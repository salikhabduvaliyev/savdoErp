from collections import namedtuple
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, Exists, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from django_filters import rest_framework as filters
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.permissions import can_see_profit, need, require_profit, sees
from apps.accounts.scope import visible_orders
from apps.core.models import SystemSettings
from apps.core.paging import page_slice
from apps.core.tenancy import current_branch_id
from apps.core.money import MoneyBag
from apps.warehouse.packs import pack_copy

from .models import Estimate, EstimateMaterial, EstimateService, Order, OrderState, ensure_order_states
from .serializers import (
    EstimateMaterialSerializer,
    EstimateSerializer,
    EstimateServiceSerializer,
    OrderSerializer,
)
from .services import new_estimate_version, order_costing


class OrderFilter(filters.FilterSet):
    date_from = filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = filters.DateFilter(field_name="date", lookup_expr="lte")
    plan_from = filters.DateFilter(field_name="plan_date", lookup_expr="gte")
    plan_to = filters.DateFilter(field_name="plan_date", lookup_expr="lte")
    status = filters.BaseInFilter(field_name="status")
    state = filters.BaseInFilter(field_name="state_id")
    overdue = filters.BooleanFilter(method="filter_overdue")
    has_debt = filters.BooleanFilter(method="filter_debt")
    department = filters.NumberFilter(field_name="tasks__department", distinct=True)
    # ustun sarlavhasidagi filtrlar: matn — qismi bo'yicha, summa — oraliq
    number = filters.CharFilter(field_name="number", lookup_expr="icontains")
    client_name = filters.CharFilter(field_name="client__name", lookup_expr="icontains")
    amount_min = filters.NumberFilter(field_name="amount", lookup_expr="gte")
    amount_max = filters.NumberFilter(field_name="amount", lookup_expr="lte")
    paid_min = filters.NumberFilter(field_name="_paid", lookup_expr="gte")
    paid_max = filters.NumberFilter(field_name="_paid", lookup_expr="lte")

    class Meta:
        model = Order
        fields = ["currency", "client", "manager", "operator"]

    def filter_overdue(self, qs, name, value):
        cond = Q(plan_date__lt=timezone.localdate()) & ~Q(status__in=Order.CLOSED_STATUSES)
        return qs.filter(cond) if value else qs.exclude(cond)

    def filter_debt(self, qs, name, value):
        return qs.filter(id__in=[r.pk for r in money_rows(qs) if (r.debt > 0) == value])


ZERO_SUM = Value(Decimal("0"), output_field=DecimalField(max_digits=18, decimal_places=2))


MoneyRow = namedtuple("MoneyRow", "pk status currency amount paid debt")


def money_rows(qs):
    """with_paid qilingan buyurtmalarning faqat summalari — filtr va jamilar uchun (to'liq obyektlar yuklanmaydi)."""
    rows = qs.select_related(None).prefetch_related(None).values_list("pk", "status", "currency", "amount", "_paid", "_sold", "_sold_total")
    return [MoneyRow(pk, status, cur, amount, paid or Decimal("0"), Order.open_debt_of(status, amount, paid, sold, sold_total))
            for pk, status, cur, amount, paid, sold, sold_total in rows]


def with_paid(qs):
    from apps.finance.models import Transaction
    from apps.sales.models import Sale, SaleItem

    return qs.annotate(
        _paid=Subquery(Transaction.objects.filter(order=OuterRef("pk"), kind=Transaction.Kind.CLIENT_PAYMENT).order_by()
                       .values("order").annotate(s=Sum("order_amount")).values("s")),
        _sold=Exists(Sale.objects.filter(order=OuterRef("pk"), status="completed")),
        _sold_total=Coalesce(Subquery(SaleItem.objects.filter(sale__order=OuterRef("pk"), sale__status="completed").order_by()
                                      .values("sale__order").annotate(s=Sum("amount")).values("s")), ZERO_SUM)
        - Coalesce(Subquery(Sale.objects.filter(order=OuterRef("pk"), status="completed").order_by()
                            .values("order").annotate(s=Sum("discount")).values("s")), ZERO_SUM),
    )


