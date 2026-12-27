from datetime import date

from django.db.models import Q
from django.utils import timezone
from django_filters import rest_framework as filters
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts.permissions import allowed, module_perm, need, user_of
from apps.accounts.scope import visible_orders, visible_sales, visible_transactions
from apps.core.money import sum_by_currency
from apps.core.paging import page_slice
from apps.core.tenancy import current_branch_id

from . import services
from .models import Account, Adjustment, ExpenseCategory, Transaction


PAY = ("finance.income:create", "finance.expense:create", "orders.payments:create", "sales.payments:create")
BALANCE_READ = ("finance.payments", "finance.adjustments", "finance.cashflow", "company.accounts")


def check_account(user, account):
    """Foydalanuvchiga biriktirilgan kassalardan boshqasiga yozib bo'lmaydi."""
    ids = user.account_ids()
    if account is not None and ids is not None and account.pk not in ids:
        raise serializers.ValidationError({"account": "Bu kassa/hisobni ishlatish huquqingiz yo'q"})


class AccountSerializer(serializers.ModelSerializer):
    balance = serializers.SerializerMethodField()
    branch_name = serializers.CharField(source="branch.name", read_only=True, default=None)

    class Meta:
        model = Account
        fields = ["id", "name", "kind", "currency", "branch", "branch_name", "opening_balance", "is_active", "balance"]

    def get_balance(self, obj):
        """Qoldiq — kassani ko'ra oladiganlarga; to'lov qabul qiluvchiga faqat kassa nomi."""
        user = user_of(self.context.get("request"))
        if user is not None and not allowed(user, BALANCE_READ, "view"):
            return None
        return str(services.account_balance(obj))


class ExpenseCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExpenseCategory
        fields = ["id", "name", "affects_profit", "is_tax"]


class TransactionSerializer(serializers.ModelSerializer):
    account_name = serializers.CharField(source="account.name", read_only=True)
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    order_number = serializers.IntegerField(source="order.number", read_only=True, default=None)
    sale_number = serializers.IntegerField(source="sale.number", read_only=True, default=None)
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    counterparty = serializers.SerializerMethodField()
    account_kind = serializers.CharField(source="account.kind", read_only=True)
    doc_type = serializers.SerializerMethodField()
    stock_doc_number = serializers.IntegerField(source="stock_doc.number", read_only=True, default=None)
    pair_account = serializers.CharField(source="pair.account.name", read_only=True, default=None)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True, default=None)

    class Meta:
        model = Transaction
        fields = [
            "id", "number", "time", "created_at", "doc_type", "account_kind", "stock_doc", "stock_doc_number", "pair", "pair_account",
            "date", "account", "account_name", "kind", "kind_display", "direction", "amount", "currency",
            "order", "order_number", "sale", "sale_number", "order_amount", "client", "client_name", "supplier", "supplier_name",
            "category", "category_name", "description", "counterparty", "employee", "employee_name", "accrual_date",
        ]
        read_only_fields = ["direction", "currency", "number", "pair"]
        extra_kwargs = {"order_amount": {"required": False}}

    def get_doc_type(self, obj):
        """MoySklad nomlari: kassa → kirim/chiqim orderi, bank → kiruvchi/chiquvchi to'lov, ko'chirish."""
        if obj.kind in (Transaction.Kind.TRANSFER_IN, Transaction.Kind.TRANSFER_OUT):
            return "Ko'chirish"
        cash = obj.account.kind == "cash"
        if obj.direction == "in":
            return "Kirim orderi" if cash else "Kiruvchi to'lov"
        return "Chiqim orderi" if cash else "Chiquvchi to'lov"

    def get_counterparty(self, obj):
        if obj.employee_id:
            return obj.employee.full_name
        return obj.client.name if obj.client_id else (obj.supplier.name if obj.supplier_id else None)

    def validate(self, attrs):
        if attrs.get("kind") in (Transaction.Kind.TRANSFER_IN, Transaction.Kind.TRANSFER_OUT):
            raise serializers.ValidationError({"kind": "Ko'chirish alohida amal orqali qilinadi"})
        if self.instance is not None and self.instance.pair_id:
            raise serializers.ValidationError({"detail": "Ko'chirishni tahrirlab bo'lmaydi — o'chirib qayta yarating"})
        if self.instance is None:
            instance = Transaction(**attrs)
        else:
            instance = Transaction.objects.get(pk=self.instance.pk)
            for key, value in attrs.items():
                setattr(instance, key, value)
        instance.clean()
        return attrs


class TransactionFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="date", lookup_expr="lte")
    unassigned = filters.BooleanFilter(field_name="order", lookup_expr="isnull")
    counterparty = filters.NumberFilter(method="filter_cp")
    # ustun sarlavhasidagi filtrlar
    number = filters.CharFilter(method="filter_number")
    cp_name = filters.CharFilter(method="filter_cp_name")
    account_name = filters.CharFilter(field_name="account__name", lookup_expr="icontains")
    basis = filters.CharFilter(method="filter_basis")
    purpose = filters.CharFilter(method="filter_purpose")
    in_min = filters.NumberFilter(method="filter_amount")
    in_max = filters.NumberFilter(method="filter_amount")
    out_min = filters.NumberFilter(method="filter_amount")
    out_max = filters.NumberFilter(method="filter_amount")

    def filter_cp(self, qs, name, value):
        return qs.filter(Q(client_id=value) | Q(supplier_id=value))

    def filter_number(self, qs, name, value):
        v = value.strip().lstrip("0")
        return qs.filter(number=int(v)) if v.isdigit() else (qs.none() if value.strip() else qs)

    def filter_cp_name(self, qs, name, value):
        return qs.filter(Q(client__name__icontains=value) | Q(supplier__name__icontains=value) | Q(pair__account__name__icontains=value))

    def filter_basis(self, qs, name, value):
        return qs.filter(Q(order__number__icontains=value) | Q(sale__number__icontains=value) | Q(stock_doc__number__icontains=value))

    def filter_purpose(self, qs, name, value):
        return qs.filter(Q(description__icontains=value) | Q(category__name__icontains=value))

    def filter_amount(self, qs, name, value):
        # in_min/in_max — kirim summasi, out_min/out_max — chiqim summasi
        direction, edge = name.split("_")
        return qs.filter(direction=direction, **{f"amount__{'gte' if edge == 'min' else 'lte'}": value})

    class Meta:
        model = Transaction
        fields = ["account", "kind", "direction", "order", "sale", "client", "supplier", "employee", "category", "currency", "stock_doc"]


class AccountViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        qs = Account.objects.select_related("branch")
        ids = self.request.user.account_ids()
        if ids is not None:
            qs = qs.filter(pk__in=ids)
        bid = current_branch_id()
        return qs.filter(Q(branch_id=bid) | Q(branch__isnull=True)) if bid else qs

    serializer_class = AccountSerializer
    module = "company.accounts"
    action_perms = {"list": (*(f"{k}:view" for k in BALANCE_READ), "finance.transfer:create", *PAY)}  # to'lovda kassa tanlash uchun ham


class ExpenseCategoryViewSet(viewsets.ModelViewSet):
    def get_queryset(self):
        return ExpenseCategory.objects.all()

    serializer_class = ExpenseCategorySerializer
    module = "settings.refs"
    public_read = True


