"""Buyurtma tannarxi (smeta) va rentabellik.

Maketda smeta jami yo'q edi va USD buyurtmaga so'mdagi xarajatlar qo'shilganda
foydani qanday hisoblash noaniq edi. Qoida:
  * har bir blok valyuta bo'yicha alohida jamlanadi (MoneyBag);
  * buyurtma valyutasiga keltirish:
      A, B — buyurtma sanasidagi kurs (reja tannarx);
      C    — xarajat sanasidagi kurs (Transaction.order_amount);
      D    — ishbay yozuvi sanasidagi kurs;
  * foyda = buyurtma summasi − tannarx (buyurtma valyutasida);
  * rentabellik (marja) = foyda / buyurtma summasi.
"""
from apps.warehouse.packs import pack_list
from decimal import Decimal

from django.db import transaction

from apps.core.money import MoneyBag, RateNotFound, convert, get_rate, price_str, q2

from .costing_data import CostingData, iter_costings
from .models import Estimate, EstimateMaterial, EstimateService, Order

ZERO = Decimal("0")


def order_costing(order: Order, data: CostingData | None = None) -> dict:
    """Bitta buyurtma hisobi. Ko'p buyurtma uchun iter_costings ishlating (data — umumiy yuklangan ma'lumot)."""
    from apps.finance.models import Transaction

    if data is None:
        order, data = CostingData.single(order)

    cur = order.currency
    actives = [e for e in order.estimates.all() if e.is_active]
    estimate = max(actives, key=lambda e: e.version) if actives else None
    warnings = []

    def conv(amount, from_cur, on_date):
        try:
            return convert(amount, from_cur, cur, on_date)
        except RateNotFound as e:
            warnings.append(str(e))
            return ZERO

    # A — materiallar. Summa sozlamadagi narxda (tannarx yoki sotuv narxi), foyda esa doim haqiqiy tannarxdan (real_*)
    from apps.production.services import material_unit_cost
    from apps.warehouse.services import sale_unit_price

    price_source = data.price_source
    a_rows, a_bag, a_conv = [], MoneyBag(), ZERO
    real_bag, real_a, real_x = MoneyBag(), ZERO, ZERO

    def a_cost(m):
        return m.qty_with_waste * Decimal(material_unit_cost(m.material) or 0) if m.price_basis == "sale" else m.amount

    # B — xizmatlar
    b_rows, b_bag, b_conv = [], MoneyBag(), ZERO
    if estimate:
        for m in estimate.materials.all():
            amt = m.amount
            a_bag.add(amt, m.currency)
            a_conv += conv(amt, m.currency, order.date)
            real_bag.add(a_cost(m), m.currency)
            real_a += conv(a_cost(m), m.currency, order.date)
            a_rows.append({
                "price_basis": m.price_basis, "cost_price": price_str(material_unit_cost(m.material)),
                "id": m.id, "material": m.material_id, "material_name": m.material.name,
                "unit": m.material.get_unit_display(), "qty": str(m.qty), "waste_pct": str(m.waste_pct),
                "pack": m.pack_id, "pack_qty": None if m.pack_qty is None else str(m.pack_qty),
                "pack_name": m.pack.name if m.pack_id else None, "pack_factor": str(m.pack.factor) if m.pack_id else None,
                "packs": pack_list(m.material),
                "qty_with_waste": str(q2(m.qty_with_waste)), "price": price_str(m.price),
                "stock": str(sum((st.qty for st in m.material.stocks.all()), ZERO).normalize()),
                "currency": m.currency, "amount": str(q2(amt)),
            })
        for s in estimate.services.all():
            amt = s.amount
            b_bag.add(amt, s.currency)
            b_conv += conv(amt, s.currency, order.date)
            b_rows.append({
                "id": s.id, "operation": s.operation_id, "operation_name": s.operation.name,
                "employee": s.employee_id, "employee_name": s.employee.full_name if s.employee_id else None,
                "department": s.operation.department.name, "unit": s.operation.get_unit_display(),
                "qty": str(s.qty), "rate": str(q2(s.rate)), "currency": s.currency, "amount": str(q2(amt)),
            })

    # C — moliyadan biriktirilgan xarajatlar (yagona manba)
    c_rows, c_bag, c_conv = [], MoneyBag(), ZERO
    for t in order.transactions.all():
        if t.direction != Transaction.Direction.OUT or (t.category_id and not t.category.affects_profit):
            continue
        if t.kind == Transaction.Kind.SALARY and t.employee_id:
            continue  # xodimga to'lov — hisoblangan haq (D) to'lovi, xarajat sifatida qayta qo'shilmaydi
        c_bag.add(t.amount, t.currency)
        c_conv += t.order_amount or ZERO
        c_rows.append({
            "id": t.id, "date": t.date.isoformat(), "time": t.time.isoformat(),
            "name": t.description or (t.category.name if t.category else t.get_kind_display()),
            "currency": t.currency, "amount": str(q2(t.amount)),
        })

    # D — ish haqi ulushi (ishbay topshiriqlardan, so'mda)
    d_rows, d_bag, d_conv = [], MoneyBag(), ZERO
    pieces = [(task, p) for task in order.tasks.all() if not (task.job_id and task.job.techcard_id) for p in data.task_pieces(task)]
    for task, p in pieces:
        d_bag.add(p.amount, "UZS")
        d_conv += conv(p.amount, "UZS", p.date)
        d_rows.append({
            "id": p.id, "date": p.date.isoformat(), "time": p.time.isoformat(), "employee": p.employee.full_name, "source": "task",
            "operation": task.operation.name, "qty": str(p.qty), "rate": str(q2(p.rate)), "currency": "UZS", "amount": str(q2(p.amount)),
        })
    crews = {}  # sotilgandan keyin yozilgan tarif haqi (montaj ...)
    for p in data.tariff_pieces(order):
        d_bag.add(p.amount, "UZS")
        d_conv += conv(p.amount, "UZS", p.date)
        crew = crews.setdefault(p.note.split(":")[0] if p.note else "Tarif", {"people": [], "amount": ZERO, "rate": p.rate, "kv": ZERO})
        crew["people"].append(p.employee.full_name)
        crew["amount"] += p.amount
        crew["kv"] += p.qty  # har komandaning o'z kv'i (Oyna ustalari — ОЙНА kv)
        d_rows.append({"id": p.id, "date": p.date.isoformat(), "time": p.time.isoformat(), "employee": p.employee.full_name, "source": "tariff",
                       "operation": p.note.split(":")[0] if p.note else "Tarif", "qty": str(p.qty), "rate": str(q2(p.rate)),
                       "currency": "UZS", "amount": str(q2(p.amount))})
    if estimate:
        for p in data.estimate_pieces(estimate):
            d_rows.append({
                "id": p.id, "date": p.date.isoformat(), "time": p.time.isoformat(), "employee": p.employee.full_name, "source": "estimate",
                "operation": p.estimate_service.operation.name, "qty": str(p.qty), "rate": str(q2(p.rate)),
                "currency": "UZS", "amount": str(q2(p.amount)),
            })

    # P — pozitsiyalardagi tovar/mahsulot tannarxi (1 birlik tannarxi manbasi tartibi):
    #   jo'natilgani — sotuvdagi haqiqiy tannarx;
    #   qolgani — ombordagi o'rtacha tannarx → texkartaning rejaviy tannarxi → oxirgi xarid narxi → kartochkadagi xarid narxi;
    #   hech biri yo'q va smeta bor (texkartasiz, o'lchamli buyurtma) — tannarx smetada (A–C bloklar):
    #   qatorga sotuv summasi ulushida taqsimlab ko'rsatiladi, jamiga qayta qo'shilmaydi.
    p_rows, p_bag, p_conv = [], MoneyBag(), ZERO
    from apps.production.services import prefetched_techcard
    from apps.sales.models import Sale

    def unit_cost(prod):
        stocks = [s for s in prod.stocks.all() if s.qty > 0]
        sq = sum((s.qty for s in stocks), ZERO)
        if sq:
            return sum((s.qty * s.avg_cost for s in stocks), ZERO) / sq, prod.currency, "o'rtacha tannarx"
        tc = prefetched_techcard(order, prod.id)  # faqat eski (texkartali zayavkasi bor) buyurtmalar
        c = data.techcard_cost(tc) if tc is not None else None
        if c is not None:
            return Decimal(c["total"]), c.get("currency", prod.currency), "texkarta"
        last = data.last_supply(prod)
        if last is not None:
            return Decimal(last.price), last.doc.currency, "oxirgi xarid narxi"
        if Decimal(prod.purchase_price or 0) > 0:
            return Decimal(prod.purchase_price), prod.currency, "xarid narxi"
        return None, prod.currency, None

    sale_items = list(order.sale_items.all())
    left = {}  # tovar bo'yicha sotilgan, hali pozitsiyaga taqsimlanmagan [miqdor, tannarx]
    for s in sale_items:
        if s.product_id and s.sale.status == Sale.Status.COMPLETED:
            r = left.setdefault(s.product_id, [ZERO, ZERO])
            r[0] += s.qty
            r[1] += s.cost_amount  # sotuv valyutasi = buyurtma valyutasi
    pending = []  # tannarxi smetadan olinadigan qatorlar
    for it in order.items.all():
        prod = it.product
        if not prod or not prod.is_stocked:
            continue
        pool = left.setdefault(prod.id, [ZERO, ZERO])
        sh_qty = min(pool[0], Decimal(it.qty))
        sh_cost = pool[1] * sh_qty / pool[0] if pool[0] else ZERO
        pool[0] -= sh_qty
        pool[1] -= sh_cost
        rest = max(ZERO, Decimal(it.qty) - sh_qty)
        unit, unit_cur, basis = (ZERO, cur, None) if not rest else unit_cost(prod)
        row = {"id": it.id, "name": prod.name, "unit": prod.get_unit_display(), "qty": str(it.qty),
               "shipped": str(sh_qty), "currency": cur, "in_total": True}
        if rest and unit is None and estimate is not None and not sh_qty:
            pending.append((row, Decimal(it.qty) * Decimal(it.price or 0)))
            p_rows.append(row)
            continue
        amount = sh_cost + conv(rest * (unit or ZERO), unit_cur, order.date)
        if sh_qty >= Decimal(it.qty):
            basis = "sotuv"
        elif sh_qty:
            basis = "aralash"
        p_bag.add(amount, cur)
        p_conv += amount
        row.update({"amount": str(q2(amount)), "unit_cost": str(q2(amount / Decimal(it.qty))) if Decimal(it.qty) else "0",
                    "basis": basis or "tannarx topilmadi"})
        p_rows.append(row)
    if pending:
        est_cost = real_a + b_conv + c_conv
        weight = sum((w for _, w in pending), ZERO)
        for row, w in pending:
            share = est_cost * (w / weight if weight else Decimal(1) / len(pending))
            row.update({"amount": str(q2(share)), "unit_cost": str(q2(share / Decimal(row["qty"]))) if Decimal(row["qty"]) else "0",
                        "basis": "smeta (A–C bloklar)", "in_total": False})

    # A+ — ishlab chiqarishda qo'shimcha sarflangan / buyurtmadan qo'lda berilgan materiallar (qaytarilgani ayirilib)
    x_rows, x_bag, x_conv = [], MoneyBag(), ZERO
    from apps.production.services import is_extra_move, prelink_cover
    from apps.warehouse.models import StockMove

    xm = {}
    for mv in data.moves(order):
        if mv.job_id and mv.job.techcard_id:
            continue  # texkarta topshirig'i — mahsulot tannarxida (P)
        sign = 1 if mv.type == StockMove.Type.OUT else -1
        if is_extra_move(mv):
            r = xm.setdefault(mv.material_id, {"material": mv.material, "name": mv.material.name, "unit": mv.material.get_unit_display(),
                                                "qty": ZERO, "amount": ZERO, "currency": mv.currency})
            r["qty"] += sign * mv.qty
            r["amount"] += sign * mv.qty * mv.price
    for mid, q in prelink_cover(order, data).items():  # smetada (A) hisoblangan qismi qayta qo'shilmaydi
        r = xm[mid]
        r["amount"] -= r["amount"] * q / r["qty"]
        r["qty"] -= q
    for mid, r in xm.items():
        if r["qty"] <= 0:
            continue
        amt = max(ZERO, r["amount"])
        real_bag.add(amt, r["currency"])
        real_x += conv(amt, r["currency"], order.date)
        unit = sale_unit_price(r["material"], order.client, r["currency"], order.date, data) if price_source == "sale" else None
        if unit:
            amt = r["qty"] * unit
        x_bag.add(amt, r["currency"])
        x_conv += conv(amt, r["currency"], order.date)
        x_rows.append({"id": mid, "name": r["name"], "unit": r["unit"], "qty": str(r["qty"].normalize()),
                       "currency": r["currency"], "amount": str(q2(amt))})

    markup = a_conv + x_conv - real_a - real_x  # sotuv narxi − tannarx: tovardan foyda
    total_bag = real_bag + b_bag + c_bag + d_bag + p_bag
    cost = real_a + real_x + b_conv + c_conv + d_conv + p_conv

    # Sotilgan buyurtma: material va tovarlar — ombordan haqiqatda chiqqani bo'yicha (reja bilan farqi alohida qator).
    # Ombor harakati umuman yo'q smeta materiali (hisobi yuritilmagan) smeta narxida qoladi.
    sold = [s for s in order.sales.all() if s.status == Sale.Status.COMPLETED]
    revenue, fact_diff = order.amount, ZERO
    if sold:
        revenue = sum((i.amount for s in sold for i in s.items.all()), ZERO) - sum((s.discount or ZERO for s in sold), ZERO)
        real, used, sold_qty, pos_qty = {}, set(), {}, {}
        moves = [m for m in data.moves(order) if not (m.job_id and m.job.techcard_id)]
        used.update(m.material_id for m in moves)
        moves += data.sale_moves(sold)
        for mv in moves:
            sign = 1 if mv.type == StockMove.Type.OUT else -1
            real[mv.material_id] = real.get(mv.material_id, ZERO) + sign * conv(mv.qty * mv.price, mv.currency, mv.date)
        for s in sold:
            for i in s.items.all():
                if i.product_id:
                    sold_qty[i.product_id] = sold_qty.get(i.product_id, ZERO) + i.qty
        for it in order.items.all():
            if it.product_id:
                pos_qty[it.product_id] = pos_qty.get(it.product_id, ZERO) + it.qty
        fact = sum((max(ZERO, v) for v in real.values()), ZERO)
        for m in (estimate.materials.all() if estimate else []):
            tracked = m.material_id in used or sold_qty.get(m.material_id, ZERO) > pos_qty.get(m.material_id, ZERO)
            if not tracked:
                fact += conv(a_cost(m), m.currency, order.date)
        fact_diff = fact - (real_a + real_x + p_conv)

    # "Ishlab chiqarish xizmati" tannarxi = ish jarayonlari (bosqichlar: bajarilgani haqiqiy, qolgani reja) + qo'shimcha xizmatlar
    # (smeta B) + montaj (komanda tanlangan bo'lsa; haq sotilganda yoziladi). Hech biri bo'lmasa — jami kv × kirim narxi.
    from apps.hr.services import planned_tariffs
    from apps.production.services import order_works
    from apps.sales.services import service_unit_cost

    def sold_unit(item, sale):
        try:
            return service_unit_cost(item, sale)
        except RateNotFound as e:
            warnings.append(str(e))
            return ZERO

    kv = order_kv(order, data.production_fields)["total"]
    norm_unit = extra_services = ZERO
    sold_services = [(i, s) for s in sold for i in s.items.all() if i.product_id and not i.product.is_stocked]
    made = [(i, s) for i, s in sold_services if i.product.system_code == "production_service"]
    if kv > 0 and made:
        norm_unit = sold_unit(*made[0])
    elif kv > 0:
        svc = data.service
        norm_unit = conv(svc.purchase_price, svc.currency, order.date) if svc else ZERO
    works, not_planned = order_works(order, data, plan=not sold)
    work_plan = sum((w["planned"] for w in works), ZERO)
    if sold:
        # ulush miqdorlari 0.001 gacha yaxlitlangan (10 / 3 = 3.333 ×3) — kv'ni 0.01 gacha qaytaramiz
        crew_rows = [{"name": n, "pending": False, **r, "kv": r["kv"].quantize(Decimal("0.01"))} for n, r in crews.items()]
        crew_plan = ZERO
    else:
        crew_rows = [{**r, "pending": True} for r in planned_tariffs(order, data)] if order.status != Order.Status.CANCELLED else []
        crew_plan = sum((r["amount"] for r in crew_rows), ZERO)
    plan_conv = conv(work_plan + crew_plan, "UZS", order.date) if work_plan + crew_plan else ZERO
    service_total = b_conv + d_conv + plan_conv
    norm_cost = ZERO if service_total else kv * norm_unit
    if sold:
        extra_services = sum((i.qty * sold_unit(i, s) for i, s in sold_services if i.product.system_code != "production_service"), ZERO)
    else:
        extra_services = sum((conv(i.qty * i.product.purchase_price, i.product.currency, order.date) for i in order.items.all()
                              if i.product_id and not i.product.is_stocked and i.product.system_code != "production_service"), ZERO)
    if plan_conv:
        total_bag.add(work_plan + crew_plan, "UZS")
    cost += plan_conv + fact_diff + norm_cost + extra_services
    if q2(fact_diff + norm_cost + extra_services):
        total_bag.add(fact_diff + norm_cost + extra_services, cur)
    profit = revenue - cost
    margin = (profit / revenue * 100) if revenue else ZERO
    try:
        rate = str(get_rate(order.date))
    except RateNotFound:
        rate = None

    return {
        "order": order.id,
        "estimate": {"id": estimate.id, "version": estimate.version, "note": estimate.note} if estimate else None,
        "versions": [{"id": e.id, "version": e.version, "is_active": e.is_active, "created_at": e.created_at}
                     for e in sorted(order.estimates.all(), key=lambda e: e.version)],
        "currency": cur,
        "rate": rate,
        "blocks": {
            "A": {"rows": a_rows, "total": a_bag.as_dict(), "converted": str(q2(a_conv))},
            "B": {"rows": b_rows, "total": b_bag.as_dict(), "converted": str(q2(b_conv))},
            "C": {"rows": c_rows, "total": c_bag.as_dict(), "converted": str(q2(c_conv))},
            "D": {"rows": d_rows, "total": d_bag.as_dict(), "converted": str(q2(d_conv))},
            "P": {"rows": p_rows, "total": p_bag.as_dict(), "converted": str(q2(p_conv))},
            "X": {"rows": x_rows, "total": x_bag.as_dict(), "converted": str(q2(x_conv))},
        },
        "price_source": price_source,
        "summary": {"materials": str(q2(a_conv + x_conv)), "markup": str(q2(markup)), "services": str(q2(b_conv)), "labor": str(q2(d_conv)),
                    "expenses": str(q2(c_conv)), "goods": str(q2(p_conv)),
                    "fact_diff": str(q2(fact_diff)), "service_norm": str(q2(norm_cost)),
                    "service_unit": str(q2(norm_unit)), "kv": f"{kv.normalize():f}", "other_services": str(q2(extra_services)),
                    "service_total": str(q2(service_total or norm_cost))},
        "works": [{**w, **{k: str(w[k]) for k in ("qty", "done")}, **{k: str(q2(w[k])) for k in ("rate", "fact", "planned", "amount")}}
                  for w in works],
        "not_planned": not_planned,
        "crews": [{**r, "kv": f"{r['kv'].normalize():f}", "rate": str(q2(r["rate"])), "amount": str(q2(r["amount"]))} for r in crew_rows],
        "sold_total": str(q2(revenue)) if sold else None,
        "total": total_bag.as_dict(),
        "cost": str(q2(cost)),
        "amount": str(q2(order.amount)),
        "profit": str(q2(profit)),
        "margin_pct": str(margin.quantize(Decimal("0.1"))),
        "warnings": sorted(set(warnings)),
    }


