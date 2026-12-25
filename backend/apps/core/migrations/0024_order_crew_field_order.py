"""Buyurtma maydonlari tartibi: ОЙНА, m² → Oyna ustalari → Montaj komandasi (sayt va mobil formada shu ketma-ketlik)."""
from django.db import migrations


def reorder(apps, schema_editor):
    CustomField = apps.get_model("core", "CustomField")
    for crew in CustomField.objects.filter(entity="order", key="oyna_ustalari"):
        glass = CustomField.objects.filter(company_id=crew.company_id, entity="order", key="oyna").first()
        if not glass:
            continue
        p = glass.position
        # boshqa komandalar (Montaj ...) oynadan keyin turadi
        CustomField.objects.filter(company_id=crew.company_id, entity="order", type="employees", main=True,
                                   position__lte=p).exclude(pk=crew.pk).update(position=min(p + 1, 32767))
        if crew.position != p:
            crew.position = p   # ОЙНА bilan bir pozitsiya — id bo'yicha undan keyin
            crew.save(update_fields=["position"])


class Migration(migrations.Migration):
    dependencies = [("core", "0023_fieldtariff_kv_field")]
    operations = [migrations.RunPython(reorder, migrations.RunPython.noop)]
