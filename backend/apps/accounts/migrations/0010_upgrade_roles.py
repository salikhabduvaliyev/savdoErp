"""Mavjud rollar yangi huquqlar daraxtiga o'tkaziladi (accounts/access.py): imkoniyatlar saqlanadi.

Istisnolar:
  * "faqat o'ziga biriktirilgan ishlar" belgisi bor rol (ishchi) — Bo'lim ekrani, doirasi "Faqat o'ziniki";
  * boshlang'ich "Omborchi" roli (buyurtmalari faqat ko'rishda bo'lsa) — buyurtmaga material beradi, summa va qarzni ko'rmaydi.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    from apps.accounts import access

    Role = apps.get_model("accounts", "Role")
    for role in Role._base_manager.all():
        old = dict(role.permissions or {})
        if not access.OLD_KEYS & set(old):
            continue
        perms = access.normalize(old, role.own_department_only)
        orders = perms["orders"]
        if role.code == "storekeeper" and role.is_system and orders["view"] and not (orders["create"] or orders["edit"] or orders["delete"]):
            for key in access.section_keys("Buyurtmalar"):
                if key != "orders":
                    perms[key] = access.empty()
            perms["orders.materials"] = access.letters("ve")
            perms["counterparties.balance"] = access.empty()
        role.permissions = access.normalize(perms)
        role.own_department_only = False
        role.save(update_fields=["permissions", "own_department_only"])


class Migration(migrations.Migration):
    dependencies = [("accounts", "0009_role_tree")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
