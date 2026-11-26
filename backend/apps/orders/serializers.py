from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from apps.core.money import q2

from .models import Estimate, EstimateMaterial, EstimateService, Order, OrderItem


class OrderVolumeSerializer(serializers.ModelSerializer):
    process_name = serializers.CharField(source="process.name", read_only=True)

    class Meta:
        from .models import OrderVolume

        model = OrderVolume
        fields = ["id", "process", "process_name", "qty", "note"]
        extra_kwargs = {"note": {"required": False, "allow_blank": True}}

    def validate_qty(self, v):
        if v <= 0:
            raise serializers.ValidationError("kv musbat bo'lishi kerak")
        return v


class OrderItemSerializer(serializers.ModelSerializer):
    product_code = serializers.CharField(source="product.sku", read_only=True, default=None)
    tc_area = serializers.SerializerMethodField()

    def get_tc_area(self, obj):
        from apps.production.models import TechCard

        if not obj.product_id:
            return None
        tc = TechCard.objects.filter(product_id=obj.product_id, is_active=True).order_by("id").first()
        return str(tc.area) if tc is not None and tc.area else None

    class Meta:
        model = OrderItem
        fields = ["id", "product", "product_code", "name", "unit", "qty", "price", "discount_pct", "amount", "tc_area"]
        read_only_fields = ["amount"]
        extra_kwargs = {"name": {"required": False, "allow_blank": True}, "unit": {"required": False}}

    def validate(self, attrs):
        if attrs.get("qty") is not None and attrs["qty"] <= 0:
            raise serializers.ValidationError({"qty": "Miqdor musbat bo'lishi kerak"})
        if attrs.get("price") is not None and attrs["price"] < 0:
            raise serializers.ValidationError({"price": "Narx manfiy bo'lmaydi"})
        if attrs.get("product") is None and not attrs.get("name"):
            raise serializers.ValidationError({"name": "Qatorda tovar yoki nom bo'lishi kerak"})
        return attrs


class OrderSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    status_display = serializers.CharField(source="state_name", read_only=True)
    state_color = serializers.CharField(source="state.color", read_only=True, default=None)
    manager_name = serializers.CharField(source="manager.full_name", read_only=True, default=None)
    operator_name = serializers.CharField(source="operator.full_name", read_only=True, default=None)
    paid = serializers.SerializerMethodField()
    debt = serializers.SerializerMethodField()
    stage = serializers.CharField(read_only=True)
    progress = serializers.SerializerMethodField()
    is_overdue = serializers.BooleanField(read_only=True)
    is_sold = serializers.BooleanField(read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)
    overdue_days = serializers.IntegerField(read_only=True)

    class Meta:
        model = Order
        fields = [
            "id", "number", "date", "time", "created_at", "client", "client_name", "currency", "amount", "volume",
            "paid", "debt", "status", "state", "state_color", "status_display", "stage", "progress",
            "plan_date", "production_date", "delivered_at", "is_overdue", "overdue_days",
            "manager", "manager_name", "operator", "operator_name", "note", "is_sold", "branch", "branch_name", "extra",
            "items", "volumes", "kv", "can_produce", "production_orders", "production_pending", "has_techcard", "reserve", "reserved",
        ]
        read_only_fields = ["number", "delivered_at", "state"]
        extra_kwargs = {"amount": {"required": False}}

    items = OrderItemSerializer(many=True, required=False)
    volumes = OrderVolumeSerializer(many=True, required=False)
    reserved = serializers.SerializerMethodField()
    can_produce = serializers.SerializerMethodField()
    kv = serializers.SerializerMethodField()

    def get_kv(self, obj):
        from .services import order_kv

        r = order_kv(obj)
        return {k: str(v.normalize()) for k, v in r.items()}
    production_orders = serializers.SerializerMethodField()
    production_pending = serializers.SerializerMethodField()
    has_techcard = serializers.SerializerMethodField()

    def get_production_pending(self, obj):
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None  # ro'yxatda hisoblanmaydi (tezlik uchun)
        from apps.sales.services import order_production_pending

        return order_production_pending(obj)

    def get_has_techcard(self, obj):
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None
        from apps.production.models import TechCard

        ids = [it.product_id for it in obj.items.all() if it.product_id]
        return bool(ids) and TechCard.objects.filter(product_id__in=ids, is_active=True).exists()

    def get_production_orders(self, obj):
        return [{"id": p.id, "number": p.number, "status": p.status} for p in obj.production_orders.all()
                if p.status != "cancelled"]

    def validate(self, attrs):
        items = attrs.get("items")
        has_items = bool(items) if items is not None else bool(self.instance and self.instance.items.exists())
        if not has_items:
            # pozitsiyasiz buyurtma ham saqlanadi; summa — "Shartnoma summasi" maydonidan (bo'lsa), aks holda kiritilgani / 0
            contract = self._contract_amount(attrs.get("extra"))
            if contract is not None:
                attrs["amount"] = contract
            elif attrs.get("amount") is None and not self.instance:
                attrs["amount"] = Decimal("0")
        return attrs

    @staticmethod
    def _contract_amount(extra):
        """Qo'shimcha maydonlardan "Shartnoma summasi" (Шартнома суммаси / договор / contract) qiymati."""
        if not extra:
            return None
        from apps.core.models import CustomField

        keys = [f.key for f in CustomField.objects.filter(entity=CustomField.Entity.ORDER, type=CustomField.Type.NUMBER)
                if any(w in f.name.lower() for w in ("шартнома", "shartnoma", "договор", "contract"))]
        for k in keys:
            raw = extra.get(k)
            if raw in (None, ""):
                continue
            try:
                return Decimal(str(raw).replace(" ", "").replace(",", "."))
            except Exception:  # noqa: BLE001
                continue
        return None

    def _write_items(self, order, items):
        order.items.all().delete()
        for pos, it in enumerate(items):
            OrderItem.objects.create(order=order, position=pos, **it)
        if items:
            order.amount = sum((i.amount for i in order.items.all()), Decimal("0"))
            order.save(update_fields=["amount", "updated_at"])

    @transaction.atomic
    def create(self, validated):
        items = validated.pop("items", None) or []
        volumes = validated.pop("volumes", None)
        if items and not validated.get("amount"):
            validated["amount"] = Decimal("0")
        order = super().create(validated)
        self._write_items(order, items)
        self._write_volumes(order, volumes)
        self._sync_volume(order)
        if order.reserve:
            from apps.warehouse.services import sync_order_reservation

            sync_order_reservation(order)
        return order

    @transaction.atomic
    def update(self, instance, validated):
        items = validated.pop("items", None)
        was = instance.reserve
        volumes = validated.pop("volumes", None)
        order = super().update(instance, validated)
        if items is not None:
            self._write_items(order, items)
        self._write_volumes(order, volumes)
        self._sync_volume(order)
        if order.reserve or was:
            from apps.warehouse.services import sync_order_reservation

            sync_order_reservation(order)
        return order

    def get_can_produce(self, obj):
        """Ishlab chiqarishga berish mumkin: pozitsiya bor yoki kv maydonlarida (ПВХ, ТЕРМО ...) qiymat bor."""
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None
        from .services import order_production_fields

        return obj.items.exists() or obj.volumes.exists() or bool(order_production_fields(obj))

    def _sync_volume(self, order):
        from .services import order_production_fields

        rows = order_production_fields(order, all_fields=True)
        if rows is not None:
            total = sum((q for _, q in rows), Decimal("0"))
            if order.volume != total:
                order.volume = total
                order.save(update_fields=["volume", "updated_at"])

    def _write_volumes(self, order, volumes):
        """Hajm qatorlari almashtiriladi; buyurtma hajmi (kalendar yuklamasi) — ularning yig'indisi."""
        if volumes is None:
            return
        from .models import OrderVolume

        order.volumes.all().delete()
        for pos, v in enumerate(volumes):
            OrderVolume.objects.create(order=order, position=pos, **v)
        if volumes:
            order.volume = sum((Decimal(v["qty"]) for v in volumes), Decimal("0"))
            order.save(update_fields=["volume", "updated_at"])

    def get_reserved(self, obj):
        """Band qilingan tovar/materiallar (faqat kartochkada)."""
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None
        rows = {}
        for r in obj.reservations.select_related("material"):
            x = rows.setdefault(r.material_id, {"material": r.material_id, "name": r.material.name,
                                                "unit": r.material.get_unit_display(), "qty": Decimal("0")})
            x["qty"] += r.qty
        return [{**x, "qty": str(x["qty"])} for x in rows.values()]

    def get_paid(self, obj):
        return str(q2(obj.paid))

    def get_debt(self, obj):
        return str(q2(obj.debt))

    def get_progress(self, obj):
        return float(round(obj.progress, 3))

    def validate_extra(self, v):
        from apps.core.custom_fields import clean_extra

        return clean_extra("order", v, partial=self.partial, existing=getattr(self.instance, "extra", None))

    def validate_amount(self, value):
        if value < 0:
            raise serializers.ValidationError("Summa manfiy bo'lmaydi")
        return value


class EstimateMaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = EstimateMaterial
        fields = ["id", "estimate", "material", "qty", "waste_pct", "price", "currency"]
        read_only_fields = ["currency"]
        extra_kwargs = {"price": {"required": False}}

    def validate(self, attrs):
        if "price" not in attrs and self.instance is None:
            stock = attrs["material"].stocks.order_by("-qty").first()
            attrs["price"] = stock.avg_cost if stock else Decimal("0")
        return attrs


class EstimateServiceSerializer(serializers.ModelSerializer):
    employee_name = serializers.CharField(source="employee.full_name", read_only=True, default=None)

    class Meta:
        model = EstimateService
        fields = ["id", "estimate", "operation", "employee", "employee_name", "qty", "rate", "currency"]
        extra_kwargs = {"rate": {"required": False}, "currency": {"required": False}, "employee": {"required": False}}

    def validate(self, attrs):
        if self.instance is None:
            op = attrs["operation"]
            # tarif: xizmat narxi (smeta B), bo'lmasa ishbay stavka
            attrs.setdefault("rate", op.default_rate if op.default_rate else op.piece_rate)
            attrs.setdefault("currency", op.rate_currency if op.default_rate else "UZS")
            if "employee" not in attrs and op.employee_id:
                attrs["employee"] = op.employee
        return attrs

    def create(self, data):
        obj = super().create(data)
        sync_estimate_piecework(obj)
        return obj

    def update(self, obj, data):
        obj = super().update(obj, data)
        sync_estimate_piecework(obj)
        return obj


def sync_estimate_piecework(svc):
    """Smeta xizmatining ijrochisiga ishbay yozuvi: miqdor × bosqichning ishbay stavkasi (oylik va KPI uchun)."""
    from apps.hr.models import PieceworkEntry

    pw = PieceworkEntry.objects.filter(estimate_service=svc).first()
    rate = svc.operation.piece_rate or Decimal("0")
    if not svc.employee_id or not rate or not svc.qty:
        if pw:
            pw.delete()
        return
    if pw is None:
        pw = PieceworkEntry(estimate_service=svc)
    pw.employee_id, pw.qty, pw.rate = svc.employee_id, svc.qty, rate
    pw.save()


class EstimateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Estimate
        fields = ["id", "order", "version", "is_active", "note", "created_at"]
        read_only_fields = ["version", "is_active"]
