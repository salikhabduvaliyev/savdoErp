from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import F, Q, Sum
from django.db.models.functions import Coalesce

from apps.core.money import MoneyBag, q2
from apps.core.tenancy import current_branch_id

from .models import Account, ExpenseCategory, Transaction

ZERO = Decimal("0")


def account_balance(account: Account, until=None) -> Decimal:
    qs = account.transactions.all()
    adj = account.adjustments.all()
    if until:
        qs = qs.filter(date__lte=until)
        adj = adj.filter(date__lte=until)
    agg = qs.aggregate(
        inc=Sum("amount", filter=Q(direction=Transaction.Direction.IN)),
        out=Sum("amount", filter=Q(direction=Transaction.Direction.OUT)),
    )
    corr = adj.aggregate(s=Sum("amount"))["s"] or ZERO
    return account.opening_balance + (agg["inc"] or ZERO) - (agg["out"] or ZERO) + corr


def balances(account_ids=None):
    """account_ids — foydalanuvchiga biriktirilgan kassalar (None — hammasi)."""
    rows, bag = [], MoneyBag()
    qs = Account.objects.filter(is_active=True)
    if account_ids is not None:
        qs = qs.filter(pk__in=account_ids)
    bid = current_branch_id()
    if bid:
        qs = qs.filter(Q(branch_id=bid) | Q(branch__isnull=True))
    for acc in qs:
        bal = account_balance(acc)
        bag.add(bal, acc.currency)
        rows.append({"id": acc.id, "name": acc.name, "kind": acc.kind, "currency": acc.currency, "balance": str(q2(bal))})
    return {"accounts": rows, "total": bag.as_dict()}


def client_debts():
    """Mijozlar qarzi (debitor), valyuta bo'yicha alohida:
    sotilmagan buyurtmalar qarzi + yakunlangan sotuvlar qarzi − hujjatga biriktirilmagan to'lovlar (avans).
    """
    from apps.orders.models import Order
    from apps.orders.views import with_paid
    from apps.sales.models import Sale
    from apps.sales.views import with_totals

    bid = current_branch_id()
    per_client = defaultdict(MoneyBag)
    names = {}
    orders = with_paid(Order.objects.exclude(status=Order.Status.CANCELLED).select_related("client"))
    sales = with_totals(Sale.objects.filter(status=Sale.Status.COMPLETED).select_related("client"))
    if bid:
        orders, sales = orders.filter(branch_id=bid), sales.filter(branch_id=bid)
    for doc in list(orders) + list(sales):
        debt = doc.debt
        if debt:
            per_client[doc.client_id].add(debt, doc.currency)
            names[doc.client_id] = doc.client.name
    # mijoz qaytarishlari qarzni kamaytiradi
    from apps.warehouse.models import StockDoc

    for d in StockDoc.objects.filter(type="sales_return", posted=True, counterparty__isnull=False)             .select_related("counterparty").prefetch_related("items"):
        per_client[d.counterparty_id].add(-d.total, d.currency)
        names[d.counterparty_id] = d.counterparty.name
    free = Transaction.objects.filter(kind=Transaction.Kind.CLIENT_PAYMENT, order__isnull=True, sale__isnull=True,
                                      client__isnull=False)
    if bid:
        free = free.filter(account__branch_id=bid)
    for row in free.values("client_id", "client__name", "currency").annotate(s=Sum("amount")):
        per_client[row["client_id"]].add(-row["s"], row["currency"])
        names[row["client_id"]] = row["client__name"]
    total = MoneyBag()
    rows = []
    for cid, bag in per_client.items():
        if all(v == 0 for _, v in bag.items()):
            continue
        total = total + bag
        rows.append({"client": cid, "name": names[cid], "debt": bag.as_dict()})
    rows.sort(key=lambda r: (-Decimal(r["debt"]["UZS"]) - Decimal(r["debt"]["USD"]) * 10000, r["name"], r["client"]))
    return {"rows": rows, "total": total.as_dict()}


