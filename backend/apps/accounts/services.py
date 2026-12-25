"""Yangi kompaniyani ro'yxatdan o'tkazish (onboarding)."""
from django.db import transaction
from django.utils import timezone

from apps.core.models import Branch, Company, ExchangeRate, SystemSettings
from apps.core.tenancy import tenant_context

from .access import default_roles
from .models import Role, User


def ensure_default_roles(company):
    with tenant_context(company):
        for code, name, desc, perms in default_roles():
            if not Role.objects.filter(code=code).exists():
                Role.objects.create(code=code, name=name, description=desc, permissions=perms, is_system=True)


def bootstrap_company(company):
    """Kompaniya uchun boshlang'ich ma'lumotnomalar: filial, rollar, kassa, ombor, narx turlari."""
    from apps.finance.models import Account, ExpenseCategory
    from apps.warehouse.models import PriceType, Warehouse

    ensure_default_roles(company)
    with tenant_context(company):
        main = Branch.objects.filter(is_main=True).first() or Branch.objects.create(name="Bosh ofis", is_main=True)
        SystemSettings.load()
        from apps.core.currency import ensure_default_currencies

        ensure_default_currencies()
        if not Account.objects.exists():
            Account.objects.create(name="Kassa (so'm)", kind="cash", currency="UZS", branch=main)
            Account.objects.create(name="Kassa (USD)", kind="cash", currency="USD", branch=main)
        if not Warehouse.objects.exists():
            Warehouse.objects.create(name="Asosiy ombor", branch=main)
        from apps.warehouse.services import production_service

        production_service()
        if not PriceType.objects.exists():
            PriceType.objects.create(name="Chakana", currency="UZS", is_default=True)
            PriceType.objects.create(name="Ulgurji", currency="UZS")
        if not ExpenseCategory.objects.exists():
            for name, affects in [("Transport", True), ("Subpodryad", True), ("Ijara", True), ("Kommunal", True),
                                  ("Ofis xarajatlari", True), ("Ish haqi", True), ("Soliqlar", True),
                                  ("Qarz qaytarish", False), ("Ta'sischi olib chiqishi", False)]:
                ExpenseCategory.objects.create(name=name, affects_profit=affects)
        from apps.crm.models import CounterpartyGroup, CounterpartyStatus

        if not CounterpartyGroup.objects.exists():
            for name, color in [("Mijozlar", "#2563eb"), ("Yetkazuvchilar", "#7c3aed"), ("Dilerlar", "#059669")]:
                CounterpartyGroup.objects.create(name=name, color=color)
        if not CounterpartyStatus.objects.exists():
            for pos, (name, color) in enumerate([("Yangi", "#f59e0b"), ("Muzokara", "#3b82f6"),
                                                 ("Doimiy mijoz", "#10b981"), ("Rad etgan", "#6b7280")]):
                CounterpartyStatus.objects.create(name=name, color=color, position=pos)
        if not ExchangeRate.objects.exists():
            last = ExchangeRate.all_objects.order_by("-date").first()
            if last:
                ExchangeRate.objects.create(date=timezone.localdate(), usd_uzs=last.usd_uzs, source="boshlang'ich")
    return main


@transaction.atomic
def ensure_akfa_order_fields(company):
    """Akfa standart buyurtma maydonlari: Шартнома суммаси va ishlab chiqarishga beriladigan ПВХ, ТЕРМО, Чемпион, АЛДОХ (m²);
    ОЙНА, m² — ishlab chiqarishga berilmaydi: kv yoziladi, Oyna ustalari tanlanadi, sotilganda ularga ОЙНА kv × tarif."""
    from apps.core.models import CustomField, FieldTariff

    with tenant_context(company):
        if CustomField.objects.filter(entity="order").exists():
            return
        CustomField.objects.create(entity="order", key="contract", name="Шартнома суммаси", type="number", main=True,
                                   filterable=False, position=0)
        for i, (key, name) in enumerate([("pvx", "ПВХ"), ("termo", "ТЕРМО"), ("chempion", "Чемпион"), ("aldox", "АЛДОХ")]):
            CustomField.objects.create(entity="order", key=key, name=name, type="number", main=True, production=True,
                                       filterable=False, position=10 + i)
        # ОЙНА — ishlab chiqarishga berilmaydi: kv yoziladi, Oyna ustalari tanlanadi, sotilganda ularga haq (ixtiyoriy)
        glass = CustomField.objects.create(entity="order", key="oyna", name="ОЙНА, m²", type="number", main=True,
                                           in_total=False, filterable=False, position=15)
        # oyna ustalari — ixtiyoriy, haqi ОЙНА kv × tarif (tarifni rahbar Sozlamalar → Tariflar'da kiritadi)
        crew = CustomField.objects.create(entity="order", key="oyna_ustalari", name="Oyna ustalari", type="employees", main=True,
                                          filterable=False, position=20)
        CustomField.objects.create(entity="order", key="montaj", name="Montaj komandasi", type="employees", main=True,
                                   filterable=False, position=21)
        FieldTariff.objects.create(field=crew, kv_field=glass, rate=0, is_active=True)
        s = SystemSettings.load()
        cfg = dict(s.field_config or {})
        cfg.setdefault("order", {})["volume"] = {"hidden": True}  # hajm — kv maydonlari yig'indisi
        s.field_config = cfg
        s.save(update_fields=["field_config"])


def register_company(*, company_name, full_name, phone, username, password, email="", akfa_defaults=False, pending=False):
    company = Company.objects.create(name=company_name, phone=phone, email=email, director=full_name,
                                     status=Company.Status.PENDING if pending else Company.Status.TRIAL)
    bootstrap_company(company)
    if akfa_defaults:
        ensure_akfa_order_fields(company)
    with tenant_context(company):
        from apps.hr.models import Employee

        parts = full_name.split(" ", 1)
        owner = User(username=username, company=company, is_owner=True, phone=phone, email=email,
                     first_name=parts[0], last_name=parts[1] if len(parts) > 1 else "",
                     role=Role.objects.get(code="director"))
        owner.set_password(password)
        owner.save()
        main = Branch.objects.get(is_main=True)
        Employee.objects.create(full_name=full_name, user=owner, position="Rahbar", phone=phone, branch=main,
                                hired_at=timezone.localdate())
    return company, owner
