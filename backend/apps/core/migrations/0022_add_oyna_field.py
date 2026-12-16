"""Mavjud Akfa kompaniyalariga ОЙНА kv maydoni: ishlab chiqarishga tushadi, jami kv va montajga qo'shilmaydi.

Faqat buyurtmada ishlab chiqarish kv maydoni (ПВХ, ТЕРМО ...) bor kompaniyalarga; oyna maydoni bor bo'lsa — tegilmaydi.
"""
from django.db import migrations
from django.db.models import Max

GLASS_NAMES = {"ойна", "oyna", "оyna", "стекло", "shisha", "шиша"}


def add_glass(apps, schema_editor):
    CustomField = apps.get_model("core", "CustomField")
    company_ids = (CustomField.objects.filter(entity="order", production=True)
                   .values_list("company_id", flat=True).distinct())
    for cid in company_ids:
        fields = CustomField.objects.filter(company_id=cid, entity="order")
        if any(f.key == "oyna" or f.name.strip().lower() in GLASS_NAMES for f in fields):
            continue
        pos = fields.filter(production=True).aggregate(m=Max("position"))["m"] or 0
        CustomField.objects.create(company_id=cid, entity="order", key="oyna", name="ОЙНА", type="number", main=True,
                                   production=True, in_total=False, filterable=False, position=min(pos + 1, 32767))


class Migration(migrations.Migration):
    dependencies = [("core", "0021_customfield_in_total")]
    operations = [migrations.RunPython(add_glass, migrations.RunPython.noop)]
