"""Soxta Claude mijozi — testlar va QA (demo baza) uchun; pul sarflamaydi, internet kerak emas.
settings.AI_CLIENT_FACTORY = "apps.ai.testing.fake_client". Savoldagi so'zlarga qarab bitta vositani chaqiradi,
keyin natijadan qisqa jadval yozadi. Haqiqiy model emas — faqat oqimni (vosita → javob) sinash uchun."""
import json
import re

RULES = [
    (("qanday", "как"), "help_search", lambda q: {"query": q}),
    (("foyda", "tushum", "прибыл"), "pnl", lambda q: {}),
    (("kassa", "bankda", "pul bor"), "cash_summary", lambda q: {}),
    (("mijozlar qarzi", "qarzdorlar"), "debts", lambda q: {"side": "clients"}),
    (("qarzi bor", "qarz"), "list_orders", lambda q: {"has_debt": True, "limit": 5}),
    (("muddati o'tgan", "kechik"), "list_orders", lambda q: {"overdue": True, "limit": 5}),
    (("minimal", "qoldiq", "material"), "stock_levels", lambda q: {"below_min": True}),
    (("ishlab chiqarish",), "production_status", lambda q: {}),
    (("oylik", "vedomost"), "payroll", lambda q: {}),
]

MONTHS = {"yanvar": 1, "fevral": 2, "mart": 3, "aprel": 4, "may": 5, "iyun": 6, "iyul": 7, "avgust": 8, "sentabr": 9, "sentyabr": 9,
          "oktabr": 10, "oktyabr": 10, "noyabr": 11, "dekabr": 12}
AMOUNT = re.compile(r"(\d[\d\s.,]*?)\s*(mln|million|ming)?\s*(\$|usd|dollar|so'm|som|sum)\b|(\d[\d\s.,]*\d|\d)\s*(mln|million)\b|(\d+)\s*\$", re.I)
ORDER_NO = re.compile(r"(?:№|#|buyurtma\s*)(\d{3,6})|(\d{3,6})\s*(?:-?\s*buyurtma|raqamli)", re.I)


def _num(text):
    return float(text.replace(" ", "").replace(",", ".")) if text else None


def _amount(q):
    m = AMOUNT.search(q)
    if not m:
        return None, None, None
    if m.group(6):
        return float(m.group(6)), "USD", m
    raw, mult, cur = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(4), m.group(5), "")
    v = _num(raw)
    if mult and mult.lower() in ("mln", "million"):
        v *= 1_000_000
    elif mult and mult.lower() == "ming":
        v *= 1_000
    return v, ("USD" if (cur or "").lower() in ("$", "usd", "dollar") else "UZS"), m


def _date_in(q):
    from datetime import date

    m = re.search(r"(\d{1,2})\s*-?\s*(" + "|".join(MONTHS) + r")", q)
    if not m:
        return None
    today = date.today()
    d = date(today.year, MONTHS[m.group(2)], int(m.group(1)))
    return (d if d >= today else d.replace(year=today.year + 1)).isoformat()


