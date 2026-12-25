"""Oylik vedomost: hisoblangan + KPI bonus − avans/ushlanma.

Maketdagi muammo: kartochkada "Jami 13 000 000", jadvalda "13 400 000".
Yechim — kartochkalar va jadval jami bitta funksiyadan (payroll) olinadi.
"""
from collections import defaultdict
from decimal import ROUND_DOWN, Decimal

from django.db import transaction
from django.db.models import Q, Sum

from apps.core.money import q2

from .models import Employee, KpiResult, KpiScale, PayrollAdjustment, PieceworkEntry, Timesheet

ZERO = Decimal("0")
CENT = Decimal("0.01")


def month_range(month):
    start = month.replace(day=1)
    end = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
    return start, end


def month_norm(month, week_days=None, holidays=None):
    """Oydagi ish kunlari soni: haftalik ish kunlari − shu kunlarga to'g'ri kelgan bayramlar (kalendardan)."""
    start, end = month_range(month)
    return work_days(start, end, week_days, holidays)


def work_days(start, end, week_days=None, holidays=None):
    """[start, end) oralig'idagi ish kunlari soni."""
    from datetime import timedelta

    if week_days is None or holidays is None:
        from apps.core.models import SystemSettings

        cfg = SystemSettings.load()
        week_days = cfg.week_days if week_days is None else week_days
        holidays = cfg.holidays if holidays is None else holidays
    once = {h["date"] for h in holidays if not h.get("yearly")}
    yearly = {h["date"][5:] for h in holidays if h.get("yearly")}
    days = (start + timedelta(days=i) for i in range((end - start).days))
    return sum(1 for d in days if d.isoweekday() in week_days and d.isoformat() not in once and d.isoformat()[5:] not in yearly)


def kpi_coefficient(own, by_department, common_scale):
    """Xodimning shaxsiy KPI'lari, bo'lmasa bo'lim KPI'lari koeffitsiyentlari o'rtachasi (shablonsiz KPI kirmaydi)."""
    results = [r for r in own if r.template_id] or by_department
    if not results:
        return None
    return sum((r.coefficient_by(common_scale) for r in results), ZERO) / len(results)


def payroll_works(employee, month):
    """Vedomostdagi "Bajarilgan ish" summasi nimalardan yig'ilgani: har bir yozuv va ish turi bo'yicha jami."""
    start, end = month_range(month)
    entries = list(
        PieceworkEntry.objects.filter(employee=employee, date__gte=start, date__lt=end)
        .select_related("task__operation", "task__order__client", "task__job__po_item", "task__job__order__client",
                        "task__job__production_order__client", "task__job__production_order__client_order__client",
                        "estimate_service__operation", "estimate_service__estimate__order__client", "order__client")
        .order_by("-date", "-time", "-id"))
    teams = {}  # komandaga bo'lingan haq (montaj ...): nechta xodim va umumiy summa
    for e in PieceworkEntry.objects.filter(sale__in={p.sale_id for p in entries if p.sale_id}):
        t = teams.setdefault((e.sale_id, e.order_id, e.tariff_field_id or e.note), {"people": 0, "qty": ZERO, "amount": ZERO})
        t["people"] += 1
        t["qty"] += e.qty
        t["amount"] += e.amount
    rows, groups = [], {}
    for p in entries:
        order = work = code = client = job = team = None
        unit = "m²"
        if p.task_id:
            kind, op, j = "task", p.task.operation, p.task.job
            name, unit, work = op.name, op.get_unit_display(), (j.po_item.name if j and j.po_item_id else None)
            po = j.production_order if j else None
            order = p.task.order or (j.order if j else None) or (po.client_order if po else None)
            job = j.pk if j else None
            if order is None and po is not None:
                code, client = po.code, (po.client.name if po.client_id else None)
        elif p.estimate_service_id:
            kind, op = "estimate", p.estimate_service.operation
            name, unit, order = op.name, op.get_unit_display(), p.estimate_service.estimate.order
        else:
            kind, order = ("tariff" if p.sale_id else "other"), p.order
            name = (p.note.split(":")[0] if p.note else "") or "Boshqa ish"
            t = teams.get((p.sale_id, p.order_id, p.tariff_field_id or p.note)) if p.sale_id else None
            if t and t["people"] > 1:
                team = {"people": t["people"], "qty": f"{t['qty'].quantize(Decimal('0.01')).normalize():f}", "amount": str(q2(t["amount"]))}
        if order is not None:
            code, client = f"№{order.number}", order.client.name
        rows.append({"id": p.pk, "date": p.date.isoformat(), "time": p.time.isoformat(), "kind": kind, "name": name, "work": work, "order": order.pk if order else None,
                     "job": job, "code": code, "client": client, "unit": unit, "qty": f"{p.qty.normalize():f}",
                     "rate": str(q2(p.rate)), "amount": str(q2(p.amount)), "team": team})
        g = groups.setdefault((kind, name, unit), {"kind": kind, "name": name, "unit": unit, "count": 0, "qty": ZERO, "amount": ZERO})
        g["count"] += 1
        g["qty"] += p.qty
        g["amount"] += p.amount
    total = sum((p.amount for p in entries), ZERO)
    return {"rows": rows, "total": str(q2(total)),
            "groups": [{**g, "qty": f"{g['qty'].normalize():f}", "amount": str(q2(g["amount"]))}
                       for g in sorted(groups.values(), key=lambda g: -g["amount"])]}