def _copy_order(order, user):
    """Buyurtma nusxasi: mijoz, valyuta, pozitsiyalar va qo'shimcha maydonlar; holat — Yangi, sana — bugun."""
    from .models import OrderItem

    new = Order.objects.create(
        client=order.client, currency=order.currency, amount=order.amount, volume=order.volume,
        plan_date=max(order.plan_date, timezone.localdate()), branch=order.branch, manager=order.manager or user,
        operator=order.operator, note=order.note, extra=order.extra, created_by=user,
    )
    for it in order.items.all():
        OrderItem.objects.create(order=new, product=it.product, name=it.name, unit=it.unit, qty=it.qty, price=it.price,
                                 discount_pct=it.discount_pct, position=it.position, **pack_copy(it))
    Estimate.objects.create(order=new, version=1)
    return new


def totals(orders):
    """orders — buyurtmalar yoki money_rows."""
    amount, paid, debt = MoneyBag(), MoneyBag(), MoneyBag()
    for o in orders:
        if o.status == Order.Status.CANCELLED:
            continue
        amount.add(o.amount, o.currency)
        paid.add(o.paid, o.currency)
        debt.add(o.debt if isinstance(o, MoneyRow) else o.open_debt, o.currency)
    return {"amount": amount.as_dict(), "paid": paid.as_dict(), "debt": debt.as_dict()}


