"""Obuna to'lovlari: kompaniya platformaga to'laydigan hisob-fakturalar (tenant emas — platforma darajasida)."""
from django.conf import settings
from django.db import models


class Invoice(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "To'lov kutilmoqda"
        PAID = "paid", "To'langan"
        CANCELLED = "cancelled", "Bekor qilingan"

    class Method(models.TextChoices):
        BANK = "bank", "Bank o'tkazmasi"
        PAYME = "payme", "Payme"
        CLICK = "click", "Click"
        MANUAL = "manual", "Qo'lda (platforma admini)"

    number = models.CharField(max_length=20, unique=True)
    company = models.ForeignKey("core.Company", on_delete=models.CASCADE, related_name="invoices")
    plan = models.ForeignKey("core.Plan", null=True, blank=True, on_delete=models.SET_NULL, related_name="invoices")
    plan_name = models.CharField(max_length=60, blank=True)
    months = models.PositiveSmallIntegerField(default=1)
    users = models.PositiveIntegerField(default=0, help_text="Hisob-faktura yozilgan paytdagi faol foydalanuvchilar")
    monthly_fee = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    discount_pct = models.PositiveSmallIntegerField(default=0)
    amount = models.DecimalField("To'lanadigan summa (so'm)", max_digits=14, decimal_places=0, default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    method = models.CharField(max_length=10, choices=Method.choices, blank=True)
    provider_txn_id = models.CharField("To'lov tizimidagi tranzaksiya", max_length=100, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.number} · {self.company} · {self.amount}"
