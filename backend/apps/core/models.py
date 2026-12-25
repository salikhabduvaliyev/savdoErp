from datetime import timedelta
from decimal import Decimal

from django.db import models
from django.utils import timezone

from .tenancy import TenantManager, TenantModel, current_company_id


class Currency(models.TextChoices):
    UZS = "UZS", "so'm"
    USD = "USD", "USD"


def money_field(**kwargs):
    """Pul summasi — hech qachon float emas."""
    kwargs.setdefault("max_digits", 18)
    kwargs.setdefault("decimal_places", 2)
    kwargs.setdefault("default", Decimal("0"))
    return models.DecimalField(**kwargs)


def qty_field(**kwargs):
    kwargs.setdefault("max_digits", 14)
    kwargs.setdefault("decimal_places", 3)
    kwargs.setdefault("default", Decimal("0"))
    return models.DecimalField(**kwargs)


class PackedLine(models.Model):
    """Hujjat qatori upakovkada (MoySklad "Упаковка"): quti, hivich, pachka ...

    `qty` va `price` doim tovarning ASOSIY birligida (qoldiq, tannarx, rezerv shu bo'yicha); upakovka tanlansa
    foydalanuvchi `pack_qty` / `pack_price` kiritadi, asosiy qiymatlar ulardan hisoblanadi:
    qty = pack_qty × koeffitsiyent, price = pack_price ÷ koeffitsiyent, summa — upakovka qiymatlaridan (aniq)."""

    pack = models.ForeignKey("warehouse.ProductPack", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pack_qty = qty_field(null=True, blank=True, default=None)
    pack_price = money_field(null=True, blank=True, default=None, max_digits=18, decimal_places=4)

    class Meta:
        abstract = True

    def apply_pack(self, product_id=None):
        """Upakovka bo'yicha asosiy qty/price; qaytaradi — chegirmasiz summa (gross)."""
        pack = self.pack if self.pack_id else None
        if pack is not None and (product_id is None or pack.product_id == product_id) and self.pack_qty is not None:
            f = Decimal(pack.factor)
            pq, pp = Decimal(self.pack_qty), Decimal(self.pack_price if self.pack_price is not None else 0)
            self.pack_price = pp
            self.qty = (pq * f).quantize(Decimal("0.001"))
            self.price = (pp / f).quantize(Decimal("0.0001"))
            return pq * pp
        self.pack, self.pack_qty, self.pack_price = None, None, None
        return Decimal(self.qty) * Decimal(self.price)


class UnitPackLine(models.Model):
    """Faqat miqdori bo'lgan qator (smeta materiali, texkarta materiali) — birlikni almashtirish:
    upakovka tanlansa `pack_qty` kiritiladi, `qty` (asosiy birlikda) = pack_qty × koeffitsiyent.
    Narx (bo'lsa) doim asosiy birlikda saqlanadi."""

    pack = models.ForeignKey("warehouse.ProductPack", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pack_qty = qty_field(null=True, blank=True, default=None)

    class Meta:
        abstract = True

    def apply_unit_pack(self, product_id):
        pack = self.pack if self.pack_id else None
        if pack is not None and pack.product_id == product_id and self.pack_qty is not None:
            self.qty = (Decimal(self.pack_qty) * Decimal(pack.factor)).quantize(Decimal("0.001"))
        else:
            self.pack, self.pack_qty = None, None


BASE_CURRENCY = "UZS"


def validate_currency(code):
    """Valyuta kompaniya ma'lumotnomasida bo'lishi kerak (UZS va USD doim ruxsat)."""
    from django.core.exceptions import ValidationError

    if code in Currency.values:
        return
    if current_company_id() is None:
        return
    if not CurrencyDef.objects.filter(code=code, is_active=True).exists():
        raise ValidationError(f"Valyuta topilmadi: {code} (Sozlamalar → Valyutalar)")


def currency_field(**kwargs):
    kwargs.setdefault("max_length", 3)
    kwargs.setdefault("default", Currency.UZS)
    kwargs.setdefault("validators", [validate_currency])
    return models.CharField(**kwargs)


def now_time():
    """Hujjat vaqti (MoySklad: sana + soat) — mahalliy soat:daqiqa."""
    from django.utils import timezone

    return timezone.localtime().time().replace(second=0, microsecond=0)


def parse_time(value):
    """So'rovdagi soat ("14:05") — bo'sh bo'lsa None (hozirgi soat qo'yiladi); noto'g'ri bo'lsa xato."""
    from datetime import time

    from rest_framework.serializers import ValidationError

    if not value:
        return None
    try:
        return time.fromisoformat(str(value)).replace(second=0, microsecond=0, tzinfo=None)
    except ValueError:
        raise ValidationError({"time": "Vaqt noto'g'ri"})


class TimeStamped(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# ---------------------------------------------------------------- tenant

_CYR = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяўқғҳ",
                ["a", "b", "v", "g", "d", "e", "yo", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "x",
                 "ts", "ch", "sh", "sh", "", "i", "", "e", "yu", "ya", "o", "q", "g", "h"]))


def login_slug(name):
    """Firma nomidan login qo'shimchasi: "Sherdor Akfa" → "sherdorakfa", "Ромакс" → "romaks" (faqat a-z va 0-9)."""
    import re

    s = "".join(_CYR.get(ch, ch) for ch in (name or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)[:30]


def free_login_suffix(name, exclude=None):
    """Band bo'lmagan qo'shimcha: romax, romax2, romax3 ..."""
    base = login_slug(name) or "firma"
    qs = Company.objects.exclude(pk=exclude) if exclude else Company.objects.all()
    taken = set(qs.filter(login_suffix__startswith=base).values_list("login_suffix", flat=True))
    if base not in taken:
        return base
    n = 2
    while f"{base}{n}" in taken:
        n += 1
    return f"{base}{n}"


class Plan(models.Model):
    """Platforma tarifi (kompaniyalarga umumiy, tenant emas).

    Oylik to'lov = asosiy narx (N foydalanuvchigacha) + har bir qo'shimcha foydalanuvchi × narx.
    Misol: Standart — 5 foydalanuvchigacha 499 000, keyingi har biri +50 000.
    Imkoniyatlar hozircha faqat matn (saytda va panelda ko'rsatiladi) — modullarni cheklash keyin o'ylanadi.
    """

    name = models.CharField("Nomi", max_length=60)
    tagline = models.CharField("Kimlar uchun", max_length=160, blank=True)
    base_price = models.DecimalField("Asosiy narx (so'm/oy)", max_digits=14, decimal_places=0, default=0)
    included_users = models.PositiveIntegerField("Narxga kiradigan foydalanuvchilar", default=1)
    extra_user_price = models.DecimalField("Har bir qo'shimcha foydalanuvchi (so'm/oy)", max_digits=14, decimal_places=0, default=0)
    max_users = models.PositiveIntegerField("Foydalanuvchilar chegarasi", default=0, help_text="0 — cheklanmagan")
    features = models.JSONField("Imkoniyatlar", default=list, blank=True)
    discount_3 = models.PositiveSmallIntegerField("3 oyga chegirma, %", default=5)
    discount_6 = models.PositiveSmallIntegerField("6 oyga chegirma, %", default=10)
    discount_12 = models.PositiveSmallIntegerField("12 oyga chegirma, %", default=20)
    featured = models.BooleanField("Saytda ajratib ko'rsatish", default=False)
    is_public = models.BooleanField("Saytda ko'rinadi", default=True)
    is_active = models.BooleanField("Faol", default=True)
    order = models.PositiveSmallIntegerField("Tartib", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "base_price", "id"]

    def __str__(self):
        return self.name

    def extra_users(self, users):
        return max(0, int(users or 0) - self.included_users)

    def monthly_fee(self, users):
        """Oylik to'lov: asosiy narx + (foydalanuvchilar − narxga kiradiganlar) × qo'shimcha narx."""
        return self.base_price + self.extra_users(users) * self.extra_user_price

    def fits(self, users):
        return not self.max_users or int(users or 0) <= self.max_users

    @classmethod
    def best_for(cls, users, qs=None):
        """Foydalanuvchilar soniga sig'adigan eng arzon faol va saytdagi (ochiq) tarif — avtomatik rejim. Yashirin tarif faqat qo'lda biriktiriladi."""
        plans = [p for p in (qs if qs is not None else cls.objects.filter(is_active=True, is_public=True)) if p.fits(users)]
        return min(plans, key=lambda p: (p.monthly_fee(users), p.order, p.id), default=None)


class Company(models.Model):
    """Mijoz-kompaniya (SaaS tenant): rekvizitlar + obuna."""

    class Status(models.TextChoices):
        PENDING = "pending", "Tasdiq kutilmoqda"
        TRIAL = "trial", "Sinov muddati"
        ACTIVE = "active", "Faol (to'langan)"
        BLOCKED = "blocked", "Bloklangan"

    TRIAL_DAYS = 30  # birinchi oy bepul

    name = models.CharField("Qisqa nomi", max_length=200)
    login_suffix = models.CharField("Login qo'shimchasi", max_length=40, unique=True, null=True, blank=True,
                                    help_text="Xodim logini: ism@shu (masalan work1@romax) — firmalar orasida chalkashmaydi")
    legal_name = models.CharField("Yuridik nomi", max_length=300, blank=True)
    inn = models.CharField("STIR", max_length=20, blank=True)
    oked = models.CharField("OKED", max_length=20, blank=True)
    vat_code = models.CharField("QQS kodi", max_length=30, blank=True)
    director = models.CharField("Rahbar", max_length=200, blank=True)
    accountant = models.CharField("Bosh hisobchi", max_length=200, blank=True)
    address = models.CharField("Yuridik manzil", max_length=300, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    website = models.CharField(max_length=200, blank=True)
    bank_name = models.CharField("Bank", max_length=200, blank=True)
    bank_mfo = models.CharField("MFO", max_length=10, blank=True)
    bank_account = models.CharField("Hisob raqam", max_length=30, blank=True)
    logo = models.FileField(upload_to="company/", null=True, blank=True)

    # obuna
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.TRIAL)
    trial_ends = models.DateField(null=True, blank=True)
    paid_until = models.DateField(null=True, blank=True)
    max_users = models.PositiveIntegerField(default=0, help_text="0 — cheklanmagan")
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.SET_NULL, related_name="companies",
                             help_text="Bo'sh — avtomatik: faol foydalanuvchilar soniga mos eng arzon tarif")
    # balans modeli: to'lov balansga tushadi, har kuni kunlik narx yechiladi (oylik × 12 / 365)
    extra_users = models.PositiveIntegerField("Sotib olingan qo'shimcha foydalanuvchilar", default=0)
    balance = models.DecimalField("Balans (so'm)", max_digits=14, decimal_places=2, default=0)
    charged_through = models.DateField("Shu kungacha to'langan (yechilgan)", null=True, blank=True)
    settled_on = models.DateField(null=True, blank=True, help_text="Kunlik yechish oxirgi marta tekshirilgan sana")
    next_plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                  help_text="Rejalashtirilgan arzonroq tarif (keyingi oydan)")
    next_extra_users = models.PositiveIntegerField(null=True, blank=True)
    next_change_on = models.DateField(null=True, blank=True)
    platform_note = models.TextField(blank=True, help_text="Platforma admini izohi")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = "companies"

    @property
    def active_users(self):
        """To'lovga kiradigan foydalanuvchilar: tizimga kira oladigan (faol) loginlar. Login'siz xodimlar kirmaydi."""
        return self.users.filter(is_active=True).count()

    def effective_plan(self, users=None):
        """Biriktirilgan tarif yoki (bo'sh bo'lsa) foydalanuvchilar soniga mos eng arzon tarif."""
        if self.plan_id:
            return self.plan
        return Plan.best_for(self.active_users if users is None else users)

    def billable_extra(self, users=None, plan=None, extra=None):
        """Haqi olinadigan qo'shimcha foydalanuvchilar: sotib olingan, lekin faol foydalanuvchilardan kam emas."""
        plan = plan or self.plan
        extra = self.extra_users if extra is None else extra
        users = self.active_users if users is None else users
        return max(extra, users - plan.included_users, 0)

    def monthly_fee(self, users=None, plan=None, extra=None):
        """Tanlangan tarif: asosiy narx + qo'shimcha o'rinlar × narx. Tarif tanlanmagan — avtomatik (faol foydalanuvchilar bo'yicha)."""
        users = self.active_users if users is None else users
        if plan is not None or self.plan_id:
            p = plan or self.plan
            return p.base_price + self.billable_extra(users, p, extra) * p.extra_user_price
        p = self.effective_plan(users)
        return None if p is None else p.monthly_fee(users)

    @property
    def seats(self):
        """Tanlangan tarifdagi o'rinlar (narxga kiradigan + sotib olingan). Avtomatik rejimda — None (cheklanmaydi)."""
        return self.plan.included_users + self.extra_users if self.plan_id else None

    def seat_limit(self, users=None, scheduled=True):
        """Foydalanuvchilar soni cheklanmagan (2026-12-12 dan oylik tarif/o'rin to'lovi olib tashlangan)."""
        return 0

    @property
    def user_limit(self):
        return 0

    def seat_error(self):
        """Login yoqish yo'llari shu tekshiruvdan o'tadi. Foydalanuvchilar cheklanmagan — har doim None."""
        return None

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.trial_ends and not self.pk and self.status != self.Status.PENDING:
            self.trial_ends = timezone.localdate() + timedelta(days=self.TRIAL_DAYS)
        if not self.login_suffix:
            self.login_suffix = free_login_suffix(self.name, exclude=self.pk)
        super().save(*args, **kwargs)

    @property
    def access_until(self):
        if self.status == self.Status.ACTIVE:
            return self.paid_until
        if self.status == self.Status.TRIAL:
            return self.trial_ends
        return None

    @property
    def is_accessible(self):
        until = self.access_until
        return self.status != self.Status.BLOCKED and until is not None and until >= timezone.localdate()

    @property
    def read_only(self):
        """Muddati tugagan (lekin bloklanmagan): kirish va ko'rish mumkin, amal bajarib bo'lmaydi."""
        return self.status not in (self.Status.BLOCKED, self.Status.PENDING) and not self.is_accessible

    def approve(self):
        """Platforma admini arizani tasdiqladi: sinov muddati shu kundan boshlanadi."""
        self.status = self.Status.TRIAL
        self.trial_ends = timezone.localdate() + timedelta(days=self.TRIAL_DAYS)
        self.save(update_fields=["status", "trial_ends"])

    @property
    def days_left(self):
        until = self.access_until
        return (until - timezone.localdate()).days if until else 0


