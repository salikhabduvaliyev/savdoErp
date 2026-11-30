"""Huquqlar daraxti — dasturning o'z menyusi bo'yicha: menyu guruhi → bo'lim → sahifa (tab) → sahifa ichidagi qism.

Rol har bir sahifa va qismga alohida amallarni beradi. Bitta ro'yxat server tekshiruvi (user.can) va rol sozlash
oynasi uchun ishlatiladi. Yangi sahifa, tab yoki amal qo'shilsa — shu yerga qo'shiladi (AccessTreeTests tekshiradi).

Amallar (bitta harf bilan yoziladi): v — ko'rish, c — yaratish, e — tahrirlash, d — o'chirish, p — o'tkazish,
i — import, x — yuklab olish. Boshqa nom kerak bo'lsa: labels={"edit": "Berish va qaytarish"}.
"""
from dataclasses import dataclass, field

ACTIONS = ["view", "create", "edit", "delete", "post", "import", "export"]
LETTERS = dict(zip("vcedpix", ACTIONS))
LABELS = {"view": "Ko'rish", "create": "Yaratish", "edit": "Tahrirlash", "delete": "O'chirish", "post": "O'tkazish",
          "import": "Import", "export": "Yuklab olish"}
# ko'rish doirasi — torroqdan kengroqqa
SCOPES = ["own", "department", "branch", "all"]
SCOPE_LABELS = {"own": "Faqat o'ziniki", "department": "O'z bo'limi", "branch": "O'z filiali", "all": "Hammasi"}


@dataclass
class Node:
    key: str
    label: str
    acts: list
    labels: dict = field(default_factory=dict)
    scopes: list = field(default_factory=list)
    parts: list = field(default_factory=list)
    hint: str = ""
    profit: bool = False  # foyda va tannarx: faqat o'zi ko'ra oladigan odam bera oladi
    whole: bool = False  # bitta "Tahrirlash" yaratish va o'chirishni ham beradi
    parent: str = ""


def node(key, label, acts, parts=(), **kw):
    n = Node(key, label, [LETTERS[a] for a in acts], parts=list(parts), **kw)
    for p in n.parts:
        p.parent = key
    return n


DOC = "vcedp"  # o'tkaziladigan hujjat
DOC_SCOPES = ["own", "department", "branch", "all"]
TEAM_SCOPES = ["own", "department", "all"]