def _action(q, raw):
    """Demo: oddiy jumladan amal (haqiqiy model emas — faqat namunaviy iboralar)."""
    phone = re.search(r"\+?998[\d\s-]{9,}\d|\b\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}\b", raw)
    if phone:  # telefon raqami summa bo'lib o'qilmasin (joylashuv saqlanadi)
        blank = " " * (phone.end() - phone.start())
        q, raw = q[:phone.start()] + blank + q[phone.end():], raw[:phone.start()] + blank + raw[phone.end():]
    amount, cur, am = _amount(q)
    on = ORDER_NO.search(q)
    order_no = (on.group(1) or on.group(2)) if on else None
    if "yangi buyurtma" in q or "buyurtma yarat" in q or "buyurtma qo'sh" in q or "buyurtma och" in q:
        start = raw.lower().find("buyurtma") + len("buyurtma")
        head = raw[start:]
        head = re.sub(r"^\s*(yarat|yaratish|qo'sh|qo'shish|och|ochish)\w*\s*:?", "", head, flags=re.I)
        head = re.sub(r"^\s*(mijoz|klient)\s*:?", "", head, flags=re.I)
        stop = re.search(r"\d|\$|\+|,|;|\b(shartnoma|summa|summasi|narx|muddat|topshirish|telefon|tel|uchun|kerak|kv)\b", head, re.I)
        name = (head[:stop.start()] if stop else head).strip(" ,:-.")
        name = name.title() if name.islower() else name
        args = {"client": name or "Yangi mijoz", "currency": cur or "UZS"}
        if amount:
            args["amount"] = amount
        if _date_in(q):
            args["plan_date"] = _date_in(q)
        kv = list(re.finditer(r"(\d+(?:[.,]\d+)?)\s*(?:kv\.?|m2|кв)\s*([^\W\d_]+)", raw, re.I))
        if kv:
            args["fields"] = {m.group(2): _num(m.group(1)) for m in kv}
        if phone:
            args["client_phone"] = re.sub(r"[\s-]", "", phone.group(0))
        rest = raw[start:]
        cut = [m.span() for m in kv] + ([am.span()] if am else [])
        for a_, b_ in sorted(((x - start, y - start) for x, y in cut), reverse=True):
            if a_ >= 0:
                rest = rest[:a_] + " " + rest[b_:]
        rest = rest.replace(name, " ", 1) if name else rest
        rest = re.sub(r"(topshirish\s+)?muddat\w*\s*:?\s*\d{1,2}\s*-?\s*[a-z']+(\s+(yani\s+)?bu\s+yil\w*)?", " ", rest, flags=re.I)
        rest = re.sub(r"\b(shartnoma\s+summasi|shartnoma|summasi|summa|mijoz|telefon|tel)\b", " ", rest, flags=re.I)
        rest = re.sub(r"\s+", " ", rest).strip(" ,.;:-")
        if len(re.sub(r"[^\w]", "", rest)) > 2:
            args["note"] = rest
        return "propose_create_order", args
    if ("to'lov" in q or "tolov" in q or "to'ladi" in q) and amount:
        acc = next((w for w in ("click", "payme", "naqd", "terminal", "plastik", "bank", "kassa") if w in q), None)
        if order_no:
            return "propose_order_payment", {"order_number": order_no, "amount": amount, **({"account": acc} if acc else {})}
    statuses = [("topshirildi", "delivered"), ("tayyor", "ready"), ("tasdiqla", "confirmed"), ("bekor", "cancelled"),
                ("ishlab chiqarishga", "in_production")]
    if order_no and ("holat" in q or "status" in q or any(w in q for w, _s in statuses)) and "bajarildi" not in q:
        st = next((s_ for w, s_ in statuses if w in q), None)
        if st:
            return "propose_order_status", {"order_number": order_no, "status": st}
    if order_no and ("rezerv" in q or "band qil" in q):
        return "propose_order_reserve", {"order_number": order_no, "reserve": "olib" not in q and "bo'shat" not in q}
    if "eslatma" in q or "hodisa" in q:
        m = re.match(r"\s*(.+?)\s*(?:ga|uchun)\s+(?:eslatma|hodisa)\w*\s*:?\s*(.*)$", raw, re.I)
        if m:
            return "propose_counterparty_note", {"counterparty": m.group(1), "text": m.group(2) or raw}
    if order_no and ("bajarildi" in q or "bajardi" in q):
        args = {"order_number": order_no}
        who = re.search(r"([A-ZА-Я][\w']+)\s+bajardi", raw)
        if who:
            args["employee"] = who.group(1)
        return "propose_production_done", args
    return None


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Block(_Obj):
    def to_dict(self):
        return dict(self.__dict__)


def _resp(blocks, stop):
    return _Obj(content=[_Block(**b) for b in blocks], stop_reason=stop, model="claude-opus-5-5",
                usage=_Obj(input_tokens=1200, output_tokens=180, cache_read_input_tokens=3000, cache_creation_input_tokens=0))


def _question(messages):
    for m in reversed(messages):
        if m["role"] == "user":
            texts = [b.get("text", "") for b in m["content"] if b.get("type") == "text" and not b.get("text", "").startswith("[Kontekst")]
            if texts:
                return texts[-1]
    return ""


def _money(v):
    try:
        return f"{float(v):,.0f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(v)


