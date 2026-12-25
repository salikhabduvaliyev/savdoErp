"""Ishlab chiqarish (MoySklad tuzilmasi asosida).

  Bosqich (Operation)          — Этап: bo'lim (ijrochi), birlik, ishbay stavka, xizmat narxi
  Texjarayon (TechProcess)     — Техпроцесс: bosqichlar ketma-ketligi
  Texkarta (TechCard)          — Техкарта: mahsulot, chiqish miqdori, materiallar me'yori (bosqichga bog'lanishi mumkin)
  Ishlab chiqarish buyurtmasi  — Заказ на производство: qaysi mahsulotdan qancha va qachongacha
  Topshiriq (ProductionJob)    — Производственное задание: texkarta × miqdor YOKI mijoz buyurtmasi (smeta)
  Bosqich topshirig'i          — ProductionTask: topshiriqning bitta bosqichi (bo'lim ekrani)
  Bosqichni bajarish           — Выполнение этапа (StageCompletion): miqdor, ijrochi → material chiqimi,
                                 ishbay haq, oxirgi bosqichda mahsulot kirimi
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Max
from django.utils import timezone

from apps.core.models import Currency, TimeStamped, UnitPackLine, currency_field, money_field, now_time, qty_field
from apps.core.numbering import numbered
from apps.core.tenancy import TenantModel

ZERO = Decimal("0")


class Unit(models.TextChoices):
    PCS = "pcs", "dona"
    M = "m", "m"
    M2 = "m2", "m²"
    KG = "kg", "kg"
    SET = "set", "to'plam"


class Department(TenantModel):
    """Ishlab chiqarish bo'limi (bosqich ijrochisi): Kesish, Bo'yash, Yig'ish, Montaj..."""

    name = models.CharField(max_length=100)
    sequence = models.PositiveSmallIntegerField(default=10, help_text="Texnologik ketma-ketlik")
    daily_capacity = qty_field(help_text="Kunlik sig'im (operatsiya birligida)")
    is_production = models.BooleanField(default=True, help_text="Ishlab chiqarish bo'limi — Bo'lim ekranida ko'rinadi")

    class Meta:
        ordering = ["sequence", "name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_department_name")]

    def __str__(self):
        return self.name


class Operation(TenantModel):
    """Bosqich (Этап). O'lchov birligi bosqichga bog'langan."""

    name = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="operations")
    unit = models.CharField(max_length=8, choices=Unit.choices, default=Unit.M2)
    default_rate = money_field(help_text="Xizmat narxi (smeta B blok / bosqich tannarxi)")
    rate_currency = currency_field()
    piece_rate = money_field(help_text="Ishbay to'lov stavkasi, so'm / birlik")
    employee = models.ForeignKey("hr.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="operations",
                                 help_text="Mas'ul xodim: ijrochi ko'rsatilmasa ishbay haq shu xodimga yoziladi")
    employees = models.ManyToManyField("hr.Employee", blank=True, related_name="assigned_operations",
                                       help_text="Bosqichni bajaradigan xodimlar (topshiriqda avtomatik tanlanadi)")
    description = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["department__sequence", "name"]
        unique_together = [("name", "department")]

    def people(self):
        """Bosqichga biriktirilgan ishlaydigan xodimlar (ish boshlashda faqat shular tanlanadi)."""
        emps = list(self.employees.all()) or ([self.employee] if self.employee_id else [])
        return [e for e in emps if e.is_active]

    def __str__(self):
        return f"{self.name} / {self.department.name}"


class TechProcess(TenantModel, TimeStamped):
    """Texjarayon — bosqichlar ketma-ketligi."""

    name = models.CharField(max_length=150)
    description = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)
    order_field = models.BooleanField(default=False, help_text="Buyurtma formasida standart kv maydoni (PVX, Termo, Aldox ...)")

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uniq_techprocess_name")]

    def __str__(self):
        return self.name


class TechProcessStage(TenantModel):
    process = models.ForeignKey(TechProcess, on_delete=models.CASCADE, related_name="stages")
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="process_stages")
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]


