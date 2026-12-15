"""AI vositalari: faqat o'qish. Har vosita saytning o'z API'sini kirgan xodim nomidan chaqiradi — huquq, ko'rish doirasi,
filial, yashirin foyda va summalar saytdagi bilan aynan bir xil (alohida tekshiruv yozilmaydi, ular o'zi ishlaydi).
Natija qisqartiriladi (≤ 50 qator) va maxfiy maydonlar olib tashlanadi. Bazaga hech narsa yozilmaydi.

Yangi vosita: shu faylda funksiya + TOOLS ro'yxatiga yozuv."""
import contextvars
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from django.urls import Resolver404, resolve
from rest_framework.test import APIRequestFactory, force_authenticate

from . import guide

MAX_ROWS = 50
_factory = APIRequestFactory()

# AI ga hech qachon yuborilmaydi: parollar, kalitlar, bank rekvizitlari, shaxsiy hujjatlar
SENSITIVE = re.compile(r"(pass|token|secret|api_?key|vault|bank_|mfo|account_number|passport|pinfl|jshshir|avatar|logo|signature)", re.I)
# hajmni kamaytirish: ko'rinish va texnik maydonlar
NOISE = {"extra", "created_at", "updated_at", "state_color", "status_color", "group_list", "can_produce", "production_pending", "volumes"}


class ToolError(Exception):
    pass


def scrub(obj, depth=0):
    if depth > 6:
        return None
    if isinstance(obj, dict):
        return {k: scrub(v, depth + 1) for k, v in obj.items() if not SENSITIVE.search(str(k)) and k not in NOISE}
    if isinstance(obj, (list, tuple)):
        return [scrub(v, depth + 1) for v in obj]
    if isinstance(obj, Decimal):
        return str(obj)
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


def call_api(ctx, path, params=None, method="get", body=None):
    """Saytning API manzilini xodim nomidan ichkaridan chaqiradi (HTTP'siz). (status, data).
    method="post" — faqat tasdiqlangan AI amali uchun (apps.ai.actions.confirm)."""
    extra = {"HTTP_X_BRANCH": str(ctx["branch_id"])} if ctx.get("branch_id") else {}
    if method == "get":
        req = _factory.get(path, {k: v for k, v in (params or {}).items() if v not in (None, "")}, **extra)
    else:
        req = getattr(_factory, method)(path, body or {}, format="json", **extra)
    force_authenticate(req, user=ctx["user"])
    try:
        match = resolve(path)
    except Resolver404:
        return 404, None
    # alohida kontekstda: ichki so'rov o'rnatgan kompaniya/filial/audit foydalanuvchisi tashqariga chiqmaydi
    resp = contextvars.copy_context().run(match.func, req, *match.args, **match.kwargs)
    return resp.status_code, getattr(resp, "data", None)


def _get(ctx, path, params=None):
    status, data = call_api(ctx, path, params)
    if status in (401, 403):
        raise ToolError("ruxsat_yoq")
    if status == 404:
        raise ToolError("topilmadi")
    if status >= 400:
        detail = data.get("detail") if isinstance(data, dict) else None
        raise ToolError(str(detail or data or f"xato {status}")[:200])
    return data


def _rows(data):
    if isinstance(data, dict):
        return data.get("results") or data.get("rows") or [], data.get("count")
    return list(data or []), None


def _pick(row, fields):
    return {f: row[f] for f in fields if f in row and row[f] not in (None, "", [], {})}


def _limit(args, default=10):
    try:
        return max(1, min(MAX_ROWS, int(args.get("limit") or default)))
    except (TypeError, ValueError):
        return default


def _date(v):
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ToolError(f"sana noto'g'ri: {v} (YYYY-MM-DD kerak)")


def _dec(v):
    try:
        return Decimal(str(v))
    except (InvalidOperation, TypeError):
        return Decimal("0")


def _totals(rows, field):
    out = {}
    for r in rows:
        cur = r.get("currency") or "?"
        out[cur] = out.get(cur, Decimal("0")) + _dec(r.get(field))
    return {k: str(v) for k, v in out.items()}


# ------------------------------------------------------------------ vositalar
def help_search(ctx, args):
    found = guide.search(ctx["user"], args.get("query") or "")
    return {"results": found} if found else {"results": [], "note": "Qo'llanmada mos bo'lim topilmadi"}


