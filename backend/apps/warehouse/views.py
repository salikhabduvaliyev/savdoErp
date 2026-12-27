from decimal import Decimal

from django.db import transaction
from django.db.models import ProtectedError, Q
from django_filters import rest_framework as filters
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.accounts.access import STOCK_DOCS
from apps.accounts.permissions import need
from apps.core.importer import ImportExportMixin
from apps.core.money import MoneyBag
from apps.core.tenancy import current_branch_id

from .models import Material, MaterialGroup, PriceType, ProductPack, ProductPrice, Stock, StockMove, UnitDef, Warehouse, ensure_units, unit_names
from .product_excel import ProductTable
from .services import post_move

STATE_LABELS = {"ok": "Yetarli", "near_min": "Minimalga yaqin", "low": "Kam"}


def _protected_destroy(instance, msg):
    try:
        instance.delete()
    except ProtectedError:
        raise serializers.ValidationError(msg)


class WarehouseSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = Warehouse
        fields = ["id", "name", "branch", "branch_name", "is_active"]


class MaterialGroupSerializer(serializers.ModelSerializer):
    products_count = serializers.SerializerMethodField()

    class Meta:
        model = MaterialGroup
        fields = ["id", "name", "parent", "products_count"]

    def get_products_count(self, obj):
        return obj.material_set.count()

    def validate_parent(self, parent):
        if parent and self.instance:
            if parent.id in self.instance.descendant_ids():
                raise serializers.ValidationError("Guruhni o'zining ichiga joylab bo'lmaydi")
        return parent


class PriceTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = PriceType
        fields = ["id", "name", "currency", "is_default"]

    @transaction.atomic
    def update(self, obj, data):
        old, new = obj.currency, data.get("currency", obj.currency)
        obj = super().update(obj, data)
        if new != old:
            convert_type_prices(obj, old, new)
        return obj


def convert_type_prices(pt, old, new):
    """Narx turi valyutasi almashdi: narxlar bugungi kurs bo'yicha o'giriladi — har doim asl narxdan;
    asl valyutaga qaytilsa asl narx aynan tiklanadi. Kurs bo'lmasa — xato (narxlar o'zgarmaydi)."""
    from apps.core.money import RateNotFound, convert, price_q

    rows = list(ProductPrice.objects.filter(price_type=pt))
    for r in rows:
        if r.src_price is None or not r.src_currency:
            r.src_price, r.src_currency = r.price, old
        try:
            r.price = r.src_price if r.src_currency == new else price_q(convert(r.src_price, r.src_currency, new), new)
        except RateNotFound as e:
            raise ValidationError({"currency": str(e)})
    ProductPrice.objects.bulk_update(rows, ["price", "src_price", "src_currency"], batch_size=500)


class UnitDefSerializer(serializers.ModelSerializer):
    used = serializers.SerializerMethodField()

    class Meta:
        model = UnitDef
        fields = ["id", "code", "name", "position", "used"]
        read_only_fields = ["code"]

    def get_used(self, obj):
        return self.context.get("used", {}).get(obj.code, 0)

    def validate_name(self, v):
        v = (v or "").strip()
        if not v:
            raise serializers.ValidationError("Nomi kiritilmagan")
        if UnitDef.objects.filter(name__iexact=v).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Bunday birlik bor")
        return v

    def create(self, validated):
        # kod avtomatik: u1, u2 ... (tovarda shu kod saqlanadi, nomi keyin o'zgarsa ham tovarlar shu birlikda qoladi)
        codes = set(UnitDef.objects.values_list("code", flat=True))
        n = 1
        while f"u{n}" in codes:
            n += 1
        from django.db.models import Max

        validated.setdefault("position", (UnitDef.objects.aggregate(m=Max("position"))["m"] or 0) + 1)
        return UnitDef.objects.create(code=f"u{n}", **validated)