def auto_days(emp, start, end, week_days, holidays):
    """Tabel kiritilmagan oklad xodimi: oy boshidan (yoki ishga kirgan kundan) bugungacha ish kunlari."""
    from datetime import timedelta

    from django.utils import timezone

    if not emp.is_active:
        return 0  # ishdan ketgan kuni noma'lum — kunlar tabelda kiritiladi
    joined = emp.hired_at or timezone.localtime(emp.created_at).date()
    return work_days(max(start, joined), min(end, timezone.localdate() + timedelta(days=1)), week_days, holidays)


def payroll(month):
    """Oylik vedomost. Yopilgan oy — yopilgandagi holati (to'langan summa kassadan jonli olinadi)."""
    from apps.finance.models import Transaction

    from .models import MonthClose

    start, end = month_range(month)
    mc = MonthClose.objects.filter(month=start, closed=True).select_related("closed_by").first()
    if mc is None or not mc.snapshot.get("rows"):
        return payroll_live(month)
    paid = dict(Transaction.objects.filter(kind=Transaction.Kind.SALARY, date__gte=start, date__lt=end).order_by()
                .values_list("employee_id").annotate(s=Sum("amount")))
    rows, totals = [], dict.fromkeys(mc.snapshot["totals"], ZERO)
    for r in mc.snapshot["rows"]:
        live = q2(paid.get(r["employee"]) or ZERO)
        r = {**r, "net": str(q2(Decimal(r["net"]) + Decimal(r["paid"]) - live)), "paid": str(live)}
        for k in totals:
            totals[k] += Decimal(r[k])
        rows.append(r)
    return {**mc.snapshot, "rows": rows, "totals": {k: str(q2(v)) for k, v in totals.items()},
            "closed": {"at": mc.closed_at, "by": mc.closed_by.full_name if mc.closed_by else None}}


