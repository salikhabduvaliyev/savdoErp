"""Obuna va to'lov API.

Kompaniya (egasi yoki Direktor): /api/billing/ — tarif, narx hisobi, hisob-fakturalar, to'lov havolasi.
Muddati tugagan (faqat ko'rish rejimidagi) kompaniya ham shu yerda to'lay oladi — boshqa POST'lar yopiq bo'lsa ham.
Platforma admini: /api/billing/platform/invoices/ — barcha hisob-fakturalar, "to'landi" deb belgilash (bank o'tkazmasi).
"""
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.utils import timezone
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.accounts.permissions import IsPlatformAdmin
from apps.core.models import Company, Plan
from apps.core.tenancy import set_context

from . import services
from .models import BalanceEntry, Invoice
from .providers import PROVIDERS


class BillingAdmin(BasePermission):
    """Kompaniya egasi yoki Direktor. Muddat tugagan bo'lsa ham kiradi (to'lash uchun); ariza va bloklangan — yo'q."""

    message = "Tarif va to'lovni faqat kompaniya egasi va Direktor ko'radi"

    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated and u.company_id):
            return False
        set_context(u.company_id, None)
        if u.company.status in (Company.Status.PENDING, Company.Status.BLOCKED):
            return False
        return u.is_company_admin


def plan_dict(p, users, company=None):
    """Tarif kartasi: hozirgi faol foydalanuvchilar uchun kerakli qo'shimcha o'rin va oylik narx."""
    need = max(0, users - p.included_users)
    sells_extra = p.extra_user_price > 0
    fits = (not p.max_users or users <= p.max_users) and (sells_extra or need == 0)
    return {"id": p.id, "name": p.name, "tagline": p.tagline, "base_price": int(p.base_price), "included_users": p.included_users,
            "extra_user_price": int(p.extra_user_price), "max_users": p.max_users, "features": p.features,
            "discount_3": p.discount_3, "discount_6": p.discount_6, "discount_12": p.discount_12,
            "min_extra": need if sells_extra else 0,
            "max_extra": (max(0, p.max_users - p.included_users) if p.max_users else None) if sells_extra else 0,
            "fits": fits, "fee": int(p.base_price + (need if sells_extra else 0) * p.extra_user_price)}


class InvoiceSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    target_plan_name = serializers.CharField(source="target_plan.name", read_only=True, default=None)

    class Meta:
        model = Invoice
        fields = ["id", "number", "company", "company_name", "plan", "plan_name", "months", "users", "monthly_fee", "discount_pct",
                  "amount", "credit", "status", "status_display", "method", "method_display", "provider_txn_id", "note",
                  "created_at", "paid_at", "target_plan", "target_plan_name", "target_extra"]
        read_only_fields = fields


def money(x):
    return None if x is None else float(x)


def summary_data(c):
    users = c.active_users
    plan = c.effective_plan(users)
    fee = c.monthly_fee(users)
    day = services.daily_fee(fee)
    until = services.forecast_until(c, day)
    plans = list(Plan.objects.filter(Q(is_active=True, is_public=True) | Q(pk=c.plan_id)))
    best = Plan.best_for(users, [p for p in plans if p.is_active and p.is_public])
    pending = Invoice.objects.filter(company=c, status=Invoice.Status.PENDING).first()
    nxt = None
    if c.next_change_on:
        np = c.next_plan or c.plan
        nxt = {"plan": np.id if np else None, "plan_name": np.name if np else "", "extra_users": c.next_extra_users,
               "on": c.next_change_on, "fee": money(c.monthly_fee(users, plan=np, extra=c.next_extra_users)) if np else None}
    return {
        "company": c.name, "status": c.status, "status_display": c.get_status_display(), "access_until": c.access_until,
        "days_left": c.days_left, "is_accessible": c.is_accessible, "read_only": c.read_only, "trial_ends": c.trial_ends,
        "auto": not c.plan_id, "active_users": users, "extra_users": c.extra_users if c.plan_id else plan.extra_users(users) if plan else 0,
        "billable_extra": (c.billable_extra(users) if c.plan_id else (plan.extra_users(users) if plan else 0)),
        "seats": c.seats, "user_limit": c.user_limit,
        "plan": plan_dict(plan, users) if plan else None,
        "monthly_fee": money(fee), "daily_fee": money(day), "balance": money(c.balance),
        "charged_through": c.charged_through, "covered_until": until,
        "covered_days": (until - timezone.localdate()).days if until else None,
        "scheduled": nxt, "best_plan": best.id if best else None,
        "packages": [{"months": q["months"], "discount_pct": q["discount_pct"], "amount": int(q["amount"]), "credit": int(q["credit"])}
                     for q in (services.package(c, m, users) for m in services.PERIODS) if q],
        "plans": [plan_dict(p, users) for p in plans],
        "providers": [{"code": p.code, "name": p.name, "enabled": p.enabled()} for p in PROVIDERS.values()],
        "pending": InvoiceSerializer(pending).data if pending else None,
        # tarifni oshirish to'lovi kutilmoqda — shu (yangi) tarif narxidagi 1/3/6/12 oylik paketlar
        "pending_packages": [{"months": q["months"], "discount_pct": q["discount_pct"], "amount": int(q["amount"]), "credit": int(q["credit"])}
                             for q in (services.package(c, m, users, plan=pending.target_plan, extra=pending.target_extra)
                                       for m in services.PERIODS) if q] if pending and pending.target_plan_id else [],
        "bank_details": settings.BILLING_BANK_DETAILS,
    }


