from django.db.models import ProtectedError
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.permissions import TenantUser, module_perm

from .models import BASE_CURRENCY, Branch, Company, Currency, CurrencyDef, CustomField, ExchangeRate, FieldTariff, SystemSettings
from .money import RateNotFound, get_rate


class ExchangeRateSerializer(serializers.ModelSerializer):
    rate = serializers.DecimalField(source="usd_uzs", max_digits=14, decimal_places=4, required=False)

    class Meta:
        model = ExchangeRate
        fields = ["id", "currency", "date", "usd_uzs", "rate", "source"]
        extra_kwargs = {"usd_uzs": {"required": False}, "source": {"required": False}}

    def validate(self, attrs):
        v = attrs.get("usd_uzs")
        if v is None and not self.instance:
            raise serializers.ValidationError({"rate": "Kursni kiriting"})
        if v is not None and v <= 0:
            raise serializers.ValidationError({"rate": "Kurs musbat bo'lishi kerak"})
        cur = attrs.get("currency", getattr(self.instance, "currency", "USD"))
        if cur == "UZS":
            raise serializers.ValidationError({"currency": "Asosiy valyuta kursi doim 1"})
        if not self.instance and "source" not in attrs:
            attrs["source"] = "qo'lda"
        qs = ExchangeRate.objects.filter(currency=cur, date=attrs.get("date", getattr(self.instance, "date", None)))
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({"date": "Bu sana uchun kurs allaqachon bor — uni tahrirlang"})
        return attrs


class ExchangeRateViewSet(viewsets.ModelViewSet):
    """Kurslar tarixi. ?currency=USD"""

    serializer_class = ExchangeRateSerializer
    module = "settings.rates"
    public_read = True
    filterset_fields = ["currency"]

    def get_queryset(self):
        return ExchangeRate.objects.all()


class CurrencyDefSerializer(serializers.ModelSerializer):
    rate = serializers.SerializerMethodField()
    rate_date = serializers.SerializerMethodField()
    rate_source = serializers.SerializerMethodField()
    base_rate = serializers.SerializerMethodField()

    class Meta:
        model = CurrencyDef
        fields = ["id", "code", "name", "symbol", "is_base", "auto_update", "is_active", "position",
                  "rate", "rate_date", "rate_source", "base_rate"]
        read_only_fields = ["is_base"]

    def _last(self, obj):
        if not hasattr(obj, "_last_rate"):
            obj._last_rate = None if obj.code == BASE_CURRENCY else ExchangeRate.objects.filter(currency=obj.code).order_by("-date").first()
        return obj._last_rate

    def get_rate(self, obj):
        """1 birlik = necha so'm (kurslar so'mga nisbatan saqlanadi — CBU)."""
        if obj.code == BASE_CURRENCY:
            return "1"
        r = self._last(obj)
        return str(r.usd_uzs) if r else None

    def get_base_rate(self, obj):
        """1 birlik = necha asosiy valyuta (asosiy valyuta so'm bo'lmasa)."""
        from decimal import Decimal

        from .currency import company_base_currency
        from .money import RateNotFound, convert

        base = self.context.setdefault("base_currency", company_base_currency())
        if base == BASE_CURRENCY or obj.code == base:
            return None
        try:
            return str(convert(Decimal("1"), obj.code, base).quantize(Decimal("0.000001")).normalize())
        except RateNotFound:
            return None

    def get_rate_date(self, obj):
        r = self._last(obj)
        return r.date if r else None

    def get_rate_source(self, obj):
        r = self._last(obj)
        return r.source if r else None

    def validate_code(self, v):
        import re

        v = (v or "").upper().strip()
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise serializers.ValidationError("Kod 3 ta lotin harfi (masalan EUR)")
        qs = CurrencyDef.objects.filter(code=v)
        if self.instance:
            if self.instance.code != v and (self.instance.is_base or self.instance.code == BASE_CURRENCY):
                raise serializers.ValidationError("Asosiy valyuta kodini o'zgartirib bo'lmaydi")
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("Bunday valyuta bor")
        return v


