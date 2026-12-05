import re
from decimal import Decimal
from datetime import date, timedelta

from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.models import Role, User
from apps.core.models import Branch, locked_company
from apps.core.tenancy import current_branch_id
from apps.accounts.views import check_role_change
from apps.accounts.permissions import CompanyAdmin, TenantUser, allowed, guard_profit_account, module_perm, sees, user_of
from apps.finance.models import Account

from .models import (
    Employee,
    KpiResult,
    MonthClose,
    month_name,
    KpiScale,
    KpiTemplate,
    PayrollAdjustment,
    PieceworkEntry,
    Timesheet,
)
from .services import month_norm, payroll, payroll_works


@api_view(["GET"])
@permission_classes([TenantUser])
def employee_lookup(request):
    """Tanlash uchun (Montaj komandasi ...) — huquqdan qat'i nazar faqat ism va lavozim (maoshsiz).
    active=False (ishdan ketgan / boshqa filial) — yangi tanlanmaydi, lekin oldin tanlangani nomi bilan ko'rinadi."""
    bid = current_branch_id()
    return Response([{"id": e.id, "full_name": e.full_name, "position": e.position,
                      "active": e.is_active and (not bid or e.branch_id in (None, bid))}
                     for e in Employee.objects.order_by("full_name")])


EMPLOYEE_FULL = ("company.employees", "hr.kpi", "hr.give", "hr.payroll", "hr.timesheet")
# ijrochi / xodim tanlanadigan sahifalar
EMPLOYEE_PICK = ("company.departments", "orders.estimate", "production.board", "production.jobs", "production.orders", "production.stages",
                 "production.completions", "production.labor", "finance.payments", "finance.expense")


class EmployeeSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True, default=None)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    pay_system_display = serializers.CharField(source="get_pay_system_display", read_only=True)
    access = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ["id", "full_name", "user", "access", "department", "department_name", "branch", "branch_name", "position", "phone",
                  "hired_at", "note", "pay_system", "pay_system_display", "base_salary", "kpi_bonus_base", "is_active"]
        read_only_fields = ["user"]

    def get_access(self, obj):
        u = obj.user
        if not u:
            return None
        return {"username": u.username, "role": u.role_id, "role_name": u.role.name if u.role_id else None,
                "is_active": u.is_active, "last_login": u.last_login, "is_owner": u.is_owner,
                "extra_roles": [r.id for r in u.extra_roles.all()], "extra_role_names": [r.name for r in u.extra_roles.all()],
                "branches": [b.id for b in u.branches.all()], "accounts": [a.id for a in u.accounts.all()]}

    # xodimlar ro'yxati yopiq, lekin ijrochi yoki xodim tanlash kerak bo'lgan foydalanuvchiga
    BRIEF = ("id", "full_name", "department", "department_name", "branch", "branch_name", "position", "is_active")

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not hasattr(self, "_closed"):
            user = user_of(self.context.get("request"))
            self._closed = (user is not None and not allowed(user, EMPLOYEE_FULL, "view"), not sees(self.context.get("request"), "company.salary"),
                            user is not None and not user.is_company_admin)
        brief, no_salary, no_access = self._closed
        if brief:
            return {k: data[k] for k in self.BRIEF}
        if no_salary:  # Rollar → Kompaniya → Oklad va haq to'lash tizimi
            data.update(base_salary=None, kpi_bonus_base=None, pay_system=None, pay_system_display=None)
        if no_access and data["access"]:
            data["access"] = {k: data["access"][k] for k in ("username", "role_name", "extra_role_names", "is_active", "is_owner")}
        return data