class Branch(TenantModel):
    """Filial."""

    name = models.CharField(max_length=150)
    address = models.CharField(max_length=300, blank=True)
    phone = models.CharField(max_length=50, blank=True)
    is_main = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_main", "name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_branch_name")]

    def __str__(self):
        return self.name


class CurrencyDef(TenantModel):
    """Valyutalar ma'lumotnomasi (MoySklad: "Валюты"). Asosiy valyuta — so'm (UZS).

    Kurs qo'lda kiritiladi yoki CBU'dan avtomatik olinadi (auto_update).
    """

    code = models.CharField(max_length=3, help_text="ISO kod: USD, EUR, RUB…")
    name = models.CharField(max_length=60)
    symbol = models.CharField(max_length=8, blank=True)
    is_base = models.BooleanField(default=False)
    auto_update = models.BooleanField(default=True, help_text="Kursni CBU'dan avtomatik olish")
    is_active = models.BooleanField(default=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["-is_base", "position", "code"]
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_currency_code")]

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        self.code = self.code.upper()
        super().save(*args, **kwargs)


class ExchangeRate(TenantModel):
    """Valyuta kursi sanalar bo'yicha: 1 birlik = rate so'm (har kompaniya o'zi yuritadi).

    Qoida: operatsiya sanasidagi (yoki undan oldingi eng yaqin) kurs ishlatiladi.
    `usd_uzs` — tarixiy nom, aslida "1 birlik valyuta necha so'm".
    """

    currency = models.CharField(max_length=3, default="USD")
    date = models.DateField()
    usd_uzs = models.DecimalField(max_digits=14, decimal_places=4)
    source = models.CharField(max_length=50, blank=True, default="CBU")

    class Meta:
        ordering = ["-date", "currency"]
        constraints = [models.UniqueConstraint(fields=["company", "currency", "date"], name="uniq_rate_cur_date")]

    def __str__(self):
        return f"{self.date}: 1 {self.currency} = {self.usd_uzs} so'm"

    @staticmethod
    def _drop_cache():
        from .money import _rate_cache

        cache = _rate_cache.get()
        if cache is not None:
            cache.clear()

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._drop_cache()

    def delete(self, *args, **kwargs):
        res = super().delete(*args, **kwargs)
        self._drop_cache()
        return res


def default_week_days():
    return [1, 2, 3, 4, 5]  # ISO: 1 — dushanba … 7 — yakshanba


class SystemSettings(TenantModel):
    """Kompaniyaning umumiy sozlamalari — biznes qoidalari kodda emas, shu yerda."""

    default_currency = currency_field()
    order_number_start = models.PositiveIntegerField(default=3200, help_text="Birinchi buyurtma raqami (shundan keyingi)")
    sale_number_start = models.PositiveIntegerField(default=1000, help_text="Birinchi sotuv raqami (shundan keyingi)")
    stock_near_min_ratio = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("1.20"),
                                               help_text="Mavjud ≤ minimal × shu koeffitsiyent → 'Minimalga yaqin'")
    daily_capacity = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("40"),
                                         help_text="Kalendar: kunlik sig'im, m²")
    defect_norm_pct = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("3"), help_text="Brak me'yori, %")
    working_days = models.PositiveSmallIntegerField(default=22, help_text="Eskirgan: norma endi week_days bo'yicha oyga qarab hisoblanadi")
    week_days = models.JSONField(default=default_week_days,
                                 help_text="Haftaning ish kunlari (1 — dushanba … 7 — yakshanba); oy normasi shundan hisoblanadi")
    holidays = models.JSONField(default=list, blank=True,
                                help_text="Bayram (dam olish) kunlari: [{date, name, yearly}]; yearly — har yili shu kun")
    kanban_delivered_days = models.PositiveSmallIntegerField(default=14, help_text="Kanbanda topshirilganlar necha kun ko'rinadi")
    allow_negative_stock = models.BooleanField(default=False, help_text="Sotuvda qoldiqdan ko'p sotishga ruxsat")
    production_without_stock = models.BooleanField(
        default=False, help_text="Material omborda yetishmasa ham ishlab chiqarishga ruxsat (sarf manfiy qoldiqqa yoziladi)")
    production_price_source = models.CharField(
        max_length=4, default="cost", choices=[("cost", "Tannarx"), ("sale", "Sotuv narxi")],
        help_text="Ishlab chiqarishga beriladigan tovar/material summasi qaysi narxda (faqat kompaniya egasi belgilaydi)")
    field_config = models.JSONField(default=dict, blank=True,
                                    help_text="Standart maydonlar: {entity: {key: {label, hidden}}}")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company"], name="uniq_settings_company")]

    @classmethod
    def load(cls):
        cid = current_company_id()
        if not cid:
            return cls()  # kontekstsiz — standart qiymatlar
        obj = cls.objects.filter(company_id=cid).first()
        return obj or cls.objects.create(company_id=cid)


