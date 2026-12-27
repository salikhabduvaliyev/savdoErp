from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import PackedLine, TimeStamped, currency_field, money_field, now_time, qty_field
from apps.core.numbering import numbered
from apps.core.tenancy import TenantModel
from apps.production.models import Unit


class Warehouse(TenantModel):
    name = models.CharField(max_length=100)
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="warehouses")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_warehouse_name")]

    def __str__(self):
        return self.name


class MaterialGroup(TenantModel):
    """Tovar guruhi (kategoriya). Ichma-ich bo'lishi mumkin (MoySklad: guruhlar daraxti)."""

    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_group_name")]

    def __str__(self):
        return self.name

    def descendant_ids(self):
        """O'zi va barcha ichki guruhlari id lari."""
        ids, frontier = [self.id], [self.id]
        while frontier:
            frontier = list(MaterialGroup.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids += frontier
        return ids


class PriceType(TenantModel):
    """Narx turi: Chakana, Ulgurji, Diler..."""

    name = models.CharField(max_length=100)
    currency = currency_field()
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_pricetype_name")]

    def __str__(self):
        return self.name


BUILTIN_UNITS = {"pcs": "dona", "m": "m", "m2": "m²", "kg": "kg", "set": "to'plam"}
_UNIT_CACHE = {}  # company_id -> (vaqt, {kod: nom}); boshqa jarayonlarda 30 soniyada yangilanadi


class UnitDef(TenantModel):
    """O'lchov birligi (Sozlamalar → Ma'lumotnomalar): dona, m, m², kg, to'plam + kompaniya qo'shganlari (litr, rulon ...).
    Tovarda `unit` — shu kod; standart birliklar nomini ham o'zgartirish mumkin."""

    code = models.CharField(max_length=8)
    name = models.CharField(max_length=20)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_unit_code")]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        _UNIT_CACHE.pop(self.company_id, None)

    def delete(self, *args, **kwargs):
        _UNIT_CACHE.pop(self.company_id, None)
        return super().delete(*args, **kwargs)


def ensure_units():
    """Standart birliklar ma'lumotnomada bo'lsin (birinchi ochilganda)."""
    have = set(UnitDef.objects.values_list("code", flat=True))
    for pos, (code, name) in enumerate(BUILTIN_UNITS.items()):
        if code not in have:
            UnitDef.objects.create(code=code, name=name, position=pos)


def unit_names():
    """{kod: nom} joriy kompaniya uchun (standartlar + ma'lumotnoma)."""
    import time

    from apps.core.tenancy import current_company_id

    cid = current_company_id()
    hit = _UNIT_CACHE.get(cid)
    if hit and time.monotonic() - hit[0] < 30:
        return hit[1]
    names = dict(BUILTIN_UNITS)
    if cid is not None:
        names.update(dict(UnitDef.objects.values_list("code", "name")))
    _UNIT_CACHE[cid] = (time.monotonic(), names)
    return names


def next_product_code():
    """Keyingi raqamli kod (5 xonali): mavjud raqamli kodlarning eng kattasi + 1."""
    mx = 0
    for c in Material.objects.exclude(code="").values_list("code", flat=True):
        if c.isdigit():
            mx = max(mx, int(c))
    return str(mx + 1).zfill(5)


class Material(TenantModel, TimeStamped):
    """Tovar / nomenklatura: xomashyo, tayyor mahsulot, qayta sotiladigan tovar yoki xizmat.

    Tannarx (o'rtacha narx) `currency` valyutasida yuritiladi; sotuv narxlari — narx turlari bo'yicha.
    """

    class Type(models.TextChoices):
        # 2026-12: faqat tovar va xizmat — tovar hamma joyda (xarid, sotuv, smeta, texkarta) ishlaydi
        GOODS = "goods", "Tovar"
        SERVICE = "service", "Xizmat"

    name = models.CharField(max_length=200)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.GOODS)
    code = models.CharField("Kod", max_length=30, blank=True, db_index=True, help_text="Avtomatik: 00001, 00002…")
    sku = models.CharField("Artikul", max_length=50, blank=True)
    barcode = models.CharField("Shtrix-kod", max_length=64, blank=True)
    group = models.ForeignKey(MaterialGroup, null=True, blank=True, on_delete=models.SET_NULL)
    supplier = models.ForeignKey("crm.Counterparty", null=True, blank=True, on_delete=models.SET_NULL, related_name="supplied_products")
    unit = models.CharField(max_length=8, default=Unit.PCS, help_text="O'lchov birligi kodi (UnitDef)")
    currency = currency_field(help_text="Tannarx (xarid) valyutasi")
    purchase_price = money_field(max_digits=18, decimal_places=4, help_text="Oxirgi/rejalashtirilgan xarid narxi")
    min_price = money_field(help_text="Minimal sotuv narxi (shu narxdan arzon sotib bo'lmaydi)")
    min_price_currency = currency_field()
    weight = models.DecimalField(max_digits=12, decimal_places=3, default=0, help_text="Og'irlik, kg")
    volume = models.DecimalField(max_digits=12, decimal_places=3, default=0, help_text="Hajm, m³")
    min_qty = qty_field(help_text="Minimal qoldiq (barcha omborlar bo'yicha)")
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    system_code = models.CharField(max_length=30, blank=True, editable=False,
                                   help_text="Tizim tovari (production_service — Ishlab chiqarish xizmati)")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @numbered("product_code", attr="code")
    def save(self, *args, **kwargs):
        if not self.code:
            self.code = next_product_code()
        if self.pk and not self.is_stocked:
            old = type(self).objects.filter(pk=self.pk).values("purchase_price", "currency").first()
            if old and old["purchase_price"] > 0 and (old["purchase_price"] != Decimal(str(self.purchase_price or 0))
                                                      or old["currency"] != self.currency):
                from apps.sales.services import freeze_service_cost

                freeze_service_cost(self, old["purchase_price"], old["currency"])
        super().save(*args, **kwargs)

    def get_unit_display(self):
        return unit_names().get(self.unit, self.unit)

    @property
    def is_stocked(self):
        return self.type != self.Type.SERVICE

    def price_for(self, price_type):
        if not price_type:
            return None
        p = self.prices.filter(price_type=price_type).first()
        return p.price if p else None


