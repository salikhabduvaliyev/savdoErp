"""Migratsiyalar uchun umumiy yordamchi."""


def fill_time_from_created(Model):
    """Mavjud yozuvlar soati — yaratilgan vaqtidan (mahalliy soat:daqiqa)."""
    from django.utils import timezone

    batch = []

    def flush():
        Model._base_manager.bulk_update(batch, ["time"], batch_size=300)
        batch.clear()

    for obj in Model._base_manager.only("id", "created_at").order_by("pk").iterator(chunk_size=1000):
        obj.time = timezone.localtime(obj.created_at).time().replace(second=0, microsecond=0)
        batch.append(obj)
        if len(batch) >= 1000:
            flush()
    flush()
