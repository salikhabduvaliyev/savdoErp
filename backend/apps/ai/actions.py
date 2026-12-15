"""AI amallari: AI faqat qoralama (AiAction) tuzadi va tasdiqlash kartasini ko'rsatadi — bazaga hech narsa yozmaydi.
Xodim "Tasdiqlash" ni bosgach, saytning o'sha API manzili o'sha xodim nomidan chaqiriladi: huquq, tekshiruv, kassa, qarz,
akt-sverka va tarix formadagi bilan aynan bir xil. Tarix yozuvlariga via=ai va amal raqami qo'shiladi.

Qoidalar: qoralama 10 daqiqa amal qiladi; ikki marta tasdiqlab bo'lmaydi (qulf); tasdiqlashda holat qayta tekshiriladi;
muddati tugagan kompaniyada amal yo'q. Yangi amal: shu faylda build-funksiya + ACTIONS ga yozuv."""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core.audit import reset_via, set_via

from .models import AiAction, AiSettings
from .tools import ToolError, _get, _rows, call_api

TTL = timedelta(minutes=10)
STATUS_NAMES = {"new": "Yangi", "confirmed": "Tasdiqlandi", "in_production": "Ishlab chiqarishda", "ready": "Tayyor",
                "delivered": "Topshirildi", "cancelled": "Bekor qilindi"}


class Changed(Exception):
    """Tasdiqlash paytida holat qoralamadagidan farq qiladi."""


# ------------------------------------------------------------------ yordamchilar
def money(v, cur):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError):
        return f"{v} {cur}"
    q = d.quantize(Decimal("0.01"))
    whole, _, frac = f"{abs(q):f}".partition(".")
    groups = f"{int(whole):,}".replace(",", " ")
    s = ("-" if q < 0 else "") + groups + (f".{frac}" if frac.strip("0") else "")
    return f"{s} so'm" if cur == "UZS" else f"{s} {cur}"


def _amount(v):
    try:
        d = Decimal(str(v).replace(" ", "").replace(",", "."))
    except (InvalidOperation, TypeError):
        raise ToolError("summa noto'g'ri")
    if d <= 0:
        raise ToolError("summa musbat bo'lsin")
    return d


def _day(v):
    if not v:
        return timezone.localdate().isoformat()
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ToolError(f"sana noto'g'ri: {v} (YYYY-MM-DD)")


def _order(ctx, number):
    num = str(number or "").strip().lstrip("№#")
    if not num.isdigit():
        raise ToolError("buyurtma raqami kerak (masalan 3220)")
    rows, _c = _rows(_get(ctx, "/api/orders/", {"search": num, "page_size": 5}))
    o = next((r for r in rows if str(r.get("number")) == num), None)
    if not o:
        raise ToolError(f"№{num} buyurtma topilmadi (yoki xodim uni ko'ra olmaydi)")
    return o


def _sale(ctx, number):
    num = str(number or "").strip().lstrip("№#")
    if not num.isdigit():
        raise ToolError("sotuv raqami kerak")
    rows, _c = _rows(_get(ctx, "/api/sales/", {"search": num, "page_size": 5}))
    s = next((r for r in rows if str(r.get("number")) == num), None)
    if not s:
        raise ToolError(f"№{num} sotuv topilmadi")
    return s


def _pick_one(items, query, name_of, what):
    """Nom bo'yicha bitta: aniq mos — o'sha; bittagina topilsa — o'sha; ko'p bo'lsa — aniqlashtirish so'raladi."""
    q = (query or "").strip().lower()
    exact = [x for x in items if name_of(x).strip().lower() == q]
    if len(exact) == 1:
        return exact[0]
    if len(items) == 1:
        return items[0]
    if not items:
        return None
    names = "; ".join(name_of(x) for x in items[:6])
    raise ToolError(f"bir nechta {what} mos keldi: {names} — xodimdan qaysi biri ekanini so'rang")


def _counterparty(ctx, name, create_ok=False):
    q = (name or "").strip()
    if len(q) < 2:
        raise ToolError("mijoz nomi kerak")
    rows, _c = _rows(_get(ctx, "/api/crm/counterparties/", {"search": q, "page_size": 6}))
    one = _pick_one(rows, q, lambda r: f"{r.get('name')}" + (f" ({r['phone']})" if r.get("phone") else ""), "kontragent")
    if one:
        return one
    if create_ok:
        return None
    raise ToolError(f"«{q}» kontragentlarda topilmadi")