class CurrencyDefViewSet(viewsets.ModelViewSet):
    """Valyutalar ma'lumotnomasi. Ro'yxat ochilganda CBU kurslari kuniga bir marta yangilanadi."""

    serializer_class = CurrencyDefSerializer
    module = "settings.rates"
    public_read = True

    def get_queryset(self):
        return CurrencyDef.objects.all()

    def list(self, request, *args, **kwargs):
        from .currency import auto_update_once_a_day, ensure_default_currencies

        ensure_default_currencies()
        auto_update_once_a_day()
        return super().list(request, *args, **kwargs)

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError

        if instance.is_base or instance.code in ("UZS", "USD"):
            raise ValidationError("Asosiy valyutani va so'm/USD'ni o'chirib bo'lmaydi — nofaol qiling")
        instance.delete()

    @action(detail=True, methods=["post"])
    def make_base(self, request, pk=None):
        """Kompaniyaning asosiy (hisob) valyutasini belgilash: hisobotlar va yangi hujjatlar shu valyutada.
        Kurslar o'zgarmaydi — ular so'mga nisbatan saqlanadi va kross-kurs orqali hisoblanadi."""
        from django.db import transaction

        cur = self.get_object()
        with transaction.atomic():
            CurrencyDef.objects.exclude(pk=cur.pk).filter(is_base=True).update(is_base=False)
            cur.is_base = True
            cur.is_active = True
            cur.save(update_fields=["is_base", "is_active"])
            st = SystemSettings.load()
            st.default_currency = cur.code
            st.save(update_fields=["default_currency"])
        return Response(self.get_serializer(cur).data)

    @action(detail=False, methods=["post"])
    def refresh(self, request):
        """CBU'dan kurslarni hozir yangilash (?codes=USD,EUR)."""
        from .currency import update_rates

        codes = request.data.get("codes") or None
        return Response(update_rates(codes=codes, force=True))

    @action(detail=False, methods=["get"])
    def rates(self, request):
        """?date= sanadagi kurslar {kod: so'm} — hujjat formasi narxni server bilan bir xil kursda o'giradi."""
        from django.utils.dateparse import parse_date

        try:
            day = parse_date(request.query_params.get("date") or "")
        except ValueError:
            day = None
        out = {BASE_CURRENCY: "1"}
        for code in CurrencyDef.objects.exclude(code=BASE_CURRENCY).values_list("code", flat=True):
            try:
                out[code] = str(get_rate(day, code))
            except RateNotFound:
                continue
        return Response(out)

    @action(detail=False, methods=["get"])
    def cbu(self, request):
        """CBU valyutalari ro'yxati — yangi valyuta qo'shishda tanlash uchun."""
        from .currency import cbu_currencies

        try:
            return Response(cbu_currencies())
        except Exception as e:
            return Response({"detail": f"CBU bilan aloqa yo'q: {e}"}, status=503)


class CustomFieldSerializer(serializers.ModelSerializer):
    type_display = serializers.CharField(source="get_type_display", read_only=True)
    entity_display = serializers.CharField(source="get_entity_display", read_only=True)
    process_name = serializers.CharField(source="process.name", read_only=True, default=None)
    is_contract = serializers.SerializerMethodField()

    def get_is_contract(self, obj):
        from apps.orders.services import is_contract_field

        return is_contract_field(obj)

    class Meta:
        model = CustomField
        fields = ["id", "entity", "entity_display", "key", "name", "type", "type_display", "options", "required",
                  "show_in_list", "filterable", "main", "production", "process", "process_name", "is_contract", "position"]
        extra_kwargs = {"key": {"required": False}}

    def validate(self, attrs):
        import re

        from django.utils.text import slugify

        if not attrs.get("key") and not self.instance:
            base = slugify(attrs.get("name", ""), allow_unicode=False).replace("-", "_") or "field"
            key, i = base[:40], 1
            while CustomField.objects.filter(entity=attrs["entity"], key=key).exists():
                i += 1
                key = f"{base[:36]}_{i}"
            attrs["key"] = key
        if attrs.get("key") and not re.fullmatch(r"[a-z0-9_]+", attrs["key"]):
            raise serializers.ValidationError({"key": "Faqat lotin kichik harflar, raqam va _"})
        opts = attrs.get("options")
        if opts is not None and not isinstance(opts, list):
            raise serializers.ValidationError({"options": "Ro'yxat bo'lishi kerak"})
        if attrs.get("type", getattr(self.instance, "type", None)) == "select" and not (opts or getattr(self.instance, "options", None)):
            raise serializers.ValidationError({"options": "Tanlash uchun variantlarni kiriting"})
        return attrs