class TechCardGroup(TenantModel):
    """Texkartalar guruhi (MoySklad: Техкарты → Группа), ichma-ich bo'lishi mumkin."""

    name = models.CharField(max_length=150)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def descendant_ids(self):
        ids, frontier = [self.id], [self.id]
        while frontier:
            frontier = list(TechCardGroup.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
            ids += frontier
        return ids


class TechCard(TenantModel, TimeStamped):
    """Texkarta: `output_qty` birlik mahsulot uchun materiallar me'yori."""

    name = models.CharField(max_length=200)
    group = models.ForeignKey(TechCardGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name="techcards")
    product = models.ForeignKey("warehouse.Material", on_delete=models.PROTECT, related_name="techcards")
    output_qty = qty_field(default=Decimal("1"))
    area = qty_field(help_text="Hajm: 1 birlik mahsulot necha m² (buyurtmada jami kv'ga qo'shiladi)")
    process = models.ForeignKey(TechProcess, null=True, blank=True, on_delete=models.PROTECT, related_name="techcards")
    note = models.CharField(max_length=300, blank=True)
    instructions = models.TextField(blank=True, help_text="Ishlab chiqarish ko'rsatmasi (MoySklad: Инструкции)")
    extra_cost = money_field(help_text="Qo'shimcha xarajat chiqish miqdori uchun, mahsulot valyutasida (MoySklad: Деньги)")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class TechCardMaterial(TenantModel, UnitPackLine):
    techcard = models.ForeignKey(TechCard, on_delete=models.CASCADE, related_name="materials")
    material = models.ForeignKey("warehouse.Material", on_delete=models.PROTECT, related_name="+")
    qty = qty_field(help_text="Texkartaning chiqish miqdori uchun")
    operation = models.ForeignKey(Operation, null=True, blank=True, on_delete=models.SET_NULL,
                                  help_text="Qaysi bosqichda sarflanadi (bo'sh — birinchi bosqichda)")

    class Meta:
        ordering = ["id"]

    def save(self, *args, **kwargs):
        self.apply_unit_pack(self.material_id)
        super().save(*args, **kwargs)


def _next_number(model, start=1):
    return max(model.objects.aggregate(m=Max("number"))["m"] or 0, start - 1) + 1


class ProductionOrder(TenantModel, TimeStamped):
    """Ishlab chiqarish buyurtmasi (Заказ на производство)."""

    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        IN_PROGRESS = "in_progress", "Jarayonda"
        DONE = "done", "Bajarildi"
        CANCELLED = "cancelled", "Bekor qilindi"

    number = models.PositiveIntegerField(editable=False)
    manual_number = models.PositiveIntegerField(null=True, blank=True, editable=False,
                                                help_text="Qo'lda (buyurtmasiz) topshiriq raqami: T-1, T-2 ...")
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    client_order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="production_orders")
    client = models.ForeignKey("crm.Counterparty", null=True, blank=True, on_delete=models.SET_NULL, related_name="manual_tasks",
                               help_text="Qo'lda topshiriq (T-…) kim uchun — ixtiyoriy")
    linked_at = models.DateTimeField(null=True, blank=True, editable=False,
                                     help_text="Qo'lda topshiriq buyurtmaga bog'langan vaqt")
    process = models.ForeignKey(TechProcess, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Mahsulotsiz buyurtma — texjarayon bosqichlari bo'yicha (stages)")
    plan_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    note = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-time", "-number"]
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_prod_order_number"),
                       models.UniqueConstraint(fields=["company", "manual_number"], name="uniq_prod_order_manual")]

    @property
    def code(self):
        return f"T-{self.manual_number}" if self.manual_number else str(self.number)

    @numbered("production_order")
    def save(self, *args, **kwargs):
        if not self.number:
            self.number = _next_number(ProductionOrder)
        super().save(*args, **kwargs)