def payroll_live(month):
    """Hisoblangan = oklad qismi + bajarilgan ish.
      * Oklad / Oklad+plan: oklad × ishlangan kun / norma. Kun — tabeldan, kiritilmagan bo'lsa ish kunlari kalendaridan.
      * Ishbay: oklad ham, ish kuni ham hisobga olinmaydi.
      * Bajarilgan ish (bosqich miqdori × stavka, montaj tarifi ...) — tizimidan qat'i nazar kim bajargan bo'lsa shunga."""
    from apps.core.models import SystemSettings

    start, end = month_range(month)
    cfg = SystemSettings.load()
    default_norm = month_norm(start, cfg.week_days, cfg.holidays)
    rows = []
    totals = {"salary": ZERO, "piece": ZERO, "accrued": ZERO, "bonus": ZERO, "advance": ZERO, "deduction": ZERO, "paid": ZERO, "net": ZERO}
    # shu oyda ishlab, keyin ishdan ketgan xodimning haqi ham vedomostda qoladi
    worked = PieceworkEntry.objects.filter(date__gte=start, date__lt=end).values("employee_id")
    tabel = Timesheet.objects.filter(month=start).values("employee_id")
    # hamma xodim bo'yicha bittadan so'rov (har xodimga alohida emas)
    from apps.finance.models import Transaction

    def by_employee(qs, *keys):
        rows = qs.order_by().values_list("employee_id", *keys).annotate(s=Sum("amount"))
        return {(r[:-1] if keys else r[0]): r[-1] or ZERO for r in rows}

    pieces = by_employee(PieceworkEntry.objects.filter(date__gte=start, date__lt=end))
    # ish yozilgan kunlar (ishbay xodimga ma'lumot uchun: haqqiga ta'sir qilmaydi — haq bajarilgan ishdan)
    active_days = defaultdict(int)
    for eid, _d in PieceworkEntry.objects.filter(date__gte=start, date__lt=end).order_by().values_list("employee_id", "date").distinct():
        active_days[eid] += 1
    adjustments = by_employee(PayrollAdjustment.objects.filter(month=start), "kind")
    payments = by_employee(Transaction.objects.filter(kind=Transaction.Kind.SALARY, date__gte=start, date__lt=end))  # kassadan, so'mda
    sheets = {t.employee_id: t for t in Timesheet.objects.filter(month=start)}
    own_kpi, dep_kpi = {}, {}
    for r in KpiResult.objects.filter(month=start).select_related("template").prefetch_related("template__scale"):
        if r.employee_id:
            own_kpi.setdefault(r.employee_id, []).append(r)
        elif r.department_id and r.template_id:
            dep_kpi.setdefault(r.department_id, []).append(r)
    common_scale = list(KpiScale.objects.filter(template__isnull=True))
    for emp in Employee.objects.filter(Q(is_active=True) | Q(pk__in=worked) | Q(pk__in=tabel)).select_related("department"):
        piece = pieces.get(emp.id, ZERO)
        ts = None
        if emp.pay_system == Employee.PaySystem.PIECE:
            days = norm = None
            salary = ZERO
        else:
            ts = sheets.get(emp.id)
            days = ts.days_worked if ts else auto_days(emp, start, end, cfg.week_days, cfg.holidays)
            norm = ts.working_days if ts else default_norm
            salary = (emp.base_salary * days / norm) if norm else ZERO
        salary, piece = q2(salary), q2(piece)
        accrued = salary + piece

        res = own_kpi.get(emp.id, [])
        coef = kpi_coefficient(res, dep_kpi.get(emp.department_id, []), common_scale)
        kpis = [{"name": r.title, "plan": str(r.plan), "fact": str(r.fact), "unit": r.unit, "kind": r.kind,
                 "pct": str(r.achievement_pct),
                 "bonus_rate_pct": str(r.bonus_rate_pct) if r.bonus_rate_pct is not None else None,
                 "bonus": str(r.bonus_amount)} for r in res]
        bonus = emp.kpi_bonus_base * coef if coef is not None else ZERO
        bonus += sum((r.bonus_amount for r in res if r.rate_scale), ZERO)  # sotuv × foiz (shablonsiz KPI)
        for r, k in zip(res, kpis):  # ishlab chiqarish: ish haqi × (koeffitsiyent − 1); 1.1 → +10%, 0.9 → −10%
            if r.wage_coefficient is not None:
                part = q2(accrued * (r.wage_coefficient - 1))
                bonus += part
                k.update(coefficient=str(r.wage_coefficient), bonus=str(part))
        adj = {k: adjustments.get((emp.id, k), ZERO) for k in PayrollAdjustment.Kind.values}
        bonus += adj["bonus"]
        paid = payments.get(emp.id, ZERO)
        net = accrued + bonus - adj["advance"] - adj["deduction"] - paid
        row = {
            "employee": emp.id, "name": emp.full_name,
            "department": emp.department.name if emp.department else None,
            "pay_system": emp.pay_system, "pay_system_display": emp.get_pay_system_display(),
            "is_active": emp.is_active, "base_salary": str(emp.base_salary), "timesheet": ts.id if ts else None,
            "days": days, "norm": norm, "work_days": active_days.get(emp.id, 0), "salary": salary, "piece": piece, "accrued": q2(accrued), "kpi_coefficient": str(coef) if coef is not None else None, "kpi": kpis,
            "bonus": q2(bonus), "advance": q2(adj["advance"]), "deduction": q2(adj["deduction"]), "paid": q2(paid), "net": q2(net),
        }
        for k in totals:
            totals[k] += row[k]
        rows.append(row)
    for r in rows:
        for k in totals:
            r[k] = str(r[k])
    return {
        "month": start.isoformat(),
        "employees": len(rows),
        "rows": rows,
        "totals": {k: str(q2(v)) for k, v in totals.items()},
        "currency": "UZS",
    }