class CustomFieldViewSet(viewsets.ModelViewSet):
    serializer_class = CustomFieldSerializer
    module = "settings.fields"
    public_read = True
    filterset_fields = ["entity"]

    def get_queryset(self):
        return CustomField.objects.select_related("process")


class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name", "address", "phone", "is_main", "is_active"]


class BranchViewSet(viewsets.ModelViewSet):
    serializer_class = BranchSerializer
    module = "company.branches"
    public_read = True

    def get_queryset(self):
        return Branch.objects.all()

    def perform_save(self, serializer):
        obj = serializer.save()
        if obj.is_main:
            Branch.objects.exclude(pk=obj.pk).update(is_main=False)

    perform_create = perform_save
    perform_update = perform_save

    def perform_destroy(self, instance):
        if instance.is_main:
            raise serializers.ValidationError("Bosh filialni o'chirib bo'lmaydi")
        try:
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError("Filialda hujjatlar bor — o'chirib bo'lmaydi, nofaol qiling")


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["name", "legal_name", "inn", "oked", "vat_code", "director", "accountant", "address", "phone", "email",
                  "website", "bank_name", "bank_mfo", "bank_account", "logo", "status", "trial_ends", "paid_until"]
        read_only_fields = ["status", "trial_ends", "paid_until"]

    def validate_logo(self, f):
        from .files import IMAGES, check_upload

        return check_upload(f, IMAGES, max_mb=3) if f else f


class SystemSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SystemSettings
        exclude = ["id", "company", "working_days", "week_days", "holidays"]  # ish kunlari — work_schedule (Kompaniya → Ish kunlari)

    def validate_stock_near_min_ratio(self, v):
        if v < 1:
            raise serializers.ValidationError("Koeffitsiyent 1 dan kichik bo'lmasligi kerak")
        return v

    def validate_sale_services(self, rules):
        """Sotuv xizmatlari: xizmat turidagi tovar, miqdor asosi, narx usuli; tenglovchi xizmat ko'pi bilan bitta."""
        from decimal import Decimal, InvalidOperation

        from apps.sales.services import SERVICE_PRICE, SERVICE_QTY
        from apps.warehouse.models import Material

        if rules is None:
            return None
        if not isinstance(rules, list):
            raise serializers.ValidationError("Ro'yxat kutilgan")
        out, seen = [], set()
        products = Material.objects.in_bulk([r.get("product") for r in rules if isinstance(r, dict)])
        for n, r in enumerate(rules, 1):
            p = products.get(r.get("product")) if isinstance(r, dict) else None
            if p is None:
                raise serializers.ValidationError(f"{n}-qator: xizmatni tanlang")
            if p.is_stocked:
                raise serializers.ValidationError(f"{n}-qator: «{p.name}» — omborli tovar, faqat xizmat tanlanadi")
            if p.id in seen:
                raise serializers.ValidationError(f"«{p.name}» ikki marta tanlangan")
            seen.add(p.id)
            qty, price = r.get("qty") or "kv", r.get("price") or "balance"
            if qty not in SERVICE_QTY or price not in SERVICE_PRICE:
                raise serializers.ValidationError(f"{n}-qator: noto'g'ri qiymat")
            field = (r.get("field") or "").strip()
            if qty == "field":
                if not CustomField.objects.filter(entity="order", key=field, type="number").exists():
                    raise serializers.ValidationError(f"{n}-qator: buyurtmaning sonli maydonini tanlang")
            try:
                amount = Decimal(str(r.get("amount") or 0).replace(" ", "").replace(",", "."))
            except InvalidOperation:
                raise serializers.ValidationError(f"{n}-qator: narx noto'g'ri") from None
            if price == "fixed" and amount <= 0:
                raise serializers.ValidationError(f"{n}-qator: «{p.name}» uchun narxni kiriting")
            out.append({"product": p.id, "qty": qty, "field": field if qty == "field" else "", "price": price,
                        "amount": str(amount if price == "fixed" else 0), "currency": r.get("currency") or BASE_CURRENCY,
                        "active": bool(r.get("active", True))})
        if sum(1 for r in out if r["price"] == "balance" and r["active"]) > 1:
            raise serializers.ValidationError("Summaga tenglovchi xizmat bittadan ko'p bo'lmaydi")
        return out