# (menyu guruhi, [(bo'lim, [sahifalar])])
MENU = [
    ("Asosiy", [
        ("Dashboard", [
            node("dashboard", "Direktor", "v", [
                node("dashboard.money", "Kassa qoldig'i va qarzlar", "v"),
                node("dashboard.profit", "Foyda va tannarx", "v", profit=True),
            ]),
            node("dashboard.production", "Ishlab chiqarish", "v", [
                node("dashboard.amounts", "Buyurtmalar summasi va qarzi", "v"),
            ]),
        ]),
    ]),
    ("Savdo", [
        ("Buyurtmalar", [
            node("orders", "Buyurtmalar", "vced", [
                node("orders.amount", "Summa, to'langan va qarz", "v", hint="Yopiq bo'lsa, summa, qarz, shartnoma summasi va narxlar umuman yuborilmaydi"),
                node("orders.items", "Pozitsiyalar", "ve"),
                node("orders.estimate", "Smeta", "ve"),
                node("orders.tasks", "Ishlab chiqarish", "ve", labels={"edit": "Ishlab chiqarishga yuborish"}),
                node("orders.payments", "To'lovlar va xarajatlar", "vc", labels={"create": "To'lov va xarajat qo'shish"}),
                node("orders.materials", "Material", "ve", labels={"edit": "Berish va qaytarish"},
                     hint="Smetadan tashqari berilgani \"qo'shimcha\" deb belgilanadi, kim bergani harakatlar jurnalida turadi"),
                node("orders.files", "Fayllar", "vcd", labels={"create": "Yuklash"}),
                node("orders.status", "Status", "e", labels={"edit": "O'zgartirish"}),
                node("orders.reserve", "Rezerv", "e", labels={"edit": "Qo'yish va olish"}),
                node("orders.states", "Statuslar ro'yxati", "e", labels={"edit": "Boshqarish"}, whole=True),
            ], scopes=DOC_SCOPES),
            node("orders.profit", "Buyurtmalar foydasi", "vx", profit=True,
                 hint="Smetaning jami qismi (tannarx, sof foyda) va \"Foyda: manfiy\" filtri ham shu bilan ochiladi"),
        ]),
        ("Sotuvlar", [
            node("sales", "Sotuvlar", DOC, [
                node("sales.payments", "To'lovlar", "vc", labels={"create": "Qabul qilish"}),
            ], scopes=DOC_SCOPES),
            node("sales_returns", "Mijoz qaytarishlari", DOC),
            node("sales.profit", "Foydalilik", "vx", profit=True, hint="Sotuv ichidagi tannarx va savdo foydasi ham shu bilan ochiladi"),
        ]),
        ("Kontragentlar", [
            node("counterparties", "Kontragentlar", "vcedix", [
                node("counterparties.balance", "Qarz va balans", "v"),
                node("counterparties.events", "Hodisalar", "vcd", labels={"create": "Yozish", "delete": "Boshqalarnikini o'chirish"}),
                node("counterparties.docs", "Hujjatlar", "v"),
                node("counterparties.stats", "Ko'rsatkichlar", "v"),
                node("counterparties.groups", "Guruhlar va holatlar", "e", labels={"edit": "Boshqarish"}, whole=True),
            ], scopes=TEAM_SCOPES),
        ]),
    ]),
    ("Xaridlar va ombor", [
        ("Xaridlar", [
            node("purchase_orders", "Yetkazuvchiga buyurtmalar", DOC),
            node("supplies", "Qabul qilish", DOC),
            node("purchase_returns", "Yetkazuvchiga qaytarish", DOC),
        ]),
        ("Ombor", [
            node("stock_enter", "Kirimlar", DOC),
            node("stock_loss", "Hisobdan chiqarish", DOC),
            node("stock_move", "Ko'chirishlar", DOC),
            node("stock_inventory", "Inventarizatsiya", DOC),
            node("warehouse.stock", "Qoldiqlar", "vx"),
            node("warehouse.turnover", "Aylanma", "v"),
            node("warehouse.moves", "Harakatlar jurnali", "v"),
            node("warehouse.places", "Omborlar", "vced"),
        ]),
        ("Tovarlar", [
            node("products", "Tovarlar va xizmatlar", "vcedix", [
                node("products.groups", "Tovar guruhlari", "e", labels={"edit": "Boshqarish"}, whole=True),
                node("products.stock", "Qoldiqlar (tovar ichida)", "v"),
                node("products.history", "Tarix (tovar ichida)", "v"),
            ]),
            node("products.prices", "Narx turlari", "vced"),
        ]),
    ]),
    ("Ishlab chiqarish", [
        ("Ishlab chiqarish dashboard", [
            node("production.dash", "Ko'rsatkichlar", "v"),
            node("production.requests", "Material zayavkalari", "ve", labels={"edit": "Holatini o'zgartirish"}, whole=True),
        ]),
        ("Ishlab chiqarish", [
            node("production.jobs", "Topshiriqlar", "ved"),
            node("production.orders", "Ishlab chiqarish buyurtmalari", "vced", [
                node("production.start", "Ishni boshlash", "e", labels={"edit": "Boshlash"}),
                node("production.link", "T-… topshiriqni buyurtmaga bog'lash", "e", labels={"edit": "Bog'lash"}),
                node("production.files", "T-… topshiriq fayllari", "vcd", labels={"create": "Yuklash"}),
                node("production.cost", "T-… topshiriq xarajati", "v"),
                node("production.history", "Tarix", "v"),
            ]),
            node("production.completions", "Bosqichlarni bajarish", "v", scopes=TEAM_SCOPES),
            node("production.labor", "Mehnatga haq", "v", scopes=TEAM_SCOPES),
            node("production.processes", "Texjarayonlar", "vced"),
            node("production.stages", "Bosqichlar", "vced"),
            node("production.status", "Ishlab chiqarish holati", "v"),
            node("production.board", "Bo'lim ekrani", "ve", [
                node("production.extra", "Qo'shimcha material", "e", labels={"edit": "Berish va qaytarish"}),
            ], scopes=TEAM_SCOPES, labels={"edit": "Bosqichni boshlash va bajarish"},
                hint="\"Faqat o'ziniki\" — ishchi o'ziga biriktirilgan ishlarni ko'radi, haqi ham faqat o'ziga yoziladi. Topshiriq ichidan bajarish ham shu huquq bilan"),
        ]),
    ]),
    ("Moliya va xodimlar", [
        ("Moliya", [
            node("finance.payments", "To'lovlar", "ved", [
                node("finance.income", "Kirim", "c"),
                node("finance.expense", "Chiqim", "c"),
                node("finance.transfer", "Hisoblar orasida ko'chirish", "c"),
            ], scopes=DOC_SCOPES, hint="Qaysi kassalar ko'rinishi har bir foydalanuvchining o'zida belgilanadi (Foydalanuvchilar → Kassalar)"),
            node("finance.settlements", "O'zaro hisob-kitoblar", "v"),
            node("finance.adjustments", "Korrektirovkalar", "vced"),
            node("finance.pnl", "Foyda va zarar", "vx", profit=True),
            node("finance.cashflow", "Pul oqimi", "v"),
            node("finance.summary", "Umumiy qarz va kassa kartochkalari", "v", hint="Buyurtmalar ro'yxati tepasidagi kartochkalar"),
        ]),
        ("KPI va oylik", [
            node("hr.kpi", "KPI natijalar", "ved"),
            node("hr.give", "KPI berish", "vced", hint="Ko'rsatkichlar (shablonlar) va koeffitsiyentlar ham shu yerda"),
            node("hr.payroll", "Oylik vedomost", "vx"),
            node("hr.timesheet", "Davomat (tabel)", "ve", whole=True),
        ]),
    ]),
    ("Tizim", [
        ("Kompaniya", [
            node("company.info", "Kompaniya ma'lumotlari", "ve"),
            node("company.branches", "Filiallar", "vced"),
            node("company.employees", "Xodimlar", "vced", [
                node("company.salary", "Oklad va haq to'lash tizimi", "ve"),
            ], hint="Login, parol va rolni faqat kompaniya egasi va Administrator beradi"),
            node("company.departments", "Bo'limlar", "vced"),
            node("company.schedule", "Ish kunlari", "ve"),
            node("company.warehouses", "Omborlar", "vced"),
            node("company.accounts", "Kassa va bank", "vced"),
            node("company.history", "Tarix", "v"),
        ]),
        ("Sozlamalar", [
            node("settings.general", "Umumiy sozlamalar", "ve"),
            node("settings.fields", "Maydonlar", "ve", whole=True),
            node("settings.tariffs", "Tariflar", "ve", whole=True),
            node("settings.rates", "Valyutalar", "ve", whole=True),
            node("settings.refs", "Ma'lumotnomalar", "ve", whole=True),
        ]),
    ]),
]

