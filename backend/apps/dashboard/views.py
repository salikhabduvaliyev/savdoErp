"""Direktor va ishlab chiqarish dashboardlari.

Rentabellik qoidasi (maketda noaniq edi): foyda har bir buyurtma bo'yicha
buyurtma valyutasida hisoblanadi, so'ng buyurtma valyutasi bo'yicha guruhlanadi.
Ya'ni "so'm" ustuni — so'mdagi buyurtmalar, "USD" — dollar buyurtmalar.
Rentabellik = foyda / tushum (marja).
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.permissions import can_see_profit, module_perm, sees
from apps.core.models import SystemSettings
from apps.core.money import MoneyBag, convert, q2
from apps.finance import services as fin
from apps.orders.models import Order
from apps.production.models import Department, ProductionTask
from apps.warehouse.models import StockMove

ZERO = Decimal("0")


def _pct(a, b):
    return float(round(a / b * 100, 1)) if b else None


def _month_start(d, back=0):
    y, m = d.year, d.month - back
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _base_sum(bag, base):
    """Ko'p valyutali summani asosiy valyutaga (joriy kurs) — faqat saralash uchun."""
    total = ZERO
    for cur, v in bag.items():
        try:
            total += convert(Decimal(v), cur, base)
        except Exception:  # noqa: BLE001 — kurs yo'q
            total += Decimal(v)
    return total


def _party_debts(request):
    """Debitor/kreditor — o'zaro hisob-kitob balansidan, bitta valyutada (?display, standart — asosiy valyuta, bugungi kurs).
    Kurs kiritilmagan bo'lsa — eski hisob (valyuta bo'yicha alohida)."""
    from apps.core.money import RateNotFound
    from apps.finance import services as fin
    from apps.finance.settlements import party_debts

    try:
        d = (request.query_params.get("display") or "").upper().strip()
        return party_debts(None if d in ("", "BASE") else d)
    except RateNotFound:
        cd, sd = fin.client_debts(), fin.supplier_debts()
        return {"display": None, "rates": {}, "clients": cd, "suppliers": sd}


def _in_display(cur, bags):
    """Kartochkalar uchun bitta valyutadagi qiymatlar (mobil ilova): {nom: "summa"}; kurs yo'q bo'lsa — None."""
    from apps.core.money import RateNotFound, consolidate

    if not cur:
        return None
    try:
        out = {k: str(consolidate(v, cur)) for k, v in bags.items()}
    except RateNotFound:
        return None
    rev, pro = Decimal(out["revenue"]), Decimal(out["profit"])
    out["margin_pct"] = str((pro / rev * 100).quantize(Decimal("0.1"))) if rev else None
    out["currency"] = cur
    return out