@api_view(["GET", "PATCH"])
@permission_classes([module_perm("company.info", public_read=True)])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def company(request):
    obj = request.user.company
    if request.method == "PATCH":
        s = CompanySerializer(obj, data=request.data, partial=True, context={"request": request})
        s.is_valid(raise_exception=True)
        s.save()
        return Response(s.data)
    return Response(CompanySerializer(obj, context={"request": request}).data)


@api_view(["GET", "PATCH"])
@permission_classes([module_perm(("settings.general", "settings.fields", "settings.sale_services"), public_read=True)])
def system_settings(request):
    obj = SystemSettings.load()
    owner = {"can_set_price_source": request.user.is_owner}
    page = {"field_config": "settings.fields", "sale_services": "settings.sale_services"}
    if request.method == "PATCH":
        # bitta manzil — bir necha sahifa: "Maydonlar" field_config, "Sotuv xizmatlari" sale_services, qolgani "Umumiy"
        part = {k: v for k, v in request.data.items() if request.user.can_edit(page.get(k, "settings.general"))}
        s = SystemSettingsSerializer(obj, data=part, partial=True)
        s.is_valid(raise_exception=True)
        if s.validated_data.get("production_price_source", obj.production_price_source) != obj.production_price_source \
                and not request.user.is_owner:
            raise serializers.ValidationError({"production_price_source": "Buni faqat kompaniya egasi o'zgartiradi"})
        s.save()
        if s.instance.production_without_stock:
            # ruxsat yoqildi — "Material yo'q" bilan to'xtagan bosqichlar qayta navbatga
            from apps.production.models import ProductionTask

            ProductionTask.objects.filter(status=ProductionTask.Status.BLOCKED).update(
                status=ProductionTask.Status.WAITING, blocked_reason="")
        return Response(_settings_out(s.data, owner))
    return Response(_settings_out(SystemSettingsSerializer(obj).data, owner))


def _settings_out(data, owner):
    """Sotuv xizmatlari sozlanmagan bo'lsa — standarti ko'rsatiladi (Ishlab chiqarish xizmati, kv, tenglash)."""
    from apps.sales.services import sale_service_rules

    return {**data, **owner, "sale_services": sale_service_rules(active_only=False),
            "sale_services_default": data.get("sale_services") is None}


@api_view(["GET", "PATCH"])
@permission_classes([module_perm("company.schedule", public_read=True)])
def work_schedule(request):
    """Kompaniya → Ish kunlari: {week_days: [1..7], holidays: [{date, name, yearly}]}. Saqlanganda joriy va keyingi
    oylar tabellari normasi yangilanadi, o'tgan oylar (hisoblangan oyliklar) o'zgarmaydi."""
    obj = SystemSettings.load()
    if request.method == "PATCH":
        from django.db import transaction
        from django.utils import timezone

        from apps.hr.models import Timesheet
        from apps.hr.services import month_norm

        if "week_days" in request.data:
            days = request.data["week_days"]
            if not isinstance(days, list) or not days or any(type(d) is not int or not 1 <= d <= 7 for d in days):
                raise serializers.ValidationError({"week_days": "Kamida bitta ish kunini tanlang"})
            obj.week_days = sorted(set(days))
        if "holidays" in request.data:
            obj.holidays = _clean_holidays(request.data["holidays"])
        with transaction.atomic():
            obj.save(update_fields=["week_days", "holidays"])
            this_month = timezone.localdate().replace(day=1)
            for m in set(Timesheet.objects.filter(month__gte=this_month).values_list("month", flat=True)):
                Timesheet.objects.filter(month=m).update(working_days=month_norm(m, obj.week_days, obj.holidays))
    return Response({"week_days": obj.week_days, "holidays": obj.holidays})


def _clean_holidays(rows):
    from datetime import date

    if not isinstance(rows, list) or len(rows) > 500:
        raise serializers.ValidationError({"holidays": "Bayramlar ro'yxati noto'g'ri"})
    out = {}
    for h in rows:
        if not isinstance(h, dict):
            raise serializers.ValidationError({"holidays": "Bayramlar ro'yxati noto'g'ri"})
        try:
            d = date.fromisoformat(str(h.get("date") or "")).isoformat()
        except ValueError:
            raise serializers.ValidationError({"holidays": "Bayram sanasi noto'g'ri"})
        name = str(h.get("name") or "").strip()[:100]
        if not name:
            raise serializers.ValidationError({"holidays": "Bayram nomini kiriting"})
        yearly = h.get("yearly") is True
        key = d[5:] if yearly else d
        if key in out:
            raise serializers.ValidationError({"holidays": f"Bu kun ro'yxatda bor: {out[key]['name']}"})
        out[key] = {"date": d, "name": name, "yearly": yearly}
    return sorted(out.values(), key=lambda x: (not x["yearly"], x["date"][5:] if x["yearly"] else x["date"]))