class OrderViewSet(viewsets.ModelViewSet):
    serializer_class = OrderSerializer
    filterset_class = OrderFilter
    search_fields = ["=number", "client__name", "note"]
    ordering_fields = ["number", "date", "plan_date", "amount", "_paid", "client__name", "state__position", "currency",
                       "manager__employee__full_name"]
    module = "orders"
    action_perms = {
        "bulk": "view", "set_status": "orders.status:edit", "bulk_status": "orders.status:edit", "reserve": "orders.reserve:edit",
        "profit": "orders.profit:view", "costing": "orders.estimate:view", "new_estimate": "orders.estimate:edit",
        "refresh_prices": "orders.estimate:edit", "send_to_production": "orders.tasks:edit", "to_job": "orders.tasks:edit",
        "files": {"GET": "orders.files:view", "POST": "orders.files:create"}, "delete_file": "orders.files:delete",
        "sale_preset": "sales:create", "material_plan": "orders.materials:view", "shortages": "orders.materials:view",
        "material_adjust": "orders.materials:edit", "sync_materials": "orders.materials:edit",
    }

    def perform_destroy(self, instance):
        from django.core.exceptions import ValidationError as DjValidationError

        try:
            check_order_deletable(instance)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        _delete_order(instance)

    def get_queryset(self):
        qs = Order.objects.select_related("client", "state", "manager__employee", "operator__employee", "branch").prefetch_related("tasks__department", "items__product__packs", "items__pack", "production_orders", "volumes__process")
        # "profit" — alohida sahifa, buyurtmalar ro'yxati yopiq bo'lsa ham ochilishi mumkin
        if self.action != "profit" or self.request.user.can_view("orders"):
            qs = visible_orders(self.request.user, qs)
        elif current_branch_id():
            qs = qs.filter(branch_id=current_branch_id())
        from apps.core.custom_fields import filter_by_extra

        # GROUP BY so'rovlarida Meta.ordering qo'llanmaydi — tartib aniq beriladi (eng yangisi tepada)
        return with_paid(filter_by_extra(qs, self.request.query_params)).order_by("-date", "-time", "-number")

    def list(self, request, *args, **kwargs):
        if request.query_params.get("negative_profit") in ("1", "true"):
            require_profit(request)
        money_q = {"has_debt", "amount_min", "amount_max", "paid_min", "paid_max"} & set(request.query_params) \
            or request.query_params.get("ordering", "").lstrip("-") in ("amount", "_paid")
        if not sees(request, "orders.amount") and money_q:
            need(request, "orders.amount", "Buyurtma summasi va qarzini ko'rish huquqingiz yo'q")
        qs = self.filter_queryset(self.get_queryset())
        if request.query_params.get("negative_profit") in ("1", "true"):
            from .services import iter_costings

            rows = orders = [o for o, c in iter_costings(qs) if Decimal(c["profit"]) < 0]
        else:
            rows, orders = money_rows(qs), qs
        # jami — filtrga tushgan hamma buyurtmadan, ro'yxat — so'ralgan sahifa
        data = self.get_serializer(orders[page_slice(request, len(rows))], many=True).data
        return Response({"count": len(rows), "results": data, "totals": totals(rows) if sees(request, "orders.amount") else None})

    def perform_create(self, serializer):
        from apps.core.models import Branch

        branch = serializer.validated_data.get("branch")
        branch_id = branch.id if branch else (
            current_branch_id() or Branch.objects.filter(is_main=True).values_list("id", flat=True).first())
        order = serializer.save(manager=serializer.validated_data.get("manager") or self.request.user,
                                created_by=self.request.user, branch_id=branch_id)
        Estimate.objects.create(order=order, version=1)

    # --- holat ---
    @action(detail=True, methods=["post"])
    def set_status(self, request, pk=None):
        order = self.get_object()
        target = _target(request.data)
        if target is None:
            return Response({"detail": "Noto'g'ri status"}, status=400)
        _apply_status(order, *target)
        return Response(self.get_serializer(with_paid(Order.objects.filter(pk=order.pk)).first()).data)

    @action(detail=True, methods=["post"])
    def reserve(self, request, pk=None):
        """Rezervni qo'yish yoki olish: {reserve: true|false}"""
        from apps.warehouse.services import sync_order_reservation

        order = self.get_object()
        order.reserve = str(request.data.get("reserve")).lower() in ("1", "true")
        with transaction.atomic():
            order.save(update_fields=["reserve", "updated_at"])
            sync_order_reservation(order)
        return Response(self.get_serializer(self.get_queryset().get(pk=order.pk)).data)

    @action(detail=False, methods=["post"])
    def bulk_status(self, request):
        ids, target = request.data.get("ids", []), _target(request.data)
        if target is None:
            return Response({"detail": "Noto'g'ri status"}, status=400)
        with transaction.atomic():
            orders = list(self.get_queryset().filter(id__in=ids))
            for order in orders:
                _apply_status(order, *target)
        return Response({"updated": len(orders)})

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Ommaviy amal (MoySklad "Изменить"): {ids, action: delete|copy|status, status?}. Har biri alohida — xatolar ro'yxatda."""
        from django.core.exceptions import ValidationError as DjValidationError
        from django.db.models import ProtectedError

        ids, act = request.data.get("ids", []), request.data.get("action")
        user = request.user
        perm = {"delete": "orders:delete", "copy": "orders:create", "status": "orders.status:edit"}.get(act)
        if not perm:
            return Response({"detail": "Noma'lum amal"}, status=400)
        need(request, perm)
        done, errors, created = 0, [], []
        for order in self.get_queryset().filter(id__in=ids):
            try:
                with transaction.atomic():
                    if act == "delete":
                        check_order_deletable(order)
                        _delete_order(order)
                    elif act == "status":
                        target = _target(request.data)
                        if target is None:
                            raise DjValidationError("noto'g'ri status")
                        _apply_status(order, *target)
                    elif act == "copy":
                        created.append(_copy_order(order, user).id)
                done += 1
            except (DjValidationError, ProtectedError) as e:
                msg = "; ".join(e.messages) if hasattr(e, "messages") else "bog'langan hujjatlar bor"
                errors.append(f"№{order.number}: {msg}")
        return Response({"done": done, "errors": errors, "created": created})

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        """Kalendarda kartochkani sudrash: {production_date} yoki {plan_date} o'zgaradi."""
        order = self.get_object()
        if "plan_date" in request.data:
            if not request.data.get("plan_date"):
                raise serializers.ValidationError({"plan_date": "Topshirish muddati bo'sh bo'lmasin"})
            order.plan_date = date.fromisoformat(request.data["plan_date"])
            order.save(update_fields=["plan_date", "updated_at"])
        else:
            value = request.data.get("production_date")
            order.production_date = date.fromisoformat(value) if value else None
            order.save(update_fields=["production_date", "updated_at"])
        return Response({"id": order.id, "production_date": order.production_date, "plan_date": order.plan_date})

    @action(detail=False, methods=["get"])
    def profit(self, request):
        """Buyurtmalar foydasi: ?date_from&date_to&currency&state=all|sold|open&losses=1&client=&search="""
        from apps.core.currency import company_base_currency

        from .services import orders_profit

        require_profit(request)
        p, today = request.query_params, timezone.localdate()
        try:
            d1 = date.fromisoformat(p["date_from"]) if p.get("date_from") else today.replace(day=1)
            d2 = date.fromisoformat(p["date_to"]) if p.get("date_to") else today
        except ValueError:
            raise serializers.ValidationError({"date_from": "Sana noto'g'ri"})
        qs = Order.objects.filter(pk__in=self.get_queryset().order_by().values("pk"))
        if str(p.get("client") or "").isdigit():
            qs = qs.filter(client_id=p["client"])
        text = (p.get("search") or "").strip().lstrip("№#")
        if text:
            qs = qs.filter(Q(client__name__icontains=text) | (Q(number=int(text)) if text.isdecimal() and len(text) < 10 else Q(pk__in=[])))
        data = orders_profit(qs, d1, d2, (p.get("currency") or company_base_currency()).upper(),
                             state=p.get("state") or "all", losses=p.get("losses") in ("1", "true"))
        return Response({"date_from": d1, "date_to": d2, **data})

    # --- smeta ---
    @action(detail=True, methods=["get"])
    def costing(self, request, pk=None):
        data = order_costing(self.get_object())
        if not can_see_profit(request):
            # material va xizmatlarni kiritish mumkin, jami tannarx va foyda ko'rinmaydi
            a = {**data["blocks"]["A"], "rows": [{k: v for k, v in r.items() if k != "cost_price"} for r in data["blocks"]["A"]["rows"]]}
            keep = ("order", "estimate", "versions", "currency", "rate", "price_source", "warnings", "amount", "sold_total")
            data = {**{k: data[k] for k in keep}, "restricted": True,
                    "blocks": {"A": a, "B": data["blocks"]["B"], "X": data["blocks"]["X"]}}
        return Response(data)

    @action(detail=True, methods=["post"])
    def new_estimate(self, request, pk=None):
        est = new_estimate_version(self.get_object(), note=request.data.get("note", ""))
        return Response(EstimateSerializer(est).data, status=201)

    # --- ishlab chiqarish va ombor ---
    @action(detail=True, methods=["post"])
    def send_to_production(self, request, pk=None):
        """Ishlab chiqarishga yuborish: faqat kv maydonlaridan zayavka; texjarayon ish boshlanganda tanlanadi."""
        from apps.production.services import production_order_from_client_order

        from django.core.exceptions import ValidationError as DjValidationError

        order = self.get_object()
        try:
            po, created = production_order_from_client_order(order, user=request.user)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response({"production_order": po.id, "production_order_number": po.number, "created": created})

    @action(detail=True, methods=["post"])
    def to_job(self, request, pk=None):
        """Mahsulotsiz buyurtma → texjarayon bo'yicha topshiriq:
        {process, stages: [{operation, qty}], plan_start, plan_end, note}"""
        from django.core.exceptions import ValidationError as DjValidationError

        from apps.production.models import Operation, TechProcess
        from apps.production.services import production_request_from_process

        order = self.get_object()
        d = request.data
        process = TechProcess.objects.filter(pk=d.get("process")).first() if d.get("process") else None
        stages = []
        for st in d.get("stages") or []:
            op = Operation.objects.filter(pk=st.get("operation")).first()
            if op is None:
                raise serializers.ValidationError({"stages": "Bosqich topilmadi"})
            try:
                q = Decimal(str(st.get("qty") or 0))
            except Exception:  # noqa: BLE001
                raise serializers.ValidationError({"stages": f"{op.name}: miqdor noto'g'ri"})
            stages.append((op, q))
        try:
            po = production_request_from_process(order, process, stages, plan_date=d.get("plan_end") or None,
                                                 note=d.get("note", ""), user=request.user)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response({"production_order": po.id, "production_order_number": po.number, "stages": po.stages.count()},
                        status=201)

    @action(detail=True, methods=["get", "post"], url_path="files")
    def files(self, request, pk=None):
        """Buyurtma fayllari: GET — ro'yxat; POST (multipart, file) — yuklash."""
        from django.core.exceptions import ValidationError as DjValidationError

        from .services import file_rows, save_upload

        order = self.get_object()
        if request.method == "POST":
            try:
                save_upload(request, order=order)
            except DjValidationError as e:
                raise serializers.ValidationError({"file": "; ".join(e.messages)})
        return Response(file_rows(order.files, request), status=201 if request.method == "POST" else 200)

    @action(detail=True, methods=["delete"], url_path=r"files/(?P<fid>\d+)")
    def delete_file(self, request, pk=None, fid=None):
        order = self.get_object()
        f = order.files.filter(pk=fid).first()
        if f is None:
            raise serializers.ValidationError({"detail": "Fayl topilmadi"})
        f.file.delete(save=False)
        f.delete()
        return Response(status=204)

    @action(detail=True, methods=["get"])
    def sale_preset(self, request, pk=None):
        """Ish tugagach sotuv: umumiy materiallar (ishlab chiqarishda sarflangani — qayta chiqimsiz; smetadan qolgani — ombordan)
        tannarx bo'yicha + bitta xizmat qatori shartnoma summasiga tenglashtiriladi (frontendda tanlanadi)."""
        from apps.core.money import RateNotFound, convert, price_q, q2
        from apps.warehouse.models import Material, StockMove

        order = self.get_object()
        cur = order.currency
        rows, total = [], Decimal("0")

        def to_cur(amount, from_cur, day):
            try:
                return convert(Decimal(amount), from_cur, cur, day)
            except RateNotFound:
                return Decimal(amount) if from_cur == cur else Decimal("0")

        from django.db.models import Q

        from apps.production.services import material_unit_cost

        # buyurtma materiallari: smeta (A blok) va ishlab chiqarishda sarflangan — material bo'yicha bitta qator
        from apps.warehouse.services import sale_unit_price

        sale_mode = SystemSettings.load().production_price_source == "sale"
        plan, plan_sale, no_sale_price = {}, {}, []
        est = order.active_estimate
        if est:
            for m in est.materials.select_related("material"):
                plan[m.material_id] = plan.get(m.material_id, Decimal("0")) + m.qty_with_waste
                if m.price_basis == "sale" and m.qty_with_waste > 0:
                    r = plan_sale.setdefault(m.material_id, [Decimal("0"), Decimal("0")])
                    r[0] += m.amount
                    r[1] += m.qty_with_waste
        from apps.production.services import order_material_moves

        issued = {}
        for mv in order_material_moves(order).select_related("material"):
            r = issued.setdefault(mv.material_id, {"qty": Decimal("0"), "value": Decimal("0")})
            sign = 1 if mv.type == StockMove.Type.OUT else -1
            r["qty"] += sign * mv.qty
            r["value"] += sign * to_cur(mv.qty * mv.price, mv.currency, mv.date)
        for mid in list(plan) + [m for m in issued if m not in plan]:
            m = Material.objects.get(pk=mid)
            if not m.is_stocked:
                continue
            iss = issued.get(mid, {"qty": Decimal("0"), "value": Decimal("0")})
            q = max(plan.get(mid, Decimal("0")), iss["qty"])
            if q <= 0:
                continue
            price = (iss["value"] / iss["qty"]) if iss["qty"] > 0 else to_cur(material_unit_cost(m) or 0, m.currency, order.date)
            if sale_mode:  # sotuv narxi: smetada kelishilgani, bo'lmasa tovarning sotuv narxi; u ham bo'lmasa — tannarx
                if plan_sale.get(mid):
                    price = to_cur(plan_sale[mid][0] / plan_sale[mid][1], m.currency, order.date)
                else:
                    unit = sale_unit_price(m, order.client, cur, order.date)
                    if unit:
                        price = unit
                    else:
                        no_sale_price.append(m.name)
            price = price_q(price, cur)
            rows.append({"product": m.id, "name": m.name, "unit": m.get_unit_display(), "qty": str(q.normalize()),
                         "price": str(price), "issued": str(iss["qty"].normalize()), "no_stock": False})
            total += q2(price * q)
        from decimal import ROUND_UP

        from apps.warehouse.services import production_service

        from .services import order_kv

        svc = production_service()
        kv = order_kv(order)["total"]
        # pozitsiyalar ham shartnoma summasi ichida
        goods = sum((i.amount for i in order.items.all()), Decimal("0"))
        rest = max(Decimal("0"), Decimal(order.amount) - total - goods)
        sq = kv if kv > 0 else Decimal("1")
        price = (rest / sq).quantize(Decimal("0.01"), rounding=ROUND_UP)
        # yaxlitlash qoldig'i yoki shartnomadan ortiq qismi — chegirma: sotuv (va qarz) shartnomaga aniq teng
        discount = max(Decimal("0"), total + goods + q2(price * sq) - Decimal(order.amount)) \
            if order.amount > 0 else Decimal("0")
        service = {"product": svc.id, "name": svc.name, "unit": svc.get_unit_display() if kv > 0 else "",
                   "qty": str(sq.normalize()), "price": str(price), "kv": str(kv.normalize())}
        return Response({"currency": cur, "contract": str(order.amount), "materials": rows, "service": service,
                         "price_source": "sale" if sale_mode else "cost", "no_sale_price": no_sale_price,
                         "materials_total": str(total.quantize(Decimal("0.01"))),
                         "positions_total": str(goods.quantize(Decimal("0.01"))), "discount": str(discount.quantize(Decimal("0.01"))),
                         "service_amount": str(rest.quantize(Decimal("0.01")))})

    @action(detail=True, methods=["post"])
    def refresh_prices(self, request, pk=None):
        """Smeta materiallari narxini hozirgi sozlama (tannarx / sotuv narxi) va joriy narxlar bo'yicha yangilash."""
        from apps.warehouse.services import production_price

        order = self.get_object()
        if order.is_sold:
            raise serializers.ValidationError({"detail": "Buyurtma sotilgan — smeta narxlari yangilanmaydi"})
        est, updated, missing = order.active_estimate, 0, []
        source = SystemSettings.load().production_price_source
        with transaction.atomic():
            for m in est.materials.select_related("material") if est else []:
                price, basis = production_price(m.material, order.client, order.date)
                if not price or basis != source:
                    missing.append(m.material.name)
                if price and (m.price, m.price_basis) != (price, basis):
                    m.price, m.price_basis = price, basis
                    m.save()
                    updated += 1
        return Response({"updated": updated, "missing": sorted(set(missing)), "price_source": source})

    @action(detail=True, methods=["get"])
    def material_plan(self, request, pk=None):
        """Material ehtiyoji: pozitsiyalar texkartasi (me'yor × miqdor) + smeta, berilgani va qoldiq bilan."""
        from apps.production.services import order_material_plan

        return Response(order_material_plan(self.get_object()))

    @action(detail=True, methods=["post"])
    def material_adjust(self, request, pk=None):
        """Buyurtmaga material berish (qty > 0, ombordan chiqim) yoki qaytarish (qty < 0, omborga kirim)."""
        from apps.production.services import _issue, _return, order_material_plan
        from apps.warehouse.models import Material, Warehouse

        from django.core.exceptions import ValidationError as DjValidationError

        order = self.get_object()
        mat = Material.objects.filter(pk=request.data.get("material")).first()
        if mat is None:
            raise serializers.ValidationError({"material": "Materialni tanlang"})
        try:
            q = Decimal(str(request.data.get("qty") or 0))
        except Exception:
            raise serializers.ValidationError({"qty": "Miqdor noto'g'ri"})
        if q == 0:
            raise serializers.ValidationError({"qty": "Miqdor 0 bo'lmasin"})
        wh = Warehouse.objects.filter(pk=request.data.get("warehouse")).first() if request.data.get("warehouse") else None
        note = (request.data.get("note") or "")[:200]
        try:
            with transaction.atomic():
                if q > 0:
                    _issue(mat, q, job=None, order=order, warehouse=wh, user=request.user,
                           note=note or f"Buyurtma №{order.number}: material berildi")
                else:
                    _return(mat, -q, order=order, warehouse=wh, user=request.user,
                            note=note or f"Buyurtma №{order.number}: omborga qaytarildi")
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response(order_material_plan(order))

    @action(detail=True, methods=["post"])
    def sync_materials(self, request, pk=None):
        """Smeta materiallarini bajarilgan ishga tenglash (kam berilgani chiqim, ortig'i qaytariladi)."""
        from django.core.exceptions import ValidationError as DjValidationError

        from apps.production.services import order_material_plan, sync_estimate_materials

        order = self.get_object()
        try:
            with transaction.atomic():
                sync_estimate_materials(order, user=request.user)
        except DjValidationError as e:
            raise serializers.ValidationError({"detail": "; ".join(e.messages)})
        return Response(order_material_plan(order))

    @action(detail=True, methods=["get"])
    def shortages(self, request, pk=None):
        from apps.warehouse.services import order_shortages

        rows = order_shortages(self.get_object())
        for r in rows:
            r["shortage"] = str(r["shortage"])
        return Response(rows)

    # --- ko'rinishlar ---
    @action(detail=False, methods=["get"])
    def kanban(self, request):
        # Topshirilganlar faqat oxirgi 14 kun — aks holda ustun cheksiz o'sadi
        recent = timezone.localdate() - timedelta(days=SystemSettings.load().kanban_delivered_days)
        orders = list(
            self.filter_queryset(self.get_queryset())
            .exclude(status=Order.Status.CANCELLED)
            .exclude(status=Order.Status.DELIVERED, delivered_at__lt=recent)
        )
        data = self.get_serializer(orders, many=True).data
        ensure_order_states()
        columns = []
        for st in OrderState.objects.exclude(kind=Order.Status.CANCELLED):
            cards = [d for d in data if d["state"] == st.id]
            bag = MoneyBag()
            for c in cards:
                bag.add(c["amount"] or 0, c["currency"])
            # Ustun jami valyuta bo'yicha alohida
            columns.append({"status": st.kind, "state": st.id, "label": st.name, "color": st.color, "count": len(cards),
                            "total": bag.as_dict() if sees(request, "orders.amount") else None, "cards": cards})
        return Response(columns)

    @action(detail=False, methods=["get"])
    def calendar(self, request):
        """Kalendar: ?by=production (ishlab chiqarish kuni, standart) yoki ?by=plan (topshirish muddati)."""
        start = request.query_params.get("start")
        days = int(request.query_params.get("days", 7))
        field = "plan_date" if request.query_params.get("by") == "plan" else "production_date"
        start = date.fromisoformat(start) if start else timezone.localdate() - timedelta(days=timezone.localdate().weekday())
        end = start + timedelta(days=days - 1)
        qs = self.filter_queryset(self.get_queryset()).filter(**{f"{field}__range": (start, end)}).exclude(
            status=Order.Status.CANCELLED
        )
        orders = list(qs)
        data = self.get_serializer(orders, many=True).data
        capacity = SystemSettings.load().daily_capacity
        result = []
        for i in range(days):
            d = start + timedelta(days=i)
            cards = [c for c, o in zip(data, orders) if getattr(o, field) == d]
            volume = sum((o.volume for o in orders if getattr(o, field) == d), Decimal("0"))
            load = float(round(volume / capacity * 100)) if capacity else 0
            result.append({"date": d.isoformat(), "load_pct": load, "volume": str(volume), "overload": load > 100, "cards": cards})
        unscheduled = self.get_serializer(
            self.get_queryset().filter(**{f"{field}__isnull": True}).exclude(status__in=Order.CLOSED_STATUSES), many=True
        ).data if field == "production_date" else []
        return Response({"start": start, "capacity": str(capacity), "days": result, "unscheduled": unscheduled})


