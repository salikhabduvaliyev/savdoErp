"""Ma'lumotnomalarni (kontragent, tovar) Excel/CSV'ga chiqarish va qaytarib olish uchun umumiy asos.

Import ikki bosqichli: avval tekshirish (hammasi bajariladi va bekor qilinadi — nima yaratilishi va nima o'zgarishi
ko'rinadi), keyin tasdiqlansa saqlash. Xato qator saqlanmaydi, qolganlari saqlanadi. Bo'sh katak mavjud qiymatni
o'chirmaydi. Faqat farq qilgan kataklar yoziladi.
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.crypto import salted_hmac
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from .money import RateNotFound
from .numbering import numbering

MAX_ROWS = 5000
PREVIEW = 300  # natijada ko'rsatiladigan qatorlar
YES = {"ha", "да", "ҳа", "yes", "true", "1", "+", "faol", "активный"}
NO = {"yo'q", "йўқ", "нет", "no", "false", "0", "-", "nofaol", "неактивный"}


@dataclass
class Col:
    key: str
    header: str
    kind: str = "text"  # text | num | bool | choice | date | phone | list
    aliases: tuple = ()
    choices: list = field(default_factory=list)  # [(qiymat, nomi, *boshqa yozilishlari)]
    info: bool = False  # faqat eksportda — importda e'tiborga olinmaydi
    required: bool = False


def norm(v):
    """Solishtirish uchun: kichik harf, bitta bo'shliq, bir xil tutuq belgisi, yulduzchasiz."""
    s = re.sub(r"[ʻʼ‘’`´]", "'", str(v if v is not None else ""))
    return re.sub(r"\s+", " ", s).strip().rstrip("*").strip().casefold()