def staff_login(raw, company, user=None):
    """Xodim logini firmaning qo'shimchasi bilan: "work1" → "work1@romax" (boshqa firmaniki bilan chalkashmaydi).
    Login o'zgartirilmasa — eskisi qoladi (qo'shimchasiz eski loginlar ham ishlayveradi); ega o'z loginini saqlaydi."""
    raw = (raw or "").strip()
    if user is not None and (raw.lower() == user.username.lower() or user.is_owner):
        return user.username
    local = raw.split("@", 1)[0].lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,40}", local):
        raise serializers.ValidationError({"username": "Login: kamida 2 ta belgi — lotin harflari, raqam, nuqta, chiziqcha (masalan: work1)"})
    if not company.login_suffix:
        company.save(update_fields=["login_suffix"])
    return f"{local}@{company.login_suffix}"


class AccessSerializer(serializers.Serializer):
    username = serializers.RegexField(r"^[\w.@+-]+$", max_length=150)
    password = serializers.CharField(required=False, allow_blank=True)
    role = serializers.PrimaryKeyRelatedField(queryset=Role.objects)
    extra_roles = serializers.PrimaryKeyRelatedField(many=True, queryset=Role.objects, required=False)
    accounts = serializers.PrimaryKeyRelatedField(many=True, queryset=Account.objects, required=False)
    is_active = serializers.BooleanField(default=True)
    branches = serializers.PrimaryKeyRelatedField(many=True, queryset=Branch.objects, required=False)


class TimesheetSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)

    class Meta:
        model = Timesheet
        fields = ["id", "employee", "employee_name", "month", "days_worked", "working_days"]
        extra_kwargs = {"working_days": {"required": False}}

    def validate_days_worked(self, v):
        if v > 31:
            raise serializers.ValidationError("Ishlangan kun 31 dan oshmaydi")
        return v

    def create(self, validated):
        validated.setdefault("working_days", month_norm(validated["month"]))
        return super().create(validated)


class PieceworkSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    order_number = serializers.SerializerMethodField()
    operation_name = serializers.SerializerMethodField()

    def get_order_number(self, obj):
        if obj.task_id:
            return obj.task.order.number if obj.task.order_id else None
        return obj.estimate_service.estimate.order.number if obj.estimate_service_id else None

    def get_operation_name(self, obj):
        if obj.task_id:
            return obj.task.operation.name
        return obj.estimate_service.operation.name if obj.estimate_service_id else None

    class Meta:
        model = PieceworkEntry
        fields = ["id", "employee", "employee_name", "task", "order_number", "operation_name", "date", "time", "qty", "rate", "amount"]
        read_only_fields = ["amount"]
        extra_kwargs = {"rate": {"required": False}}


class AdjustmentSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = PayrollAdjustment
        fields = ["id", "employee", "employee_name", "month", "kind", "kind_display", "amount", "note"]


class KpiScaleSerializer(serializers.ModelSerializer):
    class Meta:
        model = KpiScale
        fields = ["id", "template", "min_pct", "coefficient"]


class KpiTemplateSerializer(serializers.ModelSerializer):
    scale = KpiScaleSerializer(many=True, read_only=True)
    direction_display = serializers.CharField(source="get_direction_display", read_only=True)
    source_display = serializers.SerializerMethodField()

    class Meta:
        model = KpiTemplate
        fields = ["id", "name", "unit", "direction", "direction_display", "source", "source_display", "cap_pct", "scale"]

    def get_source_display(self, obj):
        from .kpi_auto import SOURCES

        return dict(SOURCES).get(obj.source, obj.source)

    def validate_source(self, v):
        from .kpi_auto import SOURCES

        if v not in dict(SOURCES):
            raise serializers.ValidationError("Noto'g'ri manba")
        return v


class KpiResultSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(source="title", read_only=True)
    unit = serializers.SerializerMethodField()
    source_code = serializers.CharField(source="fact_source", read_only=True)
    subject = serializers.SerializerMethodField()
    achievement_pct = serializers.DecimalField(max_digits=7, decimal_places=1, read_only=True)
    coefficient = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    bonus_rate_pct = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True, allow_null=True)
    bonus_amount = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)

    wage_coefficient = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True, allow_null=True)

    def get_unit(self, obj):
        return obj.unit

    class Meta:
        model = KpiResult
        fields = ["id", "template", "template_name", "name", "unit", "source", "source_code", "month", "employee", "department",
                  "subject", "plan", "fact", "achievement_pct", "coefficient", "rate_scale", "bonus_rate_pct", "bonus_amount",
                  "kind", "floor_pct", "wage_coefficient"]
        read_only_fields = ["kind", "floor_pct"]
        extra_kwargs = {"fact": {"required": False}, "template": {"required": False}}

    def get_subject(self, obj):
        return obj.employee.full_name if obj.employee_id else (obj.department.name if obj.department_id else "—")

    def validate(self, attrs):
        if not attrs.get("employee") and not attrs.get("department"):
            raise serializers.ValidationError("Xodim yoki bo'limni tanlang")
        if not attrs.get("template") and not attrs.get("name") and not getattr(self.instance, "pk", None):
            raise serializers.ValidationError({"template": "Ko'rsatkichni tanlang"})
        return attrs


class EmployeeViewSet(viewsets.ModelViewSet):
    module = "company.employees"
    read_also = (*EMPLOYEE_FULL, *EMPLOYEE_PICK)
    def get_queryset(self):
        qs = Employee.objects.select_related("department", "branch", "user__role").prefetch_related("user__branches", "user__extra_roles", "user__accounts")
        bid = current_branch_id()
        return qs.filter(Q(branch_id=bid) | Q(branch__isnull=True)) if bid else qs

    serializer_class = EmployeeSerializer
    filterset_fields = ["department", "pay_system", "is_active"]
    search_fields = ["full_name", "phone", "position"]

    def _check_salary_edit(self, serializer):
        if not self.request.user.can_edit("company.salary"):
            for k in ("base_salary", "kpi_bonus_base", "pay_system"):
                serializer.validated_data.pop(k, None)

    def perform_create(self, serializer):
        self._check_salary_edit(serializer)
        serializer.save()

    def perform_update(self, serializer):
        self._check_salary_edit(serializer)
        emp = serializer.save()
        if emp.user_id and emp.user.department_id != emp.department_id:
            emp.user.department_id = emp.department_id
            emp.user.save(update_fields=["department"])

    def perform_destroy(self, instance):
        from django.db.models import ProtectedError

        try:
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError("Xodimda ishbay yozuvlari bor — o'chirib bo'lmaydi, nofaol qiling")

    @action(detail=True, methods=["post", "delete"], permission_classes=[CompanyAdmin])
    def access(self, request, pk=None):
        """Tizimga kirish: login, parol, rollar, kassalar (faqat kompaniya egasi va Direktor). DELETE — bloklash."""
        emp = self.get_object()
        guard_profit_account(request.user, emp.user)
        if request.method == "DELETE":
            if emp.user_id:
                if emp.user == request.user:
                    raise serializers.ValidationError("O'zingizni bloklay olmaysiz")
                emp.user.is_active = False
                emp.user.save(update_fields=["is_active"])
            return Response(self.get_serializer(emp).data)
        s = AccessSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        with transaction.atomic():
            user = emp.user
            d["username"] = staff_login(d["username"], request.user.company, user)
            if User.objects.filter(username__iexact=d["username"]).exclude(pk=user.pk if user else None).exists():
                raise serializers.ValidationError({"username": "Bu login band"})
            if user is None:
                if not d.get("password"):
                    raise serializers.ValidationError({"password": "Yangi foydalanuvchi uchun parol kiriting"})
                user = User(username=d["username"], company=request.user.company)
            if d["is_active"] and not (user.pk and user.is_active):  # yangi yoki qayta yoqilayotgan login — o'rin kerak
                err = locked_company(request.user.company_id).seat_error()
                if err:
                    raise serializers.ValidationError(err)
            if user.is_owner and not d["is_active"]:
                raise serializers.ValidationError("Kompaniya egasining roli va holatini o'zgartirib bo'lmaydi")
            check_role_change(request.user, user, d)
            if user == request.user and not d["is_active"]:
                raise serializers.ValidationError("O'zingizni bloklay olmaysiz")
            user.username = d["username"]
            user.role = d["role"]
            user.is_active = d["is_active"]
            user.department_id = emp.department_id
            parts = emp.full_name.split(" ", 1)
            user.first_name, user.last_name = parts[0], (parts[1] if len(parts) > 1 else "")
            user.phone = emp.phone
            if d.get("password"):
                validate_password(d["password"], user)
                user.set_password(d["password"])
            user.save()
            for k in ("branches", "extra_roles", "accounts"):
                if k in d:
                    getattr(user, k).set(d[k])
            if emp.user_id != user.id:
                emp.user = user
                emp.save(update_fields=["user"])
        return Response(self.get_serializer(emp).data)