def _target(data):
    """{state: id} (foydalanuvchi statusi) yoki {status: kind} -> (kind, OrderState|None)."""
    if data.get("state"):
        st = OrderState.objects.filter(pk=data["state"]).first()
        return (st.kind, st) if st else None
    new = data.get("status")
    return (new, None) if new in Order.Status.values else None


def check_order_deletable(order):
    """O'chirish mumkinmi: to'lov, sotuv yoki boshlangan ishlab chiqarish bo'lsa — yo'q (bekor qilish kerak)."""
    from django.core.exceptions import ValidationError as DjValidationError

    from apps.production.models import ProductionJob, ProductionOrder

    if order.transactions.exists():
        raise DjValidationError("Buyurtmaga to'lov biriktirilgan — o'chirib bo'lmaydi, bekor qiling")
    if order.sales.exists():
        raise DjValidationError("Buyurtmadan sotuv qilingan — o'chirib bo'lmaydi, bekor qiling")
    if ProductionJob.objects.filter(order=order).exclude(status=ProductionJob.Status.CANCELLED).exists():
        raise DjValidationError("Ishlab chiqarish boshlangan — avval topshiriqlarni bekor qiling")
    if order.production_orders.exclude(status=ProductionOrder.Status.CANCELLED).filter(jobs__isnull=False).exists():
        raise DjValidationError("Ishlab chiqarish boshlangan — o'chirib bo'lmaydi")