class TransactionViewSet(viewsets.ModelViewSet):
    serializer_class = TransactionSerializer
    filterset_class = TransactionFilter
    search_fields = ["description", "client__name", "supplier__name"]
    ordering_fields = ["number", "date", "amount", "account__name", "client__name", "kind"]
    module = "finance.payments"
    action_perms = {"list": ("finance.payments:view", "orders.payments:view", "sales.payments:view"), "create": PAY,
                    "transfer": "finance.transfer:create", "allocate": ("finance.income:create", "finance.expense:create"),
                    "open_documents": PAY}

    def get_queryset(self):
        user = self.request.user
        qs = Transaction.objects.select_related("account", "order", "sale", "client", "supplier", "employee", "category", "stock_doc", "pair__account")
        if self.action == "list":
            # buyurtma va sotuv ichidagi to'lovlar — o'sha hujjatni ko'ra oladigan xodimga, Moliya yopiq bo'lsa ham
            for param, visible in (("order", visible_orders), ("sale", visible_sales)):
                pk = str(self.request.query_params.get(param) or "")
                if pk.isdecimal() and len(pk) < 12 and user.can_view(f"{param}s.payments") and visible(user).filter(pk=pk).exists():
                    return qs.filter(**{f"{param}_id": pk})
            need(self.request, "finance.payments")
        return visible_transactions(user, qs)

    def _check(self, data, instance=None):
        """Kirim/chiqim huquqi; buyurtma yoki sotuv ichidan — o'sha hujjatning "To'lovlar" huquqi bilan. Kassa — biriktirilgani."""
        user = self.request.user
        check_account(user, data.get("account"))
        if instance is not None:
            return
        kind, order, sale = data.get("kind"), data.get("order"), data.get("sale")
        key = "finance.income" if Transaction.KIND_DIRECTION.get(kind) == Transaction.Direction.IN else "finance.expense"
        K = Transaction.Kind
        if (user.can(key, "create")
                or (order and kind in (K.CLIENT_PAYMENT, K.EXPENSE) and user.can("orders.payments", "create")
                    and visible_orders(user).filter(pk=order.pk).exists())
                or (sale and kind == K.CLIENT_PAYMENT and user.can("sales.payments", "create")
                    and visible_sales(user).filter(pk=sale.pk).exists())):
            return
        raise PermissionDenied("Bu turdagi to'lovni kiritish huquqingiz yo'q")

    def perform_update(self, serializer):
        self._check(serializer.validated_data, serializer.instance)
        serializer.save()

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())
        count = qs.count()
        data = self.get_serializer(qs[page_slice(request, count)], many=True).data
        return Response({
            "count": count,
            "results": data,
            "in": sum_by_currency(qs.filter(direction="in")).as_dict(),
            "out": sum_by_currency(qs.filter(direction="out")).as_dict(),
        })

    def perform_create(self, serializer):
        self._check(serializer.validated_data)
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        from django.db import transaction as db_tx

        with db_tx.atomic():
            pair = instance.pair or Transaction.objects.filter(pair=instance).first()
            if pair:
                check_account(self.request.user, pair.account)
            if pair:
                Transaction.objects.filter(pk__in=[instance.pk, pair.pk]).update(pair=None)
                pair.delete()
            instance.delete()

    @action(detail=False, methods=["post"])
    def allocate(self, request):
        """Bitta to'lovni bir nechta hujjatga taqsimlash (MoySklad: платеж по нескольким документам).

        {..to'lov maydonlari.., amount, allocations: [{type: order|sale|supply, id, amount}]}
        Har bir hujjatga alohida yozuv yaratiladi; ortgan qismi hujjatsiz (avans) yozuv bo'ladi.
        """
        from decimal import Decimal, InvalidOperation

        from django.db import transaction as dbtx

        data = {k: v for k, v in request.data.items() if k not in ("allocations", "order", "sale", "stock_doc", "order_amount")}
        allocs = request.data.get("allocations") or []
        try:
            total = Decimal(str(request.data.get("amount") or 0))
            parts = [(a["type"], int(a["id"]), Decimal(str(a["amount"]))) for a in allocs]
        except (KeyError, ValueError, InvalidOperation):
            raise serializers.ValidationError({"allocations": "Taqsimot noto'g'ri"})
        if total <= 0:
            raise serializers.ValidationError({"amount": "Summa musbat bo'lishi kerak"})
        if any(x <= 0 for _t, _i, x in parts):
            raise serializers.ValidationError({"allocations": "Hujjatga taqsimlangan summa musbat bo'lishi kerak"})
        allocated = sum((x for _t, _i, x in parts), Decimal("0"))
        if allocated > total:
            raise serializers.ValidationError({"allocations": "Taqsimlangan summa to'lov summasidan oshib ketdi"})
        field = {"order": "order", "sale": "sale", "supply": "stock_doc"}
        created = []
        with dbtx.atomic():
            rows = [({field[t]: i}, x) for t, i, x in parts]
            if total - allocated > 0:
                rows.append(({}, total - allocated))  # avans / qolgan qismi
            for link, amount in rows:
                ser = self.get_serializer(data={**data, **link, "amount": str(amount)})
                ser.is_valid(raise_exception=True)
                self.perform_create(ser)
                created.append(ser.data)
        return Response({"created": created, "allocated": str(allocated), "rest": str(total - allocated)}, status=201)

    @action(detail=False, methods=["post"])
    def transfer(self, request):
        """Hisoblar orasida ko'chirish (MoySklad "Перемещение"): {from_account, to_account, amount, to_amount?, date?, time?, description?}"""
        from decimal import Decimal, InvalidOperation

        from django.db import transaction as db_tx

        from apps.core.models import now_time, parse_time
        from apps.core.money import RateNotFound, convert

        d = request.data
        src = Account.objects.filter(pk=d.get("from_account")).first()
        dst = Account.objects.filter(pk=d.get("to_account")).first()
        if not src or not dst or src.pk == dst.pk:
            raise serializers.ValidationError({"detail": "Ikki xil hisobni tanlang"})
        check_account(request.user, src)
        check_account(request.user, dst)
        try:
            amount = Decimal(str(d.get("amount")))
        except (InvalidOperation, TypeError):
            amount = Decimal("0")
        if amount <= 0:
            raise serializers.ValidationError({"amount": "Summa musbat bo'lishi kerak"})
        day = date.fromisoformat(d["date"]) if d.get("date") else timezone.localdate()
        at = parse_time(d.get("time")) or now_time()
        try:
            to_amount = Decimal(str(d["to_amount"])) if d.get("to_amount") else convert(amount, src.currency, dst.currency, day)
        except RateNotFound as e:
            raise serializers.ValidationError({"detail": str(e)})
        desc = d.get("description") or f"{src.name} → {dst.name}"
        with db_tx.atomic():
            out = Transaction.objects.create(date=day, time=at, account=src, kind=Transaction.Kind.TRANSFER_OUT, amount=amount,
                                             description=desc, created_by=request.user)
            inn = Transaction.objects.create(date=day, time=at, account=dst, kind=Transaction.Kind.TRANSFER_IN,
                                             amount=to_amount.quantize(Decimal("0.01")), description=desc,
                                             created_by=request.user, pair=out)
            out.pair = inn
            out.save(update_fields=["pair"])
        return Response(self.get_serializer(out).data, status=201)

    @action(detail=False, methods=["get"])
    def open_documents(self, request):
        """To'lanmagan hujjatlar (MoySklad "Привязать платеж"): ?counterparty=ID&direction=in|out"""
        from decimal import Decimal

        from apps.orders.models import Order
        from apps.orders.views import with_paid
        from apps.sales.models import Sale
        from apps.sales.views import with_totals
        from apps.warehouse.models import StockDoc

        cp = request.query_params.get("counterparty")
        direction = request.query_params.get("direction", "in")
        rows = []
        if not cp:
            return Response(rows)
        if direction == "in":
            for o in with_paid(Order.objects.filter(client_id=cp).exclude(status=Order.Status.CANCELLED)):
                if o.debt > 0 and not o.is_sold:
                    rows.append({"type": "order", "id": o.id, "label": f"Buyurtma №{o.number}", "date": o.date, "time": o.time,
                                 "amount": str(o.amount), "debt": str(o.debt), "paid": str(o.amount - o.debt), "currency": o.currency})
            for s in with_totals(Sale.objects.filter(client_id=cp, status=Sale.Status.COMPLETED)):
                if s.debt > 0:
                    rows.append({"type": "sale", "id": s.id, "label": f"Sotuv №{s.number}", "date": s.date, "time": s.time,
                                 "amount": str(s.total), "debt": str(s.debt), "paid": str(s.total - s.debt), "currency": s.currency})
        else:
            for doc in StockDoc.objects.filter(counterparty_id=cp, type="supply", posted=True).prefetch_related("items"):
                paid = sum((p.amount for p in doc.payments.all() if p.currency == doc.currency), Decimal("0"))
                debt = doc.total - paid
                if debt > 0:
                    rows.append({"type": "supply", "id": doc.id, "label": f"Qabul qilish №{doc.number}", "date": doc.date, "time": doc.time,
                                 "amount": str(doc.total), "debt": str(debt), "paid": str(paid), "currency": doc.currency})
        rows.sort(key=lambda r: (r["date"], r["time"]))
        return Response(rows)


