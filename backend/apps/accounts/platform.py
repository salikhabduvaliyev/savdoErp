"""Platforma admini: kompaniyalar, obuna muddatlari, bloklash, kompaniya foydalanuvchilari."""
import secrets
import string

from django.db.models import Count, Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.models import Company, Plan

from .permissions import IsPlatformAdmin


def clean_features(value):
    """Imkoniyatlar: qatorlar ro'yxati (bo'sh qatorlar tashlanadi)."""
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        raise serializers.ValidationError("Imkoniyatlar ro'yxat bo'lishi kerak")
    return [str(x).strip()[:160] for x in value if str(x).strip()][:30]


class PlanSerializer(serializers.ModelSerializer):
    companies_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Plan
        fields = ["id", "name", "tagline", "base_price", "included_users", "extra_user_price", "max_users", "features", "discount_3",
                  "discount_6", "discount_12", "featured", "is_public", "is_active", "order", "companies_count"]

    def validate_features(self, value):
        return clean_features(value)

    def validate(self, attrs):
        for k in ("discount_3", "discount_6", "discount_12"):
            if attrs.get(k, 0) > 90:
                raise serializers.ValidationError({k: "Chegirma 90% dan oshmasin"})
        if attrs.get("included_users") == 0:
            attrs["included_users"] = 1
        inc = attrs.get("included_users", getattr(self.instance, "included_users", 1))
        mx = attrs.get("max_users", getattr(self.instance, "max_users", 0))
        if mx and mx < inc:
            raise serializers.ValidationError({"max_users": "Chegara narxga kiradigan foydalanuvchilardan kam bo'lmasin"})
        return attrs

    def save(self, **kwargs):
        plan = super().save(**kwargs)
        if plan.featured:  # saytda faqat bitta "Ko'p tanlanadi"
            Plan.objects.exclude(pk=plan.pk).filter(featured=True).update(featured=False)
        return plan


class PlanViewSet(viewsets.ModelViewSet):
    """Tariflarni platforma admini yaratadi. Kompaniyada ishlatilgan tarif o'chirilmaydi — faolsizlantiriladi."""

    serializer_class = PlanSerializer
    permission_classes = [IsPlatformAdmin]
    pagination_class = None

    def get_queryset(self):
        return Plan.objects.annotate(companies_count=Count("companies"))

    def perform_destroy(self, instance):
        if instance.companies.exists():
            raise serializers.ValidationError("Bu tarif kompaniyalarga biriktirilgan — o'chirib bo'lmaydi. Faolsizlantiring.")
        instance.delete()


class PlatformCompanySerializer(serializers.ModelSerializer):
    users_count = serializers.IntegerField(read_only=True)
    active_users = serializers.SerializerMethodField()
    plan_name = serializers.SerializerMethodField()
    monthly_fee = serializers.SerializerMethodField()
    branches_count = serializers.SerializerMethodField()
    owner = serializers.SerializerMethodField()
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    access_until = serializers.DateField(read_only=True)
    days_left = serializers.IntegerField(read_only=True)
    is_accessible = serializers.BooleanField(read_only=True)
    seats = serializers.IntegerField(read_only=True)
    covered_until = serializers.SerializerMethodField()

    class Meta:
        model = Company
        fields = ["id", "name", "legal_name", "inn", "phone", "email", "director", "status", "status_display",
                  "trial_ends", "paid_until", "access_until", "days_left", "is_accessible", "max_users",
                  "plan", "plan_name", "active_users", "monthly_fee", "extra_users", "seats", "balance", "charged_through",
                  "covered_until", "next_change_on",
                  "platform_note", "created_at", "users_count", "branches_count", "owner"]
        read_only_fields = ["name", "legal_name", "inn", "phone", "email", "director", "created_at", "balance", "charged_through",
                            "next_change_on"]

    def get_covered_until(self, obj):
        from apps.billing.services import forecast_until

        return forecast_until(obj)

    def get_active_users(self, obj):
        n = getattr(obj, "active_count", None)
        return obj.active_users if n is None else n

    def get_plan_name(self, obj):
        plan = obj.effective_plan(self.get_active_users(obj))
        return None if plan is None else (plan.name if obj.plan_id else f"Avtomatik · {plan.name}")

    def get_monthly_fee(self, obj):
        fee = obj.monthly_fee(self.get_active_users(obj))
        return None if fee is None else int(fee)

    def update(self, instance, validated_data):
        # tarif almashtirilsa va chegara alohida berilmasa — alohida chegara olib tashlanadi: o'rinlar tarifdan
        # (narxga kiradigan + sotib olingan) va tarif cheklovi o'rin sotib olishda tekshiriladi. Eski tarif chegarasi qolib ketmasin.
        if "plan" in validated_data and validated_data["plan"] != instance.plan and "max_users" not in self.initial_data:
            validated_data["max_users"] = 0
        # admin muddatni qo'lda o'zgartirsa — balansdan yechish shu kundan keyin boshlanadi
        if "paid_until" in validated_data and validated_data["paid_until"] != instance.paid_until and validated_data["paid_until"]:
            validated_data["charged_through"] = validated_data["paid_until"]
            validated_data["settled_on"] = None
        if "trial_ends" in validated_data and instance.status == Company.Status.TRIAL and validated_data["trial_ends"]:
            validated_data["charged_through"] = validated_data["trial_ends"]
            validated_data["settled_on"] = None
        return super().update(instance, validated_data)

    def get_branches_count(self, obj):
        from apps.core.models import Branch

        return Branch.all_objects.filter(company=obj).count()

    def get_owner(self, obj):
        u = obj.users.filter(is_owner=True).first()
        return {"username": u.username, "full_name": u.full_name, "phone": u.phone, "last_login": u.last_login} if u else None


