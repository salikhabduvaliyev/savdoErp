"""Obuna: balans modeli (MoySklad kabi).

- Kompaniya tarifni o'zi tanlaydi va qo'shimcha foydalanuvchi o'rinlarini oldindan sotib oladi.
- To'lov balansga tushadi (darhol ishlaydi), har kuni kunlik narx yechiladi: oylik × 12 / 365.
- Bepul oy (yoki admin bergan muddat) tugaguncha yechilmaydi: charged_through shu kungacha.
- Tarifni oshirish (qimmatroq tarif yoki qo'shimcha o'rin) — faqat balans yangi oylik narxni qoplasa darhol; aks holda
  hisob-faktura yoziladi va pul tushishi bilan avtomatik qo'llanadi (sinov muddatida ham — o'rinlar to'lovsiz ochilmaydi).
  Pasaytirish — keyingi oyning 1-kunidan (to'langan narsa kuymaydi).
- Oldindan 3/6/12 oyga to'lansa chegirma bonus bo'lib tushadi: to'lanadi kamroq, balansga to'liq oylar narxi.
Yechish "dangasa": kompaniya har kuni birinchi so'rovida (activate_tenant) yoki to'lov tushganda hisoblanadi.
"""
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.core.models import Company, Plan

from .models import BalanceEntry, Invoice

PERIODS = (1, 3, 6, 12)
CENT = Decimal("0.01")


def discount_for(plan, months):
    return {3: plan.discount_3, 6: plan.discount_6, 12: plan.discount_12}.get(months, 0) if plan else 0


def daily_fee(monthly):
    return None if monthly is None else (Decimal(monthly) * 12 / 365).quantize(CENT, ROUND_HALF_UP)


def first_of_next_month(d):
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1)


class PaymentRequired(Exception):
    """Tarifni oshirish uchun balans yetmaydi: avval to'lov (hisob-faktura), keyin avtomatik qo'llanadi."""

    def __init__(self, plan, extra, monthly_fee, balance):
        self.plan, self.extra, self.monthly_fee, self.balance = plan, extra, monthly_fee, balance
        super().__init__(f"Balans yangi oylik to'lovni ({monthly_fee:,.0f} so'm) qoplamaydi — avval to'lov kerak".replace(",", " "))


def package(company, months, users=None, plan=None, extra=None):
    """Oldindan to'lov paketi: {months, discount_pct, amount (to'lanadi), credit (balansga), monthly_fee}.
    plan/extra berilsa — shu (yangi) tarif va o'rinlar narxida."""
    fee = company.monthly_fee(users, plan=plan, extra=extra)
    if fee is None:
        return None
    plan = plan or company.effective_plan(users)
    d = discount_for(plan, months)
    credit = Decimal(fee) * months
    amount = (credit * (100 - d) / 100).quantize(Decimal(1), ROUND_HALF_UP)
    return {"months": months, "discount_pct": d, "amount": amount, "credit": credit.quantize(Decimal(1)), "monthly_fee": fee, "plan": plan}