@api_view(["GET"])
@permission_classes([AllowAny])
def public_info(request):
    """Login sahifasi uchun (tizimga kirmasdan)."""
    return Response({"name": "Akfa ERP", "trial_days": Company.TRIAL_DAYS})


@api_view(["GET"])
@permission_classes([TenantUser])
def meta(request):
    """Frontend uchun spravochniklar: valyutalar, joriy kurs."""
    try:
        rate = str(get_rate())
    except RateNotFound:
        rate = None
    from apps.orders.models import Order
    from apps.sales.models import Sale

    return Response({
        "currencies": [{"value": c.code, "label": c.symbol or c.code, "name": c.name}
                       for c in CurrencyDef.objects.filter(is_active=True)] or [{"value": v, "label": l} for v, l in Currency.choices],
        "usd_rate": rate,
        "order_statuses": [{"value": v, "label": l} for v, l in Order.Status.choices],
        "sale_statuses": [{"value": v, "label": l} for v, l in Sale.Status.choices],
        "default_currency": SystemSettings.load().default_currency,
    })


class AuditLogSerializer(serializers.ModelSerializer):
    user_name = serializers.SerializerMethodField()
    action_display = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        from .models import AuditLog

        model = AuditLog
        fields = ["id", "created_at", "user", "user_name", "action", "action_display", "entity", "entity_id", "title", "changes"]

    def get_user_name(self, obj):
        return obj.user.full_name if obj.user else None


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    """Kompaniya tarixi. ?entity=production_order&entity_id=1&user=&action=&date_from=&date_to=&search="""

    serializer_class = AuditLogSerializer
    module = ("company.history", "production.history")

    def get_queryset(self):
        from .models import AuditLog

        qs = AuditLog.objects.select_related("user__employee")
        p = self.request.query_params
        if not self.request.user.can_view("company.history"):  # faqat bitta ishlab chiqarish buyurtmasi tarixi
            qs = qs.filter(entity="production_order") if p.get("entity") == "production_order" and p.get("entity_id") else qs.none()
        for f in ("entity", "entity_id", "user", "action"):
            if p.get(f):
                qs = qs.filter(**{f: p[f]})
        if p.get("date_from"):
            qs = qs.filter(created_at__date__gte=p["date_from"])
        if p.get("date_to"):
            qs = qs.filter(created_at__date__lte=p["date_to"])
        if p.get("search"):
            qs = qs.filter(title__icontains=p["search"])
        return qs[:2000]


class FieldTariffSerializer(serializers.ModelSerializer):
    field_name = serializers.CharField(source="field.name", read_only=True)

    class Meta:
        model = FieldTariff
        fields = ["id", "field", "field_name", "rate", "is_active"]

    def validate_field(self, f):
        if f.entity != CustomField.Entity.ORDER or f.type != CustomField.Type.EMPLOYEES:
            raise serializers.ValidationError("Tarif faqat buyurtmaning \"Xodimlar\" turidagi maydoniga qo'yiladi")
        return f


class FieldTariffViewSet(viewsets.ModelViewSet):
    """Sozlamalar → Tariflar: buyurtma "Xodimlar" maydonlari (Montaj komandasi ...) uchun so'm / m²."""

    serializer_class = FieldTariffSerializer
    module = "settings.tariffs"
    public_read = True

    def perform_create(self, serializer):
        self._accrue(serializer.save())

    def perform_update(self, serializer):
        first = not serializer.instance.rate
        t = serializer.save()
        if first:
            self._accrue(t)

    @staticmethod
    def _accrue(t):
        from apps.hr.services import accrue_missing_tariffs

        if t.is_active and t.rate > 0:
            accrue_missing_tariffs(t)

    def get_queryset(self):
        return FieldTariff.objects.select_related("field")
