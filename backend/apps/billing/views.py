"""Obuna va to'lov API.

Kompaniya (egasi yoki Direktor): /api/billing/ — tarif, narx hisobi, hisob-fakturalar, to'lov havolasi.
Muddati tugagan (faqat ko'rish rejimidagi) kompaniya ham shu yerda to'lay oladi — boshqa POST'lar yopiq bo'lsa ham.
Platforma admini: /api/billing/platform/invoices/ — barcha hisob-fakturalar, "to'landi" deb belgilash (bank o'tkazmasi).
"""
from django.conf import settings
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
from .models import Invoice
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


def plan_dict(p, users):
    return {"id": p.id, "name": p.name, "tagline": p.tagline, "base_price": int(p.base_price), "included_users": p.included_users,
            "extra_user_price": int(p.extra_user_price), "max_users": p.max_users, "features": p.features,
            "discount_3": p.discount_3, "discount_6": p.discount_6, "discount_12": p.discount_12,
            "fits": p.fits(users), "fee": int(p.monthly_fee(users)), "extra_users": p.extra_users(users)}


class InvoiceSerializer(serializers.ModelSerializer):
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    method_display = serializers.CharField(source="get_method_display", read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)

    class Meta:
        model = Invoice
        fields = ["id", "number", "company", "company_name", "plan", "plan_name", "months", "users", "monthly_fee", "discount_pct",
                  "amount", "status", "status_display", "method", "method_display", "provider_txn_id", "period_start", "period_end",
                  "note", "created_at", "paid_at"]
        read_only_fields = fields


@api_view(["GET"])
@permission_classes([BillingAdmin])
def summary(request):
    """Kompaniya tarifi: joriy (yoki avtomatik) tarif, foydalanuvchilar, oylik to'lov, 1/3/6/12 oyga narx, to'lov usullari."""
    c = Company.objects.select_related("plan").get(pk=request.user.company_id)
    users = c.active_users
    plan = c.effective_plan(users)
    plans = list(Plan.objects.filter(Q(is_active=True, is_public=True) | Q(pk=c.plan_id)))
    best = Plan.best_for(users, [p for p in plans if p.is_active and p.is_public])
    pending = Invoice.objects.filter(company=c, status=Invoice.Status.PENDING).first()
    return Response({
        "company": c.name, "status": c.status, "status_display": c.get_status_display(), "access_until": c.access_until,
        "days_left": c.days_left, "is_accessible": c.is_accessible, "read_only": c.read_only,
        "auto": not c.plan_id, "active_users": users, "max_users": c.max_users,
        "plan": plan_dict(plan, users) if plan else None,
        "monthly_fee": int(plan.monthly_fee(users)) if plan else None,
        "best_plan": best.id if best else None,
        "next_period_start": services.next_period_start(c),
        "quotes": [{"months": q["months"], "discount_pct": q["discount_pct"], "amount": int(q["amount"])}
                   for q in (services.quote(c, m, users, plan) for m in services.PERIODS) if q],
        "plans": [plan_dict(p, users) for p in plans],
        "providers": [{"code": p.code, "name": p.name, "enabled": p.enabled()} for p in PROVIDERS.values()],
        "pending": InvoiceSerializer(pending).data if pending else None,
        "bank_details": settings.BILLING_BANK_DETAILS,
    })


class CompanyInvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [BillingAdmin]
    pagination_class = None

    def get_queryset(self):
        return Invoice.objects.filter(company_id=self.request.user.company_id).select_related("company")[:50]

    def get_object(self):
        return get_object_or_404(Invoice, company_id=self.request.user.company_id, pk=self.kwargs["pk"])

    def create(self, request):
        """Yangi hisob-faktura: {months: 1|3|6|12}. Ochiq eski hisob-faktura bekor qilinadi."""
        try:
            months = int(request.data.get("months", 1))
            inv = services.create_invoice(Company.objects.get(pk=request.user.company_id), months, request.user)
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
        inv = services.apply_payment(inv, method, note=(request.data.get("note") or "").strip())
        return Response(InvoiceSerializer(inv).data)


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