def _boss_extras(date_from, date_to, account_ids, facts, pd=None):
    """Rahbar uchun: eng ko'p sotilgan 5 tovar, eng katta 5 qarzdor, bizning 5 kreditor, kassa, sotuvlar soni."""
    from apps.core.currency import company_base_currency
    from apps.crm.models import Counterparty
    from apps.sales.models import Sale
    from apps.sales.services import sale_line_costs
    from apps.warehouse.models import Material

    base = company_base_currency()
    # --- eng ko'p sotilgan tovarlar (yakunlangan sotuvlar, davr ichida)
    agg = defaultdict(lambda: {"qty": ZERO, "revenue": MoneyBag(), "profit": MoneyBag(), "base": ZERO})
    names = {}
    for sale, total, _actual, _extra in facts:
        lines = list(sale.items.all())
        costs = sale_line_costs(sale)
        gross = sum((i.amount for i in lines), ZERO)
        for i in lines:
            if not i.product_id:
                continue
            names[i.product_id] = (i.product.name, i.product.code, i.product.unit)
            amount = i.amount * total / gross if gross else ZERO  # umumiy chegirma qatorlarga bo'linadi
            g = agg[i.product_id]
            g["qty"] += i.qty
            g["revenue"].add(amount, sale.currency)
            g["profit"].add(amount - costs[i.id], sale.currency)
    for k, g in agg.items():
        g["base"] = _base_sum(g["revenue"].as_dict(), base)
    from apps.production.models import Unit

    units = dict(Unit.choices)
    top_products = [
        {"product": k, "name": names[k][0], "code": names[k][1], "unit": units.get(names[k][2], names[k][2]),
         "qty": str(q2(g["qty"])), "revenue": g["revenue"].as_dict(), "profit": g["profit"].as_dict()}
        for k, g in sorted(agg.items(), key=lambda kv: -kv[1]["base"])[:5]
    ]

    def top(rows, key):
        out = []
        for r in rows:
            debt = {c: v for c, v in r["debt"].items() if Decimal(v) > 0}
            if debt:
                out.append({"id": r[key], "name": r["name"], "debt": debt, "_s": _base_sum(debt, base)})
        out.sort(key=lambda x: -x["_s"])
        return [{k: v for k, v in x.items() if k != "_s"} for x in out[:5]]

    cd, sd = pd["clients"], pd["suppliers"]
    sales = Sale.objects.filter(status=Sale.Status.COMPLETED, date__range=(date_from, date_to))
    sales_count = sales.count()
    low_stock = sum(1 for m in Material.objects.filter(min_qty__gt=0, is_active=True).prefetch_related("stocks")
                    if sum((st.qty for st in m.stocks.all()), ZERO) <= m.min_qty)
    return {
        "base_currency": base,
        "top_products": top_products,
        "top_debtors": top(cd["rows"], "client"),
        "top_creditors": top(sd["rows"], "supplier"),
        "cash": fin.balances(account_ids)["total"],
        "kpi": {
            "orders": Order.objects.filter(date__range=(date_from, date_to)).exclude(status=Order.Status.CANCELLED).count(),
            "sales": sales_count,
            "new_clients": Counterparty.objects.filter(created_at__date__range=(date_from, date_to)).count(),
            "low_stock": low_stock,
        },
    }


