from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.urls import include, path, re_path
from django.views.static import serve

from apps.core.files import protected_media


def spa_index(request, *args, **kwargs):
    """React ilovasi (frontend/dist/index.html) — /api va /admin dan boshqa barcha manzillar uchun."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        raise Http404("Frontend build topilmadi: frontend papkasida `npm run build` bajaring")
    resp = FileResponse(open(index, "rb"), content_type="text/html")
    resp["Cache-Control"] = "no-cache"  # yangi versiya darhol ko'rinsin
    return resp


def asset(request, path):
    """Build fayllari: nomida xesh bor, mazmuni o'zgarmaydi — brauzer qayta so'ramaydi."""
    resp = serve(request, path, document_root=settings.FRONTEND_DIST / "assets")
    resp["Cache-Control"] = "public, max-age=31536000, immutable"
    return resp


def download(request, name):
    """Mobil ilova (APK) saytdan yuklab olinadi: backend/downloads/ papkasidan (repoga kirmaydi — serverga alohida yuklanadi)."""
    f = settings.DOWNLOADS_DIR / name
    if not f.is_file():
        raise Http404("Fayl topilmadi")
    resp = FileResponse(open(f, "rb"), as_attachment=True, filename=name, content_type="application/vnd.android.package-archive")
    resp["Cache-Control"] = "no-cache"  # yangi versiya shu nom bilan almashtiriladi
    return resp


def app_link(request):
    """Doimiy qisqa manzil /app — eng oxirgi APK. Xodimlarga Telegramda shu yuboriladi; APK yo'q bo'lsa — bosh sahifa."""
    from apps.core.views import MOBILE_APK

    return redirect(f"/download/{MOBILE_APK}" if (settings.DOWNLOADS_DIR / MOBILE_APK).is_file() else "/")


urlpatterns = [
    re_path(r"^app/?$", app_link),
    re_path(r"^download/(?P<name>[\w.-]+\.apk)$", download),
    path("admin/", admin.site.urls),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/core/", include("apps.core.urls")),
    path("api/crm/", include("apps.crm.urls")),
    path("api/orders/", include("apps.orders.urls")),
    path("api/sales/", include("apps.sales.urls")),
    path("api/production/", include("apps.production.urls")),
    path("api/warehouse/", include("apps.warehouse.urls")),
    path("api/finance/", include("apps.finance.urls")),
    path("api/hr/", include("apps.hr.urls")),
    path("api/dashboard/", include("apps.dashboard.urls")),
    path("api/ai/", include("apps.ai.urls")),
]

# Yuklangan fayllar — faqat imzoli havola bilan. Veb-server orqali /media/ ni to'g'ridan-to'g'ri bermang (DEPLOY.md)
urlpatterns += [re_path(r"^media/(?P<path>.*)$", protected_media)]

# Frontend build mavjud bo'lsa — Django o'zi beradi (production / PythonAnywhere).
# PythonAnywhere'da /assets/ ni Web → Static files orqali berish tezroq (DEPLOY.md).
if settings.FRONTEND_DIST.exists():
    urlpatterns += [
        re_path(r"^assets/(?P<path>.*)$", asset),
        re_path(r"^(?P<path>favicon\.svg|favicon\.png|apple-touch-icon\.png|vite\.svg|robots\.txt)$", serve, {"document_root": settings.FRONTEND_DIST}),
        re_path(r"^guide-shots/(?P<path>[\w-]+\.(?:jpg|json))$", serve, {"document_root": settings.FRONTEND_DIST / "guide-shots"}),  # qo'llanma rasmlari
        re_path(r"^(?!api/|admin/|static/|assets/|media/|download/|guide-shots/).*$", spa_index),
    ]