def supplier_debts():
    """Yetkazuvchilarga qarz (kreditor): ombor kirimlari − to'lovlar, valyuta bo'yicha."""
    from apps.warehouse.models import StockMove

    from apps.warehouse.models import StockDoc

    per_supplier = defaultdict(MoneyBag)
    names = {}
    # hujjatsiz (eski) kirimlar — material valyutasida
    for m in (
        StockMove.objects.filter(type=StockMove.Type.IN, supplier__isnull=False, doc__isnull=True)
        .values("supplier_id", "supplier__name", "currency")
        .annotate(total=Sum(F("qty") * F("price")))
    ):
        per_supplier[m["supplier_id"]].add(m["total"], m["currency"])
        names[m["supplier_id"]] = m["supplier__name"]
    # qabul qilish (+) va yetkazuvchiga qaytarish (−) — hujjat valyutasida
    for d in StockDoc.objects.filter(type__in=["supply", "purchase_return"], posted=True, counterparty__isnull=False)             .select_related("counterparty").prefetch_related("items"):
        sign = 1 if d.type == "supply" else -1
        per_supplier[d.counterparty_id].add(sign * d.total, d.currency)
        names[d.counterparty_id] = d.counterparty.name
    for t in (
        Transaction.objects.filter(kind=Transaction.Kind.SUPPLIER_PAYMENT)
        .values("supplier_id", "supplier__name", "currency")
        .annotate(total=Sum("amount"))
    ):
        per_supplier[t["supplier_id"]].add(-t["total"], t["currency"])
        names[t["supplier_id"]] = t["supplier__name"]
    total = MoneyBag()
    rows = []
    for sid, bag in per_supplier.items():
        total = total + bag
        rows.append({"supplier": sid, "name": names[sid], "debt": bag.as_dict()})
    return {"rows": rows, "total": total.as_dict()}


def _opex_transactions(date_from, date_to):
    """Operatsion xarajat to'lovlari (hisoblash sanasi bo'yicha, bo'lmasa to'lov sanasi): buyurtmaga biriktirilmagan yoki
    buyurtmasi bekor qilingan. Oyligi tizimda hisoblanadigan xodimga to'lov kirmaydi — uning haqi hisoblanganda xarajat."""
    from apps.hr.services import payroll_employee_ids, wages_start

    K = Transaction.Kind
    start, on_payroll = wages_start(), payroll_employee_ids()
    qs = (Transaction.objects.annotate(pdate=Coalesce("accrual_date", "date"))
          .filter(pdate__range=(date_from, date_to), direction=Transaction.Direction.OUT, kind__in=[K.EXPENSE, K.SALARY])
          .filter(Q(order__isnull=True) | Q(order__status="cancelled") | Q(kind=K.SALARY, employee__isnull=False))
          .exclude(category__affects_profit=False).select_related("category"))
    for t in qs:
        if t.kind == K.SALARY and t.employee_id in on_payroll and t.pdate >= start:
            continue
        yield t


def _unsold_costs(date_from, date_to):
    """Hech qachon sotilmaydigan ishlar xarajati (material va bajarilgan ish haqi): (guruh, summa, valyuta, sana).
    T-… topshiriq keyin buyurtmaga bog'lansa, bu yerdan chiqib, buyurtma tannarxiga o'tadi."""
    from apps.hr.models import PieceworkEntry
    from apps.warehouse.models import StockMove

    period = {"date__range": (date_from, date_to)}
    free_job = Q(order__isnull=True, job__order__isnull=True, job__production_order__client_order__isnull=True)
    moves = (StockMove.objects.filter(sale__isnull=True, doc__isnull=True, job__techcard__isnull=True, **period)
             .filter(Q(type=StockMove.Type.OUT) | Q(type=StockMove.Type.IN, is_return=True)))
    works = PieceworkEntry.objects.filter(task__job__techcard__isnull=True, **period)
    free_work = Q(task__order__isnull=True, task__job__order__isnull=True, task__job__production_order__client_order__isnull=True,
                  estimate_service__isnull=True, order__isnull=True, sale__isnull=True)
    groups = (
        ("Buyurtmasiz topshiriqlar (T-…)", moves.filter(free_job, job__isnull=False), works.filter(free_work)),
        ("Bekor qilingan buyurtmalar", moves.filter(Q(order__status="cancelled") | Q(job__order__status="cancelled")),
         works.filter(Q(task__order__status="cancelled") | Q(estimate_service__estimate__order__status="cancelled")
                      | Q(order__status="cancelled"))),
    )
    for label, mv_qs, pw_qs in groups:
        for m in mv_qs:
            yield label, (1 if m.type == StockMove.Type.OUT else -1) * m.qty * m.price, m.currency, m.date
        for p in pw_qs:
            yield label, p.amount, "UZS", p.date