NODES = {}
for _group, _sections in MENU:
    for _title, _pages in _sections:
        for _page in _pages:
            for _n in (_page, *_page.parts):
                assert _n.key not in NODES, _n.key
                NODES[_n.key] = _n
KEYS = list(NODES)
PROFIT_KEYS = [k for k, n in NODES.items() if n.profit]

# hujjat turlari va ombor qoldig'ini ishlatadigan sahifalar (qoldiq forma ichida kerak)
STOCK_DOCS = ["purchase_orders", "supplies", "purchase_returns", "stock_enter", "stock_loss", "stock_move", "stock_inventory", "sales_returns"]


def empty():
    return {**dict.fromkeys(ACTIONS, False), "scope": "all"}


def full():
    """Kompaniya egasi: hamma amal, hamma ma'lumot."""
    return {**dict.fromkeys(ACTIONS, True), "scope": "all"}


def letters(spec):
    """"vce:own" → {"view": True, ..., "scope": "own"}"""
    acts, _, scope = spec.partition(":")
    return {**empty(), **{LETTERS[a]: True for a in acts}, "scope": scope or "all"}


def section_keys(*titles):
    """Bo'lim nomi bo'yicha hamma sahifa va qismlar kalitlari."""
    out = [n.key for _g, sections in MENU for title, pages in sections if title in titles for p in pages for n in (p, *p.parts)]
    assert out, titles
    return out