class CustomField(TenantModel):
    """Qo'shimcha maydon (MoySklad "Дополнительные поля"): buyurtma, kontragent, sotuv uchun."""

    class Entity(models.TextChoices):
        ORDER = "order", "Buyurtma"
        COUNTERPARTY = "counterparty", "Kontragent"
        SALE = "sale", "Sotuv"

    class Type(models.TextChoices):
        TEXT = "text", "Matn"
        NUMBER = "number", "Son"
        DATE = "date", "Sana"
        BOOL = "bool", "Ha/Yo'q"
        SELECT = "select", "Ro'yxatdan tanlash"
        USER = "user", "Xodim"
        EMPLOYEES = "employees", "Xodimlar (bir yoki bir nechta)"

    entity = models.CharField(max_length=20, choices=Entity.choices)
    key = models.SlugField(max_length=50)
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.TEXT)
    options = models.JSONField(default=list, blank=True, help_text="Tanlash uchun variantlar")
    required = models.BooleanField(default=False)
    show_in_list = models.BooleanField(default=True, help_text="Ro'yxatda ustun sifatida")
    filterable = models.BooleanField(default=True)
    main = models.BooleanField(default=False, help_text="Formaning asosiy blokida (standart maydonlar qatorida)")
    production = models.BooleanField(default=False, help_text="Buyurtma: ishlab chiqarish hajmi (kv) — qiymati zayavkaga tushadi (ПВХ, ТЕРМО ...)")
    in_total = models.BooleanField(default=True, help_text="Ishlab chiqarish maydoni: jami kv'ga (montaj haqi, hajm, sotuv xizmati) "
                                                          "qo'shiladi. Oyna kabi deraza ichidagi qism uchun o'chiriladi")
    process = models.ForeignKey("production.TechProcess", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Ishlab chiqarish maydoni: ish boshlanganda shu texjarayon o'zi tanlanadi")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["entity", "position", "id"]
        constraints = [models.UniqueConstraint(fields=["company", "entity", "key"], name="uniq_custom_field_key")]

    def __str__(self):
        return f"{self.get_entity_display()}: {self.name}"


__all__ = ["CustomField", 
    "Currency", "money_field", "qty_field", "currency_field", "TimeStamped", "Company", "Branch",
    "ExchangeRate", "SystemSettings", "TenantModel", "TenantManager",
]


class NumberLock(models.Model):
    """Hujjat raqamini olishda navbat (core/numbering.py): kompaniya + hujjat turi."""

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=30)
    used = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "kind"], name="uniq_number_lock")]


