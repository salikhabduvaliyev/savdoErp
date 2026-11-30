"""Parolni terib ko'rishdan himoya (API kirish va /admin/ uchun bir xil).

15 daqiqada: bitta login + bitta IP — 5 ta, bitta login (hamma IP) — 30 ta, bitta IP (hamma login) — 100 ta xato urinish.
Chegaradan o'tilsa, to'g'ri parol ham vaqtincha qabul qilinmaydi. Yozuvlar bazada — server jarayonlari orasida umumiy.
"""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver
from django.utils import timezone

WINDOW = timedelta(minutes=15)
PER_LOGIN_IP, PER_LOGIN, PER_IP = 5, 30, 100


def client_ip(request):
    if request is None:
        return ""
    meta = request.META
    if not settings.DEBUG and meta.get("HTTP_X_FORWARDED_FOR"):
        # oxirgi qiymatni bizning proksi qo'shadi; oldingilarini mijoz o'zi yozishi mumkin
        return meta["HTTP_X_FORWARDED_FOR"].split(",")[-1].strip()[:64]
    return (meta.get("REMOTE_ADDR") or "")[:64]


def _key(username):
    return str(username or "").strip().lower()[:150]


def locked_minutes(username, request):
    """Kirish vaqtincha yopilgan bo'lsa — necha daqiqa qolgani, aks holda 0."""
    from .models import LoginFailure

    name, ip, now = _key(username), client_ip(request), timezone.now()
    recent = LoginFailure.objects.filter(created_at__gt=now - WINDOW)
    wait = 0
    for rows, limit in ((recent.filter(username=name, ip=ip), PER_LOGIN_IP), (recent.filter(username=name), PER_LOGIN),
                        (recent.filter(ip=ip) if ip else recent.none(), PER_IP)):
        # chegaradagi urinish oynadan chiqqanda ochiladi
        times = list(rows.order_by("-created_at").values_list("created_at", flat=True)[:limit])
        if len(times) >= limit:
            left = (times[-1] + WINDOW - now).total_seconds()
            wait = max(wait, int(left // 60) + 1)
    return wait


def clear_failures(username, request):
    """To'g'ri kirildi — shu kompyuterdagi xatolar hisobi tozalanadi."""
    from .models import LoginFailure

    LoginFailure.objects.filter(username=_key(username), ip=client_ip(request)).delete()


class LimitedBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if locked_minutes(username or kwargs.get("username"), request):
            raise PermissionDenied
        return super().authenticate(request, username=username, password=password, **kwargs)


@receiver(user_login_failed)
def _failed(sender, credentials, request=None, **kwargs):
    from .models import LoginFailure

    username = credentials.get("username")
    if locked_minutes(username, request):
        return  # yopiq paytdagi urinish muddatni uzaytirmaydi
    LoginFailure.objects.filter(created_at__lt=timezone.now() - timedelta(days=1)).delete()
    LoginFailure.objects.create(username=_key(username), ip=client_ip(request))


@receiver(user_logged_in)
def _ok(sender, request, user, **kwargs):
    clear_failures(user.get_username(), request)
