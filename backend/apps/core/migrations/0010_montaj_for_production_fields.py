from django.db import migrations


def add_montaj(apps, schema_editor):
    """Ishlab chiqarish kv maydonlari (ПВХ, ТЕРМО ...) bor kompaniyalarga ixtiyoriy "Montaj komandasi" (xodimlar)."""
    CustomField = apps.get_model("core", "CustomField")
    companies = set(CustomField._base_manager.filter(entity="order", production=True).values_list("company_id", flat=True))
    for cid in companies:
        if not CustomField._base_manager.filter(company_id=cid, entity="order", type="employees").exists() and \
                not CustomField._base_manager.filter(company_id=cid, entity="order", key="montaj").exists():
            CustomField._base_manager.create(company_id=cid, entity="order", key="montaj", name="Montaj komandasi",
                                             type="employees", main=True, filterable=False, position=20)


class Migration(migrations.Migration):
    dependencies = [("core", "0009_alter_customfield_type_fieldtariff")]
    operations = [migrations.RunPython(add_montaj, migrations.RunPython.noop)]