class UnitDefViewSet(viewsets.ModelViewSet):
    """O'lchov birliklari (Sozlamalar → Ma'lumotnomalar). O'qish — hammaga (tovar formasi), o'zgartirish — Ma'lumotnomalar huquqi."""

    serializer_class = UnitDefSerializer
    module = "settings.refs"
    public_read = True
    pagination_class = None

    def get_queryset(self):
        ensure_units()
        return UnitDef.objects.all()

    def get_serializer_context(self):
        from django.db.models import Count

        ctx = super().get_serializer_context()
        ctx["used"] = dict(Material.objects.values_list("unit").annotate(n=Count("id")).values_list("unit", "n"))
        return ctx

    def perform_destroy(self, instance):
        n = Material.objects.filter(unit=instance.code).count()
        if n:
            raise ValidationError({"detail": f"«{instance.name}» {n} ta tovarda ishlatilgan — o'chirib bo'lmaydi"})
        instance.delete()


class ProductSerializer(serializers.ModelSerializer):
    """Tovar: narxlar `prices: {price_type_id: narx}` ko'rinishida o'qiladi va yoziladi."""

    unit_display = serializers.CharField(source="get_unit_display", read_only=True)
    type_display = serializers.CharField(source="get_type_display", read_only=True)
    group_name = serializers.CharField(source="group.name", read_only=True, default=None)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    prices = serializers.DictField(child=serializers.DecimalField(max_digits=18, decimal_places=2, allow_null=True),
                                   required=False, write_only=True)
    stock_qty = serializers.SerializerMethodField()
    avg_cost = serializers.SerializerMethodField()
    # upakovkalar: [{id?, name, factor, barcode}] — yuborilsa ro'yxat shu bilan almashadi (id bo'yicha saqlanadi)
    packs = serializers.ListField(child=serializers.DictField(), required=False, write_only=True)

    class Meta:
        model = Material
        fields = ["id", "name", "type", "type_display", "code", "sku", "barcode", "group", "group_name", "supplier",
                  "supplier_name", "unit", "unit_display", "currency", "purchase_price", "min_price", "min_price_currency",
                  "weight", "volume", "min_qty", "description", "is_active", "prices", "stock_qty", "avg_cost",
                  "packs", "system_code", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]
        extra_kwargs = {"code": {"required": False, "allow_blank": True}}

    def validate_unit(self, v):
        if v not in unit_names():
            raise serializers.ValidationError("Bunday o'lchov birligi yo'q (Sozlamalar → Ma'lumotnomalar)")
        return v

    def validate_code(self, v):
        v = (v or "").strip()
        if v and Material.objects.filter(code=v).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Bunday kodli tovar bor")
        return v

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["prices"] = {str(p.price_type_id): str(p.price) for p in obj.prices.all()}
        data["packs"] = [{"id": p.id, "name": p.name, "factor": str(p.factor), "barcode": p.barcode} for p in obj.packs.all()]
        return data

    def validate_packs(self, rows):
        out, names = [], set()
        for r in rows:
            name = str(r.get("name") or "").strip()
            if not name:
                continue
            try:
                factor = Decimal(str(r.get("factor") or "0").replace(" ", "").replace(",", "."))
            except Exception:
                factor = Decimal("0")
            if factor <= 0:
                raise serializers.ValidationError(f"«{name}»: koeffitsiyent musbat bo'lishi kerak")
            if name.lower() in names:
                raise serializers.ValidationError(f"«{name}» upakovkasi ikki marta yozilgan")
            names.add(name.lower())
            out.append({"id": r.get("id"), "name": name[:30], "factor": factor.quantize(Decimal("0.0001")),
                        "barcode": str(r.get("barcode") or "").strip()[:64]})
        return out

    @transaction.atomic
    def _save_packs(self, product, rows):
        if rows is None:
            return
        old = {p.id: p for p in product.packs.all()}
        keep = set()
        for pos, r in enumerate(rows):
            p = old.get(int(r["id"])) if str(r.get("id") or "").isdigit() else None
            if p is None:
                p = ProductPack(product=product)
            p.name, p.factor, p.barcode, p.position = r["name"], r["factor"], r["barcode"], pos
            p.save()
            keep.add(p.id)
        # o'chirilgan upakovka — hujjat qatorlari asosiy birlikda qoladi (miqdor va narx o'zgarmaydi)
        ProductPack.objects.filter(product=product).exclude(id__in=keep).delete()

    def get_stock_qty(self, obj):
        if not obj.is_stocked:
            return None
        return str(sum((s.qty for s in obj.stocks.all()), Decimal("0")))

    def get_avg_cost(self, obj):
        stocks = [s for s in obj.stocks.all() if s.qty > 0]
        qty = sum((s.qty for s in stocks), Decimal("0"))
        if not qty:
            return None
        return str((sum((s.qty * s.avg_cost for s in stocks), Decimal("0")) / qty).quantize(Decimal("0.01")))

    @transaction.atomic
    def _save_prices(self, product, prices):
        if prices is None:
            return
        valid = set(PriceType.objects.values_list("id", flat=True))
        for pt_id, price in prices.items():
            pt_id = int(pt_id)
            if pt_id not in valid:
                continue
            if price in (None, ""):
                ProductPrice.objects.filter(product=product, price_type_id=pt_id).delete()
            else:
                cur = ProductPrice.objects.filter(product=product, price_type_id=pt_id).first()
                if cur is None:
                    ProductPrice.objects.create(product=product, price_type_id=pt_id, price=price)
                elif Decimal(str(price)) != cur.price:  # qo'lda o'zgartirildi — yangi narx asl bo'ladi
                    cur.price, cur.src_price, cur.src_currency = price, None, ""
                    cur.save(update_fields=["price", "src_price", "src_currency"])

    def create(self, validated):
        prices = validated.pop("prices", None)
        packs = validated.pop("packs", None)
        obj = super().create(validated)
        self._save_prices(obj, prices)
        self._save_packs(obj, packs)
        return obj

    def update(self, instance, validated):
        prices = validated.pop("prices", None)
        packs = validated.pop("packs", None)
        obj = super().update(instance, validated)
        self._save_prices(obj, prices)
        self._save_packs(obj, packs)
        return obj


class StockSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)
    material_type = serializers.CharField(source="material.type", read_only=True)
    unit = serializers.CharField(source="material.get_unit_display", read_only=True)
    group = serializers.IntegerField(source="material.group_id", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    currency = serializers.CharField(source="material.currency", read_only=True)
    min_qty = serializers.DecimalField(source="material.min_qty", max_digits=14, decimal_places=3, read_only=True)
    available = serializers.DecimalField(max_digits=14, decimal_places=3, read_only=True)
    value = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)
    state = serializers.SerializerMethodField()
    state_display = serializers.SerializerMethodField()

    class Meta:
        model = Stock
        fields = ["id", "material", "material_name", "material_type", "unit", "group", "warehouse", "warehouse_name",
                  "qty", "reserved", "available", "min_qty", "avg_cost", "currency", "value", "state", "state_display"]

    def _ratio(self):
        if "ratio" not in self.context:
            from apps.core.models import SystemSettings

            self.context["ratio"] = SystemSettings.load().stock_near_min_ratio
        return self.context["ratio"]

    def get_state(self, obj):
        return obj.state_for(self._ratio())

    def get_state_display(self, obj):
        return STATE_LABELS[obj.state_for(self._ratio())]


class StockMoveSerializer(serializers.ModelSerializer):
    material_name = serializers.CharField(source="material.name", read_only=True)
    unit = serializers.CharField(source="material.get_unit_display", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    to_warehouse_name = serializers.CharField(source="to_warehouse.name", read_only=True, default=None)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    order_number = serializers.IntegerField(source="order.number", read_only=True, default=None)
    sale_number = serializers.IntegerField(source="sale.number", read_only=True, default=None)
    type_display = serializers.CharField(source="get_type_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True, default=None)
    amount = serializers.DecimalField(max_digits=18, decimal_places=2, read_only=True)

    class Meta:
        model = StockMove
        fields = ["id", "date", "time", "type", "type_display", "material", "material_name", "unit", "warehouse", "warehouse_name",
                  "to_warehouse", "to_warehouse_name", "qty", "price", "currency", "amount", "supplier", "supplier_name",
                  "order", "order_number", "sale", "sale_number", "note", "created_at", "created_by_name"]
        read_only_fields = ["currency", "sale"]
        extra_kwargs = {"price": {"required": False}}

    def validate(self, attrs):
        if attrs["type"] == StockMove.Type.IN and not attrs.get("price"):
            raise serializers.ValidationError({"price": "Kirim narxini kiriting"})
        if not attrs["material"].is_stocked:
            raise serializers.ValidationError({"material": "Xizmat omborda hisobga olinmaydi"})
        return attrs


class WarehouseViewSet(viewsets.ModelViewSet):
    serializer_class = WarehouseSerializer
    module = ("warehouse.places", "company.warehouses")
    public_read = True

    def get_queryset(self):
        qs = Warehouse.objects.select_related("branch")
        bid = current_branch_id()
        return qs.filter(branch_id=bid) if bid else qs

    def perform_create(self, serializer):
        if serializer.validated_data.get("branch"):
            serializer.save()
        else:
            serializer.save(branch_id=current_branch_id())

    def perform_destroy(self, instance):
        _protected_destroy(instance, "Omborda harakatlar bor — o'chirib bo'lmaydi, nofaol qiling")


class MaterialGroupViewSet(viewsets.ModelViewSet):
    serializer_class = MaterialGroupSerializer
    module = "products.groups"
    public_read = True

    def get_queryset(self):
        return MaterialGroup.objects.all()

    def perform_destroy(self, instance):
        if instance.children.exists():
            raise serializers.ValidationError({"detail": "Guruh ichida boshqa guruhlar bor — avval ularni ko'chiring"})
        _protected_destroy(instance, "Guruhni o'chirib bo'lmaydi")


class PriceTypeViewSet(viewsets.ModelViewSet):
    serializer_class = PriceTypeSerializer
    module = "products.prices"
    public_read = True

    def get_queryset(self):
        return PriceType.objects.all()

    def perform_save(self, serializer):
        obj = serializer.save()
        if obj.is_default:
            PriceType.objects.exclude(pk=obj.pk).update(is_default=False)

    perform_create = perform_save
    perform_update = perform_save


class ProductViewSet(ImportExportMixin, viewsets.ModelViewSet):
    """Tovarlar (nomenklatura). ?type=goods|service"""

    table_class = ProductTable
    action_perms = {"import_file": "import", "import_inspect": "import", "import_template": "import", "export_file": "export"}
    serializer_class = ProductSerializer
    search_fields = ["name", "sku", "barcode", "code", "packs__barcode"]
    filterset_fields = ["currency", "is_active", "supplier"]
    module = "products"
    public_read = True

    def get_queryset(self):
        qs = Material.objects.select_related("group", "supplier").prefetch_related("prices", "stocks", "packs")
        g = self.request.query_params.get("group")
        if g == "none":
            qs = qs.filter(group__isnull=True)
        elif g:
            grp = MaterialGroup.objects.filter(pk=g).first()
            qs = qs.filter(group_id__in=grp.descendant_ids()) if grp else qs.none()
        t = self.request.query_params.get("type")
        if t:
            qs = qs.filter(type__in=t.split(","))
        # for_sale=1 — eski parametr: endi barcha tovar va xizmat sotiladi
        return qs

    def perform_destroy(self, instance):
        _protected_destroy(instance, "Tovar hujjatlarda ishlatilgan — o'chirib bo'lmaydi, nofaol qiling")


class StockViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = StockSerializer
    filterset_fields = ["warehouse", "material", "material__group", "material__type"]
    search_fields = ["material__name", "material__sku"]
    module = "warehouse.stock"
    read_also = ("products.stock", *STOCK_DOCS)  # tovar kartasi va hujjat formalarida qoldiq
    action_perms = {"export": "export"}

    def get_queryset(self):
        qs = Stock.objects.select_related("material__group", "warehouse")
        bid = current_branch_id()
        return qs.filter(warehouse__branch_id=bid) if bid else qs

    def list(self, request, *args, **kwargs):
        """Qoldiqlar: ?warehouse&group&type&search&stock=all|positive|negative|zero|nonzero&below_min&date=YYYY-MM-DD"""
        from .stock_report import stock_rows

        rows = stock_rows(request.query_params)
        bag = MoneyBag()
        for r in rows:
            bag.add(r["value"], r["currency"])
        return Response({"results": rows, "count": len(rows), "total_value": bag.as_dict(),
                         "date": request.query_params.get("date") or None})

    @action(detail=False, methods=["get"])
    def export(self, request):
        """Yuklab olish: ?fmt=xlsx|csv (+ list filtrlari)"""
        from django.utils import timezone

        from .excel import csv_response, xlsx_response
        from .stock_report import stock_rows

        rows = stock_rows(request.query_params)
        day = request.query_params.get("date") or timezone.localdate().isoformat()
        headers = ["Kod", "Artikul", "Nomi", "Guruh", "Ombor", "Birlik", "Qoldiq", "Rezerv", "Mavjud", "Minimal",
                   "O'rtacha narx", "Qiymati", "Valyuta", "Holat"]
        data = [[r["code"], r["sku"], r["material_name"], r["group_name"], r["warehouse_name"], r["unit"],
                 float(r["qty"]), float(r["reserved"]), float(r["available"]), float(r["min_qty"]),
                 float(r["avg_cost"]), float(r["value"]), r["currency"], r["state_display"]] for r in rows]
        name = f"qoldiqlar-{day}"
        if request.query_params.get("fmt") == "csv":
            return csv_response(headers, data, name)
        totals = MoneyBag()
        for r in rows:
            totals.add(r["value"], r["currency"])
        tot_rows = [[None] * 10 + ["Jami", float(v), c, None] for c, v in totals.as_dict().items() if Decimal(v)]
        return xlsx_response([(f"Qoldiqlar {day}", headers, data + tot_rows, None)], name)


class StockMoveFilter(filters.FilterSet):
    """Harakatlar: ustun sarlavhasidagi filtrlar (sana davri, matn qismi, miqdor/narx oralig'i)."""
    date_from = filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="date", lookup_expr="lte")
    material_name = filters.CharFilter(field_name="material__name", lookup_expr="icontains")
    party = filters.CharFilter(method="filter_party")
    note = filters.CharFilter(field_name="note", lookup_expr="icontains")
    qty_min = filters.NumberFilter(field_name="qty", lookup_expr="gte")
    qty_max = filters.NumberFilter(field_name="qty", lookup_expr="lte")
    price_min = filters.NumberFilter(field_name="price", lookup_expr="gte")
    price_max = filters.NumberFilter(field_name="price", lookup_expr="lte")

    def filter_party(self, qs, name, value):
        return qs.filter(Q(supplier__name__icontains=value) | Q(order__number__icontains=value))

    class Meta:
        model = StockMove
        fields = ["type", "material", "warehouse", "order", "supplier", "sale", "created_by"]


class StockMoveViewSet(mixins.CreateModelMixin, viewsets.ReadOnlyModelViewSet):
    """Harakatlar o'zgartirilmaydi — xato bo'lsa, teskari harakat (tuzatma) kiritiladi."""

    serializer_class = StockMoveSerializer
    filterset_class = StockMoveFilter
    ordering_fields = ["date", "type", "material__name", "warehouse__name", "qty", "price", "supplier__name"]
    module = "warehouse.moves"
    read_also = ("products.history",)
    # qo'lda harakat — o'sha turdagi hujjatni yaratish huquqi bilan
    TYPE_KEYS = {"in": "stock_enter", "out": "stock_loss", "transfer": "stock_move", "adjust": "stock_inventory"}
    action_perms = {"create": tuple(f"{k}:create" for k in TYPE_KEYS.values())}

    def get_queryset(self):
        qs = StockMove.objects.select_related("material", "warehouse", "to_warehouse", "supplier", "order", "sale", "created_by__employee")
        if not self.request.user.can_view("warehouse.moves") and not self.request.query_params.get("material"):
            qs = qs.none()  # faqat tovar ichidagi "Tarix" ochiq
        bid = current_branch_id()
        return qs.filter(warehouse__branch_id=bid) if bid else qs

    def list(self, request, *args, **kwargs):
        from apps.core.paging import page_slice

        qs = self.filter_queryset(self.get_queryset())
        if "page" not in request.query_params:
            return Response(self.get_serializer(qs, many=True).data)
        count = qs.count()
        return Response({"count": count, "results": self.get_serializer(qs[page_slice(request, count)], many=True).data})

    def perform_create(self, serializer):
        need(self.request, f"{self.TYPE_KEYS[serializer.validated_data['type']]}:create")
        move = StockMove(**serializer.validated_data, created_by=self.request.user)
        if move.price is None:
            move.price = Decimal("0")
        serializer.instance = post_move(move)