def _losses_and_income(date_from, date_to):
    """Hisobdan chiqarish va kamomad (nomi None, tannarxda) hamda boshqa daromadlar: (nomi, summa, valyuta, sana)."""
    from apps.warehouse.models import StockMove

    period = {"date__range": (date_from, date_to)}
    for mv in StockMove.objects.filter(doc__type="loss", **period):
        yield None, Decimal(mv.qty) * Decimal(mv.price), mv.currency, mv.date
    for mv in StockMove.objects.filter(type=StockMove.Type.ADJUST, **period):
        amount = Decimal(mv.qty) * Decimal(mv.price)
        if amount:
            yield ("Inventarizatsiya ortiqchasi" if amount > 0 else None), abs(amount), mv.currency, mv.date
    for t in (Transaction.objects.filter(kind=Transaction.Kind.OTHER_INCOME, **period)
              .exclude(category__affects_profit=False).select_related("category")):
        yield (t.category.name if t.category else "Boshqa daromadlar"), t.amount, t.currency, t.date


def profit_and_loss(date_from, date_to):
    """Foyda va zarar (valyuta bo'yicha alohida): sotilganlar tushumi va tannarxi, ustama xarajatlar — pnl_report bilan
    bir xil manbalardan."""
    from apps.hr.services import wage_expense
    from apps.sales.services import sales_revenue_cost

    revenue, cost, overhead = sales_revenue_cost(date_from, date_to)  # buyurtma xarajatlari — ustamada
    for t in _opex_transactions(date_from, date_to):
        overhead.add(t.amount, t.currency)
    overhead.add(wage_expense(date_from, date_to), "UZS")
    for _label, amount, cur, _day in _unsold_costs(date_from, date_to):
        overhead.add(amount, cur)
    other = MoneyBag()
    for label, amount, cur, _day in _losses_and_income(date_from, date_to):
        (overhead if label is None else other).add(amount, cur)
    gross = revenue - cost
    net = gross - overhead + other
    return {
        "revenue": revenue.as_dict(), "cost": cost.as_dict(), "gross_profit": gross.as_dict(),
        "overhead": overhead.as_dict(), "other_income": other.as_dict(), "net_profit": net.as_dict(),
    }