class TimesheetViewSet(viewsets.ModelViewSet):
    module = "hr.timesheet"
    read_also = ("hr.payroll",)
    action_perms = {"destroy": "edit"}  # qo'lda kiritilgan kunni bekor qilish — yana avtomatik hisoblanadi
    def get_queryset(self):
        return Timesheet.objects.select_related("employee")

    serializer_class = TimesheetSerializer
    filterset_fields = ["employee", "month"]


class PieceworkViewSet(viewsets.ModelViewSet):
    module = "hr.payroll"
    action_perms = {k: "hr.timesheet:edit" for k in ("create", "update", "partial_update", "destroy")}
    def get_queryset(self):
        return PieceworkEntry.objects.select_related("employee", "task__order", "task__operation",
                                                     "estimate_service__operation", "estimate_service__estimate__order")

    serializer_class = PieceworkSerializer
    filterset_fields = ["employee", "task", "task__order"]


class AdjustmentViewSet(viewsets.ModelViewSet):
    module = "hr.payroll"
    action_perms = {k: "hr.timesheet:edit" for k in ("create", "update", "partial_update", "destroy")}
    def get_queryset(self):
        return PayrollAdjustment.objects.select_related("employee")

    serializer_class = AdjustmentSerializer
    filterset_fields = ["employee", "month", "kind"]


def ensure_kpi_defaults():
    """Yangi kompaniyada KPI bo'sh bo'lmasin: standart shablonlar va umumiy koeffitsiyent shkalasi."""
    if not KpiTemplate.objects.exists():
        for name, unit, direction, cap, src in [("Sotuv rejasi", "mln so'm", "higher", 150, "sales_amount"),
                                                ("Muddatida topshirish", "%", "higher", 100, "on_time_pct"),
                                                ("Ishlab chiqarish hajmi", "birlik", "higher", 150, "done_qty"),
                                                ("Brak (nuqson)", "%", "lower", 150, "defect_pct")]:
            KpiTemplate.objects.create(name=name, unit=unit, direction=direction, cap_pct=cap, source=src)
    if not KpiScale.objects.filter(template__isnull=True).exists():
        for mn, k in [(110, "1.2"), (100, "1.0"), (90, "0.8"), (0, "0")]:
            KpiScale.objects.create(min_pct=mn, coefficient=Decimal(k))


class KpiTemplateViewSet(viewsets.ModelViewSet):
    module = "hr.give"
    read_also = ("hr.kpi",)

    def get_queryset(self):
        ensure_kpi_defaults()
        return KpiTemplate.objects.prefetch_related("scale")

    def perform_destroy(self, instance):
        if instance.results.exists():
            raise serializers.ValidationError({"detail": "Shablon bo'yicha natijalar bor — avval ularni o'chiring"})
        instance.delete()

    serializer_class = KpiTemplateSerializer


class KpiScaleViewSet(viewsets.ModelViewSet):
    module = "hr.give"
    read_also = ("hr.kpi",)

    def get_queryset(self):
        ensure_kpi_defaults()
        return KpiScale.objects.all()

    serializer_class = KpiScaleSerializer
    filterset_fields = ["template"]