class ProductPrice(TenantModel):
    product = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="prices")
    price_type = models.ForeignKey(PriceType, on_delete=models.CASCADE, related_name="prices")
    price = money_field()  # 2 xona; aniqlik asl narxda (src_price) — valyuta qaytganda narx shundan tiklanadi
    # asl narx: narx turi valyutasi almashtirilganda narx shundan o'giriladi; asl valyutaga qaytilsa — aynan shu narx
    # (necha marta almashtirilsa ham siljimaydi). Narx qo'lda o'zgartirilsa — tozalanadi (yangi narx asl bo'ladi).
    src_price = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    src_currency = models.CharField(max_length=3, blank=True, default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "price_type"], name="uniq_product_price")]


class ProductPack(TenantModel):
    """Upakovka (MoySklad "Упаковки"): bitta upakovkada nechta asosiy birlik. Masalan, quti = 12 dona, hivich = 6 m.
    Hujjat qatorida upakovka tanlansa miqdor va narx shu upakovkada kiritiladi; qoldiq asosiy birlikda qoladi."""

    product = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="packs")
    name = models.CharField(max_length=30, help_text="Upakovka nomi: quti, pachka, hivich ...")
    factor = models.DecimalField(max_digits=14, decimal_places=4, help_text="Bitta upakovkada nechta asosiy birlik")
    barcode = models.CharField("Shtrix-kod", max_length=64, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.name} ({self.factor:g})"


class Stock(TenantModel):
    material = models.ForeignKey(Material, on_delete=models.CASCADE, related_name="stocks")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="stocks")
    qty = qty_field()
    reserved = qty_field()
    avg_cost = money_field(max_digits=18, decimal_places=4)

    class Meta:
        unique_together = [("material", "warehouse")]
        ordering = ["material__name"]

    @property
    def available(self) -> Decimal:
        return self.qty - self.reserved

    @property
    def value(self) -> Decimal:
        return self.qty * self.avg_cost

    @property
    def state(self):
        from apps.core.models import SystemSettings

        return self.state_for(SystemSettings.load().stock_near_min_ratio)

    def state_for(self, ratio):
        """mavjud <= minimal → low; mavjud <= minimal × koeff. → near_min; aks holda ok."""
        minimum = self.material.min_qty
        if not minimum:
            return "ok"
        if self.available <= minimum:
            return "low"
        if self.available <= minimum * Decimal(str(ratio)):
            return "near_min"
        return "ok"


class Reservation(TenantModel):
    """Buyurtma uchun rezerv. Stock.reserved = shu jadval yig'indisi."""

    order = models.ForeignKey("orders.Order", on_delete=models.CASCADE, related_name="reservations")
    material = models.ForeignKey(Material, on_delete=models.CASCADE)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE)
    qty = qty_field()

    class Meta:
        unique_together = [("order", "material", "warehouse")]


