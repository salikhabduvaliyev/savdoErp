"""Huquqlar (accounts/access.py daraxti) + kompaniya konteksti + obuna tekshiruvi.

ViewSet'da:   module = "orders"            sahifa yoki qism kaliti (bir nechta: ("hr.kpi", "hr.give") — istalgani yetarli);
                                           "kalit:amal" — amal aniq ko'rsatilgan, masalan "orders.payments:create"
              read_also = ("orders",)      shu kalitlarni ko'ra oladigan ham o'qiy oladi (tanlash, bog'liq ma'lumot uchun)
              public_read = True           (ma'lumotnoma: o'qish kompaniyaning hamma xodimiga ochiq)
              action_perms = {"files": {"GET": "orders.files:view", "POST": "orders.files:create"},
                              "set_status": "orders.status:edit", "cancel": "edit", "pay": ("a:create", "b:create")}
api_view'da:  @permission_classes([module_perm("finance.pnl")])
Foydalanuvchi va rollar: CompanyAdmin — faqat kompaniya egasi va Direktor.
"""
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.core.tenancy import set_context

BRANCH_HEADER = "HTTP_X_BRANCH"


PENDING_TEXT = ("Kompaniyangiz arizasi ko'rib chiqilmoqda. Platforma administratori tasdiqlagach, "
                "shu login va parol bilan kirasiz.")


class SubscriptionExpired(APIException):
    status_code = 402
    default_detail = "Obuna muddati tugagan yoki kompaniya bloklangan. Administrator bilan bog'laning."
    default_code = "subscription_expired"


def _modules(value):
    if not value:
        return ()
    return (value,) if isinstance(value, str) else tuple(value)


def activate_tenant(request, read_only_ok=False):
    """Foydalanuvchi kompaniyasi va tanlangan filialni kontekstga o'rnatadi.
    read_only_ok — muddat tugaganda ham ruxsat (ma'lumot o'zgarmaydigan POST, masalan AI'ga savol)."""
    user = request.user
    if hasattr(user, "reset_access"):
        user.reset_access()  # huquqlar har so'rovda bazadagi roldan olinadi
    if not user or not user.is_authenticated or not user.company_id:
        set_context(None, None)
        from apps.core.audit import set_user

        set_user(None)
        return
    company = user.company
    if company.status == company.Status.BLOCKED:
        raise SubscriptionExpired("Kompaniya bloklangan. Platforma administratori bilan bog'laning.")
    if company.status == company.Status.PENDING:
        raise SubscriptionExpired(PENDING_TEXT)
    if company.read_only and request.method not in SAFE_METHODS and not read_only_ok:
        # muddat tugagan: ma'lumotlar ko'rinadi, lekin hech narsani o'zgartirib bo'lmaydi
        what = "Sinov muddati" if company.status == company.Status.TRIAL else "Obuna muddati"
        raise SubscriptionExpired(f"{what} tugagan. Ma'lumotlarni ko'rishingiz mumkin, amal bajarish uchun muddatni "
                                  "uzaytirish kerak — platforma administratori bilan bog'laning.")
    branch_id = None
    raw = request.META.get(BRANCH_HEADER)
    if raw and raw.isdigit():
        branch_id = int(raw)
        own = user.allowed_branch_ids()
        if own is not None and branch_id not in own:
            raise PermissionDenied("Bu filialga ruxsatingiz yo'q")
        from apps.core.models import Branch

        if not Branch.all_objects.filter(pk=branch_id, company_id=user.company_id).exists():
            branch_id = None
    else:
        own = user.allowed_branch_ids()
        if own:  # filiali cheklangan foydalanuvchi "hamma filial"ni ko'rmaydi — birinchi ruxsat etilgani
            branch_id = own[0]
    set_context(user.company_id, branch_id)
    request.branch_id = branch_id
    from apps.core.audit import set_user

    set_user(user)


def required_action(request, view):
    """Kerakli amal: "edit" yoki aniq "kalit:amal" (bir nechta bo'lsa — istalgani)."""
    action = getattr(view, "action", None)
    custom = (getattr(view, "action_perms", None) or {}).get(action)
    if isinstance(custom, dict):  # bitta manzilda o'qish va yozish
        custom = custom.get("GET" if request.method in SAFE_METHODS else request.method)
    if custom:
        return custom
    if request.method in SAFE_METHODS:
        return "view"
    if action == "create":
        return "create"
    if action == "destroy" or request.method == "DELETE":
        return "delete"
    return "edit"


