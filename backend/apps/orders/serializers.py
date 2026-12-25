from decimal import Decimal

from django.db import transaction
from rest_framework import serializers

from apps.core.money import q2
from apps.warehouse.packs import PackLineMixin, UnitPackMixin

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


class OrderItemSerializer(PackLineMixin, serializers.ModelSerializer):
    product_code = serializers.CharField(source="product.sku", read_only=True, default=None)
    class Meta:
        model = OrderItem
        fields = ["id", "product", "product_code", "name", "unit", "qty", "price", "discount_pct", "amount", "pack", "pack_name", "pack_factor", "pack_qty", "pack_price", "packs"]
        read_only_fields = ["amount"]
        extra_kwargs = {"name": {"required": False, "allow_blank": True}, "unit": {"required": False}}

    def validate(self, attrs):
        attrs = self.validate_pack_fields(attrs)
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
    sale_debt = serializers.SerializerMethodField()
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
            "paid", "debt", "sale_debt", "status", "state", "state_color", "status_display", "stage", "progress",
            "plan_date", "production_date", "delivered_at", "is_overdue", "overdue_days",
            "manager", "manager_name", "operator", "operator_name", "note", "is_sold", "branch", "branch_name", "extra",
            "items", "volumes", "kv", "can_produce", "production_orders", "production_pending", "reserve", "reserved",
        ]
        read_only_fields = ["number", "delivered_at", "state"]
        extra_kwargs = {"amount": {"required": False}}

    items = OrderItemSerializer(many=True, required=False)
    volumes = OrderVolumeSerializer(many=True, required=False)
    reserved = serializers.SerializerMethodField()
    can_produce = serializers.SerializerMethodField()
    kv = serializers.SerializerMethodField()

    def get_kv(self, obj):
        from .services import order_kv, production_fields

        if not hasattr(self, "_kv_fields"):
            self._kv_fields = production_fields()  # ro'yxatdagi hamma buyurtma uchun bir marta
        r = order_kv(obj, self._kv_fields)
        return {k: str(v.normalize()) for k, v in r.items()}
    production_orders = serializers.SerializerMethodField()
    production_pending = serializers.SerializerMethodField()

    def get_production_pending(self, obj):
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None  # ro'yxatda hisoblanmaydi (tezlik uchun)
        from apps.sales.services import order_production_pending

        return order_production_pending(obj)

    def get_production_orders(self, obj):
        return [{"id": p.id, "number": p.code, "status": p.status} for p in obj.production_orders.all()
                if p.status != "cancelled"]

    def _hidden(self, key, act="view"):
        from apps.accounts.permissions import sees

        return not sees(self.context.get("request"), key, act)

    def to_representation(self, obj):
        """Rolda yopiq qismlar javobda umuman bo'lmaydi (faqat ekranda yashirilmaydi)."""
        data = super().to_representation(obj)
        if not hasattr(self, "_closed"):  # ro'yxatdagi hamma buyurtma uchun bir marta
            from .services import contract_keys

            amount = self._hidden("orders.amount")
            self._closed = amount, self._hidden("orders.items"), contract_keys() if amount else []
        no_amount, no_items, contract = self._closed
        if no_items:
            data["items"] = []
        if no_amount:
            data.update(amount=None, paid=None, debt=None, sale_debt=None,
                        extra={k: v for k, v in (data["extra"] or {}).items() if k not in contract},
                        items=[{**i, "price": None, "discount_pct": None, "amount": None} for i in data["items"]])
        return data

    def _drop_closed(self, attrs):
        """Rolda yopiq qismlar saqlashda ham e'tiborga olinmaydi — mavjud qiymat joyida qoladi."""
        if self._hidden("orders.items", "edit") or (self.instance and self._hidden("orders.amount")):
            attrs.pop("items", None)  # narxi ko'rinmagan pozitsiyalar qayta yozilmaydi
        if self._hidden("orders.status", "edit"):
            attrs.pop("status", None)
        if self._hidden("orders.reserve", "edit"):
            attrs.pop("reserve", None)
        if self._hidden("orders.amount") and self.instance:
            from .services import contract_keys

            for k in ("amount", "currency"):
                attrs.pop(k, None)
            if "extra" in attrs:
                old = self.instance.extra or {}
                attrs["extra"] = {**{k: v for k, v in attrs["extra"].items() if k not in contract_keys()},
                                  **{k: old[k] for k in contract_keys() if k in old}}

    def validate(self, attrs):
        from .services import contract_amount

        self._drop_closed(attrs)
        contract = contract_amount(attrs.get("extra"))
        if contract is not None and not 0 < contract < Decimal("1e12"):
            raise serializers.ValidationError({"extra": "Shartnoma summasi noto'g'ri"})
        if not self.instance and attrs.get("amount") is None:
            attrs["amount"] = Decimal("0")
        return attrs

    @staticmethod
    def _calc_amount(order):
        """Buyurtma summasi (qarz, balans, foyda shundan) — faqat shartnoma summasi, pozitsiyalardan olinmaydi.
        Kompaniyada bunday maydon umuman bo'lmasa: pozitsiyalar yig'indisi yoki qo'lda kiritilgan summa."""
        from .models import OrderItem
        from .services import contract_amount, has_contract_field

        if has_contract_field():
            return contract_amount(order.extra) or Decimal("0")
        rows = [i.amount for i in OrderItem.objects.filter(order=order)]
        return sum(rows, Decimal("0")) if rows else order.amount

    def _sync_amount(self, order):
        amount = self._calc_amount(order)
        if order.amount != amount:
            order.amount = amount
            order.save(update_fields=["amount", "updated_at"])

    @staticmethod
    def _sync_tariffs(order, old_extra):
        """Sotilgan buyurtmada komanda (Montaj ...) yoki kv o'zgarsa — tarif haqi qayta taqsimlanadi."""
        from apps.core.custom_fields import employee_ids
        from apps.core.models import CustomField
        from apps.hr.services import accrue_order_tariffs

        sale = order.sales.filter(status="completed").order_by("id").first()
        if sale is None:
            return
        fields = list(CustomField.objects.filter(entity="order"))
        kv = any(f.production and old_extra.get(f.key) != order.extra.get(f.key) for f in fields)
        crew = [f.id for f in fields if f.type == CustomField.Type.EMPLOYEES and (
            kv or employee_ids(old_extra.get(f.key)) != employee_ids(order.extra.get(f.key))
            or isinstance(old_extra.get(f.key), str))]  # matn bo'lib saqlangan eski qiymat — haqi yozilmay qolgan
        if crew:
            accrue_order_tariffs(order, sale, fields=crew)

    def _write_items(self, order, items):
        order.items.all().delete()
        for pos, it in enumerate(items):
            OrderItem.objects.create(order=order, position=pos, **it)

    @transaction.atomic
    def create(self, validated):
        items = validated.pop("items", None) or []
        volumes = validated.pop("volumes", None)
        order = super().create(validated)
        self._write_items(order, items)
        self._sync_amount(order)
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
        old_extra = dict(instance.extra or {})
        money_changed = items is not None or "extra" in validated or "amount" in validated
        sale = instance.sales.filter(status="completed").order_by("id").first()
        old_amount, old_calc, old_currency = instance.amount, self._calc_amount(instance), instance.currency
        order = super().update(instance, validated)
        if items is not None:
            self._write_items(order, items)
        if money_changed:
            order._prefetched_objects_cache = {}
        if sale is not None:
            # sotilgan: summa qotiriladi (qarz sotuvda). Boshqa maydonlarni (montaj, izoh ...) o'zgartirish mumkin
            if self._calc_amount(order) != old_calc or order.currency != old_currency:
                raise serializers.ValidationError({"detail": f"Buyurtma sotilgan (sotuv №{sale.number}) — summasini o'zgartirib bo'lmaydi. "
                                                             "Avval sotuvda \"O'tkazilgan\" belgisini oling"})
            if order.amount != old_amount:
                order.amount = old_amount
                order.save(update_fields=["amount", "updated_at"])
        elif money_changed:
            self._sync_amount(order)
            if order.amount != old_amount:
                from apps.sales.services import rebalance_drafts

                rebalance_drafts(order, order.amount - old_amount)
        if order.extra != old_extra:
            self._sync_tariffs(order, old_extra)
        self._write_volumes(order, volumes)
        self._sync_volume(order)
        if order.reserve or was:
            from apps.warehouse.services import sync_order_reservation

            sync_order_reservation(order)
        return order

    def get_can_produce(self, obj):
        """Ishlab chiqarishga berish mumkin: kv maydonlarida (ПВХ, ТЕРМО ...) qiymat bor."""
        if self.context.get("view") is not None and getattr(self.context["view"], "action", None) == "list":
            return None
        from .services import order_production_fields

        return obj.volumes.exists() or bool(order_production_fields(obj))

    def _sync_volume(self, order):
        from .services import order_production_fields

        rows = order_production_fields(order, all_fields=True)
        if rows is not None:
            total = sum((q for f, q in rows if f.in_total), Decimal("0"))  # ОЙНА kabi qism hajmga kirmaydi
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

    def get_sale_debt(self, obj):
        """Sotilgan buyurtma: qarz sotuv hujjatida yuritiladi (faqat kartochkada)."""
        if getattr(self.context.get("view"), "action", None) == "list" or not obj.is_sold:
            return None
        return str(q2(sum((s.debt for s in obj.sales.filter(status="completed")), Decimal("0"))))

    def get_debt(self, obj):
        return str(q2(obj.open_debt))

    def get_progress(self, obj):
        return float(round(obj.progress, 3))

    def validate_extra(self, v):
        from apps.core.custom_fields import clean_extra

        return clean_extra("order", v, partial=self.partial, existing=getattr(self.instance, "extra", None))

    def validate_amount(self, value):
        if value < 0:
            raise serializers.ValidationError("Summa manfiy bo'lmaydi")
        return value


class EstimateMaterialSerializer(UnitPackMixin, serializers.ModelSerializer):
    class Meta:
        model = EstimateMaterial
        fields = ["id", "estimate", "material", "qty", "waste_pct", "price", "price_basis", "currency",
                  "pack", "pack_qty", "pack_name", "pack_factor", "packs"]
        read_only_fields = ["currency", "price_basis"]
        extra_kwargs = {"price": {"required": False}, "qty": {"required": False}}

    def validate(self, attrs):
        attrs = self.validate_unit_pack(attrs)
        if self.instance is None and "qty" not in attrs:
            raise serializers.ValidationError({"qty": "Miqdor kiritilmagan"})
        from apps.core.models import SystemSettings
        from apps.warehouse.services import production_price

        if "price" in attrs:  # qo'lda kiritilgan narx — hozirgi sozlamadagi turda
            attrs["price_basis"] = SystemSettings.load().production_price_source
        elif self.instance is None:
            order = attrs["estimate"].order
            attrs["price"], attrs["price_basis"] = production_price(attrs["material"], order.client, order.date)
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
