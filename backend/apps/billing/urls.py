from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import CompanyInvoiceViewSet, PlatformInvoiceViewSet, click_webhook, payme_webhook, summary

router = DefaultRouter()
router.register("invoices", CompanyInvoiceViewSet, basename="billing-invoice")
router.register("platform/invoices", PlatformInvoiceViewSet, basename="billing-platform-invoice")

urlpatterns = [
    path("", summary),
    path("payme/", payme_webhook),
    path("click/", click_webhook),
] + router.urls