ORDER_FIELDS = ["id", "number", "date", "client_name", "currency", "amount", "paid", "debt", "status_display", "plan_date",
                "is_overdue", "overdue_days", "progress", "manager_name", "operator_name", "branch_name", "is_sold", "note"]


def list_orders(ctx, args):
    limit = _limit(args)
    want_debt = args.get("has_debt") is True
    params = {"search": args.get("search"), "status": args.get("status"), "date_from": _date(args.get("date_from")),
              "date_to": _date(args.get("date_to")), "ordering": args.get("ordering"),
              "has_debt": "true" if want_debt else None, "overdue": "true" if args.get("overdue") is True else None,
              "page_size": MAX_ROWS if want_debt else limit}
    rows, count = _rows(_get(ctx, "/api/orders/", params))
    rows = [_pick(r, ORDER_FIELDS) for r in rows]
    out = {"count": count if count is not None else len(rows)}
    if want_debt:  # qarz bo'yicha kattasidan (har valyuta ichida)
        out["debt_total_shown"] = _totals(rows, "debt")
        rows.sort(key=lambda r: -_dec(r.get("debt")))
    out["rows"] = rows[:limit]
    if out["count"] > len(out["rows"]):
        out["note"] = f"{out['count']} tadan {len(out['rows'])} tasi ko'rsatildi — to'liq ro'yxat Buyurtmalar sahifasida"
    return out


def get_order(ctx, args):
    num = str(args.get("number") or "").strip().lstrip("№#")
    if not num.isdigit():
        raise ToolError("buyurtma raqami kerak (masalan 3220)")
    rows, _c = _rows(_get(ctx, "/api/orders/", {"search": num, "page_size": 5}))
    match = next((r for r in rows if str(r.get("number")) == num), None)
    if not match:
        raise ToolError("topilmadi")
    d = _get(ctx, f"/api/orders/{match['id']}/")
    out = _pick(d, ORDER_FIELDS + ["production_date", "delivered_at", "stage", "kv", "reserve", "sale_debt"])
    out["items"] = [_pick(i, ["product_name", "name", "code", "qty", "unit", "price", "discount", "amount", "total"]) for i in (d.get("items") or [])][:30]
    out["production"] = [_pick(p, ["number", "status_display", "progress", "title"]) for p in (d.get("production_orders") or [])][:10]
    out["page"] = f"/orders/{match['id']}"
    return out


SALE_FIELDS = ["number", "date", "client_name", "currency", "total", "discount", "paid", "debt", "status_display", "order_number",
               "seller_name", "branch_name", "warehouse_name"]


def list_sales(ctx, args):
    limit = _limit(args)
    params = {"search": args.get("search"), "status": args.get("status"), "date_from": _date(args.get("date_from")),
              "date_to": _date(args.get("date_to")), "page_size": limit}
    rows, count = _rows(_get(ctx, "/api/sales/", params))
    rows = [_pick(r, SALE_FIELDS) for r in rows]
    return {"count": count if count is not None else len(rows), "rows": rows, "total_shown": _totals(rows, "total")}


STOCK_FIELDS = ["material_name", "code", "sku", "unit", "warehouse_name", "qty", "reserved", "available", "min_qty",
                "state_display", "avg_cost", "currency", "value"]


def stock_levels(ctx, args):
    limit = _limit(args, 15)
    params = {"search": args.get("search"), "below_min": "1" if args.get("below_min") is True else None}
    rows, count = _rows(_get(ctx, "/api/warehouse/stock/", params))
    total = len(rows) if count is None else count
    return {"count": total, "rows": [_pick(r, STOCK_FIELDS) for r in rows[:limit]],
            **({"note": f"{total} tadan {limit} tasi ko'rsatildi"} if total > limit else {})}


def find_counterparty(ctx, args):
    q = (args.get("query") or "").strip()
    if len(q) < 2:
        raise ToolError("kamida 2 harf kerak")
    rows, _c = _rows(_get(ctx, "/api/crm/counterparties/", {"search": q, "page_size": 6}))
    out = []
    for r in rows[:6]:
        item = _pick(r, ["id", "name", "phone", "kind_display", "is_client", "is_supplier", "status_name", "owner_name", "orders_count", "address"])
        status, bal = call_api(ctx, "/api/finance/settlements/balance/", {"counterparty": r["id"]})
        if status == 200 and isinstance(bal, dict):
            item["balance"] = {"by_currency": bal.get("balance"), "total": bal.get("totals"), "base": bal.get("base"),
                               "meaning": "musbat — u bizga qarzdor, manfiy — biz unga qarzdormiz"}
        out.append(item)
    return {"count": len(out), "rows": out}


