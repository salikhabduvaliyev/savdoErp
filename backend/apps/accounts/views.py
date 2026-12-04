from django.contrib.auth.password_validation import validate_password
from django.db.models import Count
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.core.models import Branch, Plan
from apps.finance.models import Account
from apps.core.tenancy import set_context

from .limits import clear_failures, locked_minutes
from . import access
from .models import Role, User
from .permissions import CompanyAdmin, SubscriptionExpired, TenantUser, activate_tenant, guard_profit_account, guard_profit_role
from .services import register_company


class RoleSerializer(serializers.ModelSerializer):
    users_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Role
        fields = ["id", "code", "name", "description", "permissions", "is_system", "users_count"]
        read_only_fields = ["code", "is_system"]

    def validate_name(self, value):
        value = value.strip()
        if Role.objects.filter(name=value).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError("Bunday nomli rol allaqachon bor — boshqa nom yozing")
        return value

    def validate_permissions(self, value):
        new = access.normalize({k: v for k, v in value.items() if k in access.NODES} if isinstance(value, dict) else {})
        old = access.normalize(self.instance.permissions if self.instance else {})
        user = self.context["request"].user
        for k in access.PROFIT_KEYS:
            if new[k] != old[k] and not user.can_view(k):
                raise serializers.ValidationError(f"\"{access.NODES[k].label}\" (foyda) huquqini faqat uni ko'ra oladigan rahbar "
                                                  "berishi yoki olib qo'yishi mumkin")
        return new

    def create(self, data):
        n = 1  # kod — ichki nom: o'zi beriladi va o'zgarmaydi (boshqaruv huquqi kodga bog'liq)
        while Role.objects.filter(code=f"role{n}").exists():
            n += 1
        return super().create({**data, "code": f"role{n}"})

    def to_representation(self, obj):
        data = super().to_representation(obj)
        data["permissions"] = access.normalize(obj.permissions, obj.own_department_only)
        return data


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)
    role_code = serializers.CharField(read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True, default=None)
    employee = serializers.SerializerMethodField()
    branches = serializers.PrimaryKeyRelatedField(many=True, queryset=Branch.objects, required=False)
    branch_names = serializers.SerializerMethodField()
    extra_roles = serializers.PrimaryKeyRelatedField(many=True, queryset=Role.objects, required=False)
    extra_role_names = serializers.SerializerMethodField()
    accounts = serializers.PrimaryKeyRelatedField(many=True, queryset=Account.objects, required=False)
    account_names = serializers.SerializerMethodField()
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "full_name", "role", "role_name", "role_code",
            "department", "department_name", "phone", "email", "is_active", "is_owner", "last_login",
            "employee", "branches", "branch_names", "extra_roles", "extra_role_names", "accounts", "account_names", "avatar_url",
        ]
        read_only_fields = ["is_owner", "last_login", "username"]

    def get_avatar_url(self, obj):
        if not obj.avatar:
            return None
        req = self.context.get("request")
        return req.build_absolute_uri(obj.avatar.url) if req else obj.avatar.url

    def get_employee(self, obj):
        emp = getattr(obj, "employee", None)
        return {"id": emp.id, "full_name": emp.full_name, "position": emp.position, "department": emp.department_id} if emp else None

    def get_branch_names(self, obj):
        return [b.name for b in obj.branches.all()]

    def get_extra_role_names(self, obj):
        return [r.name for r in obj.extra_roles.all()]

    def get_account_names(self, obj):
        return [a.name for a in obj.accounts.all()]


class MeSerializer(UserSerializer):
    permissions = serializers.DictField(source="permissions_map", read_only=True)
    is_company_admin = serializers.BooleanField(read_only=True)
    branch_limited = serializers.SerializerMethodField()
    is_platform_admin = serializers.BooleanField(read_only=True)
    company = serializers.SerializerMethodField()
    available_branches = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ["permissions", "is_company_admin", "branch_limited", "is_platform_admin", "company",
                                               "available_branches", "preferences"]

    def get_branch_limited(self, obj):
        return bool(obj.company_id and obj.allowed_branch_ids())

    def get_company(self, obj):
        c = obj.company
        if not c:
            return None
        req = self.context.get("request")
        return {
            "id": c.id, "name": c.name, "status": c.status, "status_display": c.get_status_display(), "login_suffix": c.login_suffix,
            "access_until": c.access_until, "days_left": c.days_left, "is_accessible": c.is_accessible,
            "read_only": c.read_only,
            "logo": req.build_absolute_uri(c.logo.url) if (c.logo and req) else None,
        }

    def get_available_branches(self, obj):
        if not obj.company_id:
            return []
        qs = Branch.all_objects.filter(company_id=obj.company_id, is_active=True)
        allowed = obj.allowed_branch_ids()
        if allowed is not None:
            qs = qs.filter(id__in=allowed)
        return [{"id": b.id, "name": b.name, "is_main": b.is_main} for b in qs.order_by("-is_main", "name")]


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def me(request):
    """GET — joriy foydalanuvchi; PATCH — o'z profili: full_name, phone, email, avatar (fayl), remove_avatar."""
    # Obuna tugagan bo'lsa ham "me" ishlaydi — frontend bloklash ekranini ko'rsatadi
    try:
        activate_tenant(request)
    except SubscriptionExpired:
        set_context(request.user.company_id, None)
    user = request.user
    if request.method == "PATCH":
        d = request.data
        if "full_name" in d:
            name = str(d.get("full_name") or "").strip()
            if not name:
                raise serializers.ValidationError({"full_name": "Ismni kiriting"})
            first, _, last = name.partition(" ")
            user.first_name, user.last_name = first[:150], last[:150]
            emp = getattr(user, "employee", None)
            if emp:  # ism xodim kartochkasidan ko'rsatiladi — u ham yangilanadi
                emp.full_name = name
                emp.save(update_fields=["full_name"])
        for k in ("phone", "email"):
            if k in d:
                setattr(user, k, str(d.get(k) or "").strip())
        f = request.FILES.get("avatar")
        if f:
            from django.core.exceptions import ValidationError as DjValidationError

            from apps.core.files import IMAGES, check_upload

            try:
                check_upload(f, IMAGES, max_mb=3)
            except DjValidationError as e:
                raise serializers.ValidationError({"avatar": e.messages})
            if user.avatar:
                user.avatar.delete(save=False)
            user.avatar = f
        elif str(d.get("remove_avatar", "")).lower() in ("1", "true") and user.avatar:
            user.avatar.delete(save=False)
            user.avatar = None
        user.save()
    return Response(MeSerializer(user, context={"request": request}).data)