class KpiResultViewSet(viewsets.ModelViewSet):
    module = ("hr.kpi", "hr.give")
    def get_queryset(self):
        return KpiResult.objects.select_related("template", "employee", "department").prefetch_related("template__scale")

    action_perms = {"assign": "create", "rules": "view"}

    def list(self, request, *args, **kwargs):
        # avtomatik faktlar (sotuv, ishbay, bajarilgan ish...) har ochilganda yangilanadi
        m = request.query_params.get("month")
        if m:
            from .kpi_auto import refresh_month

            refresh_month(date.fromisoformat(m))
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        self._fill(serializer.save())

    def perform_update(self, serializer):
        self._fill(serializer.save())

    @staticmethod
    def _fill(r):
        from .kpi_auto import compute_fact

        fact = compute_fact(r.template or r, r.month, employee=r.employee, department=r.department_id if not r.employee_id else None)
        if fact is not None:
            r.fact = fact
            r.save(update_fields=["fact", "updated_at"])

    # KPI turlari: nomi va fakt manbai (turi tanlanadi — manba o'zi belgilanadi)
    KINDS = {"seller": ("Sotuv rejasi", "orders_amount"), "operator": ("Operator rejasi", "operator_orders"),
             "production": ("Ishlab chiqarish rejasi", "done_qty")}

    @action(detail=False, methods=["get"])
    def rules(self, request):
        """Har bir KPI turining oxirgi qoidalari (keyingi oyda o'zi to'ldiriladi): {kind: {scale, floor_pct}}."""
        out = {}
        for r in KpiResult.objects.filter(kind__in=self.KINDS, template__isnull=True).order_by("-month", "-id").only("kind", "rate_scale", "floor_pct"):
            out.setdefault(r.kind, {"scale": r.rate_scale, "floor_pct": str(r.floor_pct)})
        return Response(out)

    @action(detail=False, methods=["post"])
    def assign(self, request):
        """KPI berish (shablonsiz): {month, kind, rows: [{employee, plan}], scale: [{min_pct, rate_pct}], floor_pct}.
        Sotuvchi/operator: bonus = fakt × bajarilishga mos foiz; ishlab chiqarish: ish haqi × koeffitsiyent."""
        from django.db import transaction

        d = request.data
        try:
            month = date.fromisoformat(str(d.get("month") or ""))
        except ValueError:
            raise serializers.ValidationError({"month": "Oyni tanlang"})
        month = month.replace(day=1)
        kind = d.get("kind") or ""
        if kind and kind not in self.KINDS:
            raise serializers.ValidationError({"kind": "Noma'lum KPI turi"})
        name = (d.get("name") or (self.KINDS[kind][0] if kind else "Sotuv rejasi")).strip()[:100]
        source = self.KINDS[kind][1] if kind else (d.get("source") or "sales_amount")
        from .kpi_auto import SOURCES

        if source not in dict(SOURCES):
            raise serializers.ValidationError({"source": "Noma'lum manba"})
        scale = []
        for r in d.get("scale") or []:
            try:
                row = {"min_pct": float(r.get("min_pct") or 0), "rate_pct": float(r.get("rate_pct") or 0)}
            except (TypeError, ValueError):
                raise serializers.ValidationError({"scale": "Shkala qiymatlari son bo'lsin"})
            if row["min_pct"] < 0 or row["rate_pct"] < 0:
                raise serializers.ValidationError({"scale": "Shkala qiymatlari manfiy bo'lmaydi"})
            scale.append(row)
        if not scale:
            raise serializers.ValidationError({"scale": "Kamida bitta qator kiriting (reja bajarilishi % → bonus)"})
        if len({r["min_pct"] for r in scale}) != len(scale):
            raise serializers.ValidationError({"scale": "Bir xil «reja ≥ %» qiymati ikki marta yozilgan"})
        try:
            floor = Decimal(str(d.get("floor_pct") or 0)) if kind == "seller" else Decimal("0")
        except Exception:
            raise serializers.ValidationError({"floor_pct": "Pastki chegara son bo'lsin"})
        rows = d.get("rows") or []
        if not rows:
            raise serializers.ValidationError({"rows": "Xodimlarni tanlang"})
        out = []
        with transaction.atomic():
            for r in rows:
                emp = Employee.objects.filter(pk=r.get("employee")).first()
                if emp is None:
                    raise serializers.ValidationError({"rows": "Xodim topilmadi"})
                try:
                    plan = Decimal(str(r.get("plan") or 0))
                except Exception:
                    raise serializers.ValidationError({"rows": f"{emp.full_name}: reja noto'g'ri"})
                obj = KpiResult.objects.filter(pk=r.get("id")).first() if r.get("id") else None
                if obj is None:
                    obj = KpiResult.objects.filter(month=month, employee=emp, template__isnull=True, name=name, kind=kind).first() \
                        or KpiResult(month=month, employee=emp, template=None)
                if plan <= 0:
                    raise serializers.ValidationError({"rows": f"{emp.full_name}: reja kiritilmagan"})
                obj.name, obj.source, obj.plan, obj.rate_scale, obj.month = name, source, plan, scale, month
                obj.kind, obj.floor_pct = kind, floor
                obj.save()
                self._fill(obj)
                out.append(obj.pk)
        qs = self.get_queryset().filter(pk__in=out)
        return Response(KpiResultSerializer(qs, many=True).data)

    serializer_class = KpiResultSerializer
    filterset_fields = ["month", "employee", "department", "template", "kind"]


