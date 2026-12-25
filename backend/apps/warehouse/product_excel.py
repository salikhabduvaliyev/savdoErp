"""Tovarlar va xizmatlar: Excel/CSV eksport va import."""
from decimal import Decimal

from apps.core.currency import company_base_currency
from apps.core.importer import Col, Table, cell_text, norm
from apps.core.models import CurrencyDef
from apps.core.numbering import lock_numbers

from .models import Material, MaterialGroup, PriceType, next_product_code

CURRENCY_NAMES = {"UZS": ("so'm", "сўм", "сум"), "USD": ("$", "dollar", "доллар"), "RUB": ("rubl", "рубль", "руб"), "EUR": ("€", "yevro", "евро")}
# harakati bor tovarda o'zgarsa, qoldiq va tannarx ma'nosi buziladi
LOCKED = {"type": "Turi", "unit": "Birlik", "currency": "Valyuta"}


def fix_code(v):
    """Excel 00012 ni 12 qilib yuboradi — raqamli kod yana 5 xonaga to'ldiriladi."""
    s = cell_text(v)
    return s.zfill(5) if s.isdecimal() else s


class ProductTable(Table):
    title, name = "Tovarlar va xizmatlar", "tovarlar"
    match_keys = [("auto", "Avtomatik: kod → shtrix-kod → artikul → nomi"), ("code", "Kod"), ("barcode", "Shtrix-kod"),
                  ("sku", "Artikul"), ("name", "Nomi")]

    def load(self):
        from apps.crm.models import Counterparty

        self.groups = {norm(g.name): g for g in MaterialGroup.objects.all()}
        self.price_types = list(PriceType.objects.all())
        self.suppliers = {}
        for c in Counterparty.objects.only("id", "name"):
            self.suppliers.setdefault(norm(c.name), []).append(c.id)

    def columns(self):
        codes = list(dict.fromkeys(["UZS", "USD", *CurrencyDef.objects.filter(is_active=True).values_list("code", flat=True)]))
        currencies = [(c, c, *CURRENCY_NAMES.get(c, ())) for c in codes]
        default = next((p for p in self.price_types if p.is_default), self.price_types[0] if self.price_types else None)
        prices = [Col(f"price_{p.id}", f"Sotuv narxi: {p.name} ({p.currency})", "num",
                      (f"Sotuv narxi: {p.name}", f"Сотув нархи: {p.name}", f"Цена: {p.name}", f"Цена продажи: {p.name}", f"Narx: {p.name}",
                       *(("Sotuv narxi", "Сотув нархи", "Цена продажи", "Narx", "Нарх", "Цена") if p == default else ())))
                  for p in self.price_types]
        return [
            Col("code", "Kod", aliases=("Код", "Code")),
            Col("sku", "Artikul", aliases=("Артикул", "SKU")),
            Col("barcode", "Shtrix-kod", aliases=("Штрих-код", "Штрихкод", "Shtrix kod", "Barcode")),
            Col("name", "Nomi", aliases=("Номи", "Tovar", "Товар", "Наименование", "Название", "Name", "Mahsulot", "Mahsulot nomi", "Tovar nomi", "Маҳсулот", "Номенклатура"), required=True),
            Col("type", "Turi", "choice", ("Тури", "Тип"),
                [("goods", "Tovar (qayta sotish)", "Tovar", "Товар"),
                 ("product", "Tayyor mahsulot", "Mahsulot", "Тайёр маҳсулот", "Готовая продукция"),
                 ("raw", "Xomashyo / material", "Xomashyo", "Material", "Хомашё", "Материал", "Сырьё", "Сырье"),
                 ("service", "Xizmat", "Хизмат", "Услуга")]),
            Col("group", "Guruh", aliases=("Гуруҳ", "Группа", "Группы")),
            Col("unit", "Birlik", "choice", ("Бирлик", "Единица измерения", "Ед. изм.", "Ед.изм.", "O'lchov", "O'lchov birligi", "Ўлчов", "Ўлчов бирлиги"),
                self._units()),
            Col("purchase_price", "Xarid narxi", "num", ("Харид нархи", "Kirim narxi", "Кирим нархи", "Закупочная цена", "Цена закупки")),
            Col("currency", "Valyuta", "choice", ("Валюта", "Xarid valyutasi"), currencies),
            *prices,
            Col("min_price", "Minimal sotuv narxi", "num", ("Минимал сотув нархи", "Минимальная цена")),
            Col("min_price_currency", "Minimal narx valyutasi", "choice", ("Минимал нарх валютаси",), currencies),
            Col("supplier", "Yetkazuvchi", aliases=("Етказувчи", "Поставщик")),
            Col("min_qty", "Minimal qoldiq", "num", ("Минимал қолдиқ", "Неснижаемый остаток", "Минимальный остаток")),
            Col("weight", "Og'irlik, kg", "num", ("Оғирлик, кг", "Вес", "Og'irlik")),
            Col("volume", "Hajm, m³", "num", ("Ҳажм, м³", "Объем", "Объём", "Hajm")),
            Col("description", "Tavsif", aliases=("Тавсиф", "Описание", "Izoh")),
            Col("is_active", "Faol", "bool", ("Фаол", "Активен")),
            Col("stock", "Qoldiq", "num", ("Қолдиқ", "Остаток"), info=True),
        ]

    @staticmethod
    def _units():
        """Standart birliklar (sinonimlari bilan) + Sozlamalardagi o'lchov birliklari (litr, rulon ...)."""
        from .models import UnitDef

        base = {"pcs": ("dona", "дона", "шт", "шт.", "штук"), "m": ("m", "м", "metr", "метр"),
                "m2": ("m²", "м²", "м2", "kv", "кв", "kv.m", "кв.м"), "kg": ("kg", "кг"),
                "set": ("to'plam", "тўплам", "komplekt", "комплект", "компл")}
        out = {k: list(v) for k, v in base.items()}
        for code, name in UnitDef.objects.values_list("code", "name"):
            out.setdefault(code, [])
            if name not in out[code]:
                out[code].insert(0, name)  # birinchisi — eksportdagi nom
        return [(k, *v) for k, v in out.items()]

    def values(self, o):
        v = {k: getattr(o, k) for k in ("code", "sku", "barcode", "name", "type", "unit", "purchase_price", "currency", "min_price",
                                        "min_price_currency", "min_qty", "weight", "volume", "description", "is_active")}
        prices = {p.price_type_id: p.price for p in o.prices.all()}
        v.update(group=o.group.name if o.group_id else "", supplier=o.supplier.name if o.supplier_id else "",
                 stock=sum((s.qty for s in o.stocks.all()), Decimal("0")) if o.is_stocked else None,
                 **{f"price_{p.id}": prices.get(p.id) for p in self.price_types})
        return v

    # --- qidirish: kod → shtrix-kod → artikul → nom
    def _objects(self):
        return Material.objects.select_related("group", "supplier").prefetch_related("prices", "stocks")

    def fetch(self, pk):
        return self._objects().get(pk=pk)

    def build_index(self, rows):
        self.by = {"code": {}, "barcode": {}, "sku": {}, "name": {}}
        for o in self._objects():
            self.index(o)
        lock_numbers("product_code")
        # kodsiz yangi tovarlarga kod ketma-ket beriladi va fayldagi kodlar bilan to'qnashmaydi
        used = [int(c) for c in (fix_code(r.get("code")) for r in rows) if c.isdecimal() and len(c) < 10]
        self.next_code = max([int(next_product_code()), *(c + 1 for c in used)])

    def index(self, o):
        super().index(o)
        for key in self.by:
            value = norm(getattr(o, key))
            if value:
                self.by[key].setdefault(value, {})[o.pk] = o

    def clean(self, row):
        if "code" in row:
            row["code"] = fix_code(row["code"])

    def find(self, row):
        for key, label in (("code", "Kodi"), ("barcode", "Shtrix-kodi"), ("sku", "Artikuli"), ("name", "Nomi")):
            value = norm(row.get(key))
            found = list(self.by[key].get(value, {}).values()) if value else []
            if key != "code" and row.get("code"):
                found = []  # kodi yozilgan, lekin topilmadi — bu yangi tovar
            if len(found) > 1:
                raise ValueError(f"{label} \"{row.get(key)}\" bo'lgan {len(found)} ta tovar bor — kodini kiriting")
            if found:
                return found[0]
        if row.get("code") and self.by["name"].get(norm(row.get("name"))):
            other = next(iter(self.by["name"][norm(row["name"])].values()))
            raise ValueError(f"\"{row['name']}\" nomli tovar bor, lekin kodi boshqa ({other.code}). Kodini to'g'rilang yoki nomini o'zgartiring")
        return None

    # --- saqlash
    def _payload(self, data):
        out = {k: v for k, v in data.items() if not k.startswith("price_") and k not in ("group", "supplier")}
        prices = {k[6:]: v for k, v in data.items() if k.startswith("price_")}
        if prices:
            out["prices"] = prices
        if "group" in data:
            g = self.groups.get(norm(data["group"]))
            if g is None:
                g = self.groups[norm(data["group"])] = MaterialGroup.objects.create(name=data["group"][:100])
            out["group"] = g.id
        if "supplier" in data:
            ids = self.suppliers.get(norm(data["supplier"]), [])
            if len(ids) != 1:
                raise ValueError(f"Yetkazuvchi \"{data['supplier']}\" " + ("topilmadi — avval kontragent qilib kiriting" if not ids else "nomli kontragent bir nechta"))
            out["supplier"] = ids[0]
        return out

    def _save(self, payload, obj=None):
        from .views import ProductSerializer

        ser = ProductSerializer(obj, data=payload, partial=obj is not None, context={"request": self.request})
        ser.is_valid(raise_exception=True)
        return ser.save()

    def create(self, row):
        payload = {"type": "goods", "unit": "pcs", "currency": company_base_currency(), **self._payload(row)}
        payload.setdefault("min_price_currency", payload["currency"])
        if not payload.get("code"):
            payload["code"] = str(self.next_code).zfill(5)
            self.next_code += 1
        return self._save(payload)

    def update(self, obj, diff):
        locked = [label for k, label in LOCKED.items() if k in diff]
        if obj.system_code and (locked or "is_active" in diff):
            raise ValueError(f"\"{obj.name}\" — tizim xizmati, uning {', '.join(locked) or 'Faol belgisi'} o'zgarmaydi")
        if locked and (obj.moves.exists() or obj.doc_items.exists() or any(s.qty or s.reserved for s in obj.stocks.all())):
            raise ValueError(f"\"{obj.name}\" hujjatlarda ishlatilgan, uning {', '.join(locked)} maydonini import bilan o'zgartirib bo'lmaydi")
        return self._save(self._payload(diff), obj)

    def notes(self):
        return ["Eksport qilingan faylda tovar ID ustuni bo'yicha, boshqa faylda kodi bo'yicha topiladi. Kodi yozilmagan bo'lsa — shtrix-kodi, artikuli, keyin nomi bo'yicha.",
                "Kod bo'sh bo'lsa, yangi tovarga kod avtomatik beriladi. Yangi guruh nomi yozilsa, guruh o'zi yaratiladi.",
                "Qoldiq import qilinmaydi — uni Ombor → Kirimlar yoki Xaridlar → Qabul qilish orqali kiriting.", *super().notes()]