def cell_text(v):
    """Katak matni: 998901234567.0 → "998901234567" (Excel raqamlarni kasr qilib beradi)."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Ha" if v else "Yo'q"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (datetime, date)):
        return v.strftime("%d.%m.%Y")
    s = str(v).strip()
    return s[1:] if len(s) > 1 and s[0] == "'" and s[1] in "=@+-" else s  # CSV eksportidagi himoya belgisi


def parse_cell(col, v):
    """Katakdagi qiymat → saqlanadigan qiymat. Bo'sh — None. Noto'g'ri bo'lsa ValueError."""
    from apps.warehouse.excel import _num

    s = cell_text(v)
    if not s:
        return None
    if col.kind == "num":
        n = _num(s if isinstance(v, str) else v)
        if n is not None and (not n.is_finite() or n < 0):
            raise ValueError(f"\"{col.header}\" noto'g'ri: {s}")
        return n
    if col.kind == "bool":
        if norm(s) in YES:
            return True
        if norm(s) in NO:
            return False
        raise ValueError(f"\"{col.header}\" — Ha yoki Yo'q bo'lsin: {s}")
    if col.kind == "choice":
        for value, *labels in col.choices:
            if norm(s) in {norm(x) for x in (value, *labels)}:
                return value
        raise ValueError(f"\"{col.header}\": \"{s}\" topilmadi. Mumkin: {', '.join(str(c[1]) for c in col.choices) or '—'}")
    if col.kind == "date":
        if isinstance(v, (datetime, date)):
            return (v.date() if isinstance(v, datetime) else v).isoformat()
        for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(s, fmt).date().isoformat()
            except ValueError:
                continue
        raise ValueError(f"\"{col.header}\" — sana noto'g'ri: {s}")
    if col.kind == "list":
        return [x.strip() for x in re.split(r"[;,\n]", s) if x.strip()] or None
    return s


def same(col, a, b):
    """Katakdagi yangi qiymat mavjudi bilan bir xilmi (ikkalasi ham parse_cell ko'rinishida)."""
    if col.kind == "phone":
        return re.sub(r"\D", "", str(a or "")) == re.sub(r"\D", "", str(b or ""))
    if col.kind == "list":
        return sorted(map(norm, a or [])) == sorted(map(norm, b or []))
    if col.kind == "num":
        return Decimal(str(a or 0)) == Decimal(str(b or 0))
    if col.kind == "bool":
        return bool(a) == bool(b)
    return str(a if a is not None else "").strip() == str(b if b is not None else "").strip()


def show(col, v):
    """Qiymatning fayldagi va natijadagi ko'rinishi."""
    if v is None or v == "":
        return ""
    if col.kind == "bool":
        return "Ha" if v else "Yo'q"
    if col.kind == "choice":
        return next((str(c[1]) for c in col.choices if c[0] == v), str(v))
    if col.kind == "list":
        return "; ".join(v)
    if col.kind == "num":
        return f"{Decimal(str(v)).normalize():f}"
    if col.kind == "date":
        return date.fromisoformat(str(v)[:10]).strftime("%d.%m.%Y")
    return str(v)


def error_text(e, labels=None):
    labels = labels or {}
    if isinstance(e, DjangoValidationError):
        return "; ".join(e.messages)
    if isinstance(e, IntegrityError):
        return "bunday yozuv allaqachon bor"
    if isinstance(e, serializers.ValidationError):
        out = []

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("detail", "non_field_errors", "extra"):
                        walk(v)
                    else:
                        out.append(f"{labels.get(k, k)}: " + "; ".join(map(str, v if isinstance(v, (list, tuple)) else [v])))
            elif isinstance(x, (list, tuple)):
                for v in x:
                    walk(v)
            else:
                out.append(str(x))

        walk(e.detail)
        return "; ".join(out)
    return str(e)


ID_COL = Col("id", "ID (o'zgartirmang)", aliases=("ID",))
PREVIEW_ROWS = 8  # moslashtirish oynasida ko'rsatiladigan namunaviy qatorlar


def col_hint(c):
    """Ustun qanday yoziladi (shablon izohi va moslashtirish oynasi uchun)."""
    if c.choices:
        return ", ".join(str(x[1]) for x in c.choices)
    return {"num": "son", "bool": "Ha / Yo'q", "date": "kk.oo.yyyy", "list": "bir nechta bo'lsa — ; bilan"}.get(c.kind, "")


def record_id(obj):
    """Eksportdagi ID: yozuv raqami + imzo. Imzoda kompaniya va yaratilgan vaqt ham bor — boshqa kompaniya yoki
    boshqa bazadan olingan faylda tasodifan boshqa yozuvga mos kelib qolmaydi."""
    raw = f"{obj._meta.label}|{obj.company_id}|{obj.pk}|{obj.created_at.timestamp()}"
    return f"{obj.pk}-{salted_hmac('erp.import', raw, algorithm='sha256').hexdigest()[:10]}"


class Table:
    """Ma'lumotnoma jadvali. Voris: title, name, columns(), values(obj), fetch(pk), find(row), create(row), update(obj, diff)."""

    title = name = ""
    # qidirish kaliti (MoySklad "Искать по"): [(kalit, nomi)]; "auto" — find() tartibi
    match_keys = [("auto", "Avtomatik")]
    match_norm = {}  # kalit → solishtirish uchun tozalash funksiyasi (masalan, STIR — faqat raqamlar)

    def __init__(self, request):
        self.request = request
        self.load()
        self.cols = [*self.columns(), ID_COL]
        self.ids = {}
        self.by = {}
        self.match = "auto"
        self.allow_create = True

    def load(self):
        """Guruh, holat, narx turi kabi ma'lumotnomalar (xato qatordan keyin qayta yuklanadi)."""

    def index(self, obj):
        """Yozuvni qidiruvga qo'shish (voris o'z kalitlarini ham qo'shadi)."""
        self.ids[record_id(obj)] = obj

    def clean(self, row):
        """O'qilgan qatorni qidirishdan oldin tartibga keltirish."""

    def fetch(self, pk):
        """Yozuvning bazadagi holati (bog'liq ma'lumoti bilan)."""

    def build_index(self, rows):
        """Mavjud yozuvlarni bir marta o'qib, qidiruvga tayyorlash."""

    # --- eksport
    def export(self, objs, fmt):
        from apps.warehouse.excel import csv_response, xlsx_response

        def out(col, v):
            if v not in (None, "") and col.kind == "num":
                return float(v)
            return show(col, v) or None

        rows = []
        for o in objs:
            v = {**self.values(o), "id": record_id(o)}
            rows.append([out(c, v.get(c.key)) for c in self.cols])
        headers = [c.header for c in self.cols]
        if fmt == "csv":
            return csv_response(headers, rows, self.name)
        return xlsx_response([(self.title, headers, rows, None)], self.name)

    def template(self):
        from apps.warehouse.excel import xlsx_response

        cols = [c for c in self.cols if not c.info and c is not ID_COL]
        help_rows = [[c.header, "ha" if c.required else "", col_hint(c)] for c in cols]
        return xlsx_response([
            ("Import", [c.header + ("*" if c.required else "") for c in cols], [], None),
            ("Izoh", ["Ustun", "Majburiy", "Qanday yoziladi"], [*help_rows, [], *[[x] for x in self.notes()]], None),
        ], f"shablon-{self.name}")

    def notes(self):
        return ["Bo'sh katak mavjud qiymatni o'zgartirmaydi.", "Keraksiz ustunlarni o'chirib tashlash mumkin."]

    # --- import
    def auto_map(self, header):
        """Sarlavha nomlari bo'yicha ustun → maydon (taniganlari)."""
        names = {}
        for c in self.cols:
            for x in (c.header, *c.aliases):
                names.setdefault(norm(x), c)
        head, used = {}, set()
        for i, h in enumerate(header):
            c = names.get(norm(h)) if cell_text(h) else None
            if c is not None and not c.info and c.key not in used:
                head[i] = c
                used.add(c.key)
        return head

    def guess_header(self, raw, filled):
        """Sarlavha qatori: boshidagi 20 qatordan eng ko'p ustun nomi tanilgani; bo'lmasa — kamida 2 katagi to'lgan birinchi qator
        (fayl tepasidagi "Prays-list 2026" kabi sarlavha matni o'tkazib yuboriladi)."""
        def score(n):
            row = raw[n - 1]
            return (len(self.auto_map(row)), sum(1 for c in row if cell_text(c)) >= 2, -n)
        return max(filled[:20], key=score)

    def _sheet(self, upload, opts):
        """Tanlangan varaq: (varaqlar nomi, sarlavha qatori raqami, sarlavha, [(qator raqami, kataklar)])."""
        from apps.warehouse.excel import read_book

        book = read_book(upload)
        si = int(opts.get("sheet") or 0)
        if not 0 <= si < len(book):
            raise ValueError("Bunday varaq yo'q")
        raw = book[si][1]
        filled = [n for n, r in enumerate(raw, start=1) if any(cell_text(c) for c in r)]
        if not filled:
            raise ValueError("Fayl bo'sh" if len(book) == 1 else f"\"{book[si][0]}\" varag'i bo'sh")
        hr = int(opts.get("header_row") or self.guess_header(raw, filled))
        if not 1 <= hr <= len(raw) or not any(cell_text(c) for c in raw[hr - 1]):
            raise ValueError(f"{hr}-qator bo'sh — sarlavha qatorini to'g'ri ko'rsating")
        rows = [(n, raw[n - 1]) for n in filled if n > hr]
        if len(rows) > MAX_ROWS:
            raise ValueError(f"Faylda {len(rows)} qator bor. Bir martada {MAX_ROWS} tagacha yuklang")
        return [n for n, _r in book], si, hr, list(raw[hr - 1]), rows

    def read(self, upload, opts=None):
        """→ (qatorlar, {ustun: Col}, tanilmagan sarlavhalar). opts: sheet, header_row, mapping {maydon: ustun}."""
        opts = opts or {}
        _names, _si, _hr, header, rows = self._sheet(upload, opts)
        width = max([len(header), *(len(r) for _n, r in rows)])
        mapping = opts.get("mapping")
        if mapping is None:
            head = self.auto_map(header)
        else:
            fields = {c.key: c for c in self.cols if not c.info}
            head = {}
            for key, idx in mapping.items():
                if key not in fields or idx in (None, "", -1, "-1"):
                    continue
                idx = int(idx)
                if not 0 <= idx < width:
                    raise ValueError("Tanlangan ustun faylda yo'q")
                if idx in head:
                    raise ValueError(f"Bitta ustun ikki maydonga tanlangan: {head[idx].header} va {fields[key].header}")
                head[idx] = fields[key]
            if not head:
                raise ValueError("Hech bir ustun maydonga moslanmagan")
        used = {c.key for c in head.values()}
        unknown = [cell_text(h) or f"{i + 1}-ustun" for i, h in enumerate(header) if i not in head and cell_text(h)]
        if self.allow_create:
            missing = [c.header for c in self.cols if c.required and c.key not in used]
            if missing:
                raise ValueError(f"Majburiy maydon uchun ustun tanlanmagan: {', '.join(missing)}"
                                 + ("" if mapping is not None else ". Birinchi qatorda ustun nomlari bo'lsin (shablonni yuklab oling)"))
        if self.match != "auto" and self.match not in used:
            label = dict(self.match_keys).get(self.match, self.match)
            raise ValueError(f"Qidirish \"{label}\" bo'yicha — shu maydon uchun ustun tanlang")
        return rows, head, unknown

    def inspect(self, upload, opts=None):
        """Faylni to'liq ochib ko'rsatish (MoySklad "Сопоставление полей"): varaqlar, ustunlar, namunaviy qatorlar,
        avtomatik moslash taklifi va maydonlar ro'yxati."""
        names, si, hr, header, rows = self._sheet(upload, opts or {})
        width = max([len(header), *(len(r) for _n, r in rows[:PREVIEW_ROWS])])
        auto = self.auto_map(header)
        pad = lambda r: [cell_text(r[i]) if i < len(r) else "" for i in range(width)]  # noqa: E731
        return {
            "sheets": names, "sheet": si, "header_row": hr, "total": len(rows),
            "columns": [{"index": i, "header": cell_text(header[i]) if i < len(header) else "",
                         "field": auto[i].key if i in auto else None} for i in range(width)],
            "preview": [{"row": n, "cells": pad(r)} for n, r in rows[:PREVIEW_ROWS]],
            "fields": [{"key": c.key, "header": c.header, "kind": c.kind, "required": c.required, "hint": col_hint(c)}
                       for c in self.cols if not c.info],
            "match_keys": [list(x) for x in self.match_keys],
        }

    def find_by(self, key, row):
        """Tanlangan bitta maydon bo'yicha qidirish."""
        clean = self.match_norm.get(key, norm)
        value = clean(row.get(key))
        if not value:
            return None
        found = list(self.by.get(key, {}).get(value, {}).values())
        if len(found) > 1:
            label = dict(self.match_keys).get(key, key)
            raise ValueError(f"{label} \"{row.get(key)}\" bo'lgan {len(found)} ta yozuv bor — qaysi biri ekani noma'lum")
        return found[0] if found else None

    def process(self, cells, head, update):
        row = {}
        for i, c in head.items():
            v = parse_cell(c, cells[i] if i < len(cells) else None)
            if v is not None:
                row[c.key] = v
        self.clean(row)
        obj = self.ids.get(row.pop("id", None))  # o'zimiz eksport qilgan fayl — nomi yoki telefoni o'zgarsa ham shu yozuv
        obj = self.current = obj or (self.find(row) if self.match == "auto" else self.find_by(self.match, row))
        if obj is None and not self.allow_create:
            return "new_skip", None, []
        if obj is None:
            for c in self.cols:
                if c.required and c.key not in row:
                    raise ValueError(f"\"{c.header}\" to'ldirilmagan")
            obj = self.create(row)
            return "create", obj, []
        if obj.pk in self.seen:
            raise ValueError(f"\"{obj}\" faylda takrorlangan")
        before = self.values(obj)
        by_key = {c.key: c for c in self.cols}
        diff = {k: v for k, v in row.items() if not same(by_key[k], v, before.get(k))}
        if not diff:
            return "same", obj, []
        if not update:
            return "skip", obj, []
        self.update(obj, diff)
        obj = self.fetch(obj.pk)
        after = self.values(obj)
        return "update", obj, [[by_key[k].header, show(by_key[k], before.get(k)), show(by_key[k], after.get(k))] for k in diff]

    def run(self, upload, commit, update, opts=None):
        rows, head, unknown = self.read(upload, opts)
        self.seen = set()
        labels = {c.key.removeprefix("x_"): c.header for c in self.cols}
        out = {"create": 0, "update": 0, "same": 0, "skip": 0, "new_skip": 0, "errors": [], "rows": [], "unknown": unknown, "saved": commit,
               "mapped": [c.header for _i, c in sorted(head.items())]}
        # bir xil ma'lumotni ikki kishi birdan import qilsa, navbat bilan yozilsin (takror yozuv bo'lmasin)
        with numbering(f"import_{self.name}"):
            self.build_index([({c.key: cells[i] for i, c in head.items() if i < len(cells)}) for _n, cells in rows])
            for n, cells in rows:
                self.current = None
                try:
                    with transaction.atomic():
                        action, obj, changes = self.process(cells, head, update)
                except (ValueError, DjangoValidationError, serializers.ValidationError, IntegrityError, RateNotFound) as e:
                    out["errors"].append(f"{n}-qator: {error_text(e, labels)}")
                    self.load()  # bekor bo'lgan qatorda yaratilgan guruh va boshqalar esdan chiqsin
                    if self.current is not None:
                        self.index(self.fetch(self.current.pk))
                    continue
                if obj is None:  # yangi yozuv, lekin "yangilarini qo'shish" o'chirilgan
                    out[action] += 1
                    continue
                self.seen.add(obj.pk)
                if action in ("create", "update"):
                    self.index(obj)
                out[action] += 1
                if action in ("create", "update") and len(out["rows"]) < PREVIEW:
                    out["rows"].append({"row": n, "action": action, "name": str(obj), "changes": changes})
            if not commit:
                transaction.set_rollback(True)
        out["errors_count"] = len(out["errors"])
        out["errors"] = out["errors"][:200]
        return out


class ImportExportMixin:
    """ViewSet uchun: export_file/, import_template/, import_file/. Voris `table_class` va `module` beradi;
    action_perms ichida "import_file": "import", "import_template": "import", "export_file": "export" bo'lsin."""

    table_class = None

    def _need(self, what):
        if not self.request.user.can(self.module, what):
            raise PermissionDenied("Bu amal uchun huquqingiz yo'q")

    def export_rows(self):
        return self.filter_queryset(self.get_queryset())

    @action(detail=False, methods=["get"])
    def export_file(self, request):
        """?fmt=xlsx|csv (+ ro'yxat filtrlari)"""
        self._need("export")
        return self.table_class(request).export(self.export_rows(), request.query_params.get("fmt"))

    @action(detail=False, methods=["get"])
    def import_template(self, request):
        self._need("import")
        return self.table_class(request).template()

    def _import_opts(self, table):
        """So'rovdagi import sozlamalari: sheet, header_row, mapping (JSON), match, create."""
        import json

        d = self.request.data
        opts = {}
        try:
            if d.get("sheet") not in (None, ""):
                opts["sheet"] = int(d["sheet"])
            if d.get("header_row") not in (None, ""):
                opts["header_row"] = int(d["header_row"])
            if d.get("mapping"):
                m = json.loads(d["mapping"])
                if not isinstance(m, dict):
                    raise ValueError
                opts["mapping"] = m
        except (TypeError, ValueError):
            raise serializers.ValidationError({"detail": "Import sozlamalari noto'g'ri"})
        match = d.get("match") or "auto"
        if match not in dict(table.match_keys):
            raise serializers.ValidationError({"detail": "Qidirish maydoni noto'g'ri"})
        table.match = match
        table.allow_create = d.get("create") != "0" and self.request.user.can(self.module, "create")
        return opts

    def _upload(self):
        f = self.request.FILES.get("file")
        if not f:
            raise serializers.ValidationError({"detail": "Fayl tanlanmagan"})
        if f.size > 5 * 1024 * 1024:
            raise serializers.ValidationError({"detail": "Fayl juda katta (5 MB gacha)"})
        return f

    @staticmethod
    def _bad_file(e):
        msg = str(e) if isinstance(e, ValueError) else "fayl buzilgan yoki Excel fayli emas"
        return serializers.ValidationError({"detail": f"Faylni o'qib bo'lmadi: {msg}"})

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def import_inspect(self, request):
        """Faylni ochib ko'rsatish: varaqlar, ustunlar, namunaviy qatorlar va avtomatik moslash (sheet, header_row)."""
        self._need("import")
        f = self._upload()
        table = self.table_class(request)
        opts = self._import_opts(table)
        try:
            return Response(table.inspect(f, opts))
        except Exception as e:  # noqa: BLE001
            raise self._bad_file(e)

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def import_file(self, request):
        """Fayl (file), commit=1 — saqlash (aks holda faqat tekshirish), update=0 — mavjudlariga tegmaslik,
        create=0 — yangilarini qo'shmaslik, mapping={maydon: ustun}, sheet, header_row, match — qidirish maydoni."""
        self._need("import")
        f = self._upload()
        update = request.data.get("update") != "0" and request.user.can(self.module, "edit")
        table = self.table_class(request)
        opts = self._import_opts(table)
        try:
            table.read(f, opts)
            f.seek(0)
        except Exception as e:  # noqa: BLE001 — buzilgan yoki boshqa turdagi fayl
            raise self._bad_file(e)
        return Response(table.run(f, request.data.get("commit") == "1", update, opts))
