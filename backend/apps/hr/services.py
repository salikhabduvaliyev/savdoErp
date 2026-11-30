"""Oylik vedomost: hisoblangan + KPI bonus − avans/ushlanma.

Maketdagi muammo: kartochkada "Jami 13 000 000", jadvalda "13 400 000".
Yechim — kartochkalar va jadval jami bitta funksiyadan (payroll) olinadi.
"""
from decimal import Decimal

from django.db.models import Sum

from apps.core.money import q2

from .models import Employee, KpiResult, PayrollAdjustment, PieceworkEntry, Timesheet

ZERO = Decimal("0")


def month_range(month):
    start = month.replace(day=1)
    end = (start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1))
    return start, end


def month_norm(month, week_days=None, holidays=None):
    """Oydagi ish kunlari soni: haftalik ish kunlari − shu kunlarga to'g'ri kelgan bayramlar (kalendardan)."""
    from datetime import timedelta

    if week_days is None or holidays is None:
        from apps.core.models import SystemSettings

        cfg = SystemSettings.load()
        week_days = cfg.week_days if week_days is None else week_days
        holidays = cfg.holidays if holidays is None else holidays
    once = {h["date"] for h in holidays if not h.get("yearly")}
    yearly = {h["date"][5:] for h in holidays if h.get("yearly")}
    start, end = month_range(month)
    days = (start + timedelta(days=i) for i in range((end - start).days))
    return sum(1 for d in days if d.isoweekday() in week_days and d.isoformat() not in once and d.isoformat()[5:] not in yearly)


def employee_kpi_coefficient(employee, month):
    """Xodimning shaxsiy KPI'lari, bo'lmasa bo'lim KPI'lari koeffitsiyentlari o'rtachasi."""
    results = list(KpiResult.objects.filter(month=month, employee=employee, template__isnull=False).select_related("template"))
    if not results and employee.department_id:
        results = list(
            KpiResult.objects.filter(month=month, employee__isnull=True, department=employee.department_id,
                                     template__isnull=False).select_related("template")
        )
    if not results:
        return None
    return sum((r.coefficient for r in results), ZERO) / len(results)


def payroll(month):
    start, end = month_range(month)
    default_norm = month_norm(start)
    rows = []
    totals = {"accrued": ZERO, "bonus": ZERO, "advance": ZERO, "deduction": ZERO, "paid": ZERO, "net": ZERO}
    for emp in Employee.objects.filter(is_active=True).select_related("department"):
        ts = Timesheet.objects.filter(employee=emp, month=start).first()
        days = ts.days_worked if ts else 0
        norm = ts.working_days if ts else default_norm
        piece = PieceworkEntry.objects.filter(employee=emp, date__gte=start, date__lt=end).aggregate(s=Sum("amount"))["s"] or ZERO

        if emp.pay_system == Employee.PaySystem.PIECE:
            accrued = piece
        else:
            accrued = (emp.base_salary * days / norm) if norm else ZERO
            # tarif bo'yicha (montaj ...) — oklad xodimiga ham qo'shiladi
            accrued += PieceworkEntry.objects.filter(employee=emp, order__isnull=False, task__isnull=True, date__gte=start,
                                                     date__lt=end).aggregate(s=Sum("amount"))["s"] or ZERO

        coef = employee_kpi_coefficient(emp, start)
        res = list(KpiResult.objects.filter(month=start, employee=emp).select_related("template"))
        kpis = [{"name": r.title, "plan": str(r.plan), "fact": str(r.fact), "unit": r.template.unit if r.template_id else "so'm",
                 "pct": str(r.achievement_pct),
                 "bonus_rate_pct": str(r.bonus_rate_pct) if r.bonus_rate_pct is not None else None,
                 "bonus": str(r.bonus_amount)} for r in res]
        bonus = emp.kpi_bonus_base * coef if coef is not None else ZERO
        bonus += sum((r.bonus_amount for r in res if r.rate_scale), ZERO)  # sotuv × foiz (shablonsiz KPI)
        adj = {
            k: PayrollAdjustment.objects.filter(employee=emp, month=start, kind=k).aggregate(s=Sum("amount"))["s"] or ZERO
            for k in PayrollAdjustment.Kind.values
        }
        bonus += adj["bonus"]
        from apps.finance.models import Transaction

        paid = Transaction.objects.filter(kind=Transaction.Kind.SALARY, employee=emp, date__gte=start, date__lt=end) \
            .aggregate(s=Sum("amount"))["s"] or ZERO  # kassadan to'langan (so'mda yuritiladi)
        net = accrued + bonus - adj["advance"] - adj["deduction"] - paid
        row = {
            "employee": emp.id, "name": emp.full_name,
            "department": emp.department.name if emp.department else None,
            "pay_system": emp.pay_system, "pay_system_display": emp.get_pay_system_display(),
            "days": days, "norm": norm, "accrued": q2(accrued), "kpi_coefficient": str(coef) if coef is not None else None, "kpi": kpis,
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


def accrue_order_tariffs(order, sale):
    """Buyurtma sotilganda: tarifli "Xodimlar" maydonlaridagi xodimlarga tarif × jami kv (teng bo'lib)."""
    from apps.core.models import FieldTariff
    from apps.orders.services import order_kv

    kv = order_kv(order)["total"]
    if kv <= 0:
        return 0
    n = 0
    for t in FieldTariff.objects.filter(is_active=True, rate__gt=0, field__entity="order", field__type="employees").select_related("field"):
        raw = (order.extra or {}).get(t.field.key) or []
        ids = raw if isinstance(raw, list) else [raw]
        emps = list(Employee.objects.filter(pk__in=[int(x) for x in ids if str(x).isdigit()]))
        tag = f"{t.field.name}: buyurtma №{order.number}"
        if not emps or PieceworkEntry.objects.filter(order=order, note=tag).exists():
            continue
        share = (kv / len(emps)).quantize(Decimal("0.001"))
        for e in emps:
            PieceworkEntry.objects.create(employee=e, order=order, sale=sale, date=sale.date, qty=share, rate=t.rate, note=tag)
            n += 1
    return n
