"""Kontragentlar: Excel/CSV eksport va import."""
import re

from apps.accounts.permissions import sees
from apps.core.custom_fields import CustomField
from apps.core.importer import Col, Table, cell_text, norm

from .models import Counterparty, CounterpartyGroup, CounterpartyStatus, Kind

digits = lambda v: re.sub(r"\D", "", cell_text(v))  # noqa: E731


class CounterpartyTable(Table):
    title, name = "Kontragentlar", "kontragentlar"
    match_keys = [("auto", "Avtomatik: kod → STIR → nomi va telefoni"), ("code", "Kod"), ("inn", "STIR"), ("name", "Nomi")]
    match_norm = {"inn": digits}

    def load(self):
        from apps.warehouse.models import PriceType

        self.groups = {norm(g.name): g for g in CounterpartyGroup.objects.all()}
        self.statuses = list(CounterpartyStatus.objects.all())
        self.price_types = list(PriceType.objects.all())

    def columns(self):
        self.custom = [f for f in CustomField.objects.filter(entity="counterparty")
                       if f.type not in (CustomField.Type.USER, CustomField.Type.EMPLOYEES)]
        cols = [
            Col("name", "Nomi", aliases=("Номи", "Наименование", "Название", "Kontragent", "Контрагент", "Имя", "Ism", "Name"), required=True),
            Col("code", "Kod", aliases=("Код", "Code")),
            Col("kind", "Turi", "choice", ("Тури", "Тип", "Тип контрагента"),
                [(Kind.INDIVIDUAL, "Jismoniy shaxs", "Жисмоний шахс", "Физическое лицо", "Физлицо"),
                 (Kind.LEGAL, "Yuridik shaxs", "Юридик шахс", "Юридическое лицо", "Юрлицо")]),
            Col("groups", "Guruhlar", "list", ("Гуруҳлар", "Guruh", "Гуруҳ", "Группы", "Группа")),
            Col("status", "Holat", "choice", ("Ҳолат", "Статус"), [(s.id, s.name) for s in self.statuses]),
            Col("phone", "Telefon", "phone", ("Телефон", "Phone")),
            Col("phone2", "Telefon 2", "phone", ("Телефон 2",)),
            Col("email", "Email", aliases=("E-mail", "Эл. почта", "Электронная почта")),
            Col("address", "Manzil", aliases=("Манзил", "Адрес", "Фактический адрес")),
            Col("contact_person", "Mas'ul shaxs", aliases=("Масъул шахс", "Контактное лицо")),
            Col("inn", "STIR", aliases=("СТИР", "ИНН", "INN")),
            Col("bank_name", "Bank", aliases=("Банк",)),
            Col("bank_mfo", "MFO", aliases=("МФО",)),
            Col("bank_account", "Hisob raqami", aliases=("Ҳисоб рақами", "Расчетный счет", "Расчётный счёт")),
            Col("source", "Qayerdan keldi", aliases=("Қаердан келди", "Источник")),
            Col("supplies", "Nima yetkazadi", aliases=("Нима етказади",)),
            Col("price_type", "Narx turi", "choice", ("Нарх тури", "Тип цены"), [(p.id, p.name) for p in self.price_types]),
            Col("note", "Izoh", aliases=("Изоҳ", "Комментарий", "Описание")),
            Col("is_active", "Faol", "bool", ("Фаол", "Активен")),
        ]
        used = {norm(x) for c in cols for x in (c.header, *c.aliases)} | {"mas'ul xodim", "bizga qarzi", "bizning qarzimiz"}
        kinds = {CustomField.Type.NUMBER: "num", CustomField.Type.DATE: "date", CustomField.Type.BOOL: "bool", CustomField.Type.SELECT: "choice"}
        for f in self.custom:
            header = f.name if norm(f.name) not in used else f"{f.name} (maydon)"
            used.add(norm(header))
            options = [(str(o), str(o)) for o in f.options or []]
            kind = kinds.get(f.type, "text")
            cols.append(Col(f"x_{f.key}", header, "text" if kind == "choice" and not options else kind, choices=options, required=f.required))
        cols.append(Col("owner", "Mas'ul xodim", info=True))
        if sees(self.request, "counterparties.balance"):
            cols += [Col("receivable", "Bizga qarzi", info=True), Col("payable", "Bizning qarzimiz", info=True)]
        return cols

    def values(self, o):
        v = {k: getattr(o, k) for k in ("name", "code", "kind", "phone", "phone2", "email", "address", "contact_person", "inn", "bank_name",
                                        "bank_mfo", "bank_account", "source", "supplies", "note", "is_active")}
        v.update(groups=[g.name for g in o.groups.all()], status=o.status_id, price_type=o.price_type_id,
                 owner=o.owner.full_name if o.owner_id else "", **{f"x_{f.key}": (o.extra or {}).get(f.key) for f in self.custom})
        for key in ("receivable", "payable"):
            bag = getattr(o, f"_{key}", None) or {}
            v[key] = "; ".join(f"{amount} {cur}" for cur, amount in bag.items() if float(amount))
        return v

    # --- qidirish: kod → STIR → nom (telefoni, kodi va STIRi boshqa bo'lsa — boshqa kontragent)
    def fetch(self, pk):
        return Counterparty.objects.select_related("status", "owner", "price_type").prefetch_related("groups").get(pk=pk)

    def build_index(self, rows):
        self.by = {"code": {}, "inn": {}, "name": {}}
        for o in Counterparty.objects.select_related("status", "owner", "price_type").prefetch_related("groups"):
            self.index(o)

    def index(self, o):
        super().index(o)
        for key, value in (("code", norm(o.code)), ("inn", digits(o.inn)), ("name", norm(o.name))):
            if value:
                self.by[key].setdefault(value, {})[o.pk] = o

    def find(self, row):
        code, inn, phone = norm(row.get("code")), digits(row.get("inn")), digits(row.get("phone"))
        for key, value, label in (("code", code, "Kodi"), ("inn", inn, "STIRi")):
            found = list(self.by[key].get(value, {}).values()) if value else []
            if len(found) > 1:
                raise ValueError(f"{label} \"{value}\" bo'lgan {len(found)} ta kontragent bor — qaysi biri ekani noma'lum")
            if found:
                return found[0]
        found = [o for o in self.by["name"].get(norm(row.get("name")), {}).values()
                 if not (code and o.code) and not (inn and digits(o.inn)) and not (phone and digits(o.phone) and digits(o.phone) != phone)]
        exact = [o for o in found if phone and digits(o.phone) == phone]
        found = exact or found
        if len(found) > 1:
            raise ValueError(f"\"{row.get('name')}\" nomli {len(found)} ta kontragent bor — kodi, STIRi yoki telefonini kiriting")
        return found[0] if found else None

    # --- saqlash
    def _save(self, data, obj=None):
        from .views import CounterpartySerializer

        payload = {k: v for k, v in data.items() if not k.startswith("x_") and k != "groups"}
        extra = {k[2:]: str(v) if not isinstance(v, bool) else v for k, v in data.items() if k.startswith("x_")}
        if extra or obj is None:
            payload["extra"] = extra
        if "groups" in data:
            ids = []
            for name in data["groups"]:
                g = self.groups.get(norm(name))
                if g is None:
                    g = self.groups[norm(name)] = CounterpartyGroup.objects.create(name=name[:100])
                ids.append(g.id)
            payload["groups"] = ids
        ser = CounterpartySerializer(obj, data=payload, partial=obj is not None, context={"request": self.request})
        ser.is_valid(raise_exception=True)
        return ser.save(**({} if obj is not None else {"owner": self.request.user}))

    def create(self, row):
        return self._save(row)

    def update(self, obj, diff):
        return self._save(diff, obj)

    def notes(self):
        return ["Eksport qilingan faylda kontragent ID ustuni bo'yicha topiladi. ID bo'lmasa — kodi, keyin STIRi, keyin nomi (va telefoni) bo'yicha topiladi. Topilmasa — yangisi yaratiladi.",
                "Yangi guruh nomi yozilsa, guruh o'zi yaratiladi. Holat va narx turi oldindan kiritilgan bo'lsin.", *super().notes()]