def _delete_order(order):
    """Boshlanmagan zayavkalar, rezerv va fayllar bilan birga o'chiriladi."""
    from apps.warehouse.services import release_order

    release_order(order)
    from apps.production.services import unlink_manual_order

    for po in order.production_orders.all():
        if po.manual_number:
            unlink_manual_order(po)  # T-… topshiriq saqlanadi
            continue
        po.items.all().delete()
        po.delete()
    for f in order.files.all():
        f.file.delete(save=False)
    order.delete()


def _apply_status(order, new, state=None):
    from apps.warehouse.services import release_order

    order.status = new
    order.state = state if state is not None and state.kind == new else None
    order.save()
    if new == Order.Status.CANCELLED:
        release_order(order)
    elif order.reserve:
        from apps.warehouse.services import sync_order_reservation

        sync_order_reservation(order)  # topshirilganda bo'shaydi, qayta ochilsa yana band qilinadi


class EstimateRowMixin:
    """Smeta qatorlari — faqat foydalanuvchi ko'ra oladigan buyurtmalarniki."""

    module = "orders.estimate"
    action_perms = {"create": "edit", "destroy": "edit"}
    filterset_fields = ["estimate"]

    def visible(self, qs):
        return qs.filter(estimate__order__in=visible_orders(self.request.user).values("pk"))

    def check_estimate(self, est):
        if est is not None and not visible_orders(self.request.user).filter(pk=est.order_id).exists():
            raise serializers.ValidationError({"estimate": "Smeta topilmadi"})

    def perform_create(self, serializer):
        est = serializer.validated_data["estimate"]
        self.check_estimate(est)
        if not est.is_active:
            raise serializers.ValidationError("Faqat faol smeta versiyasini o'zgartirish mumkin")
        serializer.save()


