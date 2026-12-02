from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import TimeStamped, money_field, now_time, qty_field
from apps.core.tenancy import TenantModel

ZERO = Decimal("0")


class Employee(TenantModel, TimeStamped):
    """Ish haqi faqat so'mda yuritiladi."""

    class PaySystem(models.TextChoices):
        PIECE = "piece", "Ishbay"
        SALARY = "salary", "Oklad"
        SALARY_PLAN = "salary_plan", "Oklad+plan"

    full_name = models.CharField(max_length=200)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="employee")
    department = models.ForeignKey("production.Department", null=True, blank=True, on_delete=models.SET_NULL)
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="employees")
    position = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    hired_at = models.DateField("Ishga kirgan sana", null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    pay_system = models.CharField(max_length=16, choices=PaySystem.choices, default=PaySystem.SALARY)
    base_salary = money_field(help_text="Oklad, so'm / oy (to'liq ish kunlari uchun)")
    kpi_bonus_base = money_field(help_text="KPI bonus bazasi, so'm; bonus = baza × koeffitsiyent")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self):
        return self.full_name


MONTHS_UZ = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentyabr", "Oktyabr", "Noyabr", "Dekabr"]


def month_name(day):
    return f"{MONTHS_UZ[day.month - 1]} {day.year}"


def ensure_month_open(day, what="ish haqi ma'lumotlarini"):
    """Yopilgan oyga tabel, KPI, avans/ushlanma va bajarilgan ish yozilmaydi (kassadan to'lov — mumkin)."""
    from django.core.exceptions import ValidationError

    if day and MonthClose.objects.filter(month=day.replace(day=1), closed=True).exists():
        raise ValidationError(f"{month_name(day)} yopilgan — {what} o'zgartirib bo'lmaydi. "
                              "Qayta ochish: KPI va oylik → Oyni yopish (ega yoki Direktor).")


class MonthLocked(models.Model):
    """Saqlash va o'chirishda oy yopilganini tekshiradi (month yoki date maydoni bo'yicha)."""

    LOCK_WHAT = "ish haqi ma'lumotlarini"

    class Meta:
        abstract = True

    def _lock_day(self):
        return getattr(self, "month", None) or getattr(self, "date", None)

    def save(self, *args, **kwargs):
        ensure_month_open(self._lock_day(), self.LOCK_WHAT)
        if self.pk:  # boshqa oyga ko'chirilsa — eski oy ham ochiq bo'lishi kerak
            old = type(self)._base_manager.filter(pk=self.pk).first()
            if old is not None:
                ensure_month_open(old._lock_day(), self.LOCK_WHAT)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        ensure_month_open(self._lock_day(), self.LOCK_WHAT)
        return super().delete(*args, **kwargs)


class MonthClose(TenantModel):
    """Oyni yopish: vedomost va KPI shu holatda qotiriladi; qayta ochish — ega yoki Direktor, sababi bilan."""

    month = models.DateField(help_text="Oyning 1-sanasi")
    closed = models.BooleanField(default=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    snapshot = models.JSONField(default=dict, blank=True, help_text="Yopilgandagi oylik vedomost (payroll)")
    kpi = models.JSONField(default=list, blank=True, help_text="Yopilgandagi KPI natijalari")
    history = models.JSONField(default=list, blank=True, help_text="[{action, at, by, reason}] — yopish va qayta ochishlar")

    class Meta:
        ordering = ["-month"]
        constraints = [models.UniqueConstraint(fields=["company", "month"], name="uniq_month_close")]


class Timesheet(MonthLocked, TenantModel):
    """Davomat (tabel): oy bo'yicha ishlangan kunlar."""

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="timesheets")
    month = models.DateField(help_text="Oyning 1-sanasi")
    days_worked = models.PositiveSmallIntegerField(default=0)
    working_days = models.PositiveSmallIntegerField(default=22, help_text="Oydagi ish kunlari normasi")

    class Meta:
        unique_together = [("employee", "month")]