def orders_profit(orders, date_from, date_to, currency, state="all", losses=False):
    """Buyurtmalar foydasi: har bir buyurtma Smetadagi hisob bilan (order_costing), hisobot valyutasida.
    Sana: sotilgani — sotilgan kuni, sotilmagani — buyurtma sanasi. Sotilmagani — kutilayotgan foyda."""
    from django.db.models import Q

    from apps.sales.models import Sale

    sold_on = {}
    for oid, day, at in Sale.objects.filter(status=Sale.Status.COMPLETED, order__isnull=False).order_by("-pk").values_list("order_id", "date", "time"):
        sold_on[oid] = day, at  # bir nechta bo'lsa — birinchi sotuv
    in_period = [k for k, (d, _t) in sold_on.items() if date_from <= d <= date_to]
    qs = orders.exclude(status=Order.Status.CANCELLED)
    sold_q, open_q = Q(pk__in=in_period), Q(date__range=(date_from, date_to)) & ~Q(pk__in=list(sold_on))
    qs = qs.filter(sold_q if state == "sold" else open_q if state == "open" else sold_q | open_q)
    keys = ("amount", "materials", "service", "base_cost", "expenses", "cost", "profit")
    rows, warnings = [], set()
    totals = {g: dict.fromkeys(keys, ZERO) | {"count": 0} for g in ("sold", "open", "all")}
    for o, c in iter_costings(qs.select_related("client", "state")):
        s = {k: Decimal(v) for k, v in c["summary"].items()}
        day, at = sold_on.get(o.pk, (o.date, o.time))
        amount, cost, expenses = Decimal(c["sold_total"] or c["amount"]), Decimal(c["cost"]), s["expenses"]
        service = s["service_total"] + s["other_services"]
        profit = amount - cost
        if losses and profit >= 0:
            continue
        values = {"amount": amount, "service": service, "expenses": expenses, "base_cost": cost - expenses,
                  "materials": cost - expenses - service, "cost": cost, "profit": profit}
        warnings.update(c["warnings"])
        try:
            values = {k: convert(v, o.currency, currency, day) for k, v in values.items()}
        except RateNotFound as e:
            warnings.add(f"№{o.number}: {e}")
            continue
        sold = o.pk in sold_on
        for g in ("sold" if sold else "open", "all"):
            totals[g]["count"] += 1
            for k in keys:
                totals[g][k] += values[k]
        rows.append({"id": o.pk, "number": o.number, "date": day.isoformat(), "time": at.isoformat(), "client": o.client.name, "sold": sold,
                     "state": o.state_name, "state_kind": o.status, "currency": o.currency, "original_profit": str(q2(profit)),
                     "incomplete": c["not_planned"], **{k: str(q2(v)) for k, v in values.items()},
                     "margin_pct": str((profit / amount * 100).quantize(Decimal("0.1"))) if amount else None})
    rows.sort(key=lambda r: (r["date"], r["time"], r["number"]), reverse=True)
    out = {}
    for g, t in totals.items():
        out[g] = {"count": t["count"], **{k: str(q2(t[k])) for k in keys},
                  "margin_pct": str((t["profit"] / t["amount"] * 100).quantize(Decimal("0.1"))) if t["amount"] else None}
    return {"currency": currency, "rows": rows, "totals": out, "warnings": sorted(warnings)}