def employee_balance(employee, day):
    """Xodim bilan hisob (kassadan pul berishda ko'rinadi): shu oy va avvalgi oylar bo'yicha hisoblangan, ushlangan, to'langan.
    Qoldiq > 0 — xodimga qarzmiz, < 0 — ortiqcha (avans) berilgan. Hisob ish haqi tizimda yuritilgan oydan boshlanadi."""
    from datetime import timedelta

    month, start = day.replace(day=1), wages_start()
    keys = ("accrued", "bonus", "advance", "deduction", "paid", "net")
    cur, before = dict.fromkeys(keys, ZERO), ZERO
    m = min(start, month)
    while m <= month:
        row = next((r for r in payroll(m)["rows"] if r["employee"] == employee.id), None)
        if row:
            if m == month:
                cur = {k: Decimal(row[k]) for k in keys}
            else:
                before += Decimal(row["net"])
        m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
    return {"month": month.isoformat(), "before": str(q2(before)), **{k: str(q2(v)) for k, v in cur.items()},
            "balance": str(q2(before + cur["net"]))}


def wages_start():
    """Ish haqi hisoblash bo'yicha xarajat boshlanadigan sana — kompaniya tizimga kirgan oy boshi."""
    from django.utils import timezone

    from apps.core.models import Company
    from apps.core.tenancy import current_company_id

    c = Company.objects.filter(pk=current_company_id()).first()
    return timezone.localtime(c.created_at).date().replace(day=1) if c else timezone.localdate().replace(day=1)


def payroll_employee_ids():
    """Oyligi tizimda hisoblanadigan xodimlar — ularga to'lov yangi xarajat emas, hisoblangan haqning to'lovi."""
    ids = set(Employee.objects.exclude(pay_system=Employee.PaySystem.PIECE).filter(base_salary__gt=0).values_list("pk", flat=True))
    ids |= set(PieceworkEntry.objects.values_list("employee_id", flat=True))
    ids |= set(KpiResult.objects.filter(employee__isnull=False).values_list("employee_id", flat=True))
    ids |= set(PayrollAdjustment.objects.filter(kind=PayrollAdjustment.Kind.BONUS).values_list("employee_id", flat=True))
    return ids


