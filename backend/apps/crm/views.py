from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, ProtectedError, Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts.permissions import allowed, sees
from apps.accounts.scope import scope_q, visible_orders, visible_sales, visible_transactions
from apps.core.importer import ImportExportMixin

from .excel import CounterpartyTable
from .models import Counterparty, CounterpartyGroup, CounterpartyNote, CounterpartyStatus


class GroupSerializer(serializers.ModelSerializer):
    count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = CounterpartyGroup
        fields = ["id", "name", "color", "count"]


class StatusSerializer(serializers.ModelSerializer):
    class Meta:
        model = CounterpartyStatus
        fields = ["id", "name", "color", "position"]


class NoteSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="created_by.full_name", read_only=True, default=None)

    class Meta:
        model = CounterpartyNote
        fields = ["id", "counterparty", "text", "author", "created_at"]


class CounterpartySerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    orders_count = serializers.IntegerField(read_only=True, default=0)
    price_type_name = serializers.CharField(source="price_type.name", read_only=True, default=None)
    groups = serializers.PrimaryKeyRelatedField(many=True, queryset=CounterpartyGroup.objects, required=False)
    group_list = serializers.SerializerMethodField()
    status_name = serializers.CharField(source="status.name", read_only=True, default=None)
    status_color = serializers.CharField(source="status.color", read_only=True, default=None)
    owner_name = serializers.CharField(source="owner.full_name", read_only=True, default=None)

    class Meta:
        model = Counterparty
        fields = ["id", "name", "code", "kind", "kind_display", "groups", "group_list", "status", "status_name",
                  "status_color", "owner", "owner_name", "is_client", "is_supplier", "phone", "phone2",
                  "email", "address", "contact_person", "inn", "bank_name", "bank_mfo", "bank_account", "source",
                  "supplies", "price_type", "price_type_name", "note", "is_active", "extra", "created_at", "orders_count"]

    # kontragentlar yopiq foydalanuvchiga tanlash uchun yetarli ma'lumot
    BRIEF = ("id", "name", "code", "kind", "kind_display", "groups", "group_list", "is_client", "is_supplier", "phone",
             "price_type", "price_type_name", "is_active")

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not hasattr(self, "_brief"):
            self._brief = not sees(self.context.get("request"), "counterparties")
        return {k: data[k] for k in self.BRIEF} if self._brief else data

    def get_group_list(self, obj):
        return [{"id": g.id, "name": g.name, "color": g.color} for g in obj.groups.all()]

    def validate_extra(self, v):
        from apps.core.custom_fields import clean_extra

        return clean_extra("counterparty", v, partial=self.partial, existing=getattr(self.instance, "extra", None))

    def create(self, data):
        if data.get("status") is None:
            data["status"] = CounterpartyStatus.objects.order_by("position", "id").first()
        return super().create(data)


def net_balances():
    """Har kontragent balansi valyuta bo'yicha: {id: {valyuta: summa}}."""
    from apps.finance.settlements import _entries

    net = defaultdict(lambda: defaultdict(Decimal))
    for cp, _d, cur, inc, out, *_ in _entries():
        net[cp][cur] += Decimal(inc) - Decimal(out)
    return net


def split_balance(bal, display=None):
    """(balans, bizga qarzi, bizning qarzimiz) — har biri {valyuta: "summa"}.
    display berilsa (MoySklad kabi) — barcha valyutalar bugungi kurs bo'yicha shu valyutada bitta saldo:
    12 000 so'm qarz va $1 avans (1$ = 12 000) → 0, ya'ni ham "qarzi", ham "bizning qarz" emas."""
    if display:
        from apps.core.money import RateNotFound, consolidate

        try:
            bal = {display: consolidate(bal, display)}
        except RateNotFound:
            display = None
    curs = [display] if display else ["UZS", "USD", *sorted(set(bal) - {"UZS", "USD"})]
    zero = Decimal(0)
    return tuple({c: f"{f(bal.get(c, zero)):.2f}" for c in curs}
                 for f in (lambda x: x, lambda x: max(-x, zero), lambda x: max(x, zero)))


