"""Obuna hisob-kitobi: narx, chegirma, hisob-faktura va to'lovni qabul qilish (bitta joyda — webhook ham shu yerni chaqiradi)."""
import calendar
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.models import Company

from .models import Invoice

PERIODS = (1, 3, 6, 12)


def add_months(d, months):
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def discount_for(plan, months):
    return {3: plan.discount_3, 6: plan.discount_6, 12: plan.discount_12}.get(months, 0) if plan else 0


def quote(company, months, users=None, plan=None):
    """Necha oyga qancha: {plan, users, monthly_fee, discount_pct, amount}. Tarif bo'lmasa — None."""
    users = company.active_users if users is None else users
    plan = plan or company.effective_plan(users)
    if plan is None:
        return None
    fee = plan.monthly_fee(users)
    d = discount_for(plan, months)
    amount = (fee * months * (100 - d) / Decimal(100)).quantize(Decimal(1))
    return {"plan": plan, "users": users, "monthly_fee": fee, "discount_pct": d, "amount": amount, "months": months}


def next_period_start(company, today=None):
    """To'langan muddat davom etayotgan bo'lsa — uning oxiridan keyin, aks holda bugundan."""
    today = today or timezone.localdate()
    if company.status == Company.Status.ACTIVE and company.paid_until and company.paid_until >= today:
        return company.paid_until + timedelta(days=1)
    if company.status == Company.Status.TRIAL and company.trial_ends and company.trial_ends >= today:
        return company.trial_ends + timedelta(days=1)  # bepul oy kuymaydi
    return today


def _number():
    last = Invoice.objects.order_by("-id").values_list("id", flat=True).first() or 0
    return f"F-{last + 1:06d}"


@transaction.atomic
def create_invoice(company, months, user=None):
    if months not in PERIODS:
        raise ValueError("Davr 1, 3, 6 yoki 12 oy bo'lishi kerak")
    q = quote(company, months)
    if q is None:
        raise ValueError("Tarif topilmadi — platforma administratori bilan bog'laning")
    # bitta kompaniyada bitta ochiq hisob-faktura: eskisi bekor qilinadi
    Invoice.objects.filter(company=company, status=Invoice.Status.PENDING).update(status=Invoice.Status.CANCELLED)
    return Invoice.objects.create(
        number=_number(), company=company, plan=q["plan"], plan_name=q["plan"].name, months=months, users=q["users"],
        monthly_fee=q["monthly_fee"], discount_pct=q["discount_pct"], amount=q["amount"], created_by=user)


@transaction.atomic
def apply_payment(invoice, method, txn_id="", note=""):
    """To'lov tushdi: hisob-faktura to'langan, kompaniya obunasi uzaytiriladi. Takror chaqirilsa — o'zgarmaydi."""
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status == Invoice.Status.PAID:
        return inv
    # bekor qilingan hisob-faktura bo'yicha ham pul tushsa — qabul qilinadi (pul qaytib ketmasin)
    company = Company.objects.select_for_update().get(pk=inv.company_id)
    start = next_period_start(company)
    end = add_months(start, inv.months) - timedelta(days=1)
    company.paid_until = end
    company.status = Company.Status.ACTIVE
    company.save(update_fields=["paid_until", "status"])
    inv.status = Invoice.Status.PAID
    inv.method = method
    inv.provider_txn_id = txn_id or inv.provider_txn_id
    inv.period_start, inv.period_end = start, end
    inv.paid_at = timezone.now()
    if note:
        inv.note = "\n".join(x for x in [inv.note, note] if x)
    inv.save()
    return inv