def _period(request):
    today = timezone.localdate()
    df = request.query_params.get("date_from")
    dt = request.query_params.get("date_to")
    return (date.fromisoformat(df) if df else today.replace(month=1, day=1), date.fromisoformat(dt) if dt else today)


@api_view(["GET"])
@permission_classes([module_perm("finance.summary")])
def summary(request):
    """Moliya bosh sahifasi + buyurtmalar ro'yxati tepasidagi 3 kartochka."""
    return Response({
        "balances": services.balances(request.user.account_ids()),
        **_debts(request),
    })


def _debts(request):
    """Debitor/kreditor: ?display=UZS|USD — o'zaro hisob-kitob balansidan bitta valyutada; berilmasa — eski (valyuta bo'yicha)."""
    d = _display(request.query_params)
    if not d:
        return {"client_debts": services.client_debts()["total"], "supplier_debts": services.supplier_debts()["total"]}
    from .settlements import party_debts

    pd = party_debts(d)
    return {"client_debts": pd["clients"]["total"], "supplier_debts": pd["suppliers"]["total"], "display": d, "rates": pd["rates"]}


@api_view(["GET"])
@permission_classes([module_perm(("finance.settlements", "finance.summary"))])
def client_debts(request):
    """Debitor qarzlar — o'zaro hisob-kitob balansidan, bitta valyutada (?display, standart — asosiy valyuta, bugungi kurs)."""
    return Response(_party_side(request, "clients"))


