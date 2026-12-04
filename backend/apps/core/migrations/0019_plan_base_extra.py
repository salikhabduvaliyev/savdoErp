"""Tarif narxi: "foydalanuvchi boshiga" o'rniga "asosiy narx (N foydalanuvchigacha) + har bir qo'shimcha foydalanuvchi".

Eski tariflar: asosiy narx = eski narx × kamida foydalanuvchi, qo'shimcha = eski narx (oylik to'lov o'zgarmaydi).
Tarif umuman bo'lmasa — foydalanuvchi 2026-12-04 da bergan uchta tarif yaratiladi.
"""
from decimal import Decimal

from django.db import migrations, models

FEATURES = [
    "Buyurtma, smeta va savdo",
    "Ishlab chiqarish, ombor va xaridlar",
    "Moliya, KPI va oylik",
    "Filiallar, rollar va huquqlar",
    "O'rnatish va o'qitish integrator bilan",
]

DEFAULT_PLANS = [
    dict(name="Oddiy", tagline="Kichik jamoa — 3 foydalanuvchigacha", base_price=Decimal("449000"), included_users=3,
         extra_user_price=Decimal("0"), max_users=3, order=1, featured=False),
    dict(name="Standart", tagline="5 foydalanuvchi narxga kiradi, keyingi har biri +50 000", base_price=Decimal("499000"),
         included_users=5, extra_user_price=Decimal("50000"), max_users=10, order=2, featured=True),
    dict(name="Korporativ", tagline="10 foydalanuvchidan ko'p jamoa", base_price=Decimal("699000"), included_users=10,
         extra_user_price=Decimal("50000"), max_users=0, order=3, featured=False),
]


def forward(apps, schema_editor):
    Plan = apps.get_model("core", "Plan")
    for p in Plan.objects.all():
        p.base_price = p.price_per_user * max(1, p.min_users)
        p.included_users = max(1, p.min_users)
        p.extra_user_price = p.price_per_user
        p.save(update_fields=["base_price", "included_users", "extra_user_price"])


def seed(apps, schema_editor):
    Plan = apps.get_model("core", "Plan")
    if Plan.objects.exists():
        return
    for d in DEFAULT_PLANS:
        Plan.objects.create(features=FEATURES, **d)


class Migration(migrations.Migration):
    dependencies = [("core", "0018_plans")]

    operations = [
        migrations.AddField("plan", "base_price", models.DecimalField("Asosiy narx (so'm/oy)", max_digits=14, decimal_places=0, default=0)),
        migrations.AddField("plan", "included_users", models.PositiveIntegerField("Narxga kiradigan foydalanuvchilar", default=1)),
        migrations.AddField("plan", "extra_user_price", models.DecimalField("Har bir qo'shimcha foydalanuvchi (so'm/oy)", max_digits=14, decimal_places=0, default=0)),
        migrations.RunPython(forward, migrations.RunPython.noop),
        migrations.RemoveField("plan", "price_per_user"),
        migrations.RemoveField("plan", "min_users"),
        migrations.AlterModelOptions("plan", {"ordering": ["order", "base_price", "id"]}),
        migrations.AlterField("company", "plan", models.ForeignKey(
            blank=True, null=True, on_delete=models.deletion.SET_NULL, related_name="companies", to="core.plan",
            help_text="Bo'sh — avtomatik: faol foydalanuvchilar soniga mos eng arzon tarif")),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