def _answer(name, data):
    if name.startswith("propose_"):
        if data.get("status") == "awaiting_confirmation":
            return f"Tasdiqlash kartasi tayyor: **{data['title']}**. Tekshirib, «Tasdiqlash» tugmasini bosing — shundan keyingina bajariladi."
        return "Amalni tayyorlab bo'lmadi: " + str(data.get("message") or data.get("error"))
    if "error" in data:
        if data["error"] == "permission_denied":
            return data["message"] + ". Kerak bo'lsa, rahbaringizdan shu huquqni so'rang."
        return "Ma'lumotni olib bo'lmadi: " + str(data["error"])
    if name == "help_search":
        r = data.get("results") or []
        if not r:
            return "Qo'llanmada bu haqda bo'lim topilmadi."
        top = r[0]
        steps = "\n".join(f"{i}. {p}" for i, p in enumerate(top["points"][:4], 1))
        return f"**{top['chapter']} — {top['section']}**\n\n{steps}\n\n[Qo'llanmada ochish]({top['guide_link']})"
    if name == "list_orders":
        rows = data.get("rows") or []
        if not rows:
            return "Bunday buyurtma topilmadi."
        t = "| № | Mijoz | Qarz | Muddat |\n|---|---|---|---|\n" + "\n".join(
            f"| [{r['number']}](/orders/{r['id']}) | {r.get('client_name', '')} | {_money(r.get('debt'))} {r.get('currency')} | {r.get('plan_date', '')} |" for r in rows)
        return f"Jami {data['count']} ta buyurtma. Eng kattalari:\n\n{t}\n\nSo'm va dollar alohida — ular qo'shilmaydi."
    if name == "stock_levels":
        rows = data.get("rows") or []
        if not rows:
            return "Minimaldan kam qolgan material yo'q."
        t = "| Material | Qoldiq | Minimal |\n|---|---|---|\n" + "\n".join(
            f"| {r['material_name']} | {r.get('qty')} {r.get('unit', '')} | {r.get('min_qty', '—')} |" for r in rows)
        return f"Minimaldan kam: {data['count']} ta.\n\n{t}"
    if name == "pnl":
        rev, net = data.get("revenue") or {}, data.get("net_profit") or {}
        lines = "\n".join(f"| {c} | {_money(rev.get(c))} | {_money(net.get(c))} |" for c in rev)
        return f"Davr: {data.get('date_from')} — {data.get('date_to')}\n\n| Valyuta | Tushum | Sof foyda |\n|---|---|---|\n{lines}"
    if name == "cash_summary":
        acc = (data.get("balances") or {}).get("accounts") or []
        lines = "\n".join(f"| {a['name']} | {_money(a['balance'])} {a['currency']} |" for a in acc)
        return f"| Hisob | Qoldiq |\n|---|---|\n{lines}"
    return "Ma'lumot olindi: " + json.dumps(data, ensure_ascii=False)[:300]


class _Messages:
    def create(self, **req):
        msgs = req.get("messages") or []
        last = msgs[-1] if msgs else {"content": []}
        results = [b for b in last.get("content", []) if isinstance(b, dict) and b.get("type") == "tool_result"]
        if results:  # vosita natijasi keldi — javob yoziladi
            prev = next(m for m in reversed(msgs[:-1]) if m["role"] == "assistant")
            call = next(b for b in prev["content"] if b.get("type") == "tool_use")
            data = json.loads(results[0]["content"])
            return _resp([{"type": "text", "text": _answer(call["name"], data)}], "end_turn")
        if req.get("max_tokens", 0) <= 16:  # kalitni tekshirish
            return _resp([{"type": "text", "text": "OK"}], "end_turn")
        q = _question(msgs).lower()
        if "ob-havo" in q or "погода" in q:
            return _resp([{"type": "text", "text": "Men faqat Akfa ERP bo'yicha yordam beraman: buyurtmalar, ombor, moliya, xodimlar va dastur bilan ishlash."}], "end_turn")
        act = _action(q, _question(msgs))
        if act:
            return _resp([{"type": "tool_use", "id": f"toolu_{abs(hash(q)) % 10**8}", "name": act[0], "input": act[1]}], "tool_use")
        for words, tool, args in RULES:
            if any(w in q for w in words):
                return _resp([{"type": "tool_use", "id": f"toolu_{abs(hash(q)) % 10**8}", "name": tool, "input": args(q)}], "tool_use")
        return _resp([{"type": "text", "text": "Savolni aniqroq yozing: qaysi buyurtma, mijoz yoki davr kerak?"}], "end_turn")


class _Beta:
    messages = _Messages()


class FakeClient:
    messages = _Messages()
    beta = _Beta()


def fake_client(cfg):
    return FakeClient()
