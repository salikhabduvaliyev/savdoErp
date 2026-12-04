from django.contrib import admin

from .models import Invoice


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("number", "company", "plan_name", "months", "amount", "status", "method", "created_at", "paid_at")
    list_filter = ("status", "method")
    search_fields = ("number", "company__name")
