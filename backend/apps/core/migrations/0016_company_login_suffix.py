"""Firmaning login qo'shimchasi: xodim logini ism@firma (work1@romax). Mavjud firmalarga nomidan to'ldiriladi;
mavjud loginlar o'zgarmaydi."""
from django.db import migrations, models


def fill(apps, schema_editor):
    from apps.core.models import login_slug

    Company = apps.get_model("core", "Company")
    taken = set()
    for c in Company.objects.order_by("id"):
        base = login_slug(c.name) or "firma"
        s, n = base, 2
        while s in taken:
            s, n = f"{base}{n}", n + 1
        taken.add(s)
        c.login_suffix = s
        c.save(update_fields=["login_suffix"])


class Migration(migrations.Migration):
    dependencies = [("core", "0015_number_lock")]
    operations = [
        migrations.AddField("company", "login_suffix", models.CharField(
            "Login qo'shimchasi", max_length=40, unique=True, null=True, blank=True,
            help_text="Xodim logini: ism@shu (masalan work1@romax) — firmalar orasida chalkashmaydi")),
        migrations.RunPython(fill, migrations.RunPython.noop),
    ]