@api_view(["GET"])
@permission_classes([module_perm(("finance.settlements", "finance.summary"))])
def supplier_debts(request):
    """Kreditor qarzlar — o'zaro hisob-kitob balansidan, bitta valyutada."""
    return Response(_party_side(request, "suppliers"))


def _party_side(request, side):
    from apps.core.money import RateNotFound

    from .settlements import party_debts

    try:
        pd = party_debts(_display(request.query_params))
    except RateNotFound:  # kurs kiritilmagan — eski hisob (valyuta bo'yicha alohida)
        return services.client_debts() if side == "clients" else services.supplier_debts()
    return {**pd[side], "display": pd["display"], "rates": pd["rates"]}


@api_view(["GET"])
@permission_classes([module_perm("finance.pnl")])
def pnl(request):
    df, dt = _period(request)
    cur = request.query_params.get("currency")
    if cur:  # MoySklad uslubi: bitta hisobot valyutasida, moddalar bo'yicha
        return Response({"date_from": df, "date_to": dt, **services.pnl_report(df, dt, cur.upper())})
    return Response({"date_from": df, "date_to": dt, **services.profit_and_loss(df, dt)})


@api_view(["GET"])
@permission_classes([module_perm("finance.cashflow")])
def cash_flow(request):
    df, dt = _period(request)
    p = request.query_params
    return Response(services.cash_flow(df, dt, group=p.get("group") or "day", account=p.get("account") or None, account_ids=request.user.account_ids()))


# ------------------------------------------------------------------ o'zaro hisob-kitoblar va korrektirovkalar
@api_view(["GET"])
@permission_classes([module_perm("finance.settlements")])
def settlements_view(request):
    """Vzaimoraschyotlar: ?date_from&date_to&counterparty&group&currency&show_zero=1&search"""
    from .settlements import settlements

    df, dt = _period(request)
    p = request.query_params
    return Response(settlements(df, dt, counterparty=p.get("counterparty") or None, group=p.get("group") or None,
                                currency=p.get("currency") or None, show_zero=p.get("show_zero") in ("1", "true"),
                                search=(p.get("search") or "").strip() or None, display=_display(p)))