class ProductionOrderStage(TenantModel):
    """Mahsulotsiz ishlab chiqarish buyurtmasi: bosqich va uning hajmi (kv / miqdor)."""

    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name="stages")
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="+")
    qty = qty_field()
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]


class ProductionOrderItem(TenantModel):
    """Ishlab chiqarish buyurtmasi pozitsiyasi. Texkartasi bo'lmasa (o'lchamli buyurtma) — ish boshlanganda texjarayon tanlanadi."""

    production_order = models.ForeignKey(ProductionOrder, on_delete=models.CASCADE, related_name="items")
    techcard = models.ForeignKey(TechCard, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    product = models.ForeignKey("warehouse.Material", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=255, blank=True)
    field_key = models.CharField(max_length=50, blank=True, help_text="Ishlab chiqarish maydoni kaliti (ПВХ, ТЕРМО ...)")
    order_item = models.ForeignKey("orders.OrderItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    process = models.ForeignKey(TechProcess, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
                                help_text="Hajm qatoridan (Termo, PVX ...) — ish boshlanganda shu texjarayon taklif qilinadi")
    qty = qty_field()

    class Meta:
        ordering = ["id"]


class ProductionJob(TenantModel, TimeStamped):
    """Ishlab chiqarish topshirig'i (Производственное задание)."""

    class Status(models.TextChoices):
        NEW = "new", "Yangi"
        IN_PROGRESS = "in_progress", "Jarayonda"
        DONE = "done", "Bajarildi"
        CANCELLED = "cancelled", "Bekor qilindi"

    number = models.PositiveIntegerField(editable=False)
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    branch = models.ForeignKey("core.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    production_order = models.ForeignKey(ProductionOrder, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs")
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.CASCADE, related_name="jobs",
                              help_text="Mijoz buyurtmasi (smeta asosida) — individual buyurtmalar uchun")
    techcard = models.ForeignKey(TechCard, null=True, blank=True, on_delete=models.PROTECT, related_name="jobs")
    process = models.ForeignKey(TechProcess, null=True, blank=True, on_delete=models.SET_NULL, related_name="jobs",
                                help_text="Mahsulotsiz buyurtma topshirig'i — texjarayon bosqichlari bo'yicha")
    po_item = models.ForeignKey("production.ProductionOrderItem", null=True, blank=True, on_delete=models.SET_NULL,
                                related_name="jobs", help_text="Ishlab chiqarish buyurtmasining qaysi pozitsiyasidan berilgan")
    qty = qty_field(help_text="Rejalashtirilgan miqdor (mahsulot birligida)")
    produced_qty = qty_field()
    materials_warehouse = models.ForeignKey("warehouse.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    products_warehouse = models.ForeignKey("warehouse.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    plan_start = models.DateField(null=True, blank=True)
    plan_end = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    capitalized = money_field(help_text="Omborga kirim qilingan mahsulot qiymati (mahsulot valyutasida)")
    allow_negative = models.BooleanField(default=False, help_text="Material yetmasa ham boshlash (qoldiq minusga ketadi)")
    note = models.CharField(max_length=500, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-time", "-number"]
        constraints = [models.UniqueConstraint(fields=["company", "number"], name="uniq_job_number")]

    @numbered("production_job")
    def save(self, *args, **kwargs):
        if not self.number:
            self.number = _next_number(ProductionJob)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Topshiriq №{self.number}"

    @property
    def title(self):
        """Ishchilar uchun oson: buyurtma raqami — maydon (ПВХ, ТЕРМО ...) — kv."""
        if self.techcard_id:
            return self.techcard.product.name
        if self.po_item_id and (self.order_id or (self.production_order_id and self.production_order.manual_number)):
            it = self.po_item
            head = f"Buyurtma №{self.order.number}" if self.order_id else self.production_order.code
            q = f"{Decimal(self.qty).normalize():f}"
            unit = "m²" if (it.process_id or not it.order_item_id) else (it.order_item.unit or "")
            return f"{head} · {it.name} · {q} {unit}".strip()
        if self.order_id:
            return f"Buyurtma №{self.order.number} · {self.order.client.name}"
        return "—"

    @property
    def progress(self) -> Decimal:
        tasks = list(self.tasks.all())
        if not tasks:
            return ZERO
        return sum((t.progress for t in tasks), ZERO) / len(tasks)


class ProductionTask(TenantModel, TimeStamped):
    """Topshiriqning bitta bosqichi (bo'lim boshlig'i ekranidagi kartochka)."""

    class Status(models.TextChoices):
        WAITING = "waiting", "Kutilmoqda"
        IN_PROGRESS = "in_progress", "Jarayonda"
        PAUSED = "paused", "To'xtatilgan"
        BLOCKED = "blocked", "Material yo'q"
        DONE = "done", "Tugatildi"

    job = models.ForeignKey(ProductionJob, null=True, blank=True, on_delete=models.CASCADE, related_name="tasks")
    position = models.PositiveSmallIntegerField(default=0)
    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.CASCADE, related_name="tasks")
    operation = models.ForeignKey(Operation, on_delete=models.PROTECT, related_name="tasks")
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="tasks", editable=False)
    plan_qty = qty_field()
    done_qty = qty_field()
    defect_qty = qty_field(help_text="Brak miqdori")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    deadline = models.DateField(null=True, blank=True)
    planned_date = models.DateField(null=True, blank=True, help_text="Bo'lim rejasidagi kun")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    blocked_reason = models.CharField(max_length=300, blank=True)
    drawing = models.FileField(upload_to="drawings/", null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    employees = models.ManyToManyField("hr.Employee", blank=True, related_name="assigned_tasks",
                                       help_text="Shu bosqichni bajaradigan xodimlar (ishbay haq ulardan biriga yoziladi)")
    executor = models.ForeignKey("hr.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="executor_tasks",
                                 help_text="Ish boshlanganda tanlangan yagona ijrochi: ishni shu ko'radi, haq shunga yoziladi")

    class Meta:
        ordering = ["deadline", "position", "id"]

    def save(self, *args, **kwargs):
        self.department_id = self.operation.department_id
        new = self.pk is None
        super().save(*args, **kwargs)
        if new:  # start oynasida tanlangan bitta ijrochi; tanlanmagan bo'lsa (eski usullar) — bosqichning hamma xodimlari
            emps = [self.executor] if self.executor_id else self.operation.people()
            if emps:
                self.employees.set(emps)

    def set_executor(self, employee):
        """Ijrochini almashtirish: keyingi bajarilgan ish haqi yangi ijrochiga (oldin yozilgan haq o'zgarmaydi)."""
        self.executor = employee
        self.save(update_fields=["executor", "updated_at"])
        self.employees.set([employee])

    @property
    def unit(self):
        return self.operation.unit

    @property
    def remaining(self) -> Decimal:
        return max(ZERO, self.plan_qty - self.done_qty)

    @property
    def progress(self) -> Decimal:
        if not self.plan_qty:
            return ZERO
        return min(Decimal("1"), self.done_qty / self.plan_qty)

    @property
    def is_overdue(self):
        return bool(self.deadline and self.status != self.Status.DONE and self.deadline < timezone.localdate())

    @property
    def overdue_days(self):
        if not self.is_overdue:
            return 0
        return (timezone.localdate() - self.deadline).days

    def _notify(self):
        if self.order_id:
            self.order.on_task_changed()
        if self.job_id:
            from .services import refresh_job_status

            refresh_job_status(self.job)

    # --- holat o'tishlari (bo'lim ekrani) ---
    def start(self):
        if self.status not in (self.Status.WAITING, self.Status.PAUSED, self.Status.BLOCKED):
            raise ValidationError("Topshiriqni bu holatdan boshlab bo'lmaydi")
        if self.job_id:
            prev = self.job.tasks.filter(position__lt=self.position).order_by("-position", "-id").first()
            if prev is not None and prev.done_qty <= self.done_qty:
                raise ValidationError(f"Oldingi bosqich ({prev.operation.name} — {prev.department.name}) hali bajarilmagan — "
                                      f"ish shu bosqichga yetib kelganda boshlanadi")
        from .services import task_shortages

        shortages = task_shortages(self)
        if shortages:
            self.status = self.Status.BLOCKED
            self.blocked_reason = f"Shu ish uchun ({self.remaining.normalize():f} {self.operation.get_unit_display()}) material yetarli emas: " + "; ".join(
                f"{s['material']} — kerak {s['need']}, omborda {s['available']}, yetishmaydi {s['shortage']} {s['unit']}" for s in shortages
            )
            self.save()
            return False
        self.status = self.Status.IN_PROGRESS
        self.blocked_reason = ""
        self.started_at = self.started_at or timezone.now()
        self.save()
        self._notify()
        return True

    def pause(self, reason=""):
        if self.status != self.Status.IN_PROGRESS:
            raise ValidationError("Faqat jarayondagi topshiriqni to'xtatish mumkin")
        self.status = self.Status.PAUSED
        self.note = reason or self.note
        self.save()

    def report(self, done_qty=None, defect_qty=None, employee=None, user=None):
        """Bajarilgan miqdorni kiritish — bosqichni bajarish yozuvi orqali (farq qo'shiladi)."""
        from .services import complete_stage

        if done_qty is not None:
            delta = Decimal(done_qty) - self.done_qty
            if delta < 0:
                raise ValidationError("Bajarilgan miqdorni kamaytirib bo'lmaydi")
            if delta > 0:
                complete_stage(self, delta, defect_qty=Decimal(defect_qty or 0), employee=employee, user=user)
                return
        if defect_qty is not None:
            self.defect_qty = Decimal(defect_qty)
            self.save()

    def finish(self, employee=None, user=None):
        from .services import complete_stage

        if self.status == self.Status.DONE:
            raise ValidationError("Bosqich allaqachon tugatilgan")
        if self.remaining > 0:
            complete_stage(self, self.remaining, employee=employee, user=user)
        self.refresh_from_db()
        if self.status != self.Status.DONE:
            self.status = self.Status.DONE
            self.finished_at = timezone.now()
            self.save()
            self._notify()

    def __str__(self):
        return f"{self.job_id or self.order_id} · {self.operation}"


class StageCompletion(TenantModel, TimeStamped):
    """Bosqichni bajarish (Выполнение этапа)."""

    task = models.ForeignKey(ProductionTask, on_delete=models.CASCADE, related_name="completions")
    date = models.DateField(default=timezone.localdate)
    time = models.TimeField(default=now_time, help_text="Hujjat vaqti (sana bilan birga)")
    qty = qty_field()
    defect_qty = qty_field()
    employee = models.ForeignKey("hr.Employee", null=True, blank=True, on_delete=models.SET_NULL, related_name="stage_completions")
    piece_rate = money_field()
    amount = money_field(help_text="Ishbay haq, so'm")
    note = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-date", "-time", "-id"]


class PurchaseRequest(TenantModel, TimeStamped):
    """Material yetishmasa ishlab chiqarish menejeriga avtomatik zayavka."""

    class Status(models.TextChoices):
        OPEN = "open", "Ochiq"
        ORDERED = "ordered", "Buyurtma berildi"
        CLOSED = "closed", "Yopildi"

    order = models.ForeignKey("orders.Order", null=True, blank=True, on_delete=models.SET_NULL, related_name="purchase_requests")
    job = models.ForeignKey(ProductionJob, null=True, blank=True, on_delete=models.SET_NULL, related_name="purchase_requests")
    material = models.ForeignKey("warehouse.Material", on_delete=models.PROTECT)
    qty = qty_field()
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPEN)
    note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]


__all__ = [
    "Unit", "Department", "Operation", "TechProcess", "TechProcessStage", "TechCardGroup", "TechCard", "TechCardMaterial",
    "ProductionOrder", "ProductionOrderItem", "ProductionOrderStage", "ProductionJob", "ProductionTask", "StageCompletion",
    "PurchaseRequest", "Currency",
]