def order_cost_value(order: Order) -> Decimal:
    """Faqat tannarx summasi (buyurtma valyutasida) — dashboard uchun."""
    return Decimal(order_costing(order)["cost"])


@transaction.atomic
def new_estimate_version(order: Order, note="") -> Estimate:
    """Joriy faol smetadan nusxa olib yangi versiya yaratadi."""
    current = order.active_estimate
    version = (current.version + 1) if current else 1
    order.estimates.update(is_active=False)
    est = Estimate.objects.create(order=order, version=version, is_active=True, note=note)
    if current:
        for m in current.materials.all():
            EstimateMaterial.objects.create(
                estimate=est, material=m.material, qty=m.qty, waste_pct=m.waste_pct, price=m.price,
                price_basis=m.price_basis, pack_id=m.pack_id, pack_qty=m.pack_qty,  # tanlangan birlik ham ko'chadi
            )
        for s in current.services.all():
            EstimateService.objects.create(
                estimate=est, operation=s.operation, qty=s.qty, rate=s.rate, currency=s.currency
            )
    return est


def is_contract_field(f):
    """"Шартнома суммаси" maydonimi (buyurtma, son). "Shartnoma raqami / sanasi" kabi maydonlar summa emas."""
    name = f.name.lower()
    return (f.entity == "order" and f.type == "number" and not f.production
            and (f.key == "contract" or any(w in name for w in ("шартнома", "shartnoma", "договор", "contract")))
            and not any(w in name for w in ("рақам", "ракам", "raqam", "номер", "number", "№", "сана", "sana", "дата", "date",
                                            "муддат", "muddat", "срок")))


