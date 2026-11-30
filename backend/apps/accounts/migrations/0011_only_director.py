"""Standart rol — faqat Direktor. Qolgan rollarni kompaniya o'zi yaratadi.

  * kompaniya egasi Administrator rolida bo'lsa — Direktor roliga o'tadi (egasi baribir hamma huquqqa ega);
  * hech kimga berilmagan va nomi o'zgartirilmagan eski standart rollar o'chiriladi;
  * xodimga berilgan yoki nomi o'zgartirilgan rol o'chmaydi — kompaniyaning o'z roliga aylanadi (xohlasa o'zi o'chiradi).
"""
from django.db import migrations

OLD = {
    "admin": "Administrator", "manager": "Menejer", "operator": "Sotuv operatori", "production_manager": "Ishlab chiqarish menejeri",
    "dept_head": "Bo'lim boshlig'i", "worker": "Ishchi", "storekeeper": "Omborchi", "accountant": "Hisobchi", "cashier": "Kassir",
}


def forwards(apps, schema_editor):
    from apps.accounts import access

    Role, User = apps.get_model("accounts", "Role"), apps.get_model("accounts", "User")
    Company = apps.get_model("core", "Company")
    for company in Company._base_manager.all():
        roles = Role._base_manager.filter(company_id=company.pk)
        director = roles.filter(code="director").first()
        if director is None:
            code, name, desc, perms = access.default_roles()[0]
            if roles.filter(name=name).exists():  # kompaniya shu nomda o'z rolini ochgan bo'lsa
                name = f"{name} (standart)"
            director = Role._base_manager.create(company_id=company.pk, code=code, name=name, description=desc, permissions=perms)
        if not director.is_system:
            director.is_system = True
            director.save(update_fields=["is_system"])
        User._base_manager.filter(company_id=company.pk, is_owner=True, role__code="admin").update(role=director)
        for role in roles.filter(is_system=True, code__in=OLD):
            if role.name != OLD[role.code] or User._base_manager.filter(role=role).exists() or role.extra_users.exists():
                role.is_system = False
                role.save(update_fields=["is_system"])
            else:
                role.delete()


class Migration(migrations.Migration):
    dependencies = [("accounts", "0010_upgrade_roles"), ("core", "0015_number_lock")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