def allowed(user, spec, act):
    """spec — "kalit" (amal: act) yoki "kalit:amal"; ro'yxat bo'lsa — istalgani yetarli."""
    for one in _modules(spec):
        key, _, own = one.partition(":")
        if user.can(key, own or act):
            return True
    return False


class ModulePermission(BasePermission):
    message = "Bu amal uchun huquqingiz yo'q"

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        activate_tenant(request, read_only_ok=getattr(view, "read_only_ok", False))
        modules = _modules(getattr(view, "module", None))
        if not modules:
            return True
        if not user.company_id:  # platforma admini biznes ma'lumotlariga kirmaydi
            return False
        act = required_action(request, view)
        if act == "view" and getattr(view, "public_read", False):
            return True
        if isinstance(act, tuple) or ":" in act:
            return allowed(user, act, "")
        if act == "view" and allowed(user, getattr(view, "read_also", ()), "view"):
            return True
        return allowed(user, modules, act)


def module_perm(module, public_read=False, action=None, read_also=()):
    class _Perm(ModulePermission):
        def has_permission(self, request, view):
            view.module = module
            view.public_read = public_read
            view.read_also = read_also
            if action:
                view.action_perms = {getattr(view, "action", None): action}
            return super().has_permission(request, view)

    _Perm.__name__ = f"ModulePermission_{module}"
    return _Perm


class CompanyAdmin(BasePermission):
    """Foydalanuvchilar va rollar: faqat kompaniya egasi va Direktor."""

    message = "Foydalanuvchi va rollarni faqat kompaniya egasi va Direktor boshqaradi"

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        activate_tenant(request)
        return request.user.is_company_admin


def user_of(request):
    """Huquqi tekshiriladigan foydalanuvchi; so'rovsiz (ichki hisob) — None: cheklanmaydi."""
    user = getattr(request, "user", None)
    return user if user is not None and user.is_authenticated and user.company_id else None


def sees(request, key, act="view"):
    """Javobda shu qismni ko'rsatish mumkinmi."""
    user = user_of(request)
    return user is None or user.can(key, act)


def need(request, spec, message=None):
    if not allowed(request.user, spec, "view"):
        raise PermissionDenied(message or ModulePermission.message)


NO_PROFIT = "Foyda va tannarxni ko'rish huquqingiz yo'q"


def can_see_profit(request, key="orders.profit"):
    return bool(request and request.user.can_view(key))


def require_profit(request, key="orders.profit"):
    if not can_see_profit(request, key):
        raise PermissionDenied(NO_PROFIT)


def _profit_keys(role):
    from .access import PROFIT_KEYS, normalize

    perms = normalize(role.permissions, role.own_department_only)
    return {k for k in PROFIT_KEYS if perms[k]["view"]}


def guard_profit_role(actor, role):
    """Foydani ko'rsatadigan rolni faqat shu foydani o'zi ko'ra oladigan odam bera oladi."""
    if role is not None and any(not actor.can_view(k) for k in _profit_keys(role)):
        raise PermissionDenied("Foydani ko'radigan rolni faqat rahbar biriktira oladi")


def guard_profit_account(actor, target):
    """Foydani ko'ra oladigan hisobni (rahbar) huquqi yo'q xodim o'zgartira olmaydi: login, parol, rol, bloklash."""
    from .access import PROFIT_KEYS

    if target is not None and target.is_owner and target.pk != actor.pk:
        raise PermissionDenied("Kompaniya egasining hisobini faqat o'zi o'zgartira oladi")
    if target is not None and target.pk and target.pk != actor.pk and any(
            target.can_view(k) and not actor.can_view(k) for k in PROFIT_KEYS):
        raise PermissionDenied("Rahbar hisobini faqat foydani ko'rish huquqi bor foydalanuvchi o'zgartira oladi")


class IsPlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        set_context(None, None)
        return bool(request.user and request.user.is_authenticated and request.user.is_platform_admin)


class TenantUser(BasePermission):
    """Kompaniya xodimi (modulsiz endpointlar uchun: me, lookup)."""

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        activate_tenant(request)
        return True