class AuditLog(TenantModel):
    """Kompaniya tarixi: kim, qachon, nimani yaratdi / o'zgartirdi / o'chirdi."""

    class Action(models.TextChoices):
        CREATE = "create", "Yaratildi"
        UPDATE = "update", "O'zgartirildi"
        DELETE = "delete", "O'chirildi"
        START = "start", "Ishga tushirildi"
        STATUS = "status", "Holat o'zgardi"

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    user = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    action = models.CharField(max_length=10, choices=Action.choices)
    entity = models.CharField(max_length=30, db_index=True)
    entity_id = models.PositiveBigIntegerField(null=True, blank=True)
    title = models.CharField(max_length=250)
    changes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "entity", "entity_id"])]


class FieldTariff(TenantModel, TimeStamped):
    """Buyurtma "Xodimlar" maydoni uchun tarif (masalan, Montaj komandasi, Oyna ustalari): so'm / m².
    Buyurtma sotilganda tarif × kv maydondagi xodimlarga teng bo'lib oylikka yoziladi. kv — jami kv yoki
    buyurtmaning bitta son maydoni (Oyna ustalari — ОЙНА, m²: ishlab chiqarishga berilmaydi, jami kv'ga kirmaydi)."""

    field = models.OneToOneField(CustomField, on_delete=models.CASCADE, related_name="tariff")
    kv_field = models.ForeignKey(CustomField, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                 help_text="Qaysi kv bo'yicha: bo'sh — jami kv; aks holda buyurtmaning shu son maydoni (ОЙНА, m² ...)")
    rate = money_field(help_text="so'm / m²")
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.field.name}: {self.rate}"


def locked_company(pk):
    """Kompaniya qatorini qulflab o'qish (o'rin tekshiruvi): bir vaqtda ikki login yoqilsa ham chegara oshmasin."""
    return Company.objects.select_for_update(of=("self",)).select_related("plan", "next_plan").get(pk=pk)