class PieceworkEntry(MonthLocked, TenantModel, TimeStamped):
    """Ishbay topshiriq bajarilishi. Summa buyurtma smetasining D blokiga tushadi."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="piecework")
    task = models.ForeignKey("production.ProductionTask", null=True, blank=True, on_delete=models.PROTECT, related_name="piecework")
    estimate_service = models.OneToOneField("orders.EstimateService", null=True, blank=True, on_delete=models.CASCADE,
                                            related_name="piecework", help_text="Texkartasiz buyurtma: smetaning B blokidagi xizmat")
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="tariff_entries",
                              help_text="Tarif bo'yicha (montaj va h.k.): buyurtma sotilganda")
    sale = models.ForeignKey("sales.Sale", null=True, blank=True, on_delete=models.CASCADE, related_name="tariff_entries")
    tariff_field = models.ForeignKey("core.CustomField", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                     help_text="Qaysi maydon tarifi (Montaj komandasi ...)")
    note = models.CharField(max_length=200, blank=True)
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    qty = qty_field()
    rate = money_field(help_text="so'm / birlik")
    amount = money_field(editable=False)

    class Meta:
        ordering = ["-date", "-time", "-id"]

    LOCK_WHAT = "bajarilgan ish (ish haqi) yozib"

    def save(self, *args, **kwargs):
        if not self.rate:
            op = self.task.operation if self.task_id else (self.estimate_service.operation if self.estimate_service_id else None)
            self.rate = op.piece_rate if op else 0
        self.amount = (Decimal(self.qty) * Decimal(self.rate)).quantize(Decimal("0.01"))
        super().save(*args, **kwargs)


class PayrollAdjustment(MonthLocked, TenantModel, TimeStamped):
    class Kind(models.TextChoices):
        ADVANCE = "advance", "Avans"
        DEDUCTION = "deduction", "Ushlanma"
        BONUS = "bonus", "Qo'shimcha mukofot"

    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="adjustments")
    month = models.DateField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    amount = money_field()
    note = models.CharField(max_length=200, blank=True)


class KpiTemplate(TenantModel):
    """KPI shabloni.

    Maketda formulalar aniqlanmagan edi. Endi:
      * direction=higher: bajarilish = fakt / reja (sotuv, muddatida topshirish)
      * direction=lower:  bajarilish = reja / fakt (brak — kam bo'lgani yaxshi)
      * cap_pct: yuqori chegara (99,4/99 = 100,4% → cap=100 bo'lsa 100%)
      * koeffitsiyent KpiScale jadvalidan (bajarilish % oralig'i bo'yicha)
    """

    class Direction(models.TextChoices):
        HIGHER = "higher", "Ko'p — yaxshi"
        LOWER = "lower", "Kam — yaxshi"

    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=20, blank=True, help_text="mln, %, ...")
    direction = models.CharField(max_length=8, choices=Direction.choices, default=Direction.HIGHER)
    source = models.CharField(max_length=16, default="manual", help_text="Fakt manbai (kpi_auto.SOURCES): manual — qo'lda")
    cap_pct = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("150"))

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_kpi_template_name")]

    def __str__(self):
        return self.name


class KpiScale(TenantModel):
    """Bajarilish foizidan koeffitsiyentga o'tish (template=None — umumiy shkala)."""

    template = models.ForeignKey(KpiTemplate, null=True, blank=True, on_delete=models.CASCADE, related_name="scale")
    min_pct = models.DecimalField(max_digits=6, decimal_places=2)
    coefficient = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["-min_pct"]


class KpiResult(MonthLocked, TenantModel, TimeStamped):
    """KPI: shablon bo'yicha (koeffitsiyent) yoki shablonsiz — kind bo'yicha:
      * seller     — sotuvchi: buyurtmalar hajmi (menejer) × bajarilishga mos foiz; pastki chegaradan kam bo'lsa — 0;
      * operator   — operator: o'z buyurtmalari (shartnoma summasi) × koeffitsiyent %;
      * production — ishlab chiqarish: bajarilgan hajm (kv); koeffitsiyent xodimning oy ish haqiga (oklad + ish) qo'llanadi.
    rate_scale: [{min_pct, rate_pct}] — rate_pct: sotuvchi/operatorda foiz, ishlab chiqarishda koeffitsiyent."""

    class Kind(models.TextChoices):
        SELLER = "seller", "Sotuvchi"
        OPERATOR = "operator", "Operator"
        PRODUCTION = "production", "Ishlab chiqarish"

    template = models.ForeignKey(KpiTemplate, null=True, blank=True, on_delete=models.PROTECT, related_name="results")
    name = models.CharField(max_length=100, blank=True, help_text="Shablonsiz KPI nomi (Sotuv rejasi ...)")
    source = models.CharField(max_length=16, blank=True, help_text="Shablonsiz KPI fakt manbai (kpi_auto.SOURCES)")
    rate_scale = models.JSONField(default=list, blank=True,
                                  help_text="[{min_pct, rate_pct}] — bajarilish ≥ min_pct bo'lsa bonus = fakt × rate_pct%")
    kind = models.CharField(max_length=12, choices=Kind.choices, blank=True, help_text="KPI turi (bo'sh — eski yozuv)")
    floor_pct = models.DecimalField(max_digits=6, decimal_places=2, default=0, help_text="Pastki chegara: bajarilish undan kam bo'lsa bonus yo'q")
    month = models.DateField()
    employee = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.CASCADE, related_name="kpi_results")
    department = models.ForeignKey("production.Department", null=True, blank=True, on_delete=models.CASCADE)
    plan = models.DecimalField(max_digits=18, decimal_places=3)
    fact = models.DecimalField(max_digits=18, decimal_places=3, default=0)

    class Meta:
        ordering = ["-month", "id"]

    @property
    def title(self):
        return self.template.name if self.template_id else (self.name or "KPI")

    @property
    def unit(self):
        if self.template_id:
            return self.template.unit
        return "kv" if self.kind == self.Kind.PRODUCTION else "so'm"

    @property
    def fact_source(self):
        return self.template.source if self.template_id else (self.source or "manual")

    @property
    def achievement_pct(self) -> Decimal:
        t = self.template
        if t is None or t.direction == KpiTemplate.Direction.HIGHER:
            pct = (self.fact / self.plan * 100) if self.plan else ZERO
        else:
            pct = (self.plan / self.fact * 100) if self.fact else Decimal("100")
        cap = Decimal(str(t.cap_pct)) if t is not None else Decimal("1000")
        return min(Decimal(pct), cap).quantize(Decimal("0.1"))

    @property
    def bonus_rate_pct(self):
        """Shablonsiz KPI: bajarilishga mos bonus foizi (shkala bo'yicha). Ishlab chiqarishda — None (koeffitsiyent)."""
        if not self.rate_scale or self.kind == self.Kind.PRODUCTION:
            return None
        pct = self.achievement_pct
        if pct < Decimal(str(self.floor_pct or 0)):
            return ZERO
        for row in sorted(self.rate_scale, key=lambda r: Decimal(str(r.get("min_pct") or 0)), reverse=True):
            if pct >= Decimal(str(row.get("min_pct") or 0)):
                return Decimal(str(row.get("rate_pct") or 0))
        return ZERO

    @property
    def bonus_amount(self) -> Decimal:
        rate = self.bonus_rate_pct
        if rate is None:
            return ZERO
        return (Decimal(self.fact) * rate / 100).quantize(Decimal("0.01"))

    @property
    def wage_coefficient(self):
        """Ishlab chiqarish KPI: ish haqiga koeffitsiyent (eng past pog'onadan kam bo'lsa — 1, ya'ni o'zgarmaydi)."""
        if self.kind != self.Kind.PRODUCTION:
            return None
        pct = self.achievement_pct
        for row in sorted(self.rate_scale or [], key=lambda r: Decimal(str(r.get("min_pct") or 0)), reverse=True):
            if pct >= Decimal(str(row.get("min_pct") or 0)):
                return Decimal(str(row.get("rate_pct") or 1))
        return Decimal("1")

    @property
    def coefficient(self) -> Decimal:
        return self.coefficient_by(None)

    def coefficient_by(self, common_scale) -> Decimal:
        """common_scale — oldindan o'qilgan umumiy shkala (None — bazadan olinadi)."""
        if self.template is None:
            return ZERO
        pct = self.achievement_pct
        scale = list(self.template.scale.all())
        if not scale:
            scale = list(KpiScale.objects.filter(template__isnull=True)) if common_scale is None else common_scale
        for row in sorted(scale, key=lambda r: r.min_pct, reverse=True):
            if pct >= row.min_pct:
                return row.coefficient
        return ZERO