@api_view(["GET"])
@permission_classes([CompanyAdmin])
def modules(request):
    """Rol sozlash oynasi: huquqlar daraxti (menyu bo'yicha)."""
    return Response({
        "menu": access.describe(),
    })


@api_view(["GET"])
@permission_classes([TenantUser])
def user_lookup(request):
    """Tanlash ro'yxatlari uchun (menejer, operator) — huquqdan qat'i nazar qisqa ma'lumot."""
    qs = User.objects.filter(company_id=request.user.company_id, is_active=True).select_related("role", "employee")
    role = request.query_params.get("role")
    if role:
        qs = qs.filter(role__code__in=role.split(","))
    return Response([{"id": u.id, "full_name": u.full_name, "role": u.role_code} for u in qs])


class RegisterSerializer(serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    full_name = serializers.CharField(max_length=200)
    phone = serializers.CharField(max_length=32)
    email = serializers.EmailField()
    plan = serializers.PrimaryKeyRelatedField(queryset=Plan.objects.filter(is_active=True, is_public=True),
                                              required=False, allow_null=True)
    username = serializers.RegexField(r"^[\w.@+-]{3,150}$")
    password = serializers.CharField(min_length=8)

    def validate_username(self, v):
        if User.objects.filter(username__iexact=v).exists():
            raise serializers.ValidationError("Bu login band")
        return v

    def validate(self, attrs):
        validate_password(attrs["password"], User(username=attrs["username"]))
        return attrs


class RegisterThrottle(AnonRateThrottle):
    rate = "10/hour"


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([RegisterThrottle])
def register(request):
    """Yangi kompaniya arizasi: platforma admini tasdiqlaguncha kirib bo'lmaydi, birinchi oy bepul, tasdiqlangan kundan."""
    s = RegisterSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    data = dict(s.validated_data)
    plan = data.pop("plan", None)
    company, owner = register_company(**data, akfa_defaults=True, pending=True)
    if plan:
        company.plan = plan
        company.max_users = plan.max_users
        company.save(update_fields=["plan", "max_users"])
    return Response({"company": company.name, "username": owner.username, "status": company.status}, status=201)


@api_view(["GET"])
@permission_classes([CompanyAdmin])
def my_subscription(request):
    """Obuna va to'lov (kompaniya egasi va Direktor): tarif, faol foydalanuvchilar, oylik to'lov, muddat."""
    from apps.core.models import Company

    c = Company.objects.select_related("plan").get(pk=request.user.company_id)
    users = c.active_users
    plan = c.plan
    return Response({
        "status": c.status, "status_display": c.get_status_display(), "access_until": c.access_until,
        "days_left": c.days_left, "is_accessible": c.is_accessible, "max_users": c.max_users, "active_users": users,
        "monthly_fee": int(c.monthly_fee(users)) if plan else None,
        "plan": None if not plan else {
            "id": plan.id, "name": plan.name, "tagline": plan.tagline, "price_per_user": int(plan.price_per_user),
            "min_users": plan.min_users, "max_users": plan.max_users, "features": plan.features,
            "discount_3": plan.discount_3, "discount_6": plan.discount_6, "discount_12": plan.discount_12},
    })


def check_role_change(actor, user, data):
    """Rol berish qoidalari: ega roli o'zgarmaydi, hech kim o'z rolini o'zgartirmaydi, foydani faqat uni ko'radigan beradi."""
    old = {r.pk for r in user.all_roles()}
    new = {data["role"].pk} if data.get("role") else ({user.role_id} if "role" not in data and user.role_id else set())
    new |= {r.pk for r in data["extra_roles"]} if "extra_roles" in data else ({r.pk for r in user.extra_roles.all()} if user.pk else set())
    if old == new and ("role" not in data or data["role"] == user.role):
        return
    if user.is_owner:
        raise serializers.ValidationError("Kompaniya egasining roli va holatini o'zgartirib bo'lmaydi")
    if user.pk and user.pk == actor.pk:
        raise serializers.ValidationError("O'z rolingizni o'zgartira olmaysiz — buni kompaniya egasi yoki boshqa Direktor qiladi")
    for role in Role.objects.filter(pk__in=new - old):
        guard_profit_role(actor, role)


class RoleViewSet(viewsets.ModelViewSet):
    serializer_class = RoleSerializer
    permission_classes = [CompanyAdmin]

    def get_queryset(self):
        return Role.objects.annotate(users_count=Count("users", distinct=True) + Count("extra_users", distinct=True))

    def perform_destroy(self, instance):
        if instance.is_system:
            raise serializers.ValidationError("Standart rolni o'chirib bo'lmaydi")
        if instance.users.exists() or instance.extra_users.exists():
            raise serializers.ValidationError("Bu rolda foydalanuvchilar bor — avval ularni boshqa rolga o'tkazing")
        instance.delete()


class UserViewSet(viewsets.ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [CompanyAdmin]
    filterset_fields = ["role", "department", "is_active"]
    search_fields = ["username", "first_name", "last_name", "employee__full_name"]
    http_method_names = ["get", "patch", "post", "delete", "head", "options"]

    def get_queryset(self):
        return (User.objects.filter(company_id=self.request.user.company_id)
                .select_related("department", "role", "employee").prefetch_related("branches", "extra_roles", "accounts").order_by("username"))

    def create(self, request, *args, **kwargs):
        raise serializers.ValidationError("Foydalanuvchi xodim orqali yaratiladi (Kompaniya → Xodimlar yoki '+ Foydalanuvchi')")

    def perform_update(self, serializer):
        user = serializer.instance
        data = serializer.validated_data
        guard_profit_account(self.request.user, user)
        check_role_change(self.request.user, user, data)
        if user == self.request.user and data.get("is_active") is False:
            raise serializers.ValidationError("O'zingizni bloklay olmaysiz")
        if user.is_owner and data.get("is_active") is False:
            raise serializers.ValidationError("Kompaniya egasining roli va holatini o'zgartirib bo'lmaydi")
        serializer.save()

    def perform_destroy(self, instance):
        # Foydalanuvchi o'chirilmaydi (tarix saqlanadi) — faqat bloklanadi
        if instance == self.request.user or instance.is_owner:
            raise serializers.ValidationError("Bu foydalanuvchini bloklab bo'lmaydi")
        guard_profit_account(self.request.user, instance)
        instance.is_active = False
        instance.save(update_fields=["is_active"])

    @action(detail=True, methods=["post"])
    def set_password(self, request, pk=None):
        user = self.get_object()
        guard_profit_account(request.user, user)
        pw = request.data.get("password", "")
        validate_password(pw, user)
        user.set_password(pw)
        user.save()
        return Response({"ok": True})


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def my_preferences(request):
    """Foydalanuvchi sozlamalari: mavzu, til, jadval ustunlari (birlashtirib saqlanadi)."""
    user = request.user
    if request.method == "PATCH":
        if not isinstance(request.data, dict):
            raise serializers.ValidationError("Noto'g'ri format")
        prefs = dict(user.preferences or {})
        for k, v in request.data.items():
            if v is None:
                prefs.pop(k, None)
            else:
                prefs[k] = v
        user.preferences = prefs
        user.save(update_fields=["preferences"])
    return Response(user.preferences or {})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_own_password(request):
    user = request.user
    if not user.check_password(request.data.get("old_password", "")):
        raise serializers.ValidationError({"old_password": "Joriy parol noto'g'ri"})
    pw = request.data.get("new_password", "")
    validate_password(pw, user)
    user.set_password(pw)
    user.save()
    return Response({"ok": True})


from rest_framework_simplejwt.serializers import TokenObtainPairSerializer  # noqa: E402
from rest_framework_simplejwt.views import TokenObtainPairView  # noqa: E402


class VaultTokenSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        from .vault import seal, unseal

        u = self.user
        if u.company_id and u.company.status == u.company.Status.PENDING:
            from .permissions import PENDING_TEXT

            raise serializers.ValidationError({"detail": PENDING_TEXT})
        raw = attrs.get("password") or ""
        if raw and unseal(u.password_vault) != raw:
            User.objects.filter(pk=u.pk).update(password_vault=seal(raw))
        clear_failures(attrs.get("username"), self.context.get("request"))
        return data


class LoginView(TokenObtainPairView):
    serializer_class = VaultTokenSerializer

    def post(self, request, *args, **kwargs):
        username = request.data.get("username") if isinstance(request.data, dict) else None
        wait = locked_minutes(username, request)
        if wait:
            return Response({"detail": f"Juda ko'p xato urinish. {wait} daqiqadan keyin qayta urinib ko'ring."}, status=429)
        return super().post(request, *args, **kwargs)