class EstimateMaterialViewSet(EstimateRowMixin, viewsets.ModelViewSet):
    def get_queryset(self):
        return self.visible(EstimateMaterial.objects.select_related("material"))

    serializer_class = EstimateMaterialSerializer

    # smeta materiallari o'zgarsa — "Rezerv" belgilangan buyurtmada band qilish qayta hisoblanadi
    def _resync(self, order):
        if order.reserve:
            from apps.warehouse.services import sync_order_reservation

            sync_order_reservation(order)

    def perform_create(self, serializer):
        super().perform_create(serializer)
        self._resync(serializer.instance.estimate.order)

    def perform_update(self, serializer):
        self.check_estimate(serializer.validated_data.get("estimate"))
        serializer.save()
        self._resync(serializer.instance.estimate.order)

    def perform_destroy(self, instance):
        order = instance.estimate.order
        instance.delete()
        self._resync(order)


class EstimateServiceViewSet(EstimateRowMixin, viewsets.ModelViewSet):
    def get_queryset(self):
        return self.visible(EstimateService.objects.select_related("operation", "employee"))

    serializer_class = EstimateServiceSerializer

    def perform_update(self, serializer):
        self.check_estimate(serializer.validated_data.get("estimate"))
        serializer.save()


class EstimateViewSet(viewsets.ReadOnlyModelViewSet):
    def get_queryset(self):
        return Estimate.objects.filter(order__in=visible_orders(self.request.user).values("pk"))

    serializer_class = EstimateSerializer
    filterset_fields = ["order", "is_active"]
    module = "orders.estimate"

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        est = self.get_object()
        est.order.estimates.update(is_active=False)
        est.is_active = True
        est.save(update_fields=["is_active"])
        return Response(self.get_serializer(est).data)