def contract_keys():
    """Shartnoma summasi yoziladigan maydon(lar) kaliti."""
    from apps.core.models import CustomField

    return [f.key for f in CustomField.objects.filter(entity="order", type="number") if is_contract_field(f)]


def has_contract_field():
    """Kompaniyada "Шартнома суммаси" maydoni bormi — bo'lsa buyurtma summasi faqat shundan olinadi."""
    from apps.core.models import CustomField

    return any(is_contract_field(f) for f in CustomField.objects.filter(entity="order", type="number"))


def contract_amount(extra):
    """Buyurtmaning shartnoma summasi; kiritilmagan yoki 0 bo'lsa — None."""
    from apps.core.models import CustomField

    if not extra:
        return None
    for f in CustomField.objects.filter(entity="order", type="number"):
        raw = extra.get(f.key)
        if raw in (None, "") or not is_contract_field(f):
            continue
        try:
            v = Decimal(str(raw).replace(" ", "").replace(",", "."))
            if v.is_finite() and v != 0:
                return v.quantize(Decimal("0.01")) if abs(v) < Decimal("1e15") else v
        except ArithmeticError:
            continue
    return None


def production_fields():
    """Buyurtmaning ishlab chiqarish (kv) maydonlari sozlamasi."""
    from apps.core.models import CustomField

    return list(CustomField.objects.filter(entity=CustomField.Entity.ORDER, production=True).select_related("process")
                .order_by("position", "id"))


