"""Tarif qaysi kv bo'yicha hisoblanadi (bo'sh — jami kv). Standart, ixtiyoriy (majburiy emas) maydonlar:
"ОЙНА, m²" — ishlab chiqarishga BERILMAYDI (oddiy son maydoni: kv yoziladi), va "Oyna ustalari" (xodimlar; buyurtma sotilganda
ularga ОЙНА kv × tarif yoziladi; tarif summasi 0 — rahbar Sozlamalar → Tariflar'da kiritadi).
Mavjud ОЙНА maydonlari ishlab chiqarishdan chiqariladi va "ОЙНА, m²" deb nomlanadi (avval kiritilgan qiymatlar saqlanadi).

Qaysi kompaniyalarga: ОЙНА maydoni bor kompaniyalar va sinov (trial) rejimidagi barcha kompaniyalar.
ОЙНА bor bo'lsa qayta yaratilmaydi; "Oyna ustalari" (yoki ОЙНА kv'iga bog'langan tarif) bor bo'lsa — tegilmaydi.
"""
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import Max

GLASS_NAMES = {"ойна", "oyna", "оyna", "стекло", "shisha", "шиша"}


def _is_glass(f):
    return f.type == "number" and (f.key == "oyna" or f.name.strip().lower().replace(", m²", "") in GLASS_NAMES)


def add_glass_crew(apps, schema_editor):
    Company = apps.get_model("core", "Company")
    CustomField = apps.get_model("core", "CustomField")
    FieldTariff = apps.get_model("core", "FieldTariff")
    with_glass = {f.company_id for f in CustomField.objects.filter(entity="order", type="number") if _is_glass(f)}
    trial = set(Company.objects.filter(status="trial").values_list("id", flat=True))
    for cid in sorted(with_glass | trial):
        fields = CustomField.objects.filter(company_id=cid, entity="order")
        glass = next((f for f in fields.filter(type="number") if _is_glass(f)), None)
        if glass is not None and (glass.production or glass.name.strip() == "ОЙНА"):
            glass.production, glass.process_id = False, None  # ishlab chiqarishga berilmaydi
            if glass.name.strip() == "ОЙНА":
                glass.name = "ОЙНА, m²"
            glass.save(update_fields=["production", "process", "name"])
        if glass is None:
            if fields.filter(key="oyna").exists():  # kalit band (boshqa turdagi maydon) — tegmaymiz
                continue
            pos = fields.filter(production=True).aggregate(m=Max("position"))["m"] or fields.aggregate(m=Max("position"))["m"] or 0
            glass = CustomField.objects.create(company_id=cid, entity="order", key="oyna", name="ОЙНА, m²", type="number", main=True,
                                               production=False, in_total=False, required=False, filterable=False,
                                               position=min(pos + 1, 32767))
        if fields.filter(key="oyna_ustalari").exists() or FieldTariff.objects.filter(company_id=cid, kv_field=glass).exists():
            continue
        pos = fields.aggregate(m=Max("position"))["m"] or 0
        crew = CustomField.objects.create(company_id=cid, entity="order", key="oyna_ustalari", name="Oyna ustalari", type="employees",
                                          main=True, required=False, filterable=False, position=min(pos + 1, 32767))
        FieldTariff.objects.create(company_id=cid, field=crew, kv_field=glass, rate=0, is_active=True)


class Migration(migrations.Migration):
    dependencies = [("core", "0022_add_oyna_field")]
    # Postgres: FK qo'shib, o'sha tranzaksiyada to'ldirsak "pending trigger events" xatosi — tranzaksiyasiz
    atomic = False

    operations = [
        migrations.AddField(
            model_name="fieldtariff",
            name="kv_field",
            field=models.ForeignKey(blank=True, help_text="Qaysi kv bo'yicha: bo'sh — jami kv; aks holda shu ishlab chiqarish maydoni (ОЙНА ...)",
                                    null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="core.customfield"),
        ),
        migrations.RunPython(add_glass_crew, migrations.RunPython.noop),
    ]