@api_view(["GET"])
@permission_classes([module_perm("dashboard")])
def director(request):
    today = timezone.localdate()
    df = request.query_params.get("date_from")
    dt = request.query_params.get("date_to")
    date_from = date.fromisoformat(df) if df else today.replace(day=1)
    date_to = date.fromisoformat(dt) if dt else today

    chart_from = _month_start(today, 5)
    from apps.orders.services import iter_costings
    from apps.sales.services import return_facts, sales_facts

    # tushum va foyda — sotilgan kunda (Buyurtmalar foydasi va Foyda-zarar bilan bir xil manba)
    d1, d2 = min(date_from, chart_from), max(date_to, today)
    facts = list(sales_facts(d1, d2))
    revenue, cost, expenses = MoneyBag(), MoneyBag(), MoneyBag()
    monthly = defaultdict(lambda: {"revenue": MoneyBag(), "profit": MoneyBag()})
    # diagramma — tanlangan davr bo'yicha: 62 kungacha kunlar, undan uzun — oylar
    by_day = (date_to - date_from).days <= 62
    bucket = (lambda d: d.isoformat()) if by_day else (lambda d: d.strftime("%Y-%m"))
    series = defaultdict(lambda: {"revenue": MoneyBag(), "profit": MoneyBag()})
    order_profits = []

    def add(day, cur, rev, c):
        if date_from <= day <= date_to:
            revenue.add(rev, cur)
            cost.add(c, cur)
            b = series[bucket(day)]
            b["revenue"].add(rev, cur)
            b["profit"].add(rev - c, cur)
        if day >= chart_from:
            key = day.strftime("%Y-%m")
            monthly[key]["revenue"].add(rev, cur)
            monthly[key]["profit"].add(rev - c, cur)

    for sale, total, actual, extra_cost in facts:
        c = actual + extra_cost  # buyurtma xarajatlari bilan — haqiqiy foyda
        if date_from <= sale.date <= date_to:
            expenses.add(extra_cost, sale.currency)
        add(sale.date, sale.currency, total, c)
        if sale.order_id and date_from <= sale.date <= date_to:
            order_profits.append({"id": sale.order_id, "number": sale.order.number, "client": sale.order.client.name,
                                  "currency": sale.currency, "profit": str(q2(total - c)), "amount": str(q2(total)),
                                  "margin_pct": str(((total - c) / total * 100).quantize(Decimal("0.1"))) if total else "0"})
    for d, total, c in return_facts(d1, d2):
        add(d.date, d.currency, -total, -c)
    # hali sotilmagan buyurtmalar — kutilayotgan foyda (tushumga kirmaydi)
    pending = {"count": 0, "amount": MoneyBag(), "profit": MoneyBag()}
    for o, costing in iter_costings(Order.objects.exclude(status=Order.Status.CANCELLED).exclude(sales__status="completed").distinct()):
        pending["count"] += 1
        pending["amount"].add(o.amount, o.currency)
        pending["profit"].add(Decimal(costing["profit"]), o.currency)
    profit = revenue - cost
    margin = {cur: _pct(profit[cur], revenue[cur]) for cur in ("UZS", "USD")}
    worst = sorted([p for p in order_profits if Decimal(p["profit"]) < 0], key=lambda p: Decimal(p["profit"]))[:5]
    from apps.core.currency import company_base_currency

    base = company_base_currency()
    best = sorted([p for p in order_profits if Decimal(p["profit"]) > 0],
                  key=lambda p: -_base_sum({p["currency"]: p["profit"]}, base))[:5]

    points, d = [], date_from
    while d <= date_to:  # bo'sh kun/oy ham nuqta (diagrammada uzilish bo'lmaydi)
        k = bucket(d)
        if not points or points[-1]["key"] != k:
            points.append({"key": k, "revenue": series[k]["revenue"].as_dict(), "profit": series[k]["profit"].as_dict()})
        d += timedelta(days=1)

    months = []
    for i in range(5, -1, -1):
        key = _month_start(today, i).strftime("%Y-%m")
        months.append({"month": key, "revenue": monthly[key]["revenue"].as_dict(), "profit": monthly[key]["profit"].as_dict()})

    from apps.orders.models import OrderState, ensure_order_states

    ensure_order_states()
    st_counts = {row["state"]: row["n"] for row in Order.objects.values("state").annotate(n=Count("id"))}
    pd = _party_debts(request)
    extra = _boss_extras(date_from, date_to, request.user.account_ids(), [f for f in facts if date_from <= f[0].date <= date_to], pd)
    data = {
        **extra,
        "period": {"from": date_from, "to": date_to},
        "revenue": revenue.as_dict(), "cost": cost.as_dict(), "profit": profit.as_dict(), "margin_pct": margin,
        "order_expenses": expenses.as_dict(),
        "pending": {"count": pending["count"], "amount": pending["amount"].as_dict(), "profit": pending["profit"].as_dict()},
        "monthly": months,
        "series": {"granularity": "day" if by_day else "month", "points": points},
        "worst_orders": worst,
        "best_orders": best,
        "debts": {"clients": pd["clients"]["total"], "suppliers": pd["suppliers"]["total"], "display": pd["display"], "rates": pd["rates"]},
        "in_display": _in_display(pd["display"], {"revenue": revenue, "cost": cost, "profit": profit, "pending_amount": pending["amount"],
                                                  "pending_profit": pending["profit"], "cash": extra.get("cash") or {}}),
        "statuses": [{"status": st.kind, "label": st.name, "color": st.color, "count": st_counts.get(st.id, 0)}
                     for st in OrderState.objects.all()],
        "overdue_orders": Order.objects.filter(plan_date__lt=today).exclude(status__in=Order.CLOSED_STATUSES).count(),
        "restricted": False,
    }
    if not sees(request, "dashboard.money"):  # Rollar → Dashboard → Kassa qoldig'i va qarzlar
        data.update(cash=None, top_debtors=[], top_creditors=[], debts=None)
        if data.get("in_display"):
            data["in_display"]["cash"] = None
    data["money_hidden"] = not sees(request, "dashboard.money")
    if not can_see_profit(request, "dashboard.profit"):  # Rollar → Dashboard → Foyda va tannarx
        data.update(restricted=True, cost=None, profit=None, margin_pct=None, order_expenses=None, worst_orders=[], best_orders=[],
                    monthly=[{**m, "profit": MoneyBag().as_dict()} for m in months],
                    top_products=[{k: v for k, v in p.items() if k != "profit"} for p in extra["top_products"]])
        data["pending"] = {k: v for k, v in data["pending"].items() if k != "profit"}
        data["series"]["points"] = [{**pt, "profit": MoneyBag().as_dict()} for pt in data["series"]["points"]]
        if data.get("in_display"):
            data["in_display"].update(cost=None, profit=None, pending_profit=None, margin_pct=None)
    return Response(data)