def forecast_until(company, fee=None):
    """Balans qaysi kungacha yetadi (yechilgan kun + balans / kunlik narx)."""
    fee = daily_fee(company.monthly_fee()) if fee is None else fee
    if company.charged_through is None:
        return None
    if not fee:
        return company.charged_through
    return company.charged_through + timedelta(days=int(company.balance // fee))


def _start_point(c):
    return c.paid_until if c.status == Company.Status.ACTIVE else c.trial_ends


def _apply_scheduled(c, day, users=0):
    if c.next_change_on and day >= c.next_change_on:
        c.plan_id = c.next_plan_id or c.plan_id
        if c.next_extra_users is not None:
            c.extra_users = c.next_extra_users
        plan = Plan.objects.filter(pk=c.plan_id).first()
        if plan and plan.extra_user_price and users > plan.included_users + c.extra_users:
            c.extra_users = users - plan.included_users  # o'rinlar faol loginlardan kam bo'lmasin (platforma qo'lda yoqqan bo'lsa ham)
        c.next_plan, c.next_extra_users, c.next_change_on = None, None, None


@transaction.atomic
def settle(company, today=None):
    """Kunlik yechish: oxirgi yechilgan kundan bugungacha, balans yetguncha. Holat va muddatni yangilaydi."""
    today = today or timezone.localdate()
    c = Company.objects.select_for_update(of=("self",)).select_related("plan").get(pk=company.pk)
    if c.status in (Company.Status.PENDING, Company.Status.BLOCKED):
        return c
    if c.charged_through is None:
        c.charged_through = _start_point(c) or today - timedelta(days=1)
    users = c.active_users
    run = None  # bir xil narxdagi ketma-ket kunlar bitta yozuv bo'ladi
    day = c.charged_through + timedelta(days=1)
    while day <= today:
        _apply_scheduled(c, day, users)
        if c.plan_id:
            c.plan = Plan.objects.get(pk=c.plan_id)
        fee = daily_fee(c.monthly_fee(users))
        if not fee or c.balance < fee:
            break
        c.balance -= fee
        c.charged_through = day
        if run and run["fee"] == fee and run["plan"] == c.effective_plan(users).name:
            run["days"] += 1
            run["to"] = day
        else:
            if run:
                _charge_entry(c, run)
            run = {"fee": fee, "days": 1, "from": day, "to": day, "plan": c.effective_plan(users).name}
        day += timedelta(days=1)
    if run:
        _charge_entry(c, run)
    if c.charged_through >= today and c.status == Company.Status.TRIAL and (not c.trial_ends or c.trial_ends < today):
        c.status = Company.Status.ACTIVE
    if c.status == Company.Status.ACTIVE:
        c.paid_until = forecast_until(c) if c.charged_through >= today else c.charged_through
    c.settled_on = today
    c.save()
    for f in ("balance", "charged_through", "status", "paid_until", "settled_on", "plan_id", "extra_users",
              "next_plan_id", "next_extra_users", "next_change_on"):
        setattr(company, f, getattr(c, f))
    return c


def _charge_entry(c, run):
    BalanceEntry.objects.create(
        company=c, kind=BalanceEntry.Kind.CHARGE, amount=-(run["fee"] * run["days"]), balance_after=c.balance,
        date_from=run["from"], date_to=run["to"], days=run["days"], plan_name=run["plan"],
        note=f"{run['days']} kun × {run['fee']:,.2f}".replace(",", " "))


def settle_if_due(company):
    """activate_tenant dan: kuniga bir marta."""
    today = timezone.localdate()
    if company.settled_on != today and company.status in (Company.Status.TRIAL, Company.Status.ACTIVE):
        settle(company, today)


@transaction.atomic
def credit(company, amount, kind, note="", invoice=None, method="", user=None):
    """Balansga pul qo'shish (to'lov, bonus, tuzatish) va darhol hisob-kitob — pul tushishi bilan ishlaydi."""
    today = timezone.localdate()
    c = settle(company, today)  # avval eski balans bilan
    c = Company.objects.select_for_update().get(pk=company.pk)
    if c.charged_through and c.charged_through < today - timedelta(days=1):
        c.charged_through = today - timedelta(days=1)  # faqat ko'rish rejimida o'tgan kunlar uchun yechilmaydi
    c.balance += Decimal(amount)
    c.settled_on = None
    c.save(update_fields=["balance", "settled_on", "charged_through"])
    BalanceEntry.objects.create(company=c, kind=kind, amount=Decimal(amount), balance_after=c.balance, invoice=invoice,
                                method=method, note=note[:300], created_by=user)
    return settle(company)


def _number():
    last = Invoice.objects.order_by("-id").values_list("id", flat=True).first() or 0
    return f"F-{last + 1:06d}"


@transaction.atomic
def create_invoice(company, months=None, amount=None, user=None, target_plan=None, target_extra=None):
    """Balansni to'ldirish uchun hisob-faktura: paket (1/3/6/12 oy) yoki ixtiyoriy summa. Ochiq eskisi bekor qilinadi.
    target_plan berilsa — tarifni oshirish to'lovi: paket yangi narxda, to'langach tarif va o'rinlar avtomatik qo'llanadi."""
    if amount is not None:
        amount = Decimal(amount).quantize(Decimal(1))
        if amount < 1000:
            raise ValueError("Summa kamida 1 000 so'm bo'lsin")
        plan = company.effective_plan()
        data = {"months": 0, "discount_pct": 0, "amount": amount, "credit": amount, "monthly_fee": company.monthly_fee() or 0, "plan": plan}
    else:
        if months not in PERIODS:
            raise ValueError("Davr 1, 3, 6 yoki 12 oy bo'lishi kerak")
        data = package(company, months, plan=target_plan, extra=target_extra if target_plan else None)
        if data is None:
            raise ValueError("Tarif topilmadi — tarifni tanlang yoki platforma administratori bilan bog'laning")
    Invoice.objects.filter(company=company, status=Invoice.Status.PENDING).update(status=Invoice.Status.CANCELLED)
    plan = data["plan"]
    return Invoice.objects.create(
        number=_number(), company=company, plan=plan, plan_name=plan.name if plan else "", months=data["months"],
        users=company.active_users, monthly_fee=data["monthly_fee"], discount_pct=data["discount_pct"],
        amount=data["amount"], credit=data["credit"], created_by=user,
        target_plan=target_plan, target_extra=target_extra if target_plan else None)


@transaction.atomic
def apply_payment(invoice, method, txn_id="", note="", user=None):
    """To'lov tushdi: hisob-faktura to'langan, summa balansga. Takror chaqirilsa — o'zgarmaydi (webhook qayta yuborsa ham)."""
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status == Invoice.Status.PAID:
        return inv
    was_pending = inv.status == Invoice.Status.PENDING
    # bekor qilingan hisob-faktura bo'yicha ham pul tushsa — qabul qilinadi (pul qaytib ketmasin)
    inv.status = Invoice.Status.PAID
    inv.method = method
    inv.provider_txn_id = txn_id or inv.provider_txn_id
    inv.paid_at = timezone.now()
    if note:
        inv.note = "\n".join(x for x in [inv.note, note] if x)
    inv.save()
    label = dict(Invoice.Method.choices).get(method, method)
    bonus = f", bonus {inv.discount_pct}%" if inv.discount_pct else ""
    credit(inv.company, inv.credit or inv.amount, BalanceEntry.Kind.TOPUP, note=f"{inv.number} · {label}{bonus}" + (f" · {txn_id}" if txn_id else ""),
           invoice=inv, method=method, user=user)
    if inv.target_plan_id and was_pending:  # tarifni oshirish to'lovi — endi qo'llanadi
        try:
            change_plan(inv.company, inv.target_plan, inv.target_extra or 0, paid=True)
        except ValueError as e:
            inv.note = "\n".join(x for x in [inv.note, f"Tarif qo'llanmadi: {e}"] if x)
            inv.save(update_fields=["note"])
    return inv


@transaction.atomic
def change_plan(company, plan, extra_users, today=None, paid=False):
    """Tarif va qo'shimcha o'rinlar. Arzonroq — keyingi oyning 1-kunidan (sinovda darhol); teng — darhol;
    qimmatroq — balans yangi oylik narxni qoplasa darhol, aks holda PaymentRequired (paid=True — to'lov tushgan, tekshirilmaydi).
    Qaytaradi: {"applied": "now"|"scheduled", "on": sana}."""
    today = today or timezone.localdate()
    c = Company.objects.select_for_update(of=("self",)).select_related("plan").get(pk=company.pk)
    users = c.active_users
    extra_users = 0 if plan.extra_user_price == 0 else max(0, int(extra_users or 0))
    if not plan.is_active or (not plan.is_public and plan.pk != c.plan_id):
        raise ValueError("Bu tarifni tanlab bo'lmaydi")
    seats = plan.included_users + extra_users
    if plan.max_users and seats > plan.max_users:
        raise ValueError(f"{plan.name} tarifida ko'pi bilan {plan.max_users} foydalanuvchi")
    if seats < users:
        raise ValueError(f"Hozir {users} ta faol foydalanuvchi bor — kamida {users} o'rin kerak. "
                         "Ortiqcha loginlarni bloklang yoki qo'shimcha o'rin qo'shing.")
    # platforma qo'ygan chegara: tarifdan olingan bo'lsa (eski tarif cheklovi) — yangi tarif o'z chegarasini beradi
    derived_cap = bool(c.max_users and c.plan_id and c.max_users == c.plan.max_users)
    if c.max_users and not derived_cap and seats > c.max_users:
        raise ValueError(f"Kompaniyangiz uchun chegara — {c.max_users} foydalanuvchi. Ko'proq kerak bo'lsa, platforma bilan bog'laning.")
    settle(c, today)  # avval bugungacha eski narx bilan
    c.refresh_from_db()
    old = c.monthly_fee(users)
    new = c.monthly_fee(users, plan=plan, extra=extra_users)
    # narx oshsa YOKI o'rinlar ko'paysa (teng narxda kattaroq tarif ham) — balans yangi oylik narxni qoplashi shart
    if not paid and (old is None or new > old or seats > c.seat_limit(users, scheduled=False)) and c.balance < new:
        raise PaymentRequired(plan, extra_users, new, c.balance)
    if c.plan_id is None or old is None or new >= old or c.status == Company.Status.TRIAL:
        if derived_cap:
            c.max_users = 0
        c.plan, c.extra_users = plan, extra_users
        c.next_plan, c.next_extra_users, c.next_change_on = None, None, None
        c.settled_on = None
        c.save()
        settle(c, today)
        result = {"applied": "now", "on": today}
    else:
        c.next_plan, c.next_extra_users, c.next_change_on = plan, extra_users, first_of_next_month(today)
        c.save(update_fields=["next_plan", "next_extra_users", "next_change_on"])
        result = {"applied": "scheduled", "on": c.next_change_on}
    for f in ("plan_id", "extra_users", "next_plan_id", "next_extra_users", "next_change_on", "balance", "paid_until", "status"):
        setattr(company, f, getattr(Company.objects.get(pk=c.pk), f))
    return result


def cancel_scheduled(company):
    Company.objects.filter(pk=company.pk).update(next_plan=None, next_extra_users=None, next_change_on=None)


def grant_days(company, days=None, until=None):
    """Platforma admini bepul kun beradi: yechish shu kunlarga suriladi (balansga tegmaydi)."""
    today = timezone.localdate()
    c = Company.objects.select_for_update().get(pk=company.pk)
    base = max(c.charged_through or today, today)
    c.charged_through = until if until else base + timedelta(days=days)
    c.status = Company.Status.ACTIVE
    c.paid_until = c.charged_through
    c.settled_on = None
    c.save()
    return settle(c)