def _acc_label(a):
    cur = a.get("currency") or ""
    shown = cur in a["name"] or (cur == "UZS" and "so'm" in a["name"].lower())
    return a["name"] if shown else f"{a['name']} ({cur})"


def _account(ctx, name, currency):
    data = _get(ctx, "/api/finance/accounts/")
    accs = [a for a in (data.get("results") if isinstance(data, dict) else data) or [] if a.get("is_active", True)]
    if name:
        accs = [a for a in accs if (name or "").strip().lower() in a["name"].lower()] or accs
    same = [a for a in accs if a.get("currency") == currency]
    pool = same or accs  # avval buyurtma valyutasidagi kassalar
    if not pool:
        raise ToolError("xodimga ochiq kassa/hisob yo'q")
    if len(pool) == 1:
        return pool[0]
    one = _pick_one(pool, name, _acc_label, "kassa")
    return one


# ------------------------------------------------------------------ qoralamalar
# har biri: dict(title, lines, note, calls, result_url, edit_url, amount, currency, check, need)
# need — saytdagi o'z kaliti (istalgani yetarli); check — tasdiqlashda solishtiriladigan holat


def build_create_order(ctx, a):
    client_name = (a.get("client") or "").strip()
    cp = _counterparty(ctx, client_name, create_ok=True)
    cur = (a.get("currency") or "UZS").upper()
    if cur not in ("UZS", "USD"):
        raise ToolError("valyuta UZS yoki USD")
    amount = _amount(a.get("amount")) if a.get("amount") not in (None, "") else None
    plan = _day(a.get("plan_date")) if a.get("plan_date") else None
    note = (a.get("note") or "").strip()[:500]
    body = {"date": timezone.localdate().isoformat(), "currency": cur, "amount": str(amount or 0), "plan_date": plan, "note": note}
    calls, lines = [], []
    if cp:
        body["client"] = cp["id"]
        lines.append(["Mijoz", cp["name"] + (f" · {cp['phone']}" if cp.get("phone") else "")])
    else:
        new = {"name": client_name}
        if a.get("client_phone"):
            new["phone"] = str(a["client_phone"])[:30]
        calls.append({"method": "post", "path": "/api/crm/counterparties/", "body": new, "as": "client"})
        body["client"] = "$client"
        lines.append(["Mijoz", f"{client_name} — yangi, kontragentlarga qo'shiladi"])
    if amount is not None:
        lines.append(["Summa", money(amount, cur)])
    if plan:
        lines.append(["Topshirish muddati", plan])
    if note:
        lines.append(["Izoh", note])
    calls.append({"method": "post", "path": "/api/orders/", "body": body})
    return dict(title="Yangi buyurtma", lines=lines, note="Buyurtma «Yangi» holatida yaratiladi", calls=calls,
                result_url="/orders/{id}", result_label="Buyurtma №{number}", edit_url="/orders",
                amount=amount, currency=cur, check=None, need=["orders:create"] + ([] if cp else ["counterparties:create"]))


def build_order_payment(ctx, a):
    o = _order(ctx, a.get("order_number"))
    amount = _amount(a.get("amount"))
    acc = _account(ctx, a.get("account"), o["currency"])
    day = _day(a.get("date"))
    debt = Decimal(str(o.get("debt") or 0))
    lines = [["Buyurtma", f"№{o['number']} · {o.get('client_name') or ''}"], ["Summa", money(amount, acc["currency"])],
             ["Kassa / hisob", _acc_label(acc)], ["Sana", day]]
    if acc["currency"] == o["currency"]:
        note = f"Qarz: {money(debt, o['currency'])} → {money(debt - amount, o['currency'])}"
    else:
        note = f"Buyurtma {o['currency']} da, to'lov {acc['currency']} da — sana kursi bo'yicha hisoblanadi"
    body = {"date": day, "kind": "client_payment", "account": acc["id"], "amount": str(amount), "order": o["id"],
            "client": o.get("client"), "description": (a.get("note") or "")[:300]}
    return dict(title="Buyurtmaga to'lov qabul qilish", lines=lines, note=note,
                calls=[{"method": "post", "path": "/api/finance/transactions/", "body": body}],
                result_url=f"/orders/{o['id']}", result_label=f"Buyurtma №{o['number']}", edit_url=f"/orders/{o['id']}",
                amount=amount, currency=acc["currency"], check=str(debt), money=True,
                need=["orders.payments:create", "finance.payments:create"], recheck=("order", a.get("order_number")))