def debts(ctx, args):
    side = "supplier-debts" if args.get("side") == "suppliers" else "client-debts"
    d = _get(ctx, f"/api/finance/{side}/", {"display": args.get("currency")})
    limit = _limit(args, 15)
    return {"rows": (d.get("rows") or [])[:limit], "total": d.get("total"), "currency": d.get("display"), "rates": d.get("rates"),
            "count": len(d.get("rows") or [])}


def statement(ctx, args):
    cp = args.get("counterparty_id")
    if not cp:
        raise ToolError("counterparty_id kerak — avval find_counterparty bilan toping")
    d = _get(ctx, "/api/finance/settlements/statement/", {"counterparty": cp, "date_from": _date(args.get("date_from")),
                                                         "date_to": _date(args.get("date_to"))})
    d = scrub(d)
    for k in ("rows", "lines", "docs"):
        if isinstance(d.get(k), list) and len(d[k]) > MAX_ROWS:
            d[k] = d[k][-MAX_ROWS:]
            d["note"] = f"Oxirgi {MAX_ROWS} ta hujjat ko'rsatildi"
    return d


def cash_summary(ctx, args):
    return _get(ctx, "/api/finance/summary/")


def pnl(ctx, args):
    return _get(ctx, "/api/finance/pnl/", {"date_from": _date(args.get("date_from")), "date_to": _date(args.get("date_to")),
                                          "currency": (args.get("currency") or "").upper() or None})


def cash_flow(ctx, args):
    d = _get(ctx, "/api/finance/cash-flow/", {"date_from": _date(args.get("date_from")), "date_to": _date(args.get("date_to")), "group": "month"})
    return d


def production_status(ctx, args):
    d = _get(ctx, "/api/production/status/")
    names = {str(x["id"]): x["name"] for x in d.get("departments") or []}
    jobs = []
    for j in (d.get("jobs") or [])[:MAX_ROWS]:
        item = _pick(j, ["number", "title", "status_display", "plan_end", "progress"])
        item["stages"] = {names.get(k, k): {"progress": v.get("progress"), "state": v.get("done")} for k, v in (j.get("cells") or {}).items()}
        jobs.append(item)
    return {"jobs": jobs, "count": len(d.get("jobs") or []), "today": date.today().isoformat()}


def payroll(ctx, args):
    m = args.get("month")
    month = None
    if m:
        try:
            month = date.fromisoformat(str(m)[:7] + "-01").isoformat()
        except ValueError:
            raise ToolError("oy noto'g'ri (YYYY-MM kerak)")
    d = _get(ctx, "/api/hr/payroll/", {"month": month})
    keep = ["name", "department", "pay_system_display", "days", "norm", "salary", "piece", "bonus", "accrued", "advance", "deduction", "paid", "net"]
    return {"month": d.get("month"), "currency": d.get("currency"), "totals": d.get("totals"),
            "rows": [_pick(r, keep) for r in (d.get("rows") or [])][:MAX_ROWS]}


# ------------------------------------------------------------------ ro'yxat (model uchun tavsif)
def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


S = {"type": "string"}
DATE = {"type": "string", "description": "YYYY-MM-DD"}
LIMIT = {"type": "integer", "description": "Nechta qator (1–50)"}