@api_view(["GET"])
@permission_classes([BillingAdmin])
def summary(request):
    """Kompaniya tarifi: tarif va o'rinlar, balans va u qachongacha yetadi, to'ldirish paketlari, tariflar, to'lov usullari."""
    c = Company.objects.get(pk=request.user.company_id)
    c = services.settle(c)
    return Response(summary_data(Company.objects.select_related("plan", "next_plan").get(pk=c.pk)))


@api_view(["POST", "DELETE"])
@permission_classes([BillingAdmin])
def change_plan(request):
    """Tarifni tanlash: {plan, extra_users, months?}. Arzonroq — keyingi oyning 1-kunidan; qimmatroq — balans yetsa darhol,
    yetmasa hisob-faktura yoziladi (applied: "payment") va to'lov tushishi bilan avtomatik qo'llanadi. DELETE — rejani bekor qilish."""
    c = Company.objects.select_related("plan").get(pk=request.user.company_id)
    if request.method == "DELETE":
        services.cancel_scheduled(c)
        return Response(summary_data(Company.objects.select_related("plan").get(pk=c.pk)))
    plan = get_object_or_404(Plan, pk=request.data.get("plan"))
    try:
        res = services.change_plan(c, plan, request.data.get("extra_users", 0))
    except services.PaymentRequired as e:
        try:
            months = int(request.data.get("months") or 1)
            inv = services.create_invoice(c, months=months, user=request.user, target_plan=e.plan, target_extra=e.extra)
        except (TypeError, ValueError) as err:
            raise serializers.ValidationError(str(err)) from None
        res = {"applied": "payment", "invoice": InvoiceSerializer(inv).data}
    except (TypeError, ValueError) as e:
        raise serializers.ValidationError(str(e)) from None
    return Response({**res, "summary": summary_data(Company.objects.select_related("plan", "next_plan").get(pk=c.pk))})


def history_rows(company_id):
    """Balans tarixi: to'ldirish/bonus/tuzatish alohida, kunlik yechishlar oylar bo'yicha jamlangan."""
    rows, months = [], {}
    for e in BalanceEntry.objects.filter(company_id=company_id).order_by("-created_at", "-id")[:2000]:
        if e.kind != BalanceEntry.Kind.CHARGE:
            rows.append({"id": f"e{e.id}", "kind": e.kind, "kind_display": e.get_kind_display(), "date": e.created_at,
                         "amount": float(e.amount), "balance_after": float(e.balance_after), "note": e.note, "method": e.method})
            continue
        key = e.date_to.strftime("%Y-%m")
        m = months.get(key)
        if m is None:
            m = months[key] = {"id": f"m{key}", "kind": "charge", "kind_display": e.get_kind_display(), "date": e.created_at,
                               "month": key, "amount": 0.0, "days": 0, "plans": [], "balance_after": float(e.balance_after),
                               "date_from": e.date_from, "date_to": e.date_to}
            rows.append(m)
        m["amount"] += float(e.amount)
        m["days"] += e.days
        m["date_from"] = min(m["date_from"], e.date_from)
        if e.plan_name and e.plan_name not in m["plans"]:
            m["plans"].append(e.plan_name)
    return rows[:200]


@api_view(["GET"])
@permission_classes([BillingAdmin])
def history(request):
    return Response(history_rows(request.user.company_id))


class CompanyInvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [BillingAdmin]
    pagination_class = None

    def get_queryset(self):
        return Invoice.objects.filter(company_id=self.request.user.company_id).select_related("company")[:50]

    def get_object(self):
        return get_object_or_404(Invoice, company_id=self.request.user.company_id, pk=self.kwargs["pk"])

    def create(self, request):
        """Balansni to'ldirish faqat tarif paketi bilan: {months: 1|3|6|12} (chegirma bonus bilan). Ochiq eskisi bekor qilinadi.
        Ixtiyoriy summa yo'q — uni faqat platforma admini balansga qo'lda qo'shadi."""
        if request.data.get("amount") not in (None, ""):
            raise serializers.ValidationError("Balans faqat tarif paketi bilan to'ldiriladi")
        try:
            c = Company.objects.select_related("plan").get(pk=request.user.company_id)
            months = int(request.data.get("months", 1))
            # keep_target — tarifni oshirish to'lovining davrini almashtirish (maqsad tarif va o'rinlar saqlanadi)
            cur = Invoice.objects.filter(company=c, status=Invoice.Status.PENDING).exclude(target_plan=None).first()
            if request.data.get("keep_target") and cur:
                inv = services.create_invoice(c, months=months, user=request.user, target_plan=cur.target_plan, target_extra=cur.target_extra)
            else:
                inv = services.create_invoice(c, months=months, user=request.user)
        except (TypeError, ValueError) as e:
            raise serializers.ValidationError(str(e)) from None
        return Response(InvoiceSerializer(inv).data, status=201)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        inv = self.get_object()
        if inv.status != Invoice.Status.PENDING:
            raise serializers.ValidationError("Faqat to'lanmagan hisob-fakturani bekor qilish mumkin")
        inv.status = Invoice.Status.CANCELLED
        inv.save(update_fields=["status"])
        return Response(InvoiceSerializer(inv).data)

    @action(detail=True, methods=["post"])
    def checkout(self, request, pk=None):
        """To'lov sahifasi havolasi: {method: payme|click}. Tizim ulanmagan bo'lsa — tushunarli xato."""
        inv = self.get_object()
        if inv.status != Invoice.Status.PENDING:
            raise serializers.ValidationError("Bu hisob-faktura to'lov kutmayapti")
        p = PROVIDERS.get(request.data.get("method"))
        if not p:
            raise serializers.ValidationError("To'lov usulini tanlang")
        if not p.enabled():
            raise serializers.ValidationError(f"{p.name} orqali to'lov hali ulanmagan. Hozircha bank o'tkazmasi bilan to'lang.")
        return Response({"url": p.checkout_url(inv, request.build_absolute_uri("/company"))})


class PlatformInvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [IsPlatformAdmin]
    filterset_fields = ["company", "status"]
    search_fields = ["number", "company__name"]

    pagination_class = None

    def get_queryset(self):
        return Invoice.objects.select_related("company")

    def list(self, request, *args, **kwargs):
        qs = self.filter_queryset(self.get_queryset())[:300]  # oxirgi 300 ta — sahifalashsiz
        return Response(self.get_serializer(qs, many=True).data)

    @action(detail=True, methods=["post"])
    def mark_paid(self, request, pk=None):
        """Bank o'tkazmasi yoki naqd tushdi: {method: bank|manual, note}. Obuna avtomatik uzaytiriladi."""
        inv = self.get_object()
        method = request.data.get("method") or Invoice.Method.BANK
        if method not in (Invoice.Method.BANK, Invoice.Method.MANUAL):
            raise serializers.ValidationError("Qo'lda faqat bank o'tkazmasi yoki naqd belgilanadi")
        inv = services.apply_payment(inv, method, note=(request.data.get("note") or "").strip(), user=request.user)
        return Response(InvoiceSerializer(inv).data)


@api_view(["GET", "POST"])
@permission_classes([IsPlatformAdmin])
def platform_balance(request, company_id):
    """Platforma: kompaniya balansi tarixi (GET) va balansga qo'shish/ayirish (POST {amount, kind: topup|bonus|adjust, note})."""
    c = get_object_or_404(Company, pk=company_id)
    if request.method == "POST":
        try:
            amount = Decimal(str(request.data.get("amount")))
        except (InvalidOperation, TypeError):
            raise serializers.ValidationError({"amount": "Summani kiriting"}) from None
        kind = request.data.get("kind") or BalanceEntry.Kind.TOPUP
        if kind not in BalanceEntry.Kind.values or kind == BalanceEntry.Kind.CHARGE or not amount:
            raise serializers.ValidationError("Turi: to'ldirish, bonus yoki tuzatish; summa 0 bo'lmasin")
        if amount < 0 and kind != BalanceEntry.Kind.ADJUST:
            raise serializers.ValidationError("Ayirish faqat \"tuzatish\" bilan")
        services.credit(c, amount, kind, note=(request.data.get("note") or "").strip(),
                        method=Invoice.Method.MANUAL if kind == BalanceEntry.Kind.TOPUP else "", user=request.user)
        c.refresh_from_db()
    return Response({"balance": float(c.balance), "rows": history_rows(c.pk)})


@api_view(["POST"])
@permission_classes([])
def payme_webhook(request):
    """Payme Merchant API (JSON-RPC: CheckPerformTransaction, CreateTransaction, PerformTransaction ...).
    Kalitlar olingach yoziladi: Basic auth (PAYME_KEY) tekshiriladi, PerformTransaction'da services.apply_payment()."""
    return Response({"error": {"code": -32400, "message": "Payme hali ulanmagan"}}, status=200)


@api_view(["POST"])
@permission_classes([])
def click_webhook(request):
    """Click SHOP API (prepare / complete). Kalitlar olingach yoziladi: sign_string (CLICK_SECRET_KEY) tekshiriladi,
    complete bosqichida services.apply_payment()."""
    return Response({"error": -9, "error_note": "Click hali ulanmagan"})
