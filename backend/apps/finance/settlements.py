"""O'zaro hisob-kitoblar (MoySklad "Взаиморасчеты"): har bir kontragent bilan
davr boshidagi qoldiq, kirim, chiqim va davr oxiridagi qoldiq.

Valyuta (MoySklad kabi): kontragent balansi bitta — hisob valyutasida (display, standart — kompaniya asosiy valyutasi).
Boshqa valyutadagi hujjatlar (masalan $ to'lov) bugungi kurs bo'yicha shu valyutaga o'giriladi va bir hisobga qo'shiladi:
12 000 so'm qarz + $1 qarz, 1$ = 12 000 → 24 000 so'm (yoki $2). display berilmasa — eski rejim (valyuta bo'yicha alohida).

Ishora (MoySklad kabi): qoldiq = kirim − chiqim.
  * Kirim  — kontragentdan bizga: uning to'lovlari, u yetkazgan tovar (qabul qilish), mijoz qaytarishi, + korrektirovka.
  * Chiqim — bizdan kontragentga: sotuv / buyurtma (realizatsiya), bizning to'lovlarimiz, yetkazuvchiga qaytarish, − korrektirovka.
  Manfiy qoldiq — kontragent bizga qarzdor; musbat — biz unga qarzdormiz.
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Q, Sum

from apps.core.money import MoneyBag, RateNotFound, convert, get_rate, q2
from apps.core.tenancy import current_branch_id

ZERO = Decimal("0")


def _entries(counterparty_ids=None, date_to=None):
    """Barcha hisob-kitob yozuvlari: (cp_id, sana, valyuta, kirim, chiqim, hujjat yorlig'i, havola, soat)."""
    from apps.orders.models import Order
    from apps.sales.models import Sale
    from apps.warehouse.models import StockDoc, StockMove

    from .models import Adjustment, Transaction

    bid = current_branch_id()

    def scope(qs, field):
        if counterparty_ids is not None:
            qs = qs.filter(**{f"{field}__in": counterparty_ids})
        if date_to:
            qs = qs.filter(date__lte=date_to)
        return qs

    # realizatsiya: yakunlangan sotuvlar va hali sotilmagan (bekor qilinmagan) buyurtmalar
    sales = scope(Sale.objects.filter(status=Sale.Status.COMPLETED), "client_id").annotate(_subtotal=Sum("items__amount"))
    orders = scope(Order.objects.exclude(status=Order.Status.CANCELLED).exclude(sales__status="completed"), "client_id")
    if bid:
        sales, orders = sales.filter(branch_id=bid), orders.filter(branch_id=bid)
    for s in sales:
        yield s.client_id, s.date, s.currency, ZERO, s.total, f"Sotuv №{s.number}", {"kind": "sale", "id": s.id}, s.time
    for o in orders.distinct():
        yield o.client_id, o.date, o.currency, ZERO, o.amount, f"Buyurtma №{o.number}", {"kind": "order", "id": o.id}, o.time

    # ombor hujjatlari
    docs = scope(StockDoc.objects.filter(posted=True, counterparty__isnull=False,
                                         type__in=["supply", "purchase_return", "sales_return"]), "counterparty_id")
    if bid:
        docs = docs.filter(Q(branch_id=bid) | Q(branch__isnull=True))
    for d in docs.prefetch_related("items"):
        inc = d.type in ("supply", "sales_return")
        yield (d.counterparty_id, d.date, d.currency, d.total if inc else ZERO, ZERO if inc else d.total,
               f"{d.get_type_display()} №{d.number}", {"kind": "doc", "id": d.id, "doc_type": d.type}, d.time)
    legacy = scope(StockMove.objects.filter(type=StockMove.Type.IN, supplier__isnull=False, doc__isnull=True), "supplier_id").select_related("material")
    for m in legacy:
        yield m.supplier_id, m.date, m.currency, m.qty * m.price, ZERO, f"Kirim: {m.material.name}", {"kind": None, "id": None}, m.time

    # pul: kontragent ko'rsatilgan barcha to'lovlar
    txs = Transaction.objects.filter(Q(client__isnull=False) | Q(supplier__isnull=False)).select_related("sale", "order")
    if counterparty_ids is not None:
        txs = txs.filter(Q(client_id__in=counterparty_ids) | Q(supplier_id__in=counterparty_ids))
    if date_to:
        txs = txs.filter(date__lte=date_to)
    if bid:
        txs = txs.filter(Q(account__branch_id=bid) | Q(account__branch__isnull=True))
    for t in txs:
        cp = t.client_id or t.supplier_id
        doc = t.sale if t.sale_id else (t.order if t.order_id else None)
        cur, amt = (doc.currency, t.order_amount) if (doc is not None and t.order_amount is not None) else (t.currency, t.amount)
        label = f"{'Kirim' if t.direction == 'in' else 'Chiqim'} №{t.number}"
        link = {"kind": "payment", "id": t.id}
        if t.direction == Transaction.Direction.IN:
            yield cp, t.date, cur, amt, ZERO, label, link, t.time
        else:
            yield cp, t.date, cur, ZERO, amt, label, link, t.time

    adjs = scope(Adjustment.objects.filter(kind=Adjustment.Kind.COUNTERPARTY), "counterparty_id")
    for a in adjs:
        yield (a.counterparty_id, a.date, a.currency, a.amount if a.amount > 0 else ZERO, -a.amount if a.amount < 0 else ZERO,
               f"Korrektirovka №{a.number}", {"kind": "adjustment", "id": a.id}, a.time)


def settlements(date_from, date_to, counterparty=None, group=None, currency=None, show_zero=False, search=None, display=None):
    """Davr bo'yicha jadval.
    display berilmasa — kontragent × valyuta (har valyuta alohida qator).
    display berilsa (UZS, USD …) — har kontragentga bitta qator: barcha valyutalardagi hujjatlar bugungi kurs bo'yicha
    shu valyutaga o'giriladi (12 000 so'm va $1, 1$ = 12 000 → 24 000 so'm yoki $2). Bitta kurs — boshlang'ich + kirim − chiqim = oxirgi."""
    from apps.crm.models import Counterparty

    cps = Counterparty.objects.all()
    if counterparty:
        cps = cps.filter(pk=counterparty)
    if group:
        cps = cps.filter(groups__id=group)
    if search:
        cps = cps.filter(Q(name__icontains=search) | Q(phone__icontains=search))
    names = dict(cps.values_list("id", "name"))
    ids = list(names) if (counterparty or group or search) else None
    rate = _rater(display)

    acc = defaultdict(lambda: [ZERO, ZERO, ZERO])  # (cp, cur) -> [opening, kirim, chiqim]
    for cp, d, cur, inc, out, *_ in _entries(ids, date_to):
        if cp not in names or (currency and not display and cur != currency):
            continue
        k = rate(cur)
        a = acc[(cp, display or cur)]
        if d < date_from:
            a[0] += (Decimal(inc) - Decimal(out)) * k
        else:
            a[1] += Decimal(inc) * k
            a[2] += Decimal(out) * k

    rows, totals = [], {k: MoneyBag() for k in ("opening", "income", "outcome", "closing")}
    for (cp, cur), (op, inc, out) in acc.items():
        op, inc, out = q2(op), q2(inc), q2(out)
        closing = op + inc - out
        if not show_zero and not (op or inc or out or closing):
            continue
        rows.append({"counterparty": cp, "name": names[cp], "currency": cur, "opening": str(op), "income": str(inc),
                     "outcome": str(out), "closing": str(closing)})
        for k, v in (("opening", op), ("income", inc), ("outcome", out), ("closing", closing)):
            totals[k].add(v, cur)
    rows.sort(key=lambda r: (r["name"].lower(), r["currency"]))
    return {"date_from": date_from, "date_to": date_to, "rows": rows, "totals": {k: v.as_dict() for k, v in totals.items()},
            "display": display, "rates": rate.used}


def _rater(display, day=None):
    """Valyutadan display valyutaga koeffitsiyent (bugungi kurs). display yo'q — 1. Kurs topilmasa — RateNotFound (xabar bilan)."""
    cache = {}

    def k(cur):
        if not display or cur == display:
            return Decimal("1")
        if cur not in cache:
            cache[cur] = convert(Decimal("1"), cur, display, day)
            for c in (cur, display):
                if c not in k.used and c != _base():
                    k.used[c] = str(get_rate(day, c))
        return cache[cur]

    k.used = {}
    return k


def _base():
    from apps.core.currency import company_base_currency

    return company_base_currency()


def party_debts(display=None):
    """Debitor / kreditor qarzlar (bosh sahifa, buyurtmalar tepasi): o'zaro hisob-kitob balansidan, bitta valyutada.
    Manfiy balans — kontragent bizga qarzdor (clients), musbat — biz qarzdormiz (suppliers). Kontragent ham mijoz,
    ham yetkazuvchi bo'lsa — qarzlar bir-biridan ayriladi (MoySklad kabi bitta saldo)."""
    from apps.crm.models import Counterparty

    display = display or _base()
    rate = _rater(display)
    net = defaultdict(lambda: ZERO)
    for cp, _d, cur, inc, out, *_ in _entries():
        net[cp] += (Decimal(inc) - Decimal(out)) * rate(cur)
    names = dict(Counterparty.objects.filter(pk__in=list(net)).values_list("id", "name"))
    clients, suppliers = [], []
    tc = ts = ZERO
    for cp, v in net.items():
        v = q2(v)
        if v < 0:
            clients.append({"client": cp, "name": names.get(cp, ""), "debt": {display: str(-v)}})
            tc -= v
        elif v > 0:
            suppliers.append({"supplier": cp, "name": names.get(cp, ""), "debt": {display: str(v)}})
            ts += v
    key = lambda r: (-Decimal(r["debt"][display]), r["name"])  # noqa: E731
    return {"display": display, "rates": rate.used,
            "clients": {"rows": sorted(clients, key=key), "total": {display: str(tc)}},
            "suppliers": {"rows": sorted(suppliers, key=key), "total": {display: str(ts)}}}


def balance(counterparty, until=None):
    """Kontragent balansi valyuta bo'yicha (to'lov oynasida ko'rsatish uchun)."""
    bag = MoneyBag()
    for _cp, _d, cur, inc, out, *_ in _entries([int(counterparty)], until):
        bag.add(Decimal(inc) - Decimal(out), cur)
    return {k: str(q2(v)) for k, v in bag.items() if q2(v)}


def statement(counterparty, date_from, date_to, currency=None, display=None):
    """Akt-sverka: davr boshidagi qoldiq, hujjatlar va har yozuvdan keyingi qoldiq, davr oborotlari.
    display berilsa — bitta akt: barcha valyutadagi hujjatlar bugungi kurs bo'yicha shu valyutada (asl summa ham qatorda)."""
    rate = _rater(display)
    entries = sorted(_entries([int(counterparty)], date_to), key=lambda e: (e[1], e[7], e[5]))
    opening = defaultdict(lambda: ZERO)
    rows = []
    bal = defaultdict(lambda: ZERO)
    for _cp, d, cur, inc, out, label, link, at in entries:
        if currency and not display and cur != currency:
            continue
        k = rate(cur)
        key = display or cur
        inc_c, out_c = q2(Decimal(inc) * k), q2(Decimal(out) * k)
        if d < date_from:
            opening[key] += inc_c - out_c
            bal[key] = opening[key]
            continue
        bal[key] += inc_c - out_c
        row = {"date": d, "time": at, "currency": key, "income": str(inc_c), "outcome": str(out_c), "label": label,
               "ref": link, "balance": str(q2(bal[key]))}
        if display and cur != display:
            row["orig"] = {"currency": cur, "income": str(q2(inc)), "outcome": str(q2(out))}
        rows.append(row)
    turnover = defaultdict(lambda: [ZERO, ZERO])
    for r in rows:
        turnover[r["currency"]][0] += Decimal(r["income"])
        turnover[r["currency"]][1] += Decimal(r["outcome"])
    for cur in opening:
        bal.setdefault(cur, opening[cur])
    return {"opening": {k: str(q2(v)) for k, v in opening.items()}, "rows": rows,
            "closing": {k: str(q2(v)) for k, v in bal.items()},
            "income": {k: str(q2(v[0])) for k, v in turnover.items()}, "outcome": {k: str(q2(v[1])) for k, v in turnover.items()},
            "display": display, "rates": rate.used}
