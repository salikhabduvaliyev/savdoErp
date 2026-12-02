"""Xarajat moddasi "Soliqlar va yig'imlar" (MoySklad): foyda va zararda operatsion foydadan keyin alohida.
Nomi "Soliq..." / "Налог..." bo'lgan moddalar belgilanadi (sof foyda o'zgarmaydi, faqat qatori)."""
from django.db import migrations, models


def mark(apps, schema_editor):
    Cat = apps.get_model("finance", "ExpenseCategory")
    for c in Cat.objects.all():
        n = c.name.strip().lower()
        if n.startswith(("soliq", "налог", "солиқ")):
            c.is_tax = True
            c.save(update_fields=["is_tax"])


class Migration(migrations.Migration):
    dependencies = [("finance", "0010_entry_time")]
    operations = [
        migrations.AddField("expensecategory", "is_tax", models.BooleanField(
            "Soliqlar va yig'imlar", default=False,
            help_text="Foyda va zararda operatsion xarajat emas, «Soliqlar va yig'imlar» qatorida (MoySklad)")),
        migrations.RunPython(mark, migrations.RunPython.noop),
    ]