def build(*sections, **specs):
    """Boshlang'ich rol: build(("Buyurtmalar", "vce"), ...) — butun bo'limga; keyin aniq kalitlar (nuqta o'rniga __)."""
    perms = {}
    for titles, spec in sections:
        for key in section_keys(*([titles] if isinstance(titles, str) else titles)):
            perms[key] = letters(spec)
    for key, spec in specs.items():
        perms[key.replace("__", ".")] = letters(spec)
    return normalize(perms)


# ------------------------------------------------------------------ eski rollar (bo'lim bo'yicha bitta huquq)
OLD_KEYS = {"profit", "warehouse", "production", "finance", "hr", "company", "settings", "purchases"}
# yangi kalit → (eski bo'lim, {yangi amal: eski amal}); yozilmagan amal — nomi bir xil eski amaldan
_OLD = {
    "dashboard": "dashboard", "orders": "orders", "sales": "sales", "sales_returns": "sales", "counterparties": "counterparties",
    "products": "products", "production": "production", "finance": "finance", "hr": "hr", "company": "company", "settings": "settings",
    "warehouse": "warehouse", "stock_enter": "warehouse", "stock_loss": "warehouse", "stock_move": "warehouse", "stock_inventory": "warehouse",
    "purchase_orders": "purchases", "supplies": "purchases", "purchase_returns": "purchases",
}
_OLD_SPECIAL = {
    "orders.payments": ("finance", {}), "orders.files": ("orders", {"create": "edit", "delete": "edit"}),
    "sales.payments": ("sales", {"create": "edit"}), "counterparties.events": ("counterparties", {"create": "view"}),
    "products.history": ("warehouse", {}), "production.start": ("production", {"edit": "create"}),
    "production.files": ("production", {"create": "edit", "delete": "edit"}),
    "company.salary": ("hr", {}), "company.accounts": ("finance", {}), "production.history": ("production", {}),
}


def upgrade(old, own_only=False):
    """Eski ko'rinishdagi rol huquqlari → yangi daraxt. Imkoniyatlar o'zgarmaydi; own_only (ishchi) — faqat o'z ishlari."""

    def legacy(module, act):
        v = old.get(module)
        if isinstance(v, str):  # juda eski: none/view/edit
            return act == "view" and v in ("view", "edit") or act in ("create", "edit", "post") and v == "edit"
        v = v if isinstance(v, dict) else {}
        if act == "post" and "post" not in v:
            act = "edit"
        return bool(v.get("view") and v.get(act))

    out = {}
    for key, n in NODES.items():
        if key in old and key not in OLD_KEYS:
            module, special = key, {}
        else:
            module, special = _OLD_SPECIAL.get(key, (_OLD.get(key.split(".")[0]), {}))
        p = empty()
        for act in n.acts:
            p[act] = legacy(module, special.get(act, {"import": "create", "export": "view"}.get(act, act)))
            if n.profit:
                p[act] = legacy("profit", "view") and legacy(module, "view")
            elif key == "company.employees":  # xodimlarni "KPI va oylik" huquqi bilan ham boshqarardi
                p[act] = p[act] or (legacy("company", "view") and legacy("hr", act))
            elif key == "production.link":
                p[act] = p[act] and legacy("orders", "edit")
        v = old.get(module)
        if n.scopes and isinstance(v, dict) and v.get("scope") == "own":
            p["scope"] = "own"
        out[key] = p
    if own_only:
        for key in section_keys("Ishlab chiqarish dashboard", "Ishlab chiqarish"):
            out[key] = empty()
        if legacy("production", "view"):
            out["production.board"] = letters("ve:own" if legacy("production", "edit") else "v:own")
            out["production.extra"] = letters("e" if legacy("production", "edit") else "")
    return out