@api_view(["GET"])
@permission_classes([module_perm(("hr.payroll", "hr.timesheet"))])
def payroll_view(request):
    m = request.query_params.get("month")
    month = date.fromisoformat(m) if m else timezone.localdate().replace(day=1)
    data = payroll(month)
    if not sees(request, "hr.payroll"):  # faqat Davomat: kunlar, summalarsiz
        keep = ("employee", "name", "department", "pay_system", "pay_system_display", "is_active", "timesheet", "days", "norm")
        data = {**{k: data[k] for k in ("month", "employees", "currency")}, "totals": None, "rows": [{k: r[k] for k in keep} for r in data["rows"]]}
    return Response(data)


def _month_arg(raw):
    try:
        return date.fromisoformat(str(raw or "")).replace(day=1)
    except ValueError:
        raise serializers.ValidationError({"month": "Oyni tanlang"})


def month_checks(month):
    """Yopishdan oldingi tekshiruv: [{key, level, title, items}] — level: warn (e'tibor bering) | info."""
    from .kpi_auto import refresh_month
    from .services import month_range, payroll_live

    start, end = month_range(month)
    refresh_month(start)
    pay = payroll_live(start)
    sheets = set(Timesheet.objects.filter(month=start).values_list("employee_id", flat=True))
    no_tabel = [r["name"] for r in pay["rows"] if r["pay_system"] != Employee.PaySystem.PIECE and r["is_active"] and r["employee"] not in sheets]
    zero_kpi = [f"{r.employee.full_name if r.employee_id else r.department} — {r.title}"
                for r in KpiResult.objects.filter(month=start, fact=0).select_related("employee", "department", "template")]
    som = lambda v: f"{'−' if Decimal(v) < 0 else ''}{abs(Decimal(v)):,.0f} so'm".replace(",", " ")  # noqa: E731
    over = [f"{r['name']}: {som(r['net'])}" for r in pay["rows"] if Decimal(r["net"]) < 0]
    unpaid = [f"{r['name']}: {som(r['net'])}" for r in pay["rows"] if Decimal(r["net"]) > 0]
    from apps.production.models import ProductionTask

    open_tasks = ProductionTask.objects.filter(created_at__date__lt=end).exclude(status__in=["done", "cancelled"]).count()
    checks = [
        ("tabel", "warn", "Tabel kiritilmagan (kunlar ish kalendaridan olinadi)", no_tabel),
        ("kpi", "warn", "KPI fakti 0", zero_kpi),
        ("over", "warn", "Ortiqcha to'langan (manfiy qoldiq)", over),
        ("unpaid", "info", "To'lanmagan qoldiq — yopilgandan keyin ham kassadan to'lanadi", unpaid),
        ("tasks", "info", f"Tugallanmagan bosqichlar: {open_tasks} ta — keyin bajarilsa, bajarilgan kuni oyiga yoziladi", []),
    ]
    return [{"key": k, "level": lvl, "title": t, "items": items} for k, lvl, t, items in checks if items or (k == "tasks" and open_tasks)], pay