class PlatformCompanyViewSet(viewsets.ModelViewSet):
    serializer_class = PlatformCompanySerializer
    permission_classes = [IsPlatformAdmin]
    http_method_names = ["get", "patch", "post", "head", "options"]
    search_fields = ["name", "phone", "inn"]
    filterset_fields = ["status"]

    def get_queryset(self):
        return (Company.objects.select_related("plan")
                .annotate(users_count=Count("users", distinct=True),
                          active_count=Count("users", filter=Q(users__is_active=True), distinct=True)))

    def create(self, request, *args, **kwargs):
        raise serializers.ValidationError("Kompaniya ro'yxatdan o'tish sahifasi orqali yaratiladi")

    @action(detail=True, methods=["post"])
    def extend(self, request, pk=None):
        """Obunani uzaytirish: {days: 30} yoki {until: 'YYYY-MM-DD'} → status=active."""
        from apps.billing.services import grant_days

        c = self.get_object()
        if request.data.get("until"):
            grant_days(c, until=serializers.DateField().to_internal_value(request.data["until"]))
        else:
            grant_days(c, days=int(request.data.get("days", 30)))
        c.refresh_from_db()
        c.users_count = c.users.count()
        return Response(self.get_serializer(c).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Arizani tasdiqlash: kompaniya ochiladi, birinchi oy bepul, shu kundan boshlanadi."""
        c = self.get_object()
        if c.status != Company.Status.PENDING:
            raise serializers.ValidationError("Bu kompaniya ariza holatida emas")
        c.approve()
        c.users_count = c.users.count()
        return Response(self.get_serializer(c).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """Arizani rad etish: kompaniya bloklanadi (ma'lumot o'chirilmaydi), sabab izohga yoziladi."""
        c = self.get_object()
        if c.status != Company.Status.PENDING:
            raise serializers.ValidationError("Bu kompaniya ariza holatida emas")
        reason = (request.data.get("reason") or "").strip()
        c.status = Company.Status.BLOCKED
        c.platform_note = "\n".join(x for x in [c.platform_note, f"Ariza rad etildi: {reason}" if reason else "Ariza rad etildi"] if x)
        c.save(update_fields=["status", "platform_note"])
        c.users_count = c.users.count()
        return Response(self.get_serializer(c).data)

    @action(detail=True, methods=["get"])
    def users(self, request, pk=None):
        """Kompaniya foydalanuvchilari: login, joriy parol (shifrdan ochiladi), ism, rol, holat, oxirgi kirish."""
        from apps.core import audit

        from .models import User
        from .vault import unseal

        c = self.get_object()
        rows = []
        for u in User.objects.filter(company=c).select_related("role", "employee").order_by("-is_owner", "username"):
            rows.append({"id": u.id, "username": u.username, "full_name": u.full_name, "phone": u.phone,
                         "role": "Egasi (barcha huquqlar)" if u.is_owner else (u.role.name if u.role_id else None),
                         "is_owner": u.is_owner, "is_active": u.is_active, "last_login": u.last_login,
                         "date_joined": u.date_joined, "password": unseal(u.password_vault)})
        try:
            audit.log("passwords_viewed", c, {"Platforma admini": [None, request.user.username]})
        except Exception:  # noqa: BLE001 — audit ixtiyoriy
            pass
        return Response(rows)

    @action(detail=True, methods=["post"])
    def reset_password(self, request, pk=None):
        """Parolni tiklash: {user, password?} — berilmasa tasodifiy 10 belgili parol. Yangi parol bir marta qaytariladi."""
        from django.contrib.auth.password_validation import validate_password

        from apps.core import audit

        from .models import User

        c = self.get_object()
        u = User.objects.filter(company=c, pk=request.data.get("user")).first()
        if not u:
            raise serializers.ValidationError({"user": "Foydalanuvchi topilmadi"})
        pw = (request.data.get("password") or "").strip()
        if pw:
            validate_password(pw, u)
        else:
            alphabet = string.ascii_letters + string.digits
            pw = "".join(secrets.choice(alphabet) for _ in range(10))
        u.set_password(pw)
        u.save(update_fields=["password"])
        try:
            audit.log("password_reset", u, {"Platforma admini": [None, request.user.username]})
        except Exception:  # noqa: BLE001 — audit ixtiyoriy
            pass
        return Response({"username": u.username, "password": pw})