def build_sale_payment(ctx, a):
    s = _sale(ctx, a.get("sale_number"))
    amount = _amount(a.get("amount"))
    acc = _account(ctx, a.get("account"), s.get("currency"))
    day = _day(a.get("date"))
    debt = Decimal(str(s.get("debt") or 0))
    lines = [["Sotuv", f"№{s['number']} · {s.get('client_name') or ''}"], ["Summa", money(amount, acc["currency"])],
             ["Kassa / hisob", _acc_label(acc)], ["Sana", day]]
    note = f"Qarz: {money(debt, s['currency'])} → {money(debt - amount, s['currency'])}" if acc["currency"] == s.get("currency") else ""
    return dict(title="Sotuvga to'lov qabul qilish", lines=lines, note=note,
                calls=[{"method": "post", "path": f"/api/sales/{s['id']}/pay/",
                        "body": {"account": acc["id"], "amount": str(amount), "date": day, "description": (a.get("note") or "")[:300]}}],
                result_url="/sales", result_label=f"Sotuv №{s['number']}", edit_url="/sales",
                amount=amount, currency=acc["currency"], check=str(debt), money=True,
                need=["sales.payments:create", "finance.payments:create"], recheck=("sale", a.get("sale_number")))


def build_order_status(ctx, a):
    o = _order(ctx, a.get("order_number"))
    new = a.get("status")
    if new not in STATUS_NAMES:
        raise ToolError("holat: " + ", ".join(STATUS_NAMES))
    if o.get("status") == new:
        raise ToolError(f"buyurtma allaqachon «{STATUS_NAMES[new]}» holatida")
    lines = [["Buyurtma", f"№{o['number']} · {o.get('client_name') or ''}"],
             ["Holat", f"{o.get('status_display') or STATUS_NAMES.get(o.get('status'), o.get('status'))} → {STATUS_NAMES[new]}"]]
    return dict(title="Buyurtma holatini o'zgartirish", lines=lines, note="",
                calls=[{"method": "post", "path": f"/api/orders/{o['id']}/set_status/", "body": {"status": new}}],
                result_url=f"/orders/{o['id']}", result_label=f"Buyurtma №{o['number']}", edit_url=f"/orders/{o['id']}",
                check=o.get("status"), need=["orders.status:edit"], recheck=("order", a.get("order_number"), "status"))


def build_order_reserve(ctx, a):
    o = _order(ctx, a.get("order_number"))
    on = a.get("reserve") is not False
    lines = [["Buyurtma", f"№{o['number']} · {o.get('client_name') or ''}"], ["Rezerv", "qo'yiladi" if on else "olinadi"]]
    return dict(title="Rezerv qo'yish" if on else "Rezervni olish", lines=lines,
                note="Buyurtma materiallari omborda band qilinadi" if on else "Band qilingan materiallar bo'shatiladi",
                calls=[{"method": "post", "path": f"/api/orders/{o['id']}/reserve/", "body": {"reserve": on}}],
                result_url=f"/orders/{o['id']}", result_label=f"Buyurtma №{o['number']}", edit_url=f"/orders/{o['id']}",
                check=None, need=["orders.reserve:edit"])


def build_counterparty_note(ctx, a):
    cp = _counterparty(ctx, a.get("counterparty"))
    text = (a.get("text") or "").strip()
    if not text:
        raise ToolError("hodisa matni kerak")
    return dict(title="Kontragentga hodisa yozish", lines=[["Kontragent", cp["name"]], ["Matn", text[:1000]]], note="",
                calls=[{"method": "post", "path": "/api/crm/notes/", "body": {"counterparty": cp["id"], "text": text[:1000]}}],
                result_url=f"/counterparties/{cp['id']}", result_label=cp["name"], edit_url=f"/counterparties/{cp['id']}",
                check=None, need=["counterparties.events:create"])