def _as_date(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def cash_flow(date_from, date_to, group="day", account=None, account_ids=None):
    """Pul oqimi (MoySklad "Движение денежных средств"): davr boshidagi qoldiq, kun (yoki oy) bo'yicha
    kirim / chiqim / sof oqim va har bir qatordan keyingi qoldiq — valyuta bo'yicha alohida."""
    accs = Account.objects.all()
    bid = current_branch_id()
    if bid:
        accs = accs.filter(Q(branch_id=bid) | Q(branch__isnull=True))
    if account:
        accs = accs.filter(pk=account)
    if account_ids is not None:
        accs = accs.filter(pk__in=account_ids)
    txs = Transaction.objects.filter(account__in=accs)
    opening = MoneyBag()
    for a in accs:
        opening.add(a.opening_balance, a.currency)
    for r in txs.filter(date__lt=date_from).values("direction", "currency").annotate(s=Sum("amount")):
        opening.add(r["s"] if r["direction"] == "in" else -r["s"], r["currency"])
    from .models import Adjustment

    adjs = Adjustment.objects.filter(kind=Adjustment.Kind.ACCOUNT, account__in=accs)
    for r in adjs.filter(date__lt=date_from).values("currency").annotate(s=Sum("amount")):
        opening.add(r["s"], r["currency"])
    rows = defaultdict(lambda: {"in": MoneyBag(), "out": MoneyBag()})
    fmt = "%Y-%m" if group == "month" else "%Y-%m-%d"
    for t in txs.filter(date__range=(date_from, date_to)).values("date", "direction", "currency", "amount"):
        rows[t["date"].strftime(fmt)][t["direction"]].add(t["amount"], t["currency"])
    for a in adjs.filter(date__range=(date_from, date_to)).values("date", "currency", "amount"):
        rows[a["date"].strftime(fmt)]["in" if a["amount"] > 0 else "out"].add(abs(a["amount"]), a["currency"])
    # harakat bo'lmagan kun (oy) ham qator bo'lib chiqadi — qoldiq har kuni ko'rinsin (juda uzun davrda faqat harakatli kunlar)
    d, end = _as_date(date_from), _as_date(date_to)
    if group == "month":
        while d <= end:
            rows[d.strftime(fmt)]
            d = (d.replace(day=1) + timedelta(days=32)).replace(day=1)
    elif (end - d).days <= 1100:
        while d <= end:
            rows[d.strftime(fmt)]
            d += timedelta(days=1)
    out, bal, tin, tout = [], opening, MoneyBag(), MoneyBag()
    for k, v in sorted(rows.items()):
        net = v["in"] - v["out"]
        bal = bal + net
        tin, tout = tin + v["in"], tout + v["out"]
        out.append({"key": k, "month": k[:7], "in": v["in"].as_dict(), "out": v["out"].as_dict(), "net": net.as_dict(),
                    "balance": bal.as_dict()})
    return {"group": group, "date_from": date_from, "date_to": date_to, "opening": opening.as_dict(), "rows": out,
            "totals": {"in": tin.as_dict(), "out": tout.as_dict(), "net": (tin - tout).as_dict()}, "closing": bal.as_dict()}


def pnl_report(date_from, date_to, currency="UZS"):
    """Foyda va zarar — MoySklad tuzilmasida, bitta hisobot valyutasida.

    Har bir summa o'z sanasidagi kurs bo'yicha `currency` ga aylantiriladi (aniq, kuzatiladigan aylantirish).
    Qatorlar (MoySklad "Прибыли и убытки"): Tushum → Tannarx → Yalpi foyda → Operatsion xarajatlar (hisobdan chiqarishlar
    va hamma xarajat moddasi, nomi bo'yicha) → Operatsion foyda → [Boshqa daromadlar, bo'lsa] → Soliqlar va yig'imlar → Sof foyda.
    """
    from apps.core.money import RateNotFound, convert

    warnings = set()

    def cv(amount, cur, day):
        try:
            return convert(Decimal(amount or 0), cur, currency, day)
        except RateNotFound as e:
            warnings.add(str(e))
            return Decimal("0")

    rev = {"orders": Decimal("0"), "sales": Decimal("0"), "returns": Decimal("0")}
    cost = {"orders": Decimal("0"), "sales": Decimal("0"), "returns": Decimal("0")}
    from apps.hr.services import wage_expense
    from apps.sales.services import return_facts, sales_facts

    # tushum va haqiqiy tannarx — sotilgan kunda (Buyurtmalar foydasi bilan bir xil); sotilmagan buyurtma hali foyda emas
    opex = defaultdict(lambda: Decimal("0"))
    for sale, total, actual, extra in sales_facts(date_from, date_to):
        if extra:
            opex["Sotilgan buyurtmalar xarajatlari"] += cv(extra, sale.currency, sale.date)
        k = "orders" if sale.order_id else "sales"
        rev[k] += cv(total, sale.currency, sale.date)
        cost[k] += cv(actual, sale.currency, sale.date)
    for d, total, c in return_facts(date_from, date_to):
        rev["returns"] -= cv(total, d.currency, d.date)
        cost["returns"] -= cv(c, d.currency, d.date)

    # operatsion xarajatlar: buyurtma xarajatlari + to'lovlar + hisoblangan oylik + sotilmaydigan ishlar
    for t in _opex_transactions(date_from, date_to):
        name = t.category.name if t.category else ("Ish haqi" if t.kind == Transaction.Kind.SALARY else "Boshqa xarajatlar")
        opex[name] += cv(t.amount, t.currency, t.pdate)
    wages = wage_expense(date_from, date_to)
    if wages:  # hisoblangan oklad va KPI — "Ish haqi" moddasining o'zida (kassadan to'lov ikkinchi marta yozilmaydi)
        opex["Ish haqi"] += cv(wages, "UZS", date_to)
    cats = list(ExpenseCategory.objects.filter(affects_profit=True).values_list("name", "is_tax"))
    tax_names = {n for n, tax in cats if tax}
    plain_names = [n for n, tax in cats if not tax]
    for label, amount, cur, day in _unsold_costs(date_from, date_to):
        opex[label] += cv(amount, cur, day)
    losses = Decimal("0")
    other = defaultdict(lambda: Decimal("0"))
    for label, amount, cur, day in _losses_and_income(date_from, date_to):
        if label is None:
            losses += cv(amount, cur, day)
        else:
            other[label] += cv(amount, cur, day)

    q = lambda v: str(Decimal(v).quantize(Decimal("0.01")))  # noqa: E731
    revenue = sum(rev.values(), Decimal("0"))
    cogs = sum(cost.values(), Decimal("0"))
    gross = revenue - cogs
    # MoySklad: soliq moddalari operatsion xarajat emas — operatsion foydadan keyin alohida
    taxes = Decimal("0")
    for name in [n for n in opex if n in tax_names]:
        taxes += opex.pop(name)
    # hamma xarajat moddasi ko'rinadi (summasi 0 bo'lsa ham), nomi bo'yicha — MoySklad kabi
    for name in plain_names:
        opex.setdefault(name, Decimal("0"))
    opex_total = sum(opex.values(), Decimal("0")) + losses
    operating = gross - opex_total
    other_total = sum(other.values(), Decimal("0"))
    net = operating + other_total - taxes

    rows = [
        {"key": "revenue", "label": "Savdo", "amount": q(revenue), "level": 0},
        {"key": "cogs", "label": "Tannarx", "amount": q(cogs), "level": 0},
        {"key": "gross", "label": "Yalpi foyda", "amount": q(gross), "level": 0, "total": True},
        {"key": "opex", "label": "Operatsion xarajatlar", "amount": q(opex_total), "level": 0},
        {"key": "losses", "label": "Hisobdan chiqarishlar", "amount": q(losses), "level": 1},
        *[{"key": f"opex:{n}", "label": n, "amount": q(v), "level": 1} for n, v in sorted(opex.items(), key=lambda kv: kv[0].lower())],
        {"key": "operating", "label": "Operatsion foyda", "amount": q(operating), "level": 0, "total": True},
        # MoySklad'da yo'q: kirim qilingan boshqa daromad (inventarizatsiya ortiqchasi ...) — bo'lsagina ko'rinadi
        *([{"key": "other", "label": "Boshqa daromadlar", "amount": q(other_total), "level": 0},
           *[{"key": f"other:{n}", "label": n, "amount": q(v), "level": 1} for n, v in sorted(other.items())]] if other_total else []),
        {"key": "taxes", "label": "Soliqlar va yig'imlar", "amount": q(taxes), "level": 0},
        {"key": "net", "label": "Sof foyda", "amount": q(net), "level": 0, "total": True},
    ]
    margin = (gross / revenue * 100).quantize(Decimal("0.1")) if revenue else None
    net_margin = (net / revenue * 100).quantize(Decimal("0.1")) if revenue else None
    return {"currency": currency, "rows": rows, "gross_margin_pct": str(margin) if margin is not None else None,
            "net_margin_pct": str(net_margin) if net_margin is not None else None, "warnings": sorted(warnings)}
