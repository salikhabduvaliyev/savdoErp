import re
from collections import defaultdict
from datetime import date as date_cls
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef, ProtectedError, Q, Sum
from django_filters import rest_framework as filters
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.filters import SearchFilter
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.permissions import allowed, module_perm, need
from apps.accounts.scope import visible_orders
from apps.core.models import parse_time
from apps.core.money import price_str, q2
from apps.core.tenancy import current_branch_id
from apps.hr.models import Employee

from . import services
from .models import (
    Department,
    Operation,
    ProductionJob,
    ProductionOrder,
    ProductionOrderItem,
    ProductionTask,
    PurchaseRequest,
    StageCompletion,
    TechCard,
    TechCardGroup,
    TechCardMaterial,
    TechProcess,
    TechProcessStage,
)


def _protected(instance, msg):
    try:
        instance.delete()
    except ProtectedError:
        raise serializers.ValidationError(msg)


def _main_branch_id():
    from apps.core.models import Branch

    return current_branch_id() or Branch.objects.filter(is_main=True).values_list("id", flat=True).first()


# =================================================================== ma'lumotnomalar

class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ["id", "name", "sequence", "daily_capacity", "is_production"]


class OperationSerializer(serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    unit_display = serializers.CharField(source="get_unit_display", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True, default=None)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects, required=False)
    employees = serializers.PrimaryKeyRelatedField(many=True, required=False, queryset=Employee.objects)
    employees_names = serializers.SerializerMethodField()

    people = serializers.SerializerMethodField()

    def get_employees_names(self, obj):
        return [e.full_name for e in obj.employees.all()]

    def get_people(self, obj):
        return [{"id": e.id, "name": e.full_name} for e in obj.people()]

    def validate(self, attrs):
        if "employees" in attrs:  # birinchisi — asosiy (eski maydon bilan moslik)
            attrs["employee"] = attrs["employees"][0] if attrs["employees"] else None
        name = (attrs.get("name") or getattr(self.instance, "name", "")).strip()
        dep = attrs.get("department") or getattr(self.instance, "department", None)
        same = Operation.objects.filter(name=name)
        if dep is not None:  # bo'lim ma'lum — takror faqat shu bo'lim ichida tekshiriladi (bazadagi cheklov)
            same = same.filter(department=dep)
        if self.instance is not None:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError({"name": "Bunday bosqich bor"})
        return attrs

    def create(self, validated):
        if not validated.get("department"):  # bo'lim ekranidagi joyi bosqich bilan birga o'zi yaratiladi
            validated["department"] = services.stage_department(validated["name"])
        return super().create(validated)

    class Meta:
        model = Operation
        fields = ["id", "name", "department", "department_name", "unit", "unit_display",
                  "default_rate", "rate_currency", "piece_rate", "employee", "employee_name", "employees", "employees_names",
                  "people", "description"]
        validators = []  # unique_together bo'limni majburiy qilib qo'yadi — takror validate() da tekshiriladi


class DepartmentViewSet(viewsets.ModelViewSet):
    serializer_class = DepartmentSerializer
    module = "company.departments"
    public_read = True

    def get_queryset(self):
        qs = Department.objects.all()
        p = self.request.query_params.get("production")
        if p in ("1", "true"):
            qs = qs.filter(is_production=True)
        elif p in ("0", "false"):
            qs = qs.filter(is_production=False)
        return qs

    def perform_destroy(self, instance):
        _protected(instance, "Bo'limda bosqich yoki topshiriqlar bor — o'chirib bo'lmaydi")


class OperationViewSet(viewsets.ModelViewSet):
    """Bosqichlar (Этапы)."""

    serializer_class = OperationSerializer
    filterset_fields = ["department"]
    search_fields = ["name"]
    module = "production.stages"
    public_read = True

    def get_queryset(self):
        return Operation.objects.select_related("department", "employee").prefetch_related("employees")

    def perform_create(self, serializer):
        with transaction.atomic():
            serializer.save()

    def perform_update(self, serializer):
        old_name = serializer.instance.name
        before = set(serializer.instance.employees.values_list("id", flat=True))
        with transaction.atomic():
            op = serializer.save()
            services.rename_stage_department(op, old_name)
            services.sync_stage_employees(op, before)
        op._prefetched_objects_cache = {}

    def perform_destroy(self, instance):
        dep = instance.department
        with transaction.atomic():
            _protected(instance, "Bosqich texjarayon yoki topshiriqlarda ishlatilgan — o'chirib bo'lmaydi")
            services.drop_empty_stage_department(dep)


# =================================================================== texjarayon

class ProcessStageSerializer(serializers.ModelSerializer):
    operation_name = serializers.CharField(source="operation.name", read_only=True)
    department_name = serializers.CharField(source="operation.department.name", read_only=True)

    class Meta:
        model = TechProcessStage
        fields = ["id", "operation", "operation_name", "department_name", "position"]


class TechProcessSerializer(serializers.ModelSerializer):
    stages = ProcessStageSerializer(many=True, required=False)

    class Meta:
        model = TechProcess
        fields = ["id", "name", "description", "is_active", "order_field", "stages"]

    def validate_stages(self, v):
        if not v:
            raise serializers.ValidationError("Kamida bitta bosqich qo'shing")
        return v

    def validate(self, attrs):
        # yangi texjarayon — bosqichlar majburiy; tahrirda (masalan, faqat "buyurtmada kv maydoni") — ixtiyoriy
        if self.instance is None and not attrs.get("stages"):
            raise serializers.ValidationError({"stages": "Kamida bitta bosqich qo'shing"})
        return attrs

    @transaction.atomic
    def _write(self, obj, stages):
        if stages is None:
            return
        obj.stages.all().delete()
        for pos, st in enumerate(stages):
            TechProcessStage.objects.create(process=obj, operation=st["operation"], position=pos)

    def create(self, data):
        stages = data.pop("stages", [])
        obj = TechProcess.objects.create(**data)
        self._write(obj, stages)
        return obj

    def update(self, obj, data):
        stages = data.pop("stages", None)
        obj = super().update(obj, data)
        self._write(obj, stages)
        return obj


class TechProcessViewSet(viewsets.ModelViewSet):
    serializer_class = TechProcessSerializer
    module = "production.processes"
    read_also = ("production.orders", "production.jobs", "orders.tasks", "settings.fields")
    search_fields = ["name"]

    def get_queryset(self):
        return TechProcess.objects.prefetch_related("stages__operation__department")

    def perform_destroy(self, instance):
        _protected(instance, "Texjarayon texkartalarda ishlatilgan — o'chirib bo'lmaydi")


# =================================================================== texkarta

class TechCardMaterialSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)
    unit = serializers.CharField(source="material.get_unit_display", read_only=True)
    operation_name = serializers.CharField(source="operation.name", read_only=True, default=None)
    code = serializers.CharField(source="material.code", read_only=True)
    currency = serializers.CharField(source="material.currency", read_only=True)
    unit_cost = serializers.SerializerMethodField()

    class Meta:
        model = TechCardMaterial
        fields = ["id", "material", "material_name", "code", "unit", "qty", "operation", "operation_name", "unit_cost", "currency"]

    def get_unit_cost(self, obj):
        return price_str(services.material_unit_cost(obj.material))