def _close_info(mc):
    if mc is None:
        return None
    return {"closed": mc.closed, "closed_at": mc.closed_at, "closed_by": mc.closed_by.full_name if mc.closed_by else None,
            "history": mc.history}


@api_view(["GET"])
@permission_classes([module_perm("hr.close")])
def month_close_list(request):
    """Oxirgi 12 oy holati."""
    from .services import wages_start

    today = timezone.localdate().replace(day=1)
    by = {m.month: m for m in MonthClose.objects.select_related("closed_by")}
    first = min([wages_start(), *by]) if by else wages_start()
    rows, m = [], today
    while m >= first and len(rows) < 12:
        rows.append({"month": m, "current": m == today, **(_close_info(by.get(m)) or {"closed": False})})
        m = (m - timedelta(days=1)).replace(day=1)
    return Response(rows)


@api_view(["GET"])
@permission_classes([module_perm("hr.close")])
def month_close_view(request):
    """?month= — holati, tekshiruv va vedomost jami."""
    month = _month_arg(request.query_params.get("month"))
    mc = MonthClose.objects.filter(month=month).select_related("closed_by").first()
    if mc and mc.closed:
        from .services import payroll

        pay = payroll(month)
        return Response({"month": month, "state": _close_info(mc), "checks": [], "totals": pay["totals"], "employees": pay["employees"],
                         "kpi": mc.kpi, "can_close": False})
    checks, pay = month_checks(month)
    today = timezone.localdate().replace(day=1)
    return Response({"month": month, "state": _close_info(mc), "checks": checks, "totals": pay["totals"], "employees": pay["employees"],
                     "can_close": month < today, "why": None if month < today else "Faqat tugagan oy yopiladi"})


@api_view(["POST"])
@permission_classes([module_perm("hr.close")])
def month_close_action(request):
    """{month, action: close|reopen, reason} — yopish (hr.close tahrirlash), qayta ochish (faqat ega yoki Direktor)."""
    from django.db import transaction

    from apps.core.models import AuditLog

    from .services import payroll_live

    d = request.data
    month = _month_arg(d.get("month"))
    act = d.get("action")
    if act == "close":
        if not request.user.can("hr.close", "edit"):
            raise PermissionDenied("Oyni yopish huquqi yo'q")
        if month >= timezone.localdate().replace(day=1):
            raise serializers.ValidationError({"detail": "Faqat tugagan oy yopiladi"})
    elif act == "reopen":
        if not request.user.is_company_admin:
            raise PermissionDenied("Oyni faqat kompaniya egasi yoki Direktor qayta ochadi")
        reason = str(d.get("reason") or "").strip()
        if len(reason) < 3:
            raise serializers.ValidationError({"reason": "Qayta ochish sababini yozing"})
    else:
        raise serializers.ValidationError({"action": "Noma'lum amal"})
    with transaction.atomic():
        mc = MonthClose.objects.select_for_update().filter(month=month).first() or MonthClose(month=month, closed=False)
        now = timezone.now()
        if act == "close":
            if mc.closed:
                raise serializers.ValidationError({"detail": "Bu oy allaqachon yopilgan"})
            from .kpi_auto import refresh_month

            refresh_month(month)
            snap = payroll_live(month)
            mc.snapshot = {k: v for k, v in snap.items() if k != "closed"}
            mc.kpi = KpiResultSerializer(KpiResult.objects.filter(month=month).select_related("template", "employee", "department"),
                                         many=True).data
            mc.closed, mc.closed_at, mc.closed_by = True, now, request.user
            mc.history = [*mc.history, {"action": "close", "at": now.isoformat(), "by": request.user.full_name}]
        else:
            if not mc.closed:
                raise serializers.ValidationError({"detail": "Bu oy yopilmagan"})
            mc.closed = False
            mc.history = [*mc.history, {"action": "reopen", "at": now.isoformat(), "by": request.user.full_name, "reason": reason}]
        mc.save()
        AuditLog.objects.create(company_id=request.user.company_id, user=request.user, action=AuditLog.Action.STATUS, entity="month_close",
                                entity_id=mc.pk, title=f"{month_name(month)}: {'yopildi' if act == 'close' else 'qayta ochildi'}"[:250],
                                changes={"reason": d.get("reason")} if act == "reopen" else {})
    return Response({"month": month, "state": _close_info(mc)})