def normalize(value, own_only=False):
    """Har qanday qiymatni to'liq va ziddiyatsiz tuzilmaga keltiradi: noma'lum kalit va amallar tashlanadi,
    ko'rish yo'q joyda boshqa amal ham yo'q, sahifa yopiq bo'lsa ichidagi qismlar ham yopiq."""
    value = value if isinstance(value, dict) else {}
    if OLD_KEYS & set(value):
        value = upgrade(value, own_only)
    out = {}
    for key, n in NODES.items():
        raw = value.get(key)
        raw = raw if isinstance(raw, dict) else {}
        p = {a: bool(raw.get(a)) and a in n.acts for a in ACTIONS}
        if n.parent and not out[n.parent]["view"]:
            p = dict.fromkeys(ACTIONS, False)
        if "view" in n.acts:
            if not p["view"]:
                p = dict.fromkeys(ACTIONS, False)
        else:
            p["view"] = any(p.values())
        if n.whole:
            p["create"] = p["delete"] = p["edit"]
        scope = raw.get("scope")
        p["scope"] = scope if scope in n.scopes else "all"
        out[key] = p
    return out


def merge(perms):
    """Bir nechta rol: huquqlar qo'shiladi, ko'rish doirasi — eng kengi (shu sahifani ko'rsatadigan rollar ichida)."""
    perms = [p for p in perms if p]
    if not perms:
        return normalize({})
    if len(perms) == 1:
        return perms[0]
    out = {}
    for key in KEYS:
        rows = [p[key] for p in perms]
        out[key] = {a: any(r[a] for r in rows) for a in ACTIONS}
        out[key]["scope"] = max((r["scope"] for r in rows if r["view"]), key=SCOPES.index, default="all")
    return out


def describe():
    """Rol sozlash oynasi uchun daraxt."""

    def row(n):
        return {"key": n.key, "label": n.label, "hint": n.hint, "profit": n.profit,
                "acts": [{"key": a, "label": n.labels.get(a, LABELS[a])} for a in n.acts],
                "scopes": [{"key": s, "label": SCOPE_LABELS[s]} for s in reversed(n.scopes)],
                "parts": [row(p) for p in n.parts]}

    return [{"title": g, "sections": [{"title": t, "pages": [row(p) for p in pages]} for t, pages in sections]} for g, sections in MENU]


V = "v"
W = "vce"  # o'chirmasdan ishlash
WP = "vcepx"
A = "vcedpix"  # hammasi

# Yangi kompaniyaga yaratiladigan boshlang'ich rollar (keyin xohlagancha o'zgartiriladi).
_ALL = [t for _g, sections in MENU for t, _p in sections]
_NO_PROFIT = {k.replace(".", "__"): "" for k in PROFIT_KEYS}


def default_roles():
    """[(kod, nomi, tavsifi, huquqlar)]"""
    return [
        ("admin", "Administrator", "Hamma bo'limlar, foydadan tashqari. Foydalanuvchi va rollarni boshqaradi", build((_ALL, A), **_NO_PROFIT)),
        ("director", "Direktor", "Hamma bo'limlar, foyda bilan", build((_ALL, A))),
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
