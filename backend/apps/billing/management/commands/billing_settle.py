"""Eski kunlik vazifa (balansdan tarif narxini yechish). 2026-12-12 dan oylik to'lov olib tashlangan:
muddat faqat sinov (30 kun) va platforma admini uzaytirgan sana bilan belgilanadi. Serverda vazifa qolib ketgan
bo'lsa ham hech narsani o'zgartirmasin."""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "O'chirilgan: oylik to'lov yo'q, balansdan yechilmaydi"

    def handle(self, *args, **opts):
        self.stdout.write("Oylik to'lov o'chirilgan — hech narsa yechilmadi")