def order_production_fields(order, all_fields=False, fields=None):
    """Buyurtmaning ishlab chiqarish kv maydonlari (qo'shimcha maydonlar, "production" belgili): [(CustomField, qty)].
    all_fields=True — bunday maydon umuman bo'lmasa None (hajm qo'lda kiritiladi).
    fields — oldindan o'qilgan production_fields() (ro'yxatlarda har buyurtmaga so'rov bo'lmasligi uchun)."""
    fields = production_fields() if fields is None else fields
    if all_fields and not fields:
        return None
    out = []
    for f in fields:
        raw = (order.extra or {}).get(f.key)
        try:
            q = Decimal(str(raw).replace(" ", "").replace(",", ".")) if raw not in (None, "") else ZERO
        except Exception:  # noqa: BLE001
            q = ZERO
        if q > 0 or all_fields:
            out.append((f, q))
    return out


def order_kv(order, fields=None):
    """Jami kv: buyurtmaning ishlab chiqarish kv maydonlari (ПВХ, ТЕРМО ...) yig'indisi.
    "Jami kv'ga qo'shilmaydi" belgili maydonlar (ОЙНА — deraza ichidagi qism) kirmaydi: montaj haqi ham shundan."""
    total = sum((q for f, q in (order_production_fields(order, fields=fields) or []) if f.in_total), ZERO)
    return {"total": total}