def build_production_done(ctx, a):
    o = _order(ctx, a.get("order_number"))
    tasks, _c = _rows(_get(ctx, "/api/production/tasks/", {"order": o["id"]}))
    open_ = [t for t in tasks if t.get("status") != "done" and Decimal(str(t.get("remaining") or 0)) > 0]
    stage = (a.get("stage") or "").strip().lower()
    if stage:
        open_ = [t for t in open_ if stage in f"{t.get('department_name', '')} {t.get('operation_name', '')}".lower()]
    if not open_:
        raise ToolError(f"№{o['number']} buyurtmada bajariladigan bosqich topilmadi" + (f" («{a.get('stage')}»)" if stage else ""))
    if len(open_) > 1:
        names = "; ".join(f"{t.get('department_name')} · {t.get('operation_name')} (qoldi {t.get('remaining')} {t.get('unit') or ''})" for t in open_[:6])
        raise ToolError(f"bir nechta bosqich: {names} — qaysi biri?")
    t = open_[0]
    qty = _amount(a.get("qty") or t.get("remaining"))
    remaining = Decimal(str(t.get("remaining") or 0))
    emp = None
    who = (a.get("employee") or "").strip()
    if who:
        pool = [x for x in t.get("assigned") or [] if who.lower() in x["name"].lower()]
        if not pool:
            rows, _c = _rows(_get(ctx, "/api/hr/employees/", {"search": who, "is_active": "true"}))
            pool = [{"id": r["id"], "name": r.get("full_name") or r.get("name")} for r in rows]
        emp = _pick_one(pool, who, lambda x: x["name"], "xodim")
        if not emp:
            raise ToolError(f"«{who}» xodim topilmadi")
    elif len(t.get("assigned") or []) == 1:
        emp = t["assigned"][0]
    day = _day(a.get("date"))
    lines = [["Buyurtma", f"№{o['number']} · {o.get('client_name') or ''}"],
             ["Bosqich", f"{t.get('department_name')} · {t.get('operation_name')}"],
             ["Bajarildi", f"{qty} {t.get('unit') or ''} (qolgan {remaining})"], ["Kim bajardi", emp["name"] if emp else "—"], ["Sana", day]]
    body = {"qty": str(qty), "date": day, **({"employee": emp["id"]} if emp else {})}
    return dict(title="Bosqich qismini bajarildi deb belgilash", lines=lines,
                note="Ishbay haq bajargan xodimga yoziladi" if emp else "Xodim tanlanmagan — ishbay haq yozilmaydi",
                calls=[{"method": "post", "path": f"/api/production/tasks/{t['id']}/complete/", "body": body}],
                result_url="/production", result_label=f"Buyurtma №{o['number']}", edit_url="/production",
                check=str(remaining), need=["production.board:edit"], recheck=("task", o["id"], t["id"]))


# ------------------------------------------------------------------ ro'yxat (model uchun tavsif)
def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


S = {"type": "string"}
NUM = {"type": "number"}
DATE = {"type": "string", "description": "YYYY-MM-DD; bo'sh — bugun"}
ORDER_NO = {"type": "string", "description": "Buyurtma raqami, masalan 3220"}
ACCOUNT = {"type": "string", "description": "Kassa/hisob nomi (bo'sh — buyurtma valyutasidagi yagona kassa; bir nechta bo'lsa so'rang)"}

