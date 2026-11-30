"""Yangi "Foyda va tannarx" huquqi: mavjud Direktor roliga beriladi, qolgan rollarda yopiq (kalit yo'q = ruxsat yo'q)."""
from django.db import migrations


def forwards(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    for role in Role.objects.filter(code="director"):
        perms = dict(role.permissions or {})
        if "profit" not in perms:
            perms["profit"] = {"view": True, "create": False, "edit": False, "delete": False, "post": False, "scope": "all"}
            role.permissions = perms
            role.save(update_fields=["permissions"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0007_login_failure")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