def tariff_kv(order, tariff, fields=None):
    """Tarif hisoblanadigan kv: tarifda maydon tanlangan bo'lsa (Oyna ustalari — ОЙНА, m²) shu maydon qiymati, aks holda jami kv.
    ОЙНА ishlab chiqarishga berilmaydi — oddiy son maydoni: kv yoziladi, xodim tanlanadi, sotilganda haq yoziladi."""
    fid = getattr(tariff, "kv_field_id", None)
    if not fid:
        return order_kv(order, fields)["total"]
    raw = (order.extra or {}).get(tariff.kv_field.key)
    try:
        q = Decimal(str(raw).replace(" ", "").replace(",", ".")) if raw not in (None, "") else ZERO
    except Exception:  # noqa: BLE001
        q = ZERO
    return max(q, ZERO)


def orders_for_user(user):
    """Foydalanuvchi ko'ra oladigan buyurtmalar (filial va "faqat o'ziniki" huquqi bilan)."""
    from apps.accounts.scope import visible_orders

    return visible_orders(user)


def file_rows(files, request):
    return [{"id": x.id, "name": x.name or x.file.name.rsplit("/", 1)[-1], "size": x.size,
             "url": request.build_absolute_uri(x.file.url), "created_at": x.created_at,
             "uploaded_by": x.uploaded_by.full_name if x.uploaded_by_id else None}
            for x in files.select_related("uploaded_by")]


def save_upload(request, **owner):
    """Yuklangan faylni tekshirib saqlash: owner — order=... yoki production_order=..."""
    from django.core.exceptions import ValidationError

    from .models import OrderFile

    f = request.FILES.get("file")
    if not f:
        raise ValidationError("Faylni tanlang")
    from apps.core.files import check_upload

    check_upload(f)
    return OrderFile.objects.create(file=f, name=f.name[:255], size=f.size, uploaded_by=request.user, **owner)