TOOLS = [
    # (nomi, funksiya, tavsif, sxema, manba nomi, sahifa)
    ("help_search", help_search, "Search the in-app user guide (Qo'llanma) for how to do something in the ERP. Use for 'how do I…' questions.",
     _schema({"query": {"type": "string", "description": "Keywords in Uzbek, e.g. 'sotuv qaytarish'"}}, ["query"]), "Qo'llanma", "/guide"),
    ("list_orders", list_orders, "List customer orders (buyurtmalar) with filters. Returns amount, paid, debt per order in the order's own currency.",
     _schema({"search": {"type": "string", "description": "Order number or client name"},
              "status": {"type": "string", "enum": ["new", "confirmed", "in_production", "ready", "delivered", "cancelled"]},
              "has_debt": {"type": "boolean", "description": "Only orders with unpaid debt, sorted by debt"},
              "overdue": {"type": "boolean", "description": "Only orders past the delivery date"},
              "date_from": DATE, "date_to": DATE,
              "ordering": {"type": "string", "enum": ["-date", "date", "-amount", "amount", "plan_date", "-plan_date"]},
              "limit": LIMIT}), "Buyurtmalar", "/orders"),
    ("get_order", get_order, "Get one order by its number: items, payments state, production progress.",
     _schema({"number": {"type": "string", "description": "Order number, e.g. 3220"}}, ["number"]), "Buyurtma", "/orders"),
    ("list_sales", list_sales, "List sales (sotuvlar) with filters.",
     _schema({"search": S, "status": {"type": "string", "enum": ["draft", "completed", "cancelled"]}, "date_from": DATE, "date_to": DATE,
              "limit": LIMIT}), "Sotuvlar", "/sales"),
    ("stock_levels", stock_levels, "Warehouse stock: quantity, reserved, available, minimum. below_min=true for items below their minimum.",
     _schema({"search": {"type": "string", "description": "Product name or code"}, "below_min": {"type": "boolean"}, "limit": LIMIT}),
     "Ombor qoldiqlari", "/warehouse/stock"),
    ("find_counterparty", find_counterparty, "Find a client or supplier by name/phone; includes balance when the employee may see it.",
     _schema({"query": {"type": "string"}}, ["query"]), "Kontragentlar", "/counterparties"),
    ("debts", debts, "Debts: side=clients (who owes us) or suppliers (whom we owe). One display currency at today's rate.",
     _schema({"side": {"type": "string", "enum": ["clients", "suppliers"]}, "currency": {"type": "string", "enum": ["UZS", "USD"]},
              "limit": LIMIT}, ["side"]), "Qarzlar", "/finance"),
    ("statement", statement, "Reconciliation act (akt-sverka) for one counterparty over a period. Get counterparty_id from find_counterparty.",
     _schema({"counterparty_id": {"type": "integer"}, "date_from": DATE, "date_to": DATE}, ["counterparty_id"]), "Akt-sverka", "/counterparties"),
    ("cash_summary", cash_summary, "Cash and bank account balances, total client and supplier debts.",
     _schema({}), "Kassa va qarzlar", "/finance"),
    ("pnl", pnl, "Profit and loss (foyda-zarar) for a period. With currency: itemized report in one currency.",
     _schema({"date_from": DATE, "date_to": DATE, "currency": {"type": "string", "enum": ["UZS", "USD"]}}), "Foyda va zarar", "/finance"),
    ("cash_flow", cash_flow, "Cash flow by month: money in, out, balance.",
     _schema({"date_from": DATE, "date_to": DATE}), "Pul oqimi", "/finance"),
    ("production_status", production_status, "Production jobs and their stage progress by department, plan end dates.",
     _schema({}), "Ishlab chiqarish holati", "/production"),
    ("payroll", payroll, "Monthly payroll sheet: salary, piecework, bonus, advances, net to pay per employee.",
     _schema({"month": {"type": "string", "description": "YYYY-MM"}}), "Oylik vedomost", "/hr"),
]
BY_NAME = {t[0]: t for t in TOOLS}


def definitions():
    """API uchun vositalar ro'yxati — doim bir xil tartibda (kesh buzilmasin)."""
    return [{"name": n, "description": d, "input_schema": s} for n, _f, d, s, _src, _p in TOOLS]


def run(ctx, name, args):
    """(natija dict, qadam yozuvi). Xato bo'lsa natijada error."""
    tool = BY_NAME.get(name)
    if not tool:
        return {"error": f"noma'lum vosita: {name}"}, {"tool": name, "label": "Noma'lum vosita", "ok": False}
    _n, fn, _d, _s, source, page = tool
    try:
        data = scrub(fn(ctx, args if isinstance(args, dict) else {}))
        label = source
        if isinstance(data, dict) and isinstance(data.get("count"), int):
            label = f"{source} · {data['count']} ta"
        return data, {"tool": name, "label": label, "source": source, "page": data.get("page") if isinstance(data, dict) and data.get("page") else page, "ok": True}
    except ToolError as e:
        msg = str(e)
        if msg == "ruxsat_yoq":
            return ({"error": "permission_denied", "message": f"Xodimda «{source}» ma'lumotini ko'rish huquqi yo'q"},
                    {"tool": name, "label": f"{source} — huquq yo'q", "source": source, "ok": False})
        return {"error": msg}, {"tool": name, "label": f"{source} — {msg}", "source": source, "ok": False}