def wage_expense(date_from, date_to):
    """Davrda hisoblangan oklad + KPI va mukofot − ushlanma (so'm). Bajarilgan ish haqi bu yerda emas — u buyurtma
    tannarxida. To'liq bo'lmagan oy ish kunlari ulushida olinadi."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.core.models import SystemSettings

    cfg = SystemSettings.load()
    today = timezone.localdate()
    date_from, stop = max(date_from, wages_start()), min(date_to, today)
    total, m = ZERO, date_from.replace(day=1)
    while m <= stop:
        start, end = month_range(m)
        t = payroll(start)["totals"]
        value = Decimal(t["salary"]) + Decimal(t["bonus"]) - Decimal(t["deduction"])
        upto = min(end, today + timedelta(days=1))
        whole = work_days(start, upto, cfg.week_days, cfg.holidays)
        part = work_days(max(start, date_from), min(upto, stop + timedelta(days=1)), cfg.week_days, cfg.holidays)
        total += value * part / whole if whole else value
        m = end
    return q2(total)


@transaction.atomic
def accrue_order_tariffs(order, sale, fields=None):
    """Buyurtma sotilganda: umumiy summa = kv × tarif, "Xodimlar" maydonidagi xodimlarga teng taqsimlanadi.
    kv — tarifning asosi: jami kv (Montaj) yoki bitta maydon (Oyna ustalari — ОЙНА kv).
    Qayta chaqirilsa (sotuvdan keyin komanda yoki kv o'zgardi) — farq bo'lsa qayta taqsimlanadi; yozilgan tarif narxi saqlanadi."""
    from apps.core.custom_fields import employee_ids
    from apps.core.models import FieldTariff
    from apps.orders.services import tariff_kv

    tariffs = FieldTariff.objects.filter(field__entity="order", field__type="employees").select_related("field", "kv_field")
    if fields is not None:
        tariffs = tariffs.filter(field__in=fields)
    n = 0
    for t in tariffs:
        tag = f"{t.field.name}: buyurtma №{order.number}"
        old = list(PieceworkEntry.objects.filter(order=order, sale=sale)
                   .filter(Q(tariff_field=t.field) | Q(tariff_field__isnull=True, note=tag)).order_by("id"))
        if not old and (not t.is_active or t.rate <= 0):
            continue
        rate = old[0].rate if old else t.rate
        kv = tariff_kv(order, t)
        found = {e.id: e for e in Employee.objects.filter(pk__in=employee_ids((order.extra or {}).get(t.field.key)))}
        emps = [found[x] for x in sorted(found)] if kv > 0 else []
        # ulushlar tiyinigacha aniq: yig'indisi har doim umumiy summaga teng
        total = (kv * rate).quantize(CENT)
        base = (total / len(emps)).quantize(CENT, rounding=ROUND_DOWN) if emps else ZERO
        extra = int((total - base * len(emps)) / CENT)
        want = {e.id: base + (CENT if k < extra else ZERO) for k, e in enumerate(emps)}
        if {p.employee_id: p.amount for p in old} == want and len(old) == len(want):
            continue
        for p in old:
            p.delete()
        for e in emps:
            p = PieceworkEntry.objects.create(employee=e, order=order, sale=sale, tariff_field=t.field, date=sale.date, time=sale.time,
                                              qty=(kv / len(emps)).quantize(Decimal("0.001")), rate=rate, note=tag)
            if p.amount != want[e.id]:  # miqdor yaxlitlangani summaga ta'sir qilmasin
                PieceworkEntry.objects.filter(pk=p.pk).update(amount=want[e.id])
            n += 1
    return n


def planned_tariffs(order, data):
    """Sotilmagan buyurtmada tanlangan komandalar (Montaj ...) haqi: [{name, people, kv, rate, amount}] — sotilganda yoziladi.
    Komanda tanlanmagan maydon ro'yxatda bo'lmaydi; tarif kiritilmagan bo'lsa rate = 0. data — CostingData."""
    from apps.core.custom_fields import employee_ids
    from apps.orders.services import tariff_kv

    out = []
    for f in data.crew_fields:
        ids = set(employee_ids((order.extra or {}).get(f.key)))
        people = [name for pk, name in data.employees if pk in ids] if ids else []
        if not people:
            continue
        t = getattr(f, "tariff", None)
        rate = t.rate if t is not None and t.is_active else ZERO
        kv = tariff_kv(order, t, data.production_fields)
        out.append({"name": f.name, "people": people, "kv": kv, "rate": rate, "amount": (kv * rate).quantize(CENT)})
    return out


def accrue_missing_tariffs(tariff):
    """Tarif birinchi marta kiritilganda: joriy va o'tgan oyda sotilgan, haqi yozilmay qolgan buyurtmalar ham hisoblanadi."""
    from datetime import timedelta

    from django.utils import timezone

    from apps.sales.models import Sale

    since = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)
    n = 0
    for sale in Sale.objects.filter(status="completed", order__isnull=False, date__gte=since).select_related("order"):
        tag = f"{tariff.field.name}: buyurtma №{sale.order.number}"
        if not PieceworkEntry.objects.filter(Q(tariff_field=tariff.field) | Q(note=tag), order=sale.order).exists():
            n += accrue_order_tariffs(sale.order, sale, fields=[tariff.field_id])
    return n
