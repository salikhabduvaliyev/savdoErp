"""Namuna rollar — faqat demo kompaniya (seed_demo) va testlar uchun. Haqiqiy kompaniyaga qo'shilmaydi:
u yerda standart rol bitta (Direktor), qolganini kompaniya o'zi yaratadi."""
from .access import MENU, PROFIT_KEYS, build

V = "v"
W = "vce"  # o'chirmasdan ishlash
WP = "vcepx"
A = "vcedpix"  # hammasi

_ALL = [t for _g, sections in MENU for t, _p in sections]
_NO_PROFIT = {k.replace(".", "__"): "" for k in PROFIT_KEYS}


def sample_roles():
    """[(kod, nomi, tavsifi, huquqlar)]"""
    return [
        ("manager", "Menejer", "Savdo va buyurtmalar, boshqalarni ko'rish",
         build((["Buyurtmalar", "Sotuvlar", "Kontragentlar"], WP + "i"),
               (["Dashboard", "Ishlab chiqarish dashboard", "Ishlab chiqarish", "Ombor", "Tovarlar", "Moliya", "Kompaniya"], V),
               **{**_NO_PROFIT, "orders__states": "", "orders__payments": "v", "orders__files": "vcd", "company__salary": ""})),
        ("operator", "Sotuv operatori", "Faqat o'z buyurtma va sotuvlari",
         build((["Kontragentlar"], W), (["Ombor", "Tovarlar"], V), (["Buyurtmalar", "Sotuvlar"], WP + ":own"),
               **{**_NO_PROFIT, "orders__states": "", "orders__payments": ""})),
        ("production_manager", "Ishlab chiqarish menejeri", "Ishlab chiqarish va ombor",
         build((["Buyurtmalar", "Xaridlar", "Tovarlar"], WP), (["Ishlab chiqarish dashboard", "Ishlab chiqarish", "Ombor"], A),
               (["Dashboard", "Kontragentlar", "Kompaniya"], V),
               **{**_NO_PROFIT, "orders__payments": "", "company__salary": "", "company__accounts": ""})),
        ("dept_head", "Bo'lim boshlig'i", "O'z bo'limi ishlari (imkoniyatlarini kengaytirish mumkin)",
         build(production__board="ve:department", production__extra="e", production__completions="v:department")),
        ("worker", "Ishchi", "Faqat o'ziga biriktirilgan ishlar va o'z haqi",
         build(production__board="ve:own", production__extra="e", production__completions="v:own", production__labor="v:own")),
        ("storekeeper", "Omborchi", "Ombor, xaridlar va buyurtmaga material berish (summalarsiz)",
         build((["Ombor", "Xaridlar", "Tovarlar"], WP), (["Ishlab chiqarish"], V),
               **{"orders": "v", "orders__materials": "ve", "counterparties": "v", "production__labor": "", "production__cost": ""})),
        ("accountant", "Hisobchi", "Moliya, oylik, KPI",
         build((["Moliya", "KPI va oylik"], A), (["Dashboard", "Buyurtmalar", "Sotuvlar", "Xaridlar", "Kompaniya"], V + "x"), (["Kontragentlar"], W),
               **{**_NO_PROFIT, "orders__payments": "vc", "company__salary": "ve", "company__accounts": "vced"})),
        ("cashier", "Kassir", "Sotuv va to'lov qabul qilish",
         build((["Sotuvlar"], WP), (["Kontragentlar"], W), (["Tovarlar"], V),
               **{**_NO_PROFIT, "finance__payments": "v", "finance__income": "c", "finance__expense": "c", "finance__transfer": "c"})),
    ]


def create_sample_roles():
    """Joriy kompaniyada namuna rollarni yaratadi: {kod: rol}."""
    from .models import Role

    for code, name, desc, perms in sample_roles():
        Role.objects.get_or_create(code=code, defaults={"name": name, "description": desc, "permissions": perms})
    return {r.code: r for r in Role.objects.all()}
