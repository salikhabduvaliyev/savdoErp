"""Har kuni (masalan PythonAnywhere scheduled task): barcha kompaniyalar balansidan kunlik tarif narxini yechish.
Shartmas — kompaniya tizimga kirganda ham o'zi hisoblanadi; bu buyruq kirmagan kompaniyalar holatini ham yangilab turadi."""
from django.core.management.base import BaseCommand

from apps.billing.services import settle
from apps.core.models import Company


class Command(BaseCommand):
    help = "Balansdan kunlik tarif narxini yechish"

    def handle(self, *args, **opts):
        n = 0
        for c in Company.objects.filter(status__in=[Company.Status.TRIAL, Company.Status.ACTIVE]):
            settle(c)
            n += 1
        self.stdout.write(f"{n} ta kompaniya hisoblandi")