class OrderStateSerializer(serializers.ModelSerializer):
    kind_display = serializers.SerializerMethodField()
    department_name = serializers.CharField(source="department.name", read_only=True, default=None)

    def validate(self, attrs):
        from .models import TRIGGER_KIND

        trig = attrs.get("trigger", getattr(self.instance, "trigger", ""))
        if trig and trig not in TRIGGER_KIND:
            raise serializers.ValidationError({"trigger": "Noto'g'ri hodisa"})
        if trig == "department" and not attrs.get("department", getattr(self.instance, "department", None)):
            raise serializers.ValidationError({"department": "Bo'limni tanlang"})
        return attrs
    orders_count = serializers.SerializerMethodField()

    class Meta:
        model = OrderState
        fields = ["id", "name", "color", "kind", "kind_display", "trigger", "department", "department_name", "position",
                  "orders_count"]

    def get_kind_display(self, obj):
        return dict(Order.Status.choices).get(obj.kind, obj.kind)

    def get_orders_count(self, obj):
        return obj.orders.count()

    def validate_kind(self, v):
        if v not in Order.Status.values:
            raise serializers.ValidationError("Noto'g'ri tur")
        return v


class OrderStateViewSet(viewsets.ModelViewSet):
    """Buyurtma statuslari (MoySklad: Статусы)."""

    serializer_class = OrderStateSerializer
    module = "orders.states"
    pagination_class = None
    action_perms = {"reorder": "edit"}
    read_also = ("orders", "dashboard.production")

    def get_queryset(self):
        ensure_order_states()
        return OrderState.objects.all()

    def perform_update(self, serializer):
        old_kind = serializer.instance.kind
        st = serializer.save()
        if st.kind != old_kind:  # tur o'zgarsa - shu statusdagi buyurtmalar mantig'i ham yangi turga o'tadi
            Order.objects.filter(state=st).update(status=st.kind)

    def perform_destroy(self, instance):
        n = instance.orders.count()
        if n:
            raise serializers.ValidationError(
                {"detail": f"«{instance.name}» statusida {n} ta buyurtma bor - avval ularni boshqa statusga o'tkazing"})
        instance.delete()

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        for i, sid in enumerate(request.data.get("ids", [])):
            OrderState.objects.filter(pk=sid).update(position=(i + 1) * 10)
        return Response({"ok": True})