@api_view(["GET"])
@permission_classes([module_perm(("counterparties.balance", "finance.settlements", "finance.adjustments"))])
def settlement_balance(request):
    """Kontragent balansi (to'lov oynasi uchun): ?counterparty=ID"""
    from .settlements import balance

    from decimal import Decimal

    from apps.core.currency import company_base_currency
    from apps.core.money import RateNotFound, convert, q2

    cp = request.query_params.get("counterparty")
    if not cp:
        raise serializers.ValidationError({"counterparty": "Kontragentni tanlang"})
    bal = balance(cp)
    base = company_base_currency()
    want = (request.query_params.get("currency") or "").upper() or base
    disp = _display(request.query_params)
    # jami: barcha valyutalardagi qoldiq bugungi kurs bo'yicha bitta valyutaga (asosiy va hujjat/kassa valyutasi)
    try:
        total_base = sum((convert(Decimal(v), c, base) for c, v in bal.items()), Decimal("0"))
        totals = {base: str(q2(total_base))}
        for c in {want, disp} - {base, None}:
            totals[c] = str(q2(convert(total_base, base, c)))
    except RateNotFound:
        totals = None
    return Response({"counterparty": int(cp), "balance": bal, "totals": totals, "base": base, "currency": want, "display": disp or base})


@api_view(["GET"])
@permission_classes([module_perm(("finance.settlements", "counterparties.balance"))])
def settlement_statement(request):
    """Akt-sverka: kontragent bo'yicha davrdagi hujjatlar va qoldiq."""
    from .settlements import statement

    df, dt = _period(request)
    cp = request.query_params.get("counterparty")
    if not cp:
        raise serializers.ValidationError({"counterparty": "Kontragentni tanlang"})
    return Response(statement(cp, df, dt, currency=request.query_params.get("currency") or None, display=_display(request.query_params)))


def _display(params):
    """?display=UZS|USD — umumiy balans shu valyutada (kurs yo'q bo'lsa — tushunarli xato)."""
    d = (params.get("display") or "").upper().strip()
    if not d:
        return None
    if d == "BASE":  # mobil ilova: kompaniyaning asosiy valyutasi
        from apps.core.currency import company_base_currency

        return company_base_currency()
    from apps.core.money import RateNotFound, get_rate

    try:
        get_rate(None, d)
    except RateNotFound as e:
        raise serializers.ValidationError({"display": str(e)})
    return d


class AdjustmentSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True, default=None)
    counterparty_name = serializers.CharField(source="counterparty.name", read_only=True, default=None)

    class Meta:
        model = Adjustment
        fields = ["id", "number", "date", "time", "kind", "kind_display", "account", "account_name", "counterparty",
                  "counterparty_name", "amount", "currency", "note", "created_at"]
        read_only_fields = ["number"]
        extra_kwargs = {"currency": {"required": False}}

    def validate(self, attrs):
        inst = Adjustment(**{**({f.name: getattr(self.instance, f.name) for f in Adjustment._meta.fields} if self.instance else {}), **attrs})
        inst.clean()
        if inst.kind == Adjustment.Kind.COUNTERPARTY and not attrs.get("currency", getattr(self.instance, "currency", None)):
            raise serializers.ValidationError({"currency": "Valyutani tanlang"})
        return attrs


class AdjustmentViewSet(viewsets.ModelViewSet):
    """Korrektirovkalar (MoySklad "Корректировки"): hisob qoldig'i va kontragent balansi."""

    serializer_class = AdjustmentSerializer
    module = "finance.adjustments"
    filterset_fields = ["kind", "account", "counterparty"]
    search_fields = ["note", "counterparty__name", "account__name"]

    def get_queryset(self):
        qs = Adjustment.objects.select_related("account", "counterparty")
        ids = self.request.user.account_ids()
        return qs if ids is None else qs.filter(Q(account__isnull=True) | Q(account_id__in=ids))

    def perform_create(self, serializer):
        check_account(self.request.user, serializer.validated_data.get("account"))
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        check_account(self.request.user, serializer.validated_data.get("account"))
        serializer.save()
