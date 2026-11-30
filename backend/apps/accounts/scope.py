"""Ko'rish doirasi: rolda belgilangan "faqat o'ziniki / o'z bo'limi / o'z filiali / hammasi" — bazadagi filtr sifatida.

O'z yozuvlari har qanday doirada ko'rinadi. Bo'limi yoki filiali biriktirilmagan foydalanuvchiga "o'z bo'limi" va
"o'z filiali" — faqat o'ziniki degani (kengaytirilmaydi).
"""
from django.db.models import Q


def _people(user, fields, ids):
    q = Q(pk__in=[])
    for f in fields:
        q |= Q(**{f"{f}__in": ids})
    return q


def scope_q(user, key, fields, branch=None):
    """fields — hujjatdagi foydalanuvchi maydonlari ("manager", "created_by" ...), branch — filial maydoni."""
    scope = user.scope(key)
    if scope == "all":
        return Q()
    own = _people(user, fields, [user.pk])
    if scope == "department" and user.department_id:
        from .models import User

        team = User.objects.filter(company_id=user.company_id, department_id=user.department_id).values("pk")
        return own | _people(user, fields, team)
    if scope == "branch" and branch:
        ids = user.allowed_branch_ids() or [b for b in [getattr(getattr(user, "employee", None), "branch_id", None)] if b]
        return own | Q(**{f"{branch}__in": ids})
    return own


def visible_orders(user, qs=None):
    """Foydalanuvchi ko'ra oladigan buyurtmalar (doira + tanlangan filial); buyurtmalar yopiq bo'lsa — bo'sh."""
    from apps.core.tenancy import current_branch_id
    from apps.orders.models import Order

    qs = Order.objects.all() if qs is None else qs
    if not user.can_view("orders"):
        return qs.none()
    bid = current_branch_id()
    if bid:
        qs = qs.filter(branch_id=bid)
    return qs.filter(scope_q(user, "orders", ("manager", "operator", "created_by"), "branch"))


def visible_sales(user, qs=None):
    from apps.core.tenancy import current_branch_id
    from apps.sales.models import Sale

    qs = Sale.objects.all() if qs is None else qs
    if not user.can_view("sales"):
        return qs.none()
    bid = current_branch_id()
    if bid:
        qs = qs.filter(branch_id=bid)
    return qs.filter(scope_q(user, "sales", ("seller", "created_by"), "branch"))


def visible_transactions(user, qs=None):
    """To'lovlar sahifasi: doira, filial va ruxsat etilgan kassalar."""
    from apps.core.tenancy import current_branch_id
    from apps.finance.models import Transaction

    qs = Transaction.objects.all() if qs is None else qs
    if not user.can_view("finance.payments"):
        return qs.none()
    bid = current_branch_id()
    if bid:
        qs = qs.filter(Q(account__branch_id=bid) | Q(account__branch__isnull=True))
    ids = user.account_ids()
    if ids is not None:
        qs = qs.filter(account_id__in=ids)
    return qs.filter(scope_q(user, "finance.payments", ("created_by",), "account__branch"))
