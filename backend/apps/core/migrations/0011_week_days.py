from django.db import migrations, models

import apps.core.models


def from_norm(apps, schema_editor):
    """Boshlang'ich ish haftasi hozirgi normadan: 24–27 kun — 6 kunlik, 28+ — 7 kunlik, qolgani — 5 kunlik."""
    Settings = apps.get_model("core", "SystemSettings")
    Settings._base_manager.filter(working_days__gte=28).update(week_days=[1, 2, 3, 4, 5, 6, 7])
    Settings._base_manager.filter(working_days__gte=24, working_days__lt=28).update(week_days=[1, 2, 3, 4, 5, 6])


class Migration(migrations.Migration):
    dependencies = [("core", "0010_montaj_for_production_fields")]
    operations = [
        migrations.AlterField(
            model_name="systemsettings", name="working_days",
            field=models.PositiveSmallIntegerField(
                default=22, help_text="Eskirgan: norma endi week_days bo'yicha oyga qarab hisoblanadi")),
        migrations.AddField(
            model_name="systemsettings", name="week_days",
            field=models.JSONField(
                default=apps.core.models.default_week_days,
                help_text="Haftaning ish kunlari (1 — dushanba … 7 — yakshanba); oy normasi shundan hisoblanadi")),
        migrations.RunPython(from_norm, migrations.RunPython.noop),
    ]