@api_view(["GET"])
@permission_classes([module_perm(("dashboard.production", "production.dash"))])
def production(request):
    today = timezone.localdate()
    since = today - timedelta(days=30)

    todays = ProductionTask.objects.filter(planned_date=today).aggregate(p=Sum("plan_qty"), d=Sum("done_qty"))
    delivered = Order.objects.filter(status=Order.Status.DELIVERED, delivered_at__gte=since)
    on_time = delivered.filter(delivered_at__lte=F("plan_date")).count()
    recent = ProductionTask.objects.filter(finished_at__date__gte=since).aggregate(d=Sum("done_qty"), b=Sum("defect_qty"))

    departments = []
    load = {r["department"]: r for r in ProductionTask.objects.exclude(status=ProductionTask.Status.DONE).order_by()
            .values("department").annotate(p=Sum("plan_qty"), d=Sum("done_qty"), n=Count("id"))}
    for dep in Department.objects.all():
        agg = load.get(dep.id, {"p": None, "d": None, "n": 0})
        departments.append({
            "id": dep.id, "name": dep.name, "queue": agg["n"],
            "progress_pct": _pct(agg["d"] or ZERO, agg["p"]) if agg["p"] else 100.0,
        })

    stalled = []
    for t in ProductionTask.objects.filter(status=ProductionTask.Status.BLOCKED).select_related("order__client"):
        stalled.append({"order": t.order_id, "number": t.order.number, "client": t.order.client.name,
                        "reason": t.blocked_reason or "Material yo'q", "kind": "blocked"})

    # Muddat ogohlantirishi: qizil — topshirish kuni bugun yoki o'tib ketgan, sariq — 3 kun ichida (topshirilmagan buyurtmalar)
    SOON_DAYS = 3
    late, soon = [], []
    dq = Order.objects.filter(plan_date__lte=today + timedelta(days=SOON_DAYS)).exclude(status__in=Order.CLOSED_STATUSES)
    if request.query_params.get("manager"):
        dq = dq.filter(manager_id=request.query_params["manager"])
    for o in dq.select_related("client", "state").order_by("plan_date", "id")[:300]:
        days = (o.plan_date - today).days
        row = {"order": o.id, "number": o.number, "client": o.client.name, "plan_date": o.plan_date, "days": days,
               "status": o.state_name}
        (late if days <= 0 else soon).append(row)

    # Material sarfi: me'yor (smeta, chiqindi bilan) va haqiqat (ombordan chiqim)
    norm, fact, names = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO), {}
    with_estimate = []
    for o in Order.objects.filter(status__in=[Order.Status.READY, Order.Status.DELIVERED], updated_at__date__gte=today - timedelta(days=90)) \
            .prefetch_related("estimates__materials__material"):
        est = max((e for e in o.estimates.all() if e.is_active), key=lambda e: e.version, default=None)
        if not est:
            continue
        with_estimate.append(o.pk)
        for m in est.materials.all():
            norm[m.material_id] += m.qty_with_waste
            names[m.material_id] = m.material.name
    for mv in StockMove.objects.filter(order__in=with_estimate, type=StockMove.Type.OUT).order_by().values("material_id").annotate(s=Sum("qty")):
        fact[mv["material_id"]] += mv["s"]
    consumption = [
        {"material": names[mid], "norm": str(q2(n)), "fact": str(q2(fact[mid])),
         "deviation_pct": _pct(fact[mid] - n, n)}
        for mid, n in norm.items() if n
    ]

    # --- xodimlar uchun (pulsiz): ishlar holati va navbatdagi ishlar
    open_tasks = ProductionTask.objects.exclude(status=ProductionTask.Status.DONE).select_related(
        "department", "operation__employee", "order__client", "job__techcard__product", "job__order__client", "job__production_order",
        "job__po_item__order_item")
    if request.query_params.get("department"):
        open_tasks = open_tasks.filter(department_id=request.query_params["department"])
    by_status = {k: 0 for k, _ in ProductionTask.Status.choices}
    for st in open_tasks.values("status").annotate(n=Count("id")):
        by_status[st["status"]] = st["n"]
    done_today = ProductionTask.objects.filter(status=ProductionTask.Status.DONE, finished_at__date=today)
    if request.query_params.get("department"):
        done_today = done_today.filter(department_id=request.query_params["department"])
    by_status["done_today"] = done_today.count()
    queue = []
    for t in open_tasks.order_by("deadline", "position", "id")[:30]:
        title = t.job.title if t.job_id else (f"Buyurtma №{t.order.number}" if t.order_id else "—")
        queue.append({"id": t.id, "title": title, "order": t.order_id, "order_number": t.order.number if t.order_id else None,
                      "operation": t.operation.name, "department": t.department.name, "status": t.status,
                      "status_display": t.get_status_display(), "plan_qty": str(t.plan_qty), "done_qty": str(t.done_qty),
                      "unit": t.operation.get_unit_display(), "deadline": t.deadline, "is_overdue": t.is_overdue,
                      "employee": t.operation.employee.full_name if t.operation.employee_id else None})

    # --- statuslar bo'yicha: nechta buyurtma va qancha summa (faqat rahbar: ?boss=1 va dashboard huquqi)
    from apps.core.currency import company_base_currency
    from apps.orders.models import OrderState, ensure_order_states

    boss = request.query_params.get("boss") in ("1", "true") and request.user.can_view("dashboard.production")
    show_money = sees(request, "dashboard.amounts")
    ensure_order_states()
    base = company_base_currency()
    qp = request.query_params
    from apps.orders.views import with_paid

    oq = with_paid(Order.objects.select_related("client", "state", "manager__employee"))
    if qp.get("date_from"):
        oq = oq.filter(date__gte=qp["date_from"])
    if qp.get("date_to"):
        oq = oq.filter(date__lte=qp["date_to"])
    if qp.get("manager"):
        oq = oq.filter(manager_id=qp["manager"])
    if not qp.get("date_from") and not qp.get("date_to"):
        oq = oq.exclude(status__in=[Order.Status.DELIVERED, Order.Status.CANCELLED])  # standart: osilib turganlari
    by_state = {}
    for o in (oq.order_by("plan_date", "id")[:2000] if boss else []):
        g = by_state.setdefault(o.state_id, {"count": 0, "amount": MoneyBag(), "debt": MoneyBag(), "orders": []})
        g["count"] += 1
        g["amount"].add(o.amount, o.currency)
        debt = o.open_debt
        g["debt"].add(debt, o.currency)
        g["orders"].append({"id": o.id, "number": o.number, "client": o.client.name, "date": o.date, "time": o.time, "plan_date": o.plan_date,
                            "amount": str(q2(o.amount)) if show_money else None, "debt": str(q2(debt)) if show_money else None, "currency": o.currency,
                            "manager": o.manager.full_name if o.manager_id else None, "overdue_days": o.overdue_days})
    statuses = []
    for st in OrderState.objects.all():
        g = by_state.get(st.id)
        if not g:
            continue
        statuses.append({"id": st.id, "label": st.name, "color": st.color, "kind": st.kind, "count": g["count"],
                         "amount": g["amount"].as_dict() if show_money else None, "debt": g["debt"].as_dict() if show_money else None,
                         "amount_base": str(q2(_base_sum(g["amount"].as_dict(), base))) if show_money else None, "orders": g["orders"]})

    return Response({
        "base_currency": base,
        "statuses": statuses,
        "tasks_by_status": by_status,
        "queue": queue,
        "plan_completion_pct": _pct(todays["d"] or ZERO, todays["p"]) if todays["p"] else None,
        "on_time_pct": _pct(Decimal(on_time), Decimal(delivered.count())),
        "defect_pct": _pct(recent["b"] or ZERO, recent["d"]) if recent["d"] else None,
        "defect_norm_pct": float(SystemSettings.load().defect_norm_pct),
        "departments": departments,
        "stalled": stalled,
        "deadlines": {"late": late, "soon": soon, "soon_days": SOON_DAYS},
        "consumption": consumption,
    })
