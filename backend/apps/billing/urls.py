from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (CompanyInvoiceViewSet, PlatformInvoiceViewSet, change_plan, click_webhook, history, payme_webhook, platform_balance,
                    summary)

router = DefaultRouter()
router.register("invoices", CompanyInvoiceViewSet, basename="billing-invoice")
router.register("platform/invoices", PlatformInvoiceViewSet, basename="billing-platform-invoice")

urlpatterns = [
    path("", summary),
    path("plan/", change_plan),
    path("history/", history),
    path("platform/companies/<int:company_id>/balance/", platform_balance),
    path("payme/", payme_webhook),
    path("click/", click_webhook),
] + router.urls
