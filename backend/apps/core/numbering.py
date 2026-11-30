"""Hujjat raqamlari takrorlanmasin: bir kompaniyada bir turdagi raqamni bir vaqtda faqat bitta so'rov oladi.

Qulf — NumberLock qatorini yangilash: PostgreSQL/MySQL'da qator, SQLite'da baza tranzaksiya oxirigacha band bo'ladi,
shuning uchun keyingi so'rov oldingisi saqlagan raqamni ko'radi.
"""
from contextlib import contextmanager
from functools import wraps

from django.db import transaction
from django.db.models import F

from .tenancy import current_company_id


def lock_numbers(kind, company_id=None):
    """Tranzaksiya ichida chaqiriladi."""
    from .models import NumberLock

    cid = company_id or current_company_id()
    if not cid:
        return
    rows = NumberLock.objects.filter(company_id=cid, kind=kind)
    if not rows.update(used=F("used") + 1):
        NumberLock.objects.get_or_create(company_id=cid, kind=kind)
        rows.update(used=F("used") + 1)


@contextmanager
def numbering(kind, company_id=None):
    with transaction.atomic():
        lock_numbers(kind, company_id)
        yield


def numbered(kind, attr="number"):
    """Model.save() uchun: raqami hali yo'q yozuv saqlanganda raqam olish va saqlash bitta qulf ichida."""

    def wrap(save):
        @wraps(save)
        def inner(self, *args, **kwargs):
            if getattr(self, attr):
                return save(self, *args, **kwargs)
            with numbering(kind, self.company_id):
                return save(self, *args, **kwargs)

        return inner

    return wrap