class StockMove(TenantModel, TimeStamped):
    class Type(models.TextChoices):
        IN = "in", "Kirim"
        OUT = "out", "Chiqim"
        TRANSFER = "transfer", "Ichki o'tkazma"
        ADJUST = "adjust", "Inventarizatsiya tuzatmasi"

    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    type = models.CharField(max_length=10, choices=Type.choices)
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="moves")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="moves")
    to_warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="moves_in")
    qty = qty_field(help_text="Inventarizatsiyada: farq (+/-)")
    price = money_field(max_digits=18, decimal_places=4, help_text="Kirimda — xarid narxi; chiqimda — o'rtacha narx")
    base_price = money_field(max_digits=18, decimal_places=4, null=True, blank=True, default=None, editable=False,
                             help_text="Chiqim minusga bo'lib, keyingi kirim narxida qayta baholangan bo'lsa — dastlabki narxi")
    currency = currency_field()
    supplier = models.ForeignKey("crm.Counterparty", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_moves")
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_moves")
    sale = models.ForeignKey("sales.Sale", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_moves")
    job = models.ForeignKey("production.ProductionJob", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_moves")
    doc = models.ForeignKey("warehouse.StockDoc", null=True, blank=True, on_delete=models.PROTECT, related_name="moves")
    note = models.CharField(max_length=300, blank=True)
    is_return = models.BooleanField(default=False, help_text="Buyurtma/topshiriqqa berilgan materialning omborga qaytarilishi (kirim)")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-date", "-time", "-id"]

    @property
    def amount(self):
        return self.qty * self.price


class StockCover(TenantModel):
    """Minusga chiqqan miqdorni qoplagan kirim: chiqimning shu qismi kirim narxida baholanadi (kirim bekor qilinsa — qaytadi)."""

    out_move = models.ForeignKey(StockMove, on_delete=models.CASCADE, related_name="covers")
    in_move = models.ForeignKey(StockMove, on_delete=models.CASCADE, related_name="covering")
    qty = qty_field()


class StockDoc(TenantModel, TimeStamped):
    """Ombor/xarid hujjati (MoySklad uslubi): bir nechta pozitsiya, "o'tkazilgan" (Проведено) belgisi.

    O'tkazilganda qoldiqqa ta'sir qiladi (StockMove.doc), o'tkazilmagani — qoralama.
    """

    class Type(models.TextChoices):
        PURCHASE_ORDER = "purchase_order", "Yetkazuvchiga buyurtma"
        SUPPLY = "supply", "Qabul qilish"
        PURCHASE_RETURN = "purchase_return", "Yetkazuvchiga qaytarish"
        ENTER = "enter", "Kirim"
        LOSS = "loss", "Hisobdan chiqarish"
        MOVE = "move", "Ko'chirish"
        INVENTORY = "inventory", "Inventarizatsiya"
        SALES_RETURN = "sales_return", "Mijoz qaytarishi"

    # qaysi modul huquqi bilan ishlanadi
    MODULE = {
        "purchase_order": "purchase_orders", "supply": "supplies", "purchase_return": "purchase_returns",
        "enter": "stock_enter", "loss": "stock_loss", "move": "stock_move", "inventory": "stock_inventory",
        "sales_return": "sales_returns",
    }

    type = models.CharField(max_length=20, choices=Type.choices)
    number = models.PositiveIntegerField(editable=False)
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_docs")
    warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="docs")
    to_warehouse = models.ForeignKey(Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="docs_in")
    counterparty = models.ForeignKey("crm.Counterparty", null=True, blank=True, on_delete=models.PROTECT, related_name="stock_docs")
    currency = currency_field()
    posted = models.BooleanField(default=True, help_text="O'tkazilgan (qoldiqqa ta'sir qiladi)")
    plan_date = models.DateField(null=True, blank=True, help_text="Yetkazuvchiga buyurtma: kutilgan sana")
    source = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="derived",
                               help_text="Asos hujjat (buyurtma → qabul qilish → qaytarish)")
    sale = models.ForeignKey("sales.Sale", null=True, blank=True, on_delete=models.PROTECT, related_name="returns")
    note = models.TextField(blank=True)
    extra = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-time", "-number"]
        constraints = [models.UniqueConstraint(fields=["company", "type", "number"], name="uniq_stockdoc_number")]

    def __str__(self):
        return f"{self.get_type_display()} №{self.number}"

    @numbered("stock_doc")
    def save(self, *args, **kwargs):
        if not self.number:
            last = StockDoc.objects.filter(type=self.type).aggregate(m=models.Max("number"))["m"] or 0
            self.number = last + 1
        super().save(*args, **kwargs)

    @property
    def total(self) -> Decimal:
        return sum((i.amount for i in self.items.all()), Decimal("0"))


class StockDocItem(TenantModel, PackedLine):
    doc = models.ForeignKey(StockDoc, on_delete=models.CASCADE, related_name="items")
    material = models.ForeignKey(Material, on_delete=models.PROTECT, related_name="doc_items")
    qty = qty_field(help_text="Inventarizatsiyada — haqiqiy (sanalgan) miqdor")
    book_qty = qty_field(null=True, blank=True, help_text="Inventarizatsiya: hisobdagi qoldiq")
    price = money_field(max_digits=18, decimal_places=4)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0"))
    amount = money_field(editable=False)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def save(self, *args, **kwargs):
        if self.doc.type == StockDoc.Type.INVENTORY:
            self.pack = None  # inventarizatsiya — faqat asosiy birlikda (hisobdagi qoldiq bilan solishtiriladi)
        gross = self.apply_pack(self.material_id)
        if self.doc.type == StockDoc.Type.INVENTORY and self.book_qty is not None:
            gross = (Decimal(self.qty) - Decimal(self.book_qty)) * Decimal(self.price)  # farq summasi
        self.amount = (gross * (1 - Decimal(self.discount_pct) / 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        super().save(*args, **kwargs)
