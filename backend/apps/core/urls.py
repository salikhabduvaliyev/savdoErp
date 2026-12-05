from django.urls import path
from rest_framework.routers import DefaultRouter

from .report_export import export_table
from .views import (AuditLogViewSet, BranchViewSet, CurrencyDefViewSet, CustomFieldViewSet, ExchangeRateViewSet, FieldTariffViewSet,
                    company, meta, public_info, public_mobile_app, public_plans, system_settings, work_schedule)

router = DefaultRouter()
router.register("rates", ExchangeRateViewSet, basename="rate")
router.register("currencies", CurrencyDefViewSet, basename="currency")
router.register("branches", BranchViewSet, basename="branch")
router.register("audit", AuditLogViewSet, basename="audit")
router.register("custom-fields", CustomFieldViewSet, basename="custom-field")
router.register("field-tariffs", FieldTariffViewSet, basename="field-tariff")

urlpatterns = [
    path("export/", export_table),
    path("work-schedule/", work_schedule),
    path("meta/", meta),
    path("public/", public_info),
    path("public/plans/", public_plans),
    path("public/mobile-app/", public_mobile_app),
    path("company/", company),
    path("settings/", system_settings),
] + router.urls