@api_view(["GET"])
@permission_classes([module_perm(("hr.payroll", "finance.payments"))])
def employee_balance_view(request):
    """Xodim bilan hisob: ?employee=&date= (kassadan pul berishda — oylik vedomost bilan bir xil hisob)."""
    from .services import employee_balance

    raw = request.query_params.get("employee") or ""
    emp = Employee.objects.filter(pk=raw).first() if raw.isdecimal() and len(raw) < 12 else None
    if emp is None:
        raise serializers.ValidationError({"employee": "Xodim topilmadi"})
    try:
        day = date.fromisoformat(request.query_params.get("date") or "")
    except ValueError:
        day = timezone.localdate()
    return Response(employee_balance(emp, day))


@api_view(["GET"])
@permission_classes([module_perm("hr.payroll")])
def payroll_works_view(request):
    """Bajarilgan ish tafsiloti: ?employee=&month="""
    try:
        month = date.fromisoformat(request.query_params.get("month") or timezone.localdate().isoformat())
    except ValueError:
        raise serializers.ValidationError({"month": "Oyni tanlang"})
    raw = request.query_params.get("employee") or ""
    emp = Employee.objects.filter(pk=raw).first() if raw.isdecimal() and len(raw) < 12 else None
    if emp is None:
        raise serializers.ValidationError({"employee": "Xodim topilmadi"})
    return Response(payroll_works(emp, month))


@api_view(["GET"])
@permission_classes([TenantUser])
def my_work(request):
    """Mobil ilova: o'zim bajargan ishlar va ishbay haqim (?month=YYYY-MM-01). Faqat o'z xodim kartochkasi — boshqaniki ko'rinmaydi,
    shuning uchun alohida huquq kalitisiz (shaxsiy ma'lumot, profil kabi). Oklad va KPI — oy yopilganda vedomostda."""
    emp = getattr(request.user, "employee", None)
    try:
        month = date.fromisoformat(request.query_params.get("month") or timezone.localdate().replace(day=1).isoformat()).replace(day=1)
    except ValueError:
        raise serializers.ValidationError({"month": "Oyni tanlang"}) from None
    nxt = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    if emp is None:
        return Response({"month": month, "employee": None, "total": "0", "count": 0, "days": 0, "rows": []})
    qs = (PieceworkEntry.objects.filter(employee=emp, date__gte=month, date__lt=nxt)
          .select_related("employee", "task__order", "task__operation", "task__department",
                          "estimate_service__operation", "estimate_service__estimate__order"))
    rows = list(qs[:500])
    data = PieceworkSerializer(rows, many=True).data
    for r, e in zip(data, rows):
        r["unit"] = e.task.operation.unit if e.task_id else ""
        r["department_name"] = e.task.department.name if e.task_id and e.task.department_id else ""
    return Response({"month": month, "employee": {"id": emp.id, "full_name": emp.full_name},
                     "total": str(sum((e.amount for e in rows), Decimal(0))), "count": len(rows),
                     "days": len({e.date for e in rows}), "rows": data})
