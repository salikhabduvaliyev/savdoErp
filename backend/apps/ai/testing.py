"""Soxta Claude mijozi — testlar va QA (demo baza) uchun; pul sarflamaydi, internet kerak emas.
settings.AI_CLIENT_FACTORY = "apps.ai.testing.fake_client". Savoldagi so'zlarga qarab bitta vositani chaqiradi,
keyin natijadan qisqa jadval yozadi. Haqiqiy model emas — faqat oqimni (vosita → javob) sinash uchun."""
import json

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