ACTIONS = [
    ("propose_create_order", build_create_order, "Yangi buyurtma qoralamasi (mijoz topilmasa yangi mijoz ham qo'shiladi).",
     _schema({"client": S, "client_phone": S, "amount": NUM, "currency": {"type": "string", "enum": ["UZS", "USD"]},
              "plan_date": {"type": "string", "description": "Topshirish muddati YYYY-MM-DD"}, "note": {"type": "string", "description": "Nima: mahsulot, hajm (masalan «50 kv termo»), shartnoma"}},
             ["client"]), False),
    ("propose_order_payment", build_order_payment, "Buyurtmaga mijoz to'lovini qabul qilish qoralamasi.",
     _schema({"order_number": ORDER_NO, "amount": NUM, "account": ACCOUNT, "date": DATE, "note": S}, ["order_number", "amount"]), True),
    ("propose_sale_payment", build_sale_payment, "Sotuvga to'lov qabul qilish qoralamasi.",
     _schema({"sale_number": S, "amount": NUM, "account": ACCOUNT, "date": DATE, "note": S}, ["sale_number", "amount"]), True),
    ("propose_order_status", build_order_status, "Buyurtma holatini o'zgartirish qoralamasi.",
     _schema({"order_number": ORDER_NO, "status": {"type": "string", "enum": list(STATUS_NAMES)}}, ["order_number", "status"]), False),
    ("propose_order_reserve", build_order_reserve, "Buyurtma materiallariga rezerv qo'yish (reserve=true) yoki olish (false).",
     _schema({"order_number": ORDER_NO, "reserve": {"type": "boolean"}}, ["order_number", "reserve"]), False),
    ("propose_counterparty_note", build_counterparty_note, "Mijoz/yetkazuvchi kartasiga hodisa yoki eslatma yozish qoralamasi.",
     _schema({"counterparty": S, "text": S}, ["counterparty", "text"]), False),
    ("propose_production_done", build_production_done,
     "Buyurtmaning ishlab chiqarish bosqichidan bir qismini bajarildi deb belgilash (kim bajardi bilan) qoralamasi.",
     _schema({"order_number": ORDER_NO, "stage": {"type": "string", "description": "Bo'lim yoki operatsiya nomi"}, "qty": NUM,
              "employee": {"type": "string", "description": "Kim bajardi (xodim ismi)"}, "date": DATE}, ["order_number"]), False),
]
BY_NAME = {a[0]: a for a in ACTIONS}
INSTRUCTION = ("Tasdiqlash kartasi xodimga ko'rsatildi (Tasdiqlash / O'zgartirish / Bekor). Amal HALI BAJARILMAGAN — buni aytmang. "
               "Bir-ikki gap bilan kartani tekshirib «Tasdiqlash» ni bosishini so'rang.")


def available(user, cfg):
    """Shu xodim uchun qaysi amal vositalari modelga beriladi."""
    company = getattr(user, "company", None)
    if not cfg or not cfg.actions_enabled or not user.can("ai.actions", "edit") or (company and company.read_only):
        return []
    return [a for a in ACTIONS if cfg.money_actions or not a[4]]


def definitions(user, cfg):
    return [{"name": n, "description": d, "input_schema": s} for n, _f, d, s, _m in available(user, cfg)]


def _allowed(user, need):
    return any(user.can(k.partition(":")[0], k.partition(":")[2] or "view") for k in need)


def card(a):
    return {"id": a.id, "tool": a.tool, "title": a.title, "status": a.status, "status_display": a.get_status_display(),
            "lines": a.preview.get("lines", []), "note": a.preview.get("note", ""), "edit_url": a.preview.get("edit_url"),
            "amount": str(a.amount) if a.amount is not None else None, "currency": a.currency, "result": a.result, "error": a.error,
            "expires_at": a.expires_at, "confirmed_at": a.confirmed_at, "created_at": a.created_at,
            "user": a.user_id, "user_name": a.user.full_name}


def propose(ctx, name, args, run=None):
    """Qoralama yaratadi. (model uchun natija, qadam yozuvi)."""
    item = BY_NAME.get(name)
    user = ctx["user"]
    cfg = AiSettings.objects.filter().first()
    if not item or item not in available(user, cfg):
        return ({"error": "action_unavailable", "message": "Bu xodim uchun AI orqali amal o'chirilgan"},
                {"tool": name, "label": "Amal o'chirilgan", "source": "Amal", "ok": False})
    _n, build, _d, _s, _m = item
    try:
        d = build(ctx, args if isinstance(args, dict) else {})
    except ToolError as e:
        msg = str(e)
        if msg == "ruxsat_yoq":
            msg = "xodimda bu ma'lumotni ko'rish huquqi yo'q"
        return {"error": msg}, {"tool": name, "label": f"Amal tayyorlanmadi — {msg}", "source": "Amal", "ok": False}
    if not _allowed(user, d["need"]):
        return ({"error": "permission_denied", "message": f"Xodimda «{d['title']}» amaliga huquq yo'q"},
                {"tool": name, "label": f"{d['title']} — huquq yo'q", "source": "Amal", "ok": False})
    a = AiAction.objects.create(
        conversation=run.conversation if run else None, run=run, user=user, tool=name, params=args or {},
        preview={k: d.get(k) for k in ("lines", "note", "result_url", "result_label", "edit_url", "check", "need", "recheck")},
        calls=d["calls"], title=d["title"], amount=d.get("amount"), currency=d.get("currency") or "",
        expires_at=timezone.now() + TTL)
    summary = {"action_id": a.id, "status": "awaiting_confirmation", "title": d["title"], "details": dict(d["lines"]),
               **({"result": d["note"]} if d.get("note") else {}), "instruction": INSTRUCTION}
    return summary, {"tool": name, "label": d["title"], "source": "Amal", "ok": True, "action": a.id}