class TechCardSerializer(serializers.ModelSerializer):
    materials = TechCardMaterialSerializer(many=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_unit = serializers.CharField(source="product.get_unit_display", read_only=True)
    product_code = serializers.CharField(source="product.code", read_only=True)
    product_currency = serializers.CharField(source="product.currency", read_only=True)
    process_name = serializers.CharField(source="process.name", read_only=True, default=None)
    group_name = serializers.CharField(source="group.name", read_only=True, default=None)
    cost = serializers.SerializerMethodField()

    class Meta:
        model = TechCard
        fields = ["id", "name", "group", "group_name", "product", "product_name", "product_code", "product_unit", "product_currency", "output_qty", "area",
                  "process", "process_name", "note", "instructions", "extra_cost", "is_active", "materials", "cost",
                  "created_at", "updated_at"]

    def get_cost(self, obj):
        try:
            c = services.techcard_cost(obj)
        except Exception:  # kurs yo'q va h.k.
            return None
        return {k: str(v) for k, v in c.items()}

    def validate(self, attrs):
        if attrs.get("output_qty") is not None and attrs["output_qty"] <= 0:
            raise serializers.ValidationError({"output_qty": "Chiqish miqdori musbat bo'lishi kerak"})
        return attrs

    @transaction.atomic
    def _write(self, obj, mats):
        if mats is None:
            return
        obj.materials.all().delete()
        for m in mats:
            TechCardMaterial.objects.create(techcard=obj, **m)

    def create(self, data):
        mats = data.pop("materials", [])
        obj = TechCard.objects.create(**data)
        self._write(obj, mats)
        return obj

    def update(self, obj, data):
        mats = data.pop("materials", None)
        obj = super().update(obj, data)
        self._write(obj, mats)
        return obj


class TechCardGroupSerializer(serializers.ModelSerializer):
    techcards_count = serializers.SerializerMethodField()

    class Meta:
        model = TechCardGroup
        fields = ["id", "name", "parent", "techcards_count"]

    def get_techcards_count(self, obj):
        return obj.techcards.count()

    def validate_parent(self, parent):
        if parent and self.instance and parent.id in self.instance.descendant_ids():
            raise serializers.ValidationError("Guruhni o'zining ichiga joylab bo'lmaydi")
        return parent


class TechCardGroupViewSet(viewsets.ModelViewSet):
    """Texkarta guruhlari (MoySklad: chapdagi guruhlar daraxti)."""

    serializer_class = TechCardGroupSerializer
    module = "production.processes"
    pagination_class = None

    def get_queryset(self):
        return TechCardGroup.objects.all()

    def perform_destroy(self, instance):
        if instance.children.exists():
            raise serializers.ValidationError({"detail": "Guruh ichida boshqa guruhlar bor — avval ularni ko'chiring"})
        instance.delete()  # texkartalar guruhsiz qoladi


class TechCardViewSet(viewsets.ModelViewSet):
    serializer_class = TechCardSerializer
    module = "production.processes"
    search_fields = ["name", "product__name", "note"]
    action_perms = {"import_materials": "view", "bulk": "edit"}
    filterset_fields = ["product", "process", "is_active"]

    def get_queryset(self):
        qs = TechCard.objects.select_related("product", "process", "group").prefetch_related(
            "materials__material__stocks", "materials__operation", "process__stages__operation")
        g = self.request.query_params.get("group")
        if g == "none":
            qs = qs.filter(group__isnull=True)
        elif g:
            grp = TechCardGroup.objects.filter(pk=g).first()
            qs = qs.filter(group_id__in=grp.descendant_ids()) if grp else qs.none()
        return qs

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Ommaviy amal (MoySklad "Изменить"): {ids, action: move|activate|deactivate|delete, group?}"""
        ids, act = request.data.get("ids") or [], request.data.get("action")
        qs = TechCard.objects.filter(id__in=ids)
        if act == "move":
            g = request.data.get("group")
            grp = TechCardGroup.objects.filter(pk=g).first() if g else None
            if g and grp is None:
                raise serializers.ValidationError({"group": "Guruh topilmadi"})
            n = qs.update(group=grp)
        elif act in ("activate", "deactivate"):
            n = qs.update(is_active=act == "activate")
        elif act == "delete":
            if not request.user.can("production.processes", "delete"):
                raise serializers.ValidationError({"detail": "O'chirish huquqi yo'q"})
            n, errors = 0, []
            for tc in qs:
                if tc.jobs.exists():
                    errors.append(f"{tc.name}: topshiriqlarda ishlatilgan — nofaol qiling")
                    continue
                tc.delete()
                n += 1
            return Response({"updated": n, "errors": errors})
        else:
            raise serializers.ValidationError({"action": "Noma'lum amal"})
        return Response({"updated": n, "errors": []})

    def perform_destroy(self, instance):
        _protected(instance, "Texkarta topshiriqlarda ishlatilgan — o'chirib bo'lmaydi, nofaol qiling")

    @action(detail=False, methods=["get"])
    def import_template(self, request):
        """Materiallar importi shabloni (xlsx): Kod, Artikul, Nomi, Miqdor (me'yor)."""
        from apps.warehouse.excel import template_response
        from apps.warehouse.models import Material

        mats = list(Material.objects.filter(is_active=True).exclude(type=Material.Type.SERVICE).order_by("name"))
        return template_response("texkarta", mats, with_price=False)

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def import_materials(self, request):
        """Excel/CSV'dan materiallar me'yori: {lines, errors}. Texkarta saqlanmaydi — forma to'ldiriladi."""
        from apps.warehouse.excel import parse_items
        from apps.warehouse.models import Material

        f = request.FILES.get("file")
        if not f:
            return Response({"detail": "Fayl tanlanmagan"}, status=400)
        if f.size > 5 * 1024 * 1024:
            return Response({"detail": "Fayl juda katta (5 MB gacha)"}, status=400)
        try:
            lines, errors = parse_items(f, Material.objects.exclude(type=Material.Type.SERVICE), with_price=False)
        except Exception as e:  # noqa: BLE001 — buzilgan fayl
            return Response({"detail": f"Faylni o'qib bo'lmadi: {e}"}, status=400)
        return Response({"lines": lines, "errors": errors})


# =================================================================== ishlab chiqarish buyurtmasi

def _stage_executor(op, raw, required=True):
    """Bosqichning yagona ijrochisi: faqat biriktirilgan ishlaydigan xodim; bitta bo'lsa — o'zi.
    Bir nechta bo'lsa: required=False (ishni boshlash) — tanlanmaydi, ish bo'lim ekranida hammasiga ko'rinadi va
    birinchi boshlagan xodimga o'tadi (ProductionTaskViewSet._claim); required=True (topshiriqni tahrirlash) — tanlash shart."""
    people = op.people()
    if raw not in (None, ""):
        emp = next((e for e in people if str(e.id) == str(raw)), None)
        if emp is None:
            raise serializers.ValidationError({"stages": f"{op.name}: faqat shu bosqichga biriktirilgan bitta xodim tanlanadi"})
        return emp
    if len(people) > 1 and required:
        raise serializers.ValidationError({"stages": f"{op.name}: ijrochini tanlang (bitta xodim)"})
    return people[0] if len(people) == 1 else None


class ProductionOrderItemSerializer(serializers.ModelSerializer):
    techcard_name = serializers.CharField(source="techcard.name", read_only=True, default=None)
    process_name = serializers.CharField(source="process.name", read_only=True, default=None)
    product_name = serializers.SerializerMethodField()
    unit = serializers.SerializerMethodField()
    produced = serializers.SerializerMethodField()
    started = serializers.SerializerMethodField()
    remaining = serializers.SerializerMethodField()
    default_process = serializers.SerializerMethodField()

    def get_default_process(self, obj):
        """Ish boshlashda taklif qilinadigan texjarayon: qatorniki yoki maydonga (ПВХ, ТЕРМО ...) biriktirilgani."""
        if obj.process_id or obj.techcard_id or obj.product_id or obj.order_item_id:
            return obj.process_id
        root = self.root
        if not hasattr(root, "_field_process"):
            from apps.core.models import CustomField

            fields = CustomField.objects.filter(entity="order", production=True, process__is_active=True)
            root._field_process = {k: f.process_id for f in fields for k in (("key", f.key), ("name", f.name))}
        # eski zayavkalarda maydon kaliti yo'q — nomi bo'yicha
        return root._field_process.get(("key", obj.field_key) if obj.field_key else ("name", obj.name))

    class Meta:
        model = ProductionOrderItem
        fields = ["id", "techcard", "techcard_name", "product", "product_name", "name", "field_key", "unit", "qty", "produced",
                  "started", "remaining", "process", "process_name", "default_process"]
        extra_kwargs = {"techcard": {"required": False, "allow_null": True}, "field_key": {"read_only": True}}

    def get_product_name(self, obj):
        if obj.techcard_id:
            return obj.techcard.product.name
        return obj.name or (obj.product.name if obj.product_id else "—")

    def get_unit(self, obj):
        p = obj.techcard.product if obj.techcard_id else obj.product
        if p is not None:
            return p.get_unit_display()
        if obj.process_id or not obj.order_item_id:
            return "m²"  # kv maydonlari / hajm qatorlari
        return obj.order_item.unit

    def get_produced(self, obj):
        loaded = services.active_jobs(obj)
        if loaded is not None:
            if obj.techcard_id:
                s = sum(j.produced_qty for j in loaded if j.po_item_id == obj.pk or (
                    j.po_item_id is None and j.techcard_id == obj.techcard_id))
            else:
                s = sum(j.qty for j in loaded if j.po_item_id == obj.pk and j.status == ProductionJob.Status.DONE)
            return str(s or 0)
        jobs = obj.production_order.jobs.exclude(status=ProductionJob.Status.CANCELLED)
        if obj.techcard_id:
            s = jobs.filter(Q(po_item=obj) | Q(po_item__isnull=True, techcard=obj.techcard)).aggregate(s=Sum("produced_qty"))["s"]
        else:  # texkartasiz — tugagan topshiriqlar miqdori
            s = jobs.filter(po_item=obj, status=ProductionJob.Status.DONE).aggregate(s=Sum("qty"))["s"]
        return str(s or 0)

    def get_started(self, obj):
        return str(services.item_started_qty(obj))

    def get_remaining(self, obj):
        return str(max(Decimal("0"), Decimal(obj.qty) - services.item_started_qty(obj)))


class ProductionOrderSerializer(serializers.ModelSerializer):
    items = ProductionOrderItemSerializer(many=True, required=False)
    process_name = serializers.CharField(source="process.name", read_only=True, default=None)
    stages = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    client_order_number = serializers.IntegerField(source="client_order.number", read_only=True, default=None)
    jobs_count = serializers.SerializerMethodField()
    code = serializers.CharField(read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)

    class Meta:
        model = ProductionOrder
        fields = ["id", "number", "manual_number", "code", "date", "time", "created_at", "branch", "client", "client_name", "client_order", "client_order_number", "plan_date", "status",
                  "status_display", "note", "items", "jobs_count", "process", "process_name", "stages"]
        read_only_fields = ["status", "manual_number", "client"]

    def get_jobs_count(self, obj):
        if "jobs" in getattr(obj, "_prefetched_objects_cache", {}):
            return sum(1 for j in obj.jobs.all() if j.status != ProductionJob.Status.CANCELLED)
        return obj.jobs.exclude(status=ProductionJob.Status.CANCELLED).count()

    def get_stages(self, obj):
        return [{"id": s.id, "operation": s.operation_id, "operation_name": s.operation.name,
                 "department": s.operation.department.name if s.operation.department_id else None,
                 "employee": ", ".join(e.full_name for e in s.operation.employees.all())
                 or (s.operation.employee.full_name if s.operation.employee_id else None),
                 "unit": s.operation.get_unit_display(), "qty": str(s.qty)}
                for s in (obj.stages.all() if "stages" in getattr(obj, "_prefetched_objects_cache", {})
                          else obj.stages.select_related("operation__department", "operation__employee"))]

    def validate(self, attrs):
        items = attrs.get("items")
        has_stages = bool(self.instance and self.instance.stages.exists())
        if not has_stages and (items is not None or not self.instance) and not items:
            raise serializers.ValidationError({"items": "Kamida bitta mahsulot qo'shing"})
        return attrs

    @transaction.atomic
    def _write(self, obj, items):
        if items is None:
            return
        obj.items.all().delete()
        for it in items:
            ProductionOrderItem.objects.create(production_order=obj, **it)

    def create(self, data):
        items = data.pop("items", [])
        obj = ProductionOrder.objects.create(**data)
        self._write(obj, items)
        return obj

    def update(self, obj, data):
        items = data.pop("items", None)
        obj = super().update(obj, data)
        self._write(obj, items)
        return obj


class ProductionOrderViewSet(viewsets.ModelViewSet):
    serializer_class = ProductionOrderSerializer
    module = "production.orders"
    filterset_fields = ["status", "client_order"]
    search_fields = ["=number", "note"]
    action_perms = {"create_jobs": "production.start:edit", "start": "production.start:edit", "cancel": "edit", "requirements": "view",
                    "create_manual": "create", "update_manual": "edit", "cost": "production.cost:view",
                    "files": {"GET": "production.files:view", "POST": "production.files:create"}, "delete_file": "production.files:delete",
                    "linkable": "production.link:edit", "link": "production.link:edit"}

    def _manual(self):
        po = self.get_object()
        if po.manual_number is None:
            raise serializers.ValidationError({"detail": "Faqat qo'lda ochilgan (T-…) topshiriq uchun"})
        return po

    @action(detail=True, methods=["get", "post"], url_path="files")
    def files(self, request, pk=None):
        """T-… topshiriq fayllari: GET — ro'yxat; POST (multipart, file) — yuklash."""
        from django.core.exceptions import ValidationError as DjValidationError

        from apps.orders.services import file_rows, save_upload

        po = self._manual()
        if request.method == "POST":
            try:
                save_upload(request, production_order=po, order=po.client_order)
            except DjValidationError as e:
                raise serializers.ValidationError({"file": "; ".join(e.messages)})
        return Response(file_rows(po.files, request), status=201 if request.method == "POST" else 200)

    @action(detail=True, methods=["delete"], url_path=r"files/(?P<fid>\d+)")
    def delete_file(self, request, pk=None, fid=None):
        f = self._manual().files.filter(pk=fid).first()
        if f is None:
            raise serializers.ValidationError({"detail": "Fayl topilmadi"})
        f.file.delete(save=False)
        f.delete()
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def cost(self, request, pk=None):
        """T-… topshiriq xarajati: material + ish haqi."""
        return Response(services.production_order_cost(self._manual()))

    def _orders(self):
        from apps.orders.services import orders_for_user

        return orders_for_user(self.request.user)

    @action(detail=True, methods=["get"])
    def linkable(self, request, pk=None):
        from apps.orders.services import order_production_fields

        qs = services.linkable_orders(self._manual(), self._orders()).select_related("client").order_by("-date", "-time", "-number")[:200]
        return Response([{"id": o.id, "number": o.number, "client": o.client.name,
                          "fields": [{"name": f.name, "qty": str(q)} for f, q in order_production_fields(o)]} for o in qs])

    @action(detail=True, methods=["post"])
    def link(self, request, pk=None):
        """T-… topshiriqni buyurtmaga bog'lash: {order}"""
        from django.core.exceptions import ValidationError as DjValidationError

        po, oid = self._manual(), str(request.data.get("order") or "")
        order = self._orders().filter(pk=int(oid)).first() if oid.isdecimal() and len(oid) < 10 else None
        if order is None:
            raise serializers.ValidationError({"order": "Buyurtmani tanlang"})
        try:
            services.link_manual_order(po, order)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response(self.get_serializer(self.get_object()).data)

    def _save_manual(self, po):
        from django.core.exceptions import ValidationError as DjValidationError

        d = self.request.data
        attrs = {}
        for k in ("date", "plan_date"):
            if k in d:
                try:
                    attrs[k] = date_cls.fromisoformat(str(d[k])) if d[k] else None
                except ValueError:
                    raise serializers.ValidationError({k: "Sana noto'g'ri"})
        if attrs.get("date", True) is None:
            attrs.pop("date")
        if d.get("time"):
            attrs["time"] = parse_time(d["time"])
        if "note" in d:
            attrs["note"] = str(d.get("note") or "")[:500]
        if "client" in d:
            cid = str(d.get("client") or "")
            current = str(po.client_id or "") if po else ""
            if cid and cid != current:
                from apps.crm.models import Counterparty

                ok = self.request.user.can_view("counterparties") and cid.isdecimal() and len(cid) < 10
                if not ok or not Counterparty.objects.filter(pk=int(cid)).exists():
                    raise serializers.ValidationError({"client": "Mijoz topilmadi"})
            attrs["client_id"] = int(cid) if cid else None
        if po is None:
            attrs["branch_id"] = _main_branch_id()
        try:
            po = services.save_manual_order(po, d.get("fields") or {}, user=self.request.user, **attrs)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return self.get_serializer(ProductionOrder.objects.get(pk=po.pk)).data

    @action(detail=False, methods=["post"], url_path="manual")
    def create_manual(self, request):
        """Qo'lda topshiriq (T-1 ...): {fields: {kalit: kv}, plan_date, note}"""
        return Response(self._save_manual(None), status=201)

    @action(detail=True, methods=["patch"], url_path="manual")
    def update_manual(self, request, pk=None):
        return Response(self._save_manual(self.get_object()))

    def get_queryset(self):
        qs = ProductionOrder.objects.select_related("client_order", "client").prefetch_related("items__techcard__product")
        if self.action == "list":  # faqat ro'yxatda: amallardan keyin kartochka doim bazadan o'qiladi
            qs = qs.select_related("process").prefetch_related(
                "jobs", "items__product", "items__process", "items__order_item", "stages__operation__department",
                "stages__operation__employee", "stages__operation__employees")
        bid = current_branch_id()
        return qs.filter(branch_id=bid) if bid else qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, branch_id=_main_branch_id())

    def perform_update(self, serializer):
        po = serializer.instance
        if po.status in (ProductionOrder.Status.DONE, ProductionOrder.Status.CANCELLED):
            raise serializers.ValidationError({"detail": "Bajarilgan yoki bekor qilingan buyurtmani tahrirlab bo'lmaydi"})
        if "items" in serializer.validated_data and po.jobs.exclude(status=ProductionJob.Status.CANCELLED).exists():
            raise serializers.ValidationError({"detail": "Ish boshlangan — mahsulotlarni o'zgartirish uchun avval topshiriqlarni bekor qiling"})
        serializer.save()

    @transaction.atomic
    def perform_destroy(self, po):
        active = po.jobs.exclude(status=ProductionJob.Status.CANCELLED)
        if active.filter(tasks__done_qty__gt=0).exists():
            raise serializers.ValidationError({"detail": "Bosqichlar bajarilgan — o'chirib bo'lmaydi, bekor qiling"})
        for j in active:
            services.cancel_job(j)
        po.jobs.all().delete()
        po.files.filter(order__isnull=False).update(production_order=None)  # buyurtmaning fayli bo'lib qoladi
        names = [(f.file.storage, f.file.name) for f in po.files.all()]
        po.delete()
        transaction.on_commit(lambda: [st.delete(n) for st, n in names])

    @action(detail=True, methods=["get"])
    def requirements(self, request, pk=None):
        """Ishni boshlashdan oldin material yetarliligi: ?warehouse=ID"""
        from apps.warehouse.models import Warehouse

        wh = Warehouse.objects.filter(pk=request.query_params.get("warehouse")).first()
        return Response(services.production_order_requirements(self.get_object(), wh))

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        """Ishni boshlash — tanlangan pozitsiyalar va miqdor:
        {items: [{item, qty, process?, stages?: [{operation, qty}]}], materials_warehouse, products_warehouse, allow_negative}"""
        from django.core.exceptions import ValidationError as DjValidationError

        from apps.core.models import SystemSettings
        from apps.warehouse.models import Warehouse

        po = self.get_object()
        d = request.data
        mw = Warehouse.objects.filter(pk=d.get("materials_warehouse")).first()
        pw = Warehouse.objects.filter(pk=d.get("products_warehouse")).first()
        items = {it.id: it for it in po.items.select_related("techcard__process", "product")}
        rows = []
        for r in d.get("items") or []:
            item = items.get(int(r.get("item") or 0))
            if item is None:
                raise serializers.ValidationError({"items": "Pozitsiya topilmadi"})
            try:
                qty = Decimal(str(r.get("qty") or 0))
            except Exception:  # noqa: BLE001
                raise serializers.ValidationError({"items": "Miqdor noto'g'ri"})
            if qty <= 0:
                continue
            if item.techcard_id and not pw:
                raise serializers.ValidationError({"products_warehouse": "Tayyor mahsulot qaysi omborga tushishini tanlang"})
            stages = []
            for st in r.get("stages") or []:
                op = Operation.objects.filter(pk=st.get("operation")).first()
                if op is None:
                    raise serializers.ValidationError({"stages": "Bosqich topilmadi"})
                st_qty = Decimal(str(st.get("qty") or 0))
                stages.append((op, st_qty, _stage_executor(op, st.get("employee"), required=False)))
            rows.append({"item": item, "qty": qty, "stages": stages,
                         "process": TechProcess.objects.filter(pk=r.get("process")).first() if r.get("process") else None})
        allow = bool(d.get("allow_negative")) or SystemSettings.load().production_without_stock
        try:
            jobs = services.start_production_items(po, rows, materials_warehouse=mw, products_warehouse=pw,
                                                   user=request.user, allow_negative=allow)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response({"created": len(jobs), "jobs": [j.id for j in jobs]})

    @action(detail=True, methods=["post"])
    def create_jobs(self, request, pk=None):
        """Ishni boshlash: {materials_warehouse, products_warehouse, allow_negative}"""
        from apps.core import audit
        from apps.warehouse.models import Warehouse

        po = self.get_object()
        mw = Warehouse.objects.filter(pk=request.data.get("materials_warehouse")).first()
        pw = Warehouse.objects.filter(pk=request.data.get("products_warehouse")).first()
        if not pw and po.items.exists():
            raise serializers.ValidationError({"products_warehouse": "Mahsulot qaysi omborga tushishini tanlang"})
        from apps.core.models import SystemSettings

        allow = bool(request.data.get("allow_negative")) or SystemSettings.load().production_without_stock
        short = [r for r in services.production_order_requirements(po, mw) if Decimal(r["shortage"]) > 0]
        if short and not allow:
            return Response({"detail": "Material yetarli emas", "shortages": short}, status=409)
        jobs = services.create_jobs_for_production_order(po, materials_warehouse=mw, products_warehouse=pw,
                                                         user=request.user, allow_negative=allow)
        audit.log("start", po, {"Topshiriqlar": [None, ", ".join(f"№{j.number}" for j in jobs)],
                                "Minusga ruxsat": [None, "ha" if allow else "yo'q"]})
        return Response({"created": len(jobs), "jobs": [j.id for j in jobs]})

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        po = self.get_object()
        for j in po.jobs.exclude(status__in=[ProductionJob.Status.CANCELLED, ProductionJob.Status.DONE]):
            services.cancel_job(j)
        po.status = ProductionOrder.Status.CANCELLED
        po.save(update_fields=["status", "updated_at"])
        return Response(self.get_serializer(po).data)


# =================================================================== topshiriq va bosqichlar

def _work_files(order, po, request):
    """Ishchiga ko'rinadigan fayllar: buyurtmaniki va qo'lda topshiriqniki (takrorsiz)."""
    files = {}
    for owner in (order, po if po is not None and po.manual_number else None):
        for f in owner.files.all() if owner is not None else []:
            files[f.id] = f
    return [{"id": f.id, "name": f.name or f.file.name.rsplit("/", 1)[-1],
             "url": request.build_absolute_uri(f.file.url) if request else f.file.url} for f in files.values()]



class TaskSerializer(serializers.ModelSerializer):
    order_number = serializers.IntegerField(source="order.number", read_only=True, default=None)
    client_name = serializers.SerializerMethodField()
    job_number = serializers.IntegerField(source="job.number", read_only=True, default=None)
    job_title = serializers.SerializerMethodField()
    operation_name = serializers.CharField(source="operation.name", read_only=True)
    operation_employee = serializers.IntegerField(source="operation.employee_id", read_only=True, default=None)
    assigned = serializers.SerializerMethodField()

    def get_assigned(self, obj):
        """Tanlangan ijrochi (yagona); tanlanmagan bo'lsa — topshiriqqa biriktirilganlar + bosqichning hozirgi xodimlari."""
        if obj.executor_id:
            return [{"id": obj.executor_id, "name": obj.executor.full_name}]
        out, seen = [], set()
        for e in list(obj.employees.all()) + list(obj.operation.employees.all()):
            if e.id not in seen:
                seen.add(e.id)
                out.append({"id": e.id, "name": e.full_name})
        return out
    def validate_drawing(self, f):
        from apps.core.files import check_upload

        return check_upload(f) if f else f

    people = serializers.SerializerMethodField()

    def get_people(self, obj):
        """Ijrochi qilib tanlash mumkin bo'lganlar (topshiriqni tahrirlashda)."""
        return [{"id": e.id, "name": e.full_name} for e in obj.operation.people()]

    department_name = serializers.CharField(source="department.name", read_only=True)
    unit = serializers.CharField(source="operation.get_unit_display", read_only=True)
    piece_rate = serializers.DecimalField(source="operation.piece_rate", max_digits=18, decimal_places=2, read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    progress = serializers.SerializerMethodField()
    remaining = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    overdue_days = serializers.IntegerField(read_only=True)
    materials = serializers.SerializerMethodField()
    flow = serializers.SerializerMethodField()
    order_files = serializers.SerializerMethodField()

    def get_order_files(self, obj):
        return _work_files(obj.order, obj.job.production_order if obj.job_id else None, self.context.get("request"))

    class Meta:
        model = ProductionTask
        fields = ["flow",
            "id", "job", "job_number", "job_title", "position", "order", "order_number", "client_name", "operation",
            "operation_name", "operation_employee", "assigned", "executor", "people", "department", "department_name", "unit", "piece_rate", "plan_qty", "done_qty",
            "remaining", "defect_qty", "status", "status_display", "progress", "deadline", "planned_date",
            "is_overdue", "overdue_days", "started_at", "finished_at", "blocked_reason", "drawing", "note", "materials",
            "order_files",
        ]
        read_only_fields = ["department", "status", "started_at", "finished_at", "blocked_reason", "done_qty", "defect_qty", "executor"]

    def get_client_name(self, obj):
        if obj.order_id:
            return obj.order.client.name
        po = obj.job.production_order if obj.job_id else None
        return po.client.name if po is not None and po.client_id else None

    def get_flow(self, obj):
        """Ketma-ketlik: oldingi bosqichdan kelgan (hozir bajarish mumkin) miqdor, oldingi va keyingi bosqich."""
        if not obj.job_id:
            return {"ready": str(obj.remaining), "prev": None, "next": None}
        tasks = sorted(obj.job.tasks.all(), key=lambda t: (t.position, t.id))
        i = next((k for k, t in enumerate(tasks) if t.id == obj.id), 0)
        prev = tasks[i - 1] if i > 0 else None
        nxt = tasks[i + 1] if i + 1 < len(tasks) else None
        ready = obj.remaining if prev is None else max(Decimal("0"), min(obj.remaining, prev.done_qty - obj.done_qty))
        return {"ready": str(ready), "prev": prev.department.name if prev else None, "next": nxt.department.name if nxt else None,
                "prev_done": str(prev.done_qty) if prev else None}

    def get_job_title(self, obj):
        return obj.job.title if obj.job_id else None

    def get_progress(self, obj):
        return float(round(obj.progress, 3))

    def get_materials(self, obj):
        if not self.context.get("with_materials", True):
            return []
        if obj.job_id and obj.job.techcard_id:
            return [{"name": m.name, "qty": str(q), "unit": m.get_unit_display(), "reserved": "0"}
                    for m, q in services.techcard_requirements(obj.job, task=obj, qty=obj.remaining)]
        if not obj.order_id:
            return []
        actives = [e for e in obj.order.estimates.all() if e.is_active]
        est = max(actives, key=lambda e: e.version) if actives else None
        if not est:
            return []
        reserved = {r.material_id: r.qty for r in obj.order.reservations.all()}
        return [{"name": m.material.name, "qty": str(m.qty_with_waste.quantize(m.qty)), "unit": m.material.get_unit_display(),
                 "reserved": str(reserved.get(m.material_id, 0))} for m in est.materials.all()]


class JobSerializer(serializers.ModelSerializer):
    title = serializers.CharField(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    product_unit = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()
    order_number = serializers.IntegerField(source="order.number", read_only=True, default=None)
    client_name = serializers.SerializerMethodField()
    work_name = serializers.SerializerMethodField()
    production_order_number = serializers.IntegerField(source="production_order.number", read_only=True, default=None)
    manual_code = serializers.SerializerMethodField()
    techcard_name = serializers.CharField(source="techcard.name", read_only=True, default=None)
    process_name = serializers.CharField(source="process.name", read_only=True, default=None)
    order_files = serializers.SerializerMethodField()
    materials_warehouse_name = serializers.CharField(source="materials_warehouse.name", read_only=True, default=None)
    products_warehouse_name = serializers.CharField(source="products_warehouse.name", read_only=True, default=None)
    stages = serializers.SerializerMethodField()

    class Meta:
        model = ProductionJob
        fields = ["id", "number", "date", "time", "created_at", "title", "po_item", "status", "status_display", "techcard", "techcard_name", "process", "process_name",
                  "order_files", "order",
                  "order_number", "client_name", "work_name", "production_order", "production_order_number", "manual_code", "qty", "produced_qty", "product_unit",
                  "materials_warehouse", "materials_warehouse_name", "products_warehouse", "products_warehouse_name",
                  "plan_start", "plan_end", "started_at", "finished_at", "capitalized", "progress", "note", "stages"]
        read_only_fields = ["status", "produced_qty", "started_at", "finished_at", "capitalized", "order", "production_order"]

    def get_product_unit(self, obj):
        return obj.techcard.product.get_unit_display() if obj.techcard_id else "m²"

    def get_order_files(self, obj):
        return _work_files(obj.order, obj.production_order, self.context.get("request"))

    def get_client_name(self, obj):
        if obj.order_id:
            return obj.order.client.name
        po = obj.production_order
        return po.client.name if po is not None and po.client_id else None

    def get_manual_code(self, obj):
        po = obj.production_order
        return po.code if po is not None and po.manual_number else None

    def get_work_name(self, obj):
        """Buyurtma ichidagi ish nomi: ПВХ, ТЕРМО… yoki mahsulot / texjarayon."""
        if obj.po_item_id:
            it = obj.po_item
            return it.name or (it.product.name if it.product_id else (it.techcard.product.name if it.techcard_id else None))
        if obj.techcard_id:
            return obj.techcard.product.name
        return obj.process.name if obj.process_id else None

    def get_progress(self, obj):
        return float(round(obj.progress, 3))

    def get_stages(self, obj):
        return [{"id": t.id, "operation": t.operation.name, "department": t.department.name, "plan_qty": str(t.plan_qty),
                 "done_qty": str(t.done_qty), "status": t.status, "progress": float(round(t.progress, 3)),
                 "unit": t.operation.get_unit_display()} for t in obj.tasks.all()]


class JobFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="date", lookup_expr="lte")
    status = filters.BaseInFilter(field_name="status")
    kind = filters.CharFilter(method="filter_kind")

    class Meta:
        model = ProductionJob
        fields = ["techcard", "order", "production_order"]

    def filter_kind(self, qs, name, value):
        if value == "techcard":
            return qs.filter(techcard__isnull=False)
        if value == "order":
            return qs.filter(order__isnull=False)
        if value == "manual":
            return qs.filter(production_order__manual_number__isnull=False)
        return qs


class JobViewSet(viewsets.ModelViewSet):
    """Ishlab chiqarish topshiriqlari. Yaratish: {techcard, qty, materials_warehouse, products_warehouse, plan_start, plan_end}"""

    serializer_class = JobSerializer
    module = "production.jobs"
    filterset_class = JobFilter
    search_fields = ["=number", "=order__number", "techcard__product__name", "order__client__name", "production_order__client__name", "note"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def filter_queryset(self, queryset):
        m = re.fullmatch(r"[tTтТ]-?(\d{1,9})", (self.request.query_params.get("search") or "").strip())
        if m is None:
            return super().filter_queryset(queryset)
        # "T-5" — qo'lda topshiriq raqami bo'yicha
        qs = queryset.filter(production_order__manual_number=int(m.group(1)))
        for backend in self.filter_backends:
            if not issubclass(backend, SearchFilter):
                qs = backend().filter_queryset(self.request, qs, self)
        return qs
    action_perms = {"list": ("production.jobs:view", "production.orders:view", "orders.tasks:view"), "create": "production.start:edit",
                    "cancel": "edit", "materials": "view", "edit": "edit"}

    def perform_destroy(self, job):
        """Faqat hali bajarilgan ishi yo'q topshiriq o'chiriladi (ishbay haq, material chiqimi buzilmasin)."""
        from apps.warehouse.models import StockMove

        if job.tasks.filter(done_qty__gt=0).exists() or StageCompletion.objects.filter(task__job=job).exists():
            raise serializers.ValidationError({"detail": "Topshiriqda bajarilgan ish bor — o'chirib bo'lmaydi. "
                                                         "\"Bekor qilish\" tugmasidan foydalaning"})
        if StockMove.objects.filter(job=job).exists():
            raise serializers.ValidationError({"detail": "Topshiriq bo'yicha material chiqimi bor — o'chirib bo'lmaydi, bekor qiling"})
        order, po = job.order, job.production_order
        with transaction.atomic():
            job.tasks.all().delete()
            job.delete()
            if po is not None and po.status == ProductionOrder.Status.IN_PROGRESS and not po.jobs.exists():
                po.status = ProductionOrder.Status.NEW  # zayavka — yana boshlanmagan
                po.save(update_fields=["status", "updated_at"])
        if order is not None:
            order.on_task_changed()

    @action(detail=True, methods=["post"])
    def edit(self, request, pk=None):
        """Tahrirlash: {plan_start, plan_end, note, stages: [{id, plan_qty, deadline, employee}]}"""
        job = self.get_object()
        if job.status in (ProductionJob.Status.DONE, ProductionJob.Status.CANCELLED):
            raise serializers.ValidationError({"detail": "Yopilgan topshiriqni tahrirlab bo'lmaydi"})
        d = request.data
        parse = lambda v: date_cls.fromisoformat(v) if v else None  # noqa: E731
        with transaction.atomic():
            for k in ("plan_start", "plan_end"):
                if k in d:
                    setattr(job, k, parse(d.get(k)))
            if "note" in d:
                job.note = (d.get("note") or "")[:500]
            job.save()
            tasks = {t.id: t for t in job.tasks.all()}
            for st in d.get("stages") or []:
                t = tasks.get(int(st.get("id") or 0))
                if t is None:
                    raise serializers.ValidationError({"stages": "Bosqich topilmadi"})
                if "plan_qty" in st:
                    q = Decimal(str(st.get("plan_qty") or 0))
                    if q <= 0 or q < t.done_qty:
                        raise serializers.ValidationError({"stages": f"{t.operation.name}: reja {t.done_qty.normalize():f} dan kam "
                                                                     f"bo'lmasin (bajarilgan) va musbat bo'lsin"})
                    t.plan_qty = q
                if "deadline" in st:
                    t.deadline = parse(st.get("deadline"))
                t.save()
                if st.get("employee") and str(st["employee"]) != str(t.executor_id) and t.status != ProductionTask.Status.DONE:
                    t.set_executor(_stage_executor(t.operation, st["employee"]))
                if t.done_qty >= t.plan_qty and t.status != ProductionTask.Status.DONE:
                    t.status = ProductionTask.Status.DONE
                    t.save(update_fields=["status", "updated_at"])
        services.refresh_job_status(job)
        return Response(self.get_serializer(self.get_queryset().get(pk=job.pk)).data)

    def get_queryset(self):
        qs = ProductionJob.objects.select_related(
            "techcard__product", "order__client", "production_order__client", "materials_warehouse", "products_warehouse", "po_item"
        ).prefetch_related("tasks__operation", "tasks__department")
        if self.action == "list":
            qs = qs.select_related("process", "po_item__order_item", "po_item__product", "po_item__techcard__product") \
                .prefetch_related("order__files", "production_order__files")
        user = self.request.user
        if not allowed(user, ("production.jobs", "production.orders"), "view"):  # faqat buyurtma ichidagi "Ishlab chiqarish"
            mine = visible_orders(user).values("pk")
            qs = qs.filter(Q(order__in=mine) | Q(production_order__client_order__in=mine))
        bid = current_branch_id()
        return qs.filter(branch_id=bid) if bid else qs

    def create(self, request, *args, **kwargs):
        from apps.warehouse.models import Warehouse

        d = request.data
        tc = TechCard.objects.filter(pk=d.get("techcard")).first()
        if not tc:
            raise serializers.ValidationError({"techcard": "Texkartani tanlang"})
        mw = Warehouse.objects.filter(pk=d.get("materials_warehouse")).first()
        pw = Warehouse.objects.filter(pk=d.get("products_warehouse")).first()
        if not pw:
            raise serializers.ValidationError({"products_warehouse": "Mahsulot omborini tanlang"})
        parse = lambda v: date_cls.fromisoformat(v) if v else None  # noqa: E731
        job = services.create_job_from_techcard(
            tc, Decimal(str(d.get("qty") or 0)), materials_warehouse=mw, products_warehouse=pw,
            plan_start=parse(d.get("plan_start")), plan_end=parse(d.get("plan_end")),
            branch_id=_main_branch_id(), user=request.user, note=d.get("note", ""),
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=job.pk)).data, status=201)

    @action(detail=True, methods=["get"])
    def materials(self, request, pk=None):
        return Response(services.job_materials(self.get_object()))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return Response(self.get_serializer(services.cancel_job(self.get_object())).data)


class TaskViewSet(viewsets.ModelViewSet):
    """Bosqich topshiriqlari: bo'lim boshlig'i ekrani, bosqichni bajarish."""

    serializer_class = TaskSerializer
    filterset_fields = ["department", "status", "order", "job", "operation"]
    module = "production.board"
    action_perms = {**{k: ("production.board:view", "production.jobs:view", "orders.tasks:view") for k in ("list", "retrieve")},
                    **{k: "production.board:edit" for k in ("start", "pause", "report", "complete", "finish")},
                    "create": "production.start:edit", "update": "production.jobs:edit", "partial_update": "production.jobs:edit"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self):
        qs = (ProductionTask.objects.select_related("order__client", "operation", "department", "job__techcard__product", "executor",
                                                    "job__order__client", "job__production_order__client", "job__po_item")
              .prefetch_related("job__tasks__department", "job__techcard__materials__material", "job__tasks__operation",
                                "order__estimates__materials__material", "order__reservations"))
        if self.action == "list":
            qs = qs.select_related("operation__employee", "job__po_item__order_item") \
                .prefetch_related("employees", "operation__employees", "order__files", "job__production_order__files")
        user = self.request.user
        qs = qs.filter(self._visible(user))
        if self.request.query_params.get("active") in ("1", "true"):
            qs = qs.exclude(status=ProductionTask.Status.DONE).exclude(job__status=ProductionJob.Status.CANCELLED)
        bid = current_branch_id()
        if bid:
            qs = qs.filter(Q(job__branch_id=bid) | Q(job__branch__isnull=True))
        return qs

    def _visible(self, user):
        """Bo'lim ekrani — rolning ko'rish doirasida; topshiriqlar sahifasi ochiq bo'lsa — hammasi (bajarish baribir doirada);
        buyurtma ichidagi "Ishlab chiqarish" — ko'rinadigan buyurtmalarniki."""
        doing = self.action in ("start", "pause", "report", "complete", "finish")
        if not doing and user.can_view("production.jobs"):
            return Q()
        q = Q(pk__in=[])
        if user.can_view("production.board"):
            scope = user.scope("production.board")
            if scope == "all":
                return Q()
            q = self._own_tasks(user)
            if scope == "department" and user.department_id:
                q = q | Q(department_id=user.department_id)
        if not doing and user.can_view("orders.tasks"):
            q = q | Q(order__in=visible_orders(user).values("pk"))
        return q

    @staticmethod
    def _own_tasks(user):
        """Ishchi faqat o'z ishini ko'radi: topshiriqda biriktirilgan; topshiriqda hech kim bo'lmasa — bosqich xodimi.
        Umuman hech kimga biriktirilmagan ish — foydalanuvchining bo'limi bo'yicha."""
        task_emp = ProductionTask.employees.through.objects.filter(productiontask_id=OuterRef("pk"))
        op_emp = Operation.employees.through.objects.filter(operation_id=OuterRef("operation_id"))
        me = getattr(user, "employee", None)
        nobody = ~Exists(task_emp) & ~Exists(op_emp) & Q(operation__employee__isnull=True)
        own = nobody & Q(department_id=user.department_id) if user.department_id else Q(pk__in=[])
        if me is not None:
            own = own | Q(Exists(task_emp.filter(employee_id=me.id)))
            own = own | (~Exists(task_emp) & Q(Exists(op_emp.filter(employee_id=me.id))))
            own = own | (~Exists(task_emp) & ~Exists(op_emp) & Q(operation__employee_id=me.id))
        return own

    def _employee(self, task=None):
        """Ijrochi: so'rovda ko'rsatilgan → yagona biriktirilgan → bo'lim ekranida o'zi (biriktirilganlar ichida bo'lsa)."""
        emp_id = self.request.data.get("employee")
        user = self.request.user
        own_only = user.scope("production.board") == "own"
        if own_only and getattr(user, "employee", None) is not None:
            emp_id = None  # ishchi boshqa xodim nomidan yoza olmaydi
        if task is not None and task.executor_id and not emp_id:
            return task.executor  # ish boshlanganda tanlangan — avtomatik
        if task is not None and not task.executor_id and own_only:
            me = getattr(user, "employee", None)  # ishchi o'zi bosadi — haq faqat o'ziga yoziladi
            if me is not None and (task.employees.filter(pk=me.pk).exists() or task.operation.employees.filter(pk=me.pk).exists()):
                return me
        if task is not None and not emp_id:
            assigned = list(task.employees.all()) or list(task.operation.employees.all())
            if len(assigned) == 1:
                return assigned[0]
            if len(assigned) > 1:
                me = getattr(self.request.user, "employee", None)
                return me if me in assigned else None  # bo'lim ekrani: o'zi bosgan ishchi
            if task.operation.employee_id:
                return task.operation.employee
        if emp_id:
            return Employee.objects.filter(pk=emp_id).first()
        return getattr(self.request.user, "employee", None)

    def _extra(self):
        from apps.warehouse.models import Material

        out = []
        if self.request.data.get("extra_materials"):
            need(self.request, "production.extra:edit", "Qo'shimcha material berish huquqingiz yo'q")
        for r in self.request.data.get("extra_materials") or []:
            m = Material.objects.filter(pk=r.get("material")).first()
            q = Decimal(str(r.get("qty") or 0))
            if m and q != 0:
                out.append((m, q))
        return out

    def _done(self, task):
        task.refresh_from_db()
        return Response(self.get_serializer(task).data)

    def _claim(self, task):
        """Ijrochisiz bosqich (bir nechta xodim biriktirilgan): ishni birinchi boshlagan yoki bajarganini yozgan
        biriktirilgan xodim oladi — u ijrochi bo'ladi, boshqa xodimlarning bo'lim ekranidan ish yo'qoladi."""
        if task.executor_id:
            return
        raw = self.request.data.get("employee")
        if raw and self.request.user.scope("production.board") != "own":
            # rahbar biriktirilgan xodim nomidan yozmoqda — ish o'sha xodimga o'tadi (rahbarning o'ziga emas)
            emp = task.employees.filter(pk=raw, is_active=True).first() if str(raw).isdecimal() else None
            if emp is not None:
                task.set_executor(emp)
            return
        me = getattr(self.request.user, "employee", None)
        if task.executor_id or me is None or not me.is_active:
            return
        if task.employees.filter(pk=me.pk).exists() or (not task.employees.exists() and task.operation.employees.filter(pk=me.pk).exists()):
            task.set_executor(me)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        task = self.get_object()
        ok = task.start()
        if ok:
            self._claim(task)
        resp = self._done(task)
        if not ok:
            resp.status_code = 409
        return resp

    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        task = self.get_object()
        task.pause(request.data.get("reason", ""))
        return self._done(task)

    @action(detail=True, methods=["post"])
    def report(self, request, pk=None):
        task = self.get_object()
        self._claim(task)
        task.report(request.data.get("done_qty"), request.data.get("defect_qty"), employee=self._employee(task), user=request.user)
        return self._done(task)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        """Bosqichni bajarish: {qty, defect_qty?, employee?, date?, time?, note?}"""
        task = self.get_object()
        self._claim(task)
        d = request.data
        services.complete_stage(
            task, Decimal(str(d.get("qty") or 0)), defect_qty=Decimal(str(d.get("defect_qty") or 0)),
            employee=self._employee(task), date=date_cls.fromisoformat(d["date"]) if d.get("date") else None,
            time=parse_time(d.get("time")), user=request.user, note=d.get("note", ""), extra_materials=self._extra(),
        )
        return self._done(task)

    @action(detail=True, methods=["post"])
    def finish(self, request, pk=None):
        task = self.get_object()
        self._claim(task)
        task.finish(employee=self._employee(task), user=request.user)
        return self._done(task)


def _team(user, key):
    """Bajarilgan ishlar: hammasi / o'z bo'limi / faqat o'ziniki."""
    scope = user.scope(key)
    if scope == "all":
        return Q()
    me = getattr(user, "employee", None)
    q = Q(employee=me) if me is not None else Q(pk__in=[])
    return q | Q(task__department_id=user.department_id) if scope == "department" and user.department_id else q


class CompletionSerializer(serializers.ModelSerializer):
    job_number = serializers.IntegerField(source="task.job.number", read_only=True, default=None)
    job_title = serializers.SerializerMethodField()
    operation_name = serializers.CharField(source="task.operation.name", read_only=True)
    department_name = serializers.CharField(source="task.department.name", read_only=True)
    unit = serializers.CharField(source="task.operation.get_unit_display", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True, default=None)

    class Meta:
        model = StageCompletion
        fields = ["id", "date", "time", "task", "job_number", "job_title", "operation_name", "department_name", "unit", "qty",
                  "defect_qty", "employee", "employee_name", "piece_rate", "amount", "note", "created_at"]

    def get_job_title(self, obj):
        return obj.task.job.title if obj.task.job_id else None


class CompletionFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = StageCompletion
        fields = ["employee", "task__job", "task__department", "task__operation"]


class CompletionViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Bosqichlarni bajarish jurnali (Выполнение этапов)."""

    serializer_class = CompletionSerializer
    module = "production.completions"
    filterset_class = CompletionFilter

    def get_queryset(self):
        return StageCompletion.objects.filter(_team(self.request.user, "production.completions")).select_related("task__job__techcard__product", "task__job__order__client",
                                                      "task__operation", "task__department", "employee")


@api_view(["GET"])
@permission_classes([module_perm(("production.labor", "hr.payroll"))])
def labor(request):
    """Mehnatga haq (Оплата труда): xodim × bosqich bo'yicha davr uchun."""
    qs = StageCompletion.objects.select_related("employee", "task__operation").filter(employee__isnull=False)
    if not request.user.can_view("hr.payroll"):
        qs = qs.filter(_team(request.user, "production.labor"))
    df, dt = request.query_params.get("date_from"), request.query_params.get("date_to")
    if df:
        qs = qs.filter(date__gte=df)
    if dt:
        qs = qs.filter(date__lte=dt)
    rows = defaultdict(lambda: {"qty": Decimal("0"), "amount": Decimal("0"), "ops": defaultdict(lambda: [Decimal("0"), Decimal("0")])})
    names = {}
    for c in qs:
        r = rows[c.employee_id]
        names[c.employee_id] = c.employee.full_name
        r["qty"] += c.qty
        r["amount"] += c.amount
        r["ops"][c.task.operation.name][0] += c.qty
        r["ops"][c.task.operation.name][1] += c.amount
    out = [{"employee": eid, "name": names[eid], "amount": str(q2(r["amount"])),
            "operations": [{"operation": k, "qty": str(v[0]), "amount": str(q2(v[1]))} for k, v in r["ops"].items()]}
           for eid, r in rows.items()]
    out.sort(key=lambda x: -Decimal(x["amount"]))
    return Response({"rows": out, "total": str(q2(sum((Decimal(r["amount"]) for r in out), Decimal("0"))))})


@api_view(["GET"])
@permission_classes([module_perm("production.status")])
def status_board(request):
    """Ishlab chiqarish holati: faol topshiriqlar × bosqichlar."""
    qs = ProductionJob.objects.exclude(status__in=[ProductionJob.Status.CANCELLED]).select_related(
        "techcard__product", "order__client", "production_order", "po_item__order_item").prefetch_related("tasks__operation", "tasks__department")
    if request.query_params.get("all") not in ("1", "true"):
        qs = qs.exclude(status=ProductionJob.Status.DONE)
    bid = current_branch_id()
    if bid:
        qs = qs.filter(branch_id=bid)
    jobs = list(qs[:200])
    deps = list(Department.objects.all())
    data = []
    for j in jobs:
        cells = {}
        for t in j.tasks.all():
            c = cells.setdefault(t.department_id, {"plan": Decimal("0"), "done": Decimal("0"), "status": []})
            c["plan"] += t.plan_qty
            c["done"] += t.done_qty
            c["status"].append(t.status)
        data.append({
            "id": j.id, "number": j.number, "title": j.title, "status": j.status, "status_display": j.get_status_display(),
            "plan_end": j.plan_end, "progress": float(round(j.progress, 3)),
            "cells": {str(k): {"progress": float(round(v["done"] / v["plan"], 3)) if v["plan"] else 0,
                               "done": "done" if all(s == "done" for s in v["status"]) else (
                                   "active" if any(s in ("in_progress", "paused") for s in v["status"]) or v["done"] > 0 else (
                                       "blocked" if "blocked" in v["status"] else "waiting"))}
                      for k, v in cells.items()},
        })
    return Response({"departments": [{"id": d.id, "name": d.name} for d in deps], "jobs": data})


# =================================================================== zayavkalar

class PurchaseRequestSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)
    order_number = serializers.IntegerField(source="order.number", read_only=True, default=None)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = PurchaseRequest
        fields = ["id", "order", "order_number", "material", "material_name", "qty", "status", "status_display", "note", "created_at"]


class PurchaseRequestViewSet(viewsets.ModelViewSet):
    serializer_class = PurchaseRequestSerializer
    filterset_fields = ["status", "order"]
    module = "production.requests"

    def get_queryset(self):
        return PurchaseRequest.objects.select_related("material", "order")
