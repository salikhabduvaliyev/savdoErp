"""AI yordamchi: kompaniya ulanishi (o'z Claude kaliti), suhbatlar, xabarlar va javob tayyorlash navbati."""
from django.conf import settings
from django.db import models

from apps.core.tenancy import TenantModel


class AiSettings(TenantModel):
    """Kompaniyaning AI ulanishi. Kalit shifrlangan holda saqlanadi va hech qachon to'liq qaytarilmaydi."""

    class Provider(models.TextChoices):
        ANTHROPIC = "anthropic", "Claude (Anthropic)"
        GOOGLE = "google", "Gemini (Google)"

    enabled = models.BooleanField(default=False)
    provider = models.CharField(max_length=20, choices=Provider.choices, default=Provider.ANTHROPIC)
    api_key = models.TextField(blank=True, default="")  # shifrlangan (apps.ai.secret)
    key_hint = models.CharField(max_length=20, blank=True, default="")  # sk-ant-…a4F2
    model = models.CharField(max_length=40, default="claude-opus-5-5")
    model_list = models.JSONField(default=list, blank=True, help_text="Gemini: kalit bilan ochiq modellar [{id, label}]")
    user_limit = models.PositiveIntegerField(default=0, help_text="Bitta xodimga oyiga savollar soni; 0 — cheklanmagan")
    retention_days = models.PositiveIntegerField(default=90)
    actions_enabled = models.BooleanField(default=True, help_text="AI amal taklif qila oladimi (har biri xodim tasdig'i bilan)")
    money_actions = models.BooleanField(default=True, help_text="Pul amallari: to'lov qabul qilish")
    checked_at = models.DateTimeField(null=True, blank=True)
    check_error = models.CharField(max_length=300, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company"], name="ai_settings_one_per_company")]


class AiConversation(TenantModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_conversations")
    title = models.CharField(max_length=120, blank=True, default="")
    page_context = models.JSONField(default=dict, blank=True)
    pinned = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ["-pinned", "-updated_at", "-id"]


class AiMessage(TenantModel):
    """Suhbat xabari API ko'rinishida (content — bloklar ro'yxati). role: user — savol, assistant — AI javobi,
    tool — vositalar natijasi (API'ga user sifatida yuboriladi)."""

    class Role(models.TextChoices):
        USER = "user", "Savol"
        ASSISTANT = "assistant", "Javob"
        TOOL = "tool", "Vosita natijasi"

    conversation = models.ForeignKey(AiConversation, on_delete=models.CASCADE, related_name="messages")
    run = models.ForeignKey("AiRun", null=True, blank=True, on_delete=models.SET_NULL, related_name="messages")
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.JSONField(default=list)
    text = models.TextField(blank=True, default="")  # ko'rsatish va qidirish uchun
    model = models.CharField(max_length=40, blank=True, default="")
    tokens_in = models.PositiveIntegerField(default=0)
    tokens_out = models.PositiveIntegerField(default=0)
    cache_read = models.PositiveIntegerField(default=0)
    cache_write = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=10, decimal_places=6, default=0)  # USD, taxminiy
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class AiRun(TenantModel):
    """Bitta savolga javob tayyorlash. Har qadam (model chaqiruvi + vositalar) alohida so'rovda bajariladi —
    uzoq ish bitta veb-so'rovni band qilmaydi va fon jarayoni kerak emas."""

    class Status(models.TextChoices):
        RUNNING = "running", "Tayyorlanmoqda"
        DONE = "done", "Tayyor"
        ERROR = "error", "Xato"
        CANCELLED = "cancelled", "To'xtatildi"

    conversation = models.ForeignKey(AiConversation, on_delete=models.CASCADE, related_name="runs")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING, db_index=True)
    steps = models.JSONField(default=list, blank=True)  # [{"tool", "label", "source", "page"}]
    tool_calls = models.PositiveSmallIntegerField(default=0)
    model_calls = models.PositiveSmallIntegerField(default=0)
    error = models.CharField(max_length=300, blank=True, default="")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)  # bitta qadam bir vaqtda bitta so'rovda

    class Meta:
        ordering = ["-id"]


class AiAction(TenantModel):
    """AI taklif qilgan amal (qoralama). O'zi hech narsa yozmaydi: xodim tasdiqlagach, saytning o'sha API'si
    o'sha xodim nomidan chaqiriladi (tekshiruv, kassa, qarz, tarix — formadagidek). Suhbat o'chsa ham audit uchun qoladi."""

    class Status(models.TextChoices):
        PENDING = "pending", "Tasdiq kutilmoqda"
        DONE = "done", "Bajarildi"
        CANCELLED = "cancelled", "Bekor qilindi"
        EXPIRED = "expired", "Eskirdi"
        ERROR = "error", "Xato"

    conversation = models.ForeignKey(AiConversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="actions")
    run = models.ForeignKey(AiRun, on_delete=models.SET_NULL, null=True, blank=True, related_name="actions")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ai_actions")
    tool = models.CharField(max_length=40)
    params = models.JSONField(default=dict, blank=True)  # AI bergan qiymatlar
    preview = models.JSONField(default=dict, blank=True)  # kartadagi ko'rinish: sarlavha, qatorlar, natija
    calls = models.JSONField(default=list, blank=True)  # tasdiqdan keyin: [{"method", "path", "body"}]
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    title = models.CharField(max_length=200, blank=True, default="")
    amount = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True, default="")
    result = models.JSONField(default=dict, blank=True)  # {"entity", "id", "url", "label"}
    error = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    expires_at = models.DateTimeField()
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