def _subst(body, saved):
    return {k: (saved.get(v[1:]) if isinstance(v, str) and v.startswith("$") else v) for k, v in body.items()}


def _recheck(ctx, a):
    """Holat qoralamadan keyin o'zgarmaganmi (to'lov boshqa yo'l bilan kiritilgan, status o'zgargan…)."""
    spec, check = a.preview.get("recheck"), a.preview.get("check")
    if not spec or check is None:
        return
    kind = spec[0]
    if kind == "order":
        o = _order(ctx, spec[1])
        now = o.get(spec[2]) if len(spec) > 2 else str(Decimal(str(o.get("debt") or 0)))
    elif kind == "sale":
        now = str(Decimal(str(_sale(ctx, spec[1]).get("debt") or 0)))
    elif kind == "task":
        t = _get(ctx, f"/api/production/tasks/{spec[2]}/")
        now = str(Decimal(str(t.get("remaining") or 0)))
    else:
        return
    if str(now) != str(check):
        raise Changed("Holat o'zgardi: qoralamadan keyin ma'lumot yangilangan — AI dan qayta so'rang")


def confirm(action_id, user, branch_id=None):
    """Tasdiqlash: huquq va holat qayta tekshiriladi, keyin saytning o'z API'si chaqiriladi. Qaytaradi: AiAction."""
    ctx = {"user": user, "branch_id": branch_id}
    with transaction.atomic():
        a = AiAction.objects.select_for_update().get(pk=action_id, user=user)
        if a.status != AiAction.Status.PENDING:
            return a
        if a.expires_at < timezone.now():
            a.status, a.error = AiAction.Status.EXPIRED, "Qoralama eskirdi (10 daqiqa) — AI dan qayta so'rang"
            a.save(update_fields=["status", "error"])
            return a
        cfg = AiSettings.objects.filter().first()
        item = BY_NAME.get(a.tool)
        if not item or item not in available(user, cfg) or not _allowed(user, a.preview.get("need") or []):
            a.status, a.error = AiAction.Status.ERROR, "Huquq yo'q yoki AI orqali amallar o'chirilgan"
            a.save(update_fields=["status", "error"])
            return a
        try:
            with transaction.atomic():
                _recheck(ctx, a)
                saved, last = {}, None
                token = set_via(a.id)
                try:
                    for c in a.calls:
                        status, data = call_api(ctx, c["path"], method=c["method"], body=_subst(c.get("body") or {}, saved))
                        if status >= 400:
                            raise Changed(_detail(data, status))
                        if c.get("as") and isinstance(data, dict):
                            saved[c["as"]] = data.get("id")
                        last = data if isinstance(data, dict) else {}
                finally:
                    reset_via(token)
        except (Changed, ToolError) as e:
            a.status, a.error = AiAction.Status.ERROR, str(e)[:300]
            a.save(update_fields=["status", "error"])
            return a
        url = (a.preview.get("result_url") or "").format(**{k: v for k, v in (last or {}).items() if isinstance(v, (int, str))})
        label = (a.preview.get("result_label") or "").format(**{k: v for k, v in (last or {}).items() if isinstance(v, (int, str))})
        a.status, a.confirmed_at = AiAction.Status.DONE, timezone.now()
        a.result = {"id": (last or {}).get("id"), "url": url, "label": label}
        a.save(update_fields=["status", "confirmed_at", "result"])
        return a


def _detail(data, status):
    if status == 402:
        return "Muddat tugagan: faqat ko'rish rejimi"
    if status in (401, 403):
        return "Bu amalga huquq yo'q"
    if isinstance(data, dict):
        if data.get("detail"):
            return str(data["detail"])
        parts = []
        for k, v in data.items():
            v = v[0] if isinstance(v, list) and v else v
            parts.append(f"{k}: {v}")
        return "; ".join(parts) or f"xato {status}"
    if isinstance(data, list) and data:
        return str(data[0])
    return f"xato {status}"


def cancel(action_id, user):
    with transaction.atomic():
        a = AiAction.objects.select_for_update().get(pk=action_id, user=user)
        if a.status == AiAction.Status.PENDING:
            a.status = AiAction.Status.CANCELLED
            a.save(update_fields=["status"])
        return a