class CounterpartyViewSet(ImportExportMixin, viewsets.ModelViewSet):
    """?role=client|supplier  ?with_debt=1"""

    table_class = CounterpartyTable
    action_perms = {"import_file": "import", "import_inspect": "import", "import_template": "import", "export_file": "export",
                    "card": "counterparties:view", "retrieve": "counterparties:view"}
    serializer_class = CounterpartySerializer
    module = "counterparties"
    public_read = True  # tanlash ro'yxatlari (buyurtma, sotuv, ombor, moliya) uchun
    search_fields = ["name", "phone", "inn", "contact_person"]
    filterset_fields = ["kind", "is_active", "is_client", "is_supplier"]

    def get_queryset(self):
        from apps.core.custom_fields import filter_by_extra

        qs = (Counterparty.objects.annotate(orders_count=Count("orders", filter=~Q(orders__status="cancelled"), distinct=True))
              .select_related("status", "owner", "price_type").prefetch_related("groups"))
        p = self.request.query_params
        user = self.request.user
        if user.can_view("counterparties"):  # yopiq bo'lsa — tanlash ro'yxati uchun qisqa ma'lumot (serializer)
            qs = qs.filter(scope_q(user, "counterparties", ("owner",)))
        if p.get("group"):
            qs = qs.filter(groups__id__in=p["group"].split(",")).distinct()
        if p.get("status"):
            qs = qs.filter(status_id=p["status"])
        if p.get("owner"):
            qs = qs.filter(owner_id=p["owner"])
        return filter_by_extra(qs, p)

    def perform_create(self, serializer):
        serializer.save(owner=serializer.validated_data.get("owner") or self.request.user)

    def list(self, request, *args, **kwargs):
        rows = self.get_serializer(self.filter_queryset(self.get_queryset()), many=True).data
        if request.query_params.get("with_debt") in ("1", "true") and request.user.can_view("counterparties.balance"):
            # Sof balans (o'zaro hisob-kitob): kontragent ham mijoz, ham yetkazuvchi bo'lsa — qarzlar bir-biridan ayriladi.
            # Manfiy — u bizga qarzdor (receivable), musbat — biz unga qarzdormiz (payable).
            net = net_balances()
            disp = (request.query_params.get("display") or "").upper().strip() or None
            if disp == "BASE":
                from apps.core.currency import company_base_currency

                disp = company_base_currency()
            for r in rows:
                r["balance"], r["receivable"], r["payable"] = split_balance(net.get(r["id"], {}), disp)
        return Response(rows)

    def export_rows(self):
        """Ro'yxatdagi filtrlar (?debt=1 — faqat qarzi borlar), qarzlari bilan."""
        if not sees(self.request, "counterparties.balance"):
            return super().export_rows()
        from apps.core.currency import company_base_currency

        net, rows = net_balances(), []
        disp = (self.request.query_params.get("display") or "").upper().strip() or company_base_currency()
        for o in super().export_rows():
            _bal, o._receivable, o._payable = split_balance(net.get(o.pk, {}), disp)
            if self.request.query_params.get("debt") != "1" or any(float(v) for v in [*o._receivable.values(), *o._payable.values()]):
                rows.append(o)
        return rows

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError("Bu kontragent hujjatlarda ishlatilgan — o'chirib bo'lmaydi. Uni nofaol qiling.")

    @action(detail=True, methods=["get"])
    def card(self, request, pk=None):
        """Kontragent kartasi: buyurtmalar, sotuvlar, kirimlar, to'lovlar."""
        from apps.finance.models import Transaction
        from apps.finance.views import TransactionSerializer
        from apps.orders.serializers import OrderSerializer
        from apps.orders.views import totals, with_paid
        from apps.sales.models import Sale
        from apps.sales.serializers import SaleListSerializer
        from apps.warehouse.models import StockMove
        from apps.warehouse.views import StockMoveSerializer

        cp = self.get_object()
        # har bir ro'yxat — foydalanuvchining o'sha bo'limdagi huquqi va ko'rish doirasi bo'yicha
        user, docs, stats = request.user, sees(request, "counterparties.docs"), sees(request, "counterparties.stats")
        ctx = self.get_serializer_context()
        any_docs = docs or stats
        orders = list(visible_orders(user, with_paid(cp.orders.select_related("client", "manager", "operator")
                                                     .prefetch_related("tasks__department")))) if any_docs else []
        sales = list(visible_sales(user, Sale.objects.filter(client=cp).select_related("client", "warehouse", "branch", "created_by"))[:100]) \
            if any_docs else []
        moves, txs = [], []
        if docs and allowed(user, ("warehouse.moves", "supplies", "products.history"), "view"):
            moves = StockMove.objects.filter(supplier=cp).select_related("material", "warehouse", "to_warehouse", "supplier", "order")[:100]
        if docs:
            txs = visible_transactions(user, Transaction.objects.filter(Q(client=cp) | Q(supplier=cp)).select_related(
                "account", "order", "sale", "client", "supplier", "category"))[:200]
        return Response({
            "notes": NoteSerializer(cp.notes.select_related("created_by")[:100], many=True).data
            if sees(request, "counterparties.events") else [],
            "counterparty": self.get_serializer(cp).data,
            "orders": OrderSerializer(orders, many=True, context=ctx).data if docs else [],
            "order_totals": totals(orders) if stats and sees(request, "orders.amount") else None,
            "orders_count": len(orders), "sales_count": len(sales),
            "sales": SaleListSerializer(sales if docs else [], many=True).data,
            "moves": StockMoveSerializer(moves, many=True).data,
            "transactions": TransactionSerializer(txs, many=True).data,
        })


class GroupViewSet(viewsets.ModelViewSet):
    serializer_class = GroupSerializer
    module = "counterparties.groups"
    public_read = True

    def get_queryset(self):
        return CounterpartyGroup.objects.annotate(count=Count("counterparties"))


class StatusViewSet(viewsets.ModelViewSet):
    serializer_class = StatusSerializer
    module = "counterparties.groups"
    public_read = True

    def get_queryset(self):
        return CounterpartyStatus.objects.all()


class NoteViewSet(viewsets.ModelViewSet):
    serializer_class = NoteSerializer
    module = "counterparties.events"
    filterset_fields = ["counterparty"]
    # o'z yozuvini o'chirish yoki tuzatish uchun yozish huquqi yetarli (boshqalarnikini — perform_* tekshiradi)
    action_perms = {"update": "create", "partial_update": "create", "destroy": ("counterparties.events:create", "counterparties.events:delete")}

    def get_queryset(self):
        cps = Counterparty.objects.filter(scope_q(self.request.user, "counterparties", ("owner",)))
        return CounterpartyNote.objects.filter(counterparty__in=cps.values("pk")).select_related("created_by")

    def perform_create(self, serializer):
        cp = serializer.validated_data["counterparty"]
        if not Counterparty.objects.filter(scope_q(self.request.user, "counterparties", ("owner",)), pk=cp.pk).exists():
            raise PermissionDenied()
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.created_by_id != self.request.user.id:
            raise PermissionDenied("Faqat o'z izohingizni tuzata olasiz")
        serializer.save(counterparty=serializer.instance.counterparty)

    def perform_destroy(self, instance):
        if instance.created_by_id != self.request.user.id and not self.request.user.can("counterparties.events", "delete"):
            raise PermissionDenied("Faqat o'z izohingizni o'chira olasiz")
        instance.delete()
