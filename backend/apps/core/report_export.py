"""Hisobotni faylga aylantirish: sahifada turgan jadval (filtri, tartibi va tili bilan) Excel yoki CSV bo'ladi.

Bazadan hech narsa o'qilmaydi — faqat foydalanuvchi ekranida turgan qatorlar formatlanadi, shuning uchun alohida bo'lim
huquqi kerak emas (hisobotni ko'rish huquqi uni ochishda tekshirilgan) va muddat tugaganda ham ishlaydi.
"""
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated

MAX_ROWS, MAX_COLS = 20000, 60
NUMERIC = {"money", "qty", "pct", "int"}
FORMATS = {"pct": '0.0"%"', "int": "0", "qty": "#,##0.###"}


def _value(v, kind):
    if v is None or v == "":
        return None
    if kind in NUMERIC:
        try:
            n = Decimal(str(v))
        except InvalidOperation:
            return str(v)[:1000]
        return n if n.is_finite() and n.adjusted() < 30 else None
    if kind == "date":
        try:
            d = datetime.fromisoformat(str(v))
            return d.replace(tzinfo=None) if len(str(v)) > 10 else d.date()
        except ValueError:
            return str(v)[:1000]
    return str(v)[:5000]


def _text(v):
    if isinstance(v, datetime):
        return v.strftime("%d.%m.%Y %H:%M")
    if isinstance(v, date):
        return v.strftime("%d.%m.%Y")
    return v


def _xlsx(title, info, columns, rows, total):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    from apps.warehouse.excel import safe_append

    wb = Workbook()
    ws = wb.active
    ws.title = re.sub(r"[\[\]:*?/\\']", " ", title).strip()[:31] or "Hisobot"
    safe_append(ws, [title])
    ws.cell(1, 1).font = Font(bold=True, size=14)
    for line in info:
        safe_append(ws, [line])
        ws.cell(ws.max_row, 1).font = Font(color="666666")
    head = ws.max_row + 2
    for i, c in enumerate(columns, start=1):
        cell = ws.cell(head, i, c["label"])
        cell.data_type = "s"
        cell.font, cell.fill = Font(bold=True), PatternFill("solid", fgColor="E8EEF8")
        cell.alignment = Alignment(vertical="center", wrap_text=True, horizontal="right" if c["kind"] in NUMERIC else None)
    ws.freeze_panes = ws.cell(head + 1, 1)
    lines = [*rows, *([total] if total else [])]
    # hamma summa butun bo'lsa (so'm) — tiyinsiz ko'rsatiladi
    whole = {i for i in range(len(columns))
             if all(not isinstance(r["cells"][i], Decimal) or r["cells"][i] == r["cells"][i].to_integral_value() for r in lines)}
    widths = [len(c["label"]) for c in columns]
    for r in lines:
        safe_append(ws, r["cells"])
        n = ws.max_row
        for i, c in enumerate(columns):
            cell, v = ws.cell(n, i + 1), r["cells"][i]
            if isinstance(v, Decimal):
                cell.number_format = FORMATS.get(c["kind"]) or ("#,##0" if i in whole else "#,##0.00")
            elif isinstance(v, datetime):
                cell.number_format = "dd.mm.yyyy hh:mm"
            elif isinstance(v, date):
                cell.number_format = "dd.mm.yyyy"
            if r["bold"] or r is total:
                cell.font = Font(bold=True)
            if r is total:
                cell.border = Border(top=Side(style="thin"))
            if i == 0 and r["indent"]:
                cell.alignment = Alignment(indent=2 * r["indent"])
            shown = f"{v:,.2f}" if isinstance(v, Decimal) else str(_text(v) if v is not None else "")
            widths[i] = max(widths[i], *(len(x) for x in shown.split("\n")))
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(head, i).column_letter].width = min(max(w + 3, 9), 60)
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _row(r, columns):
    r = r if isinstance(r, dict) else {"cells": r}
    cells = list(r["cells"])[:len(columns)]
    cells += [None] * (len(columns) - len(cells))
    return {"cells": [_value(v, c["kind"]) for v, c in zip(cells, columns)],
            "bold": bool(r.get("bold")), "indent": min(max(int(r.get("indent") or 0), 0), 5)}


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def export_table(request):
    """{fmt: xlsx|csv, name, title, info: [], columns: [{label, kind}], rows: [[...] | {cells, bold, indent}], total?: [...]}
    kind: text | money | qty | pct | int | date."""
    from apps.warehouse.excel import XLSX, csv_response

    d = request.data
    try:
        columns = [{"label": str(c["label"])[:200], "kind": str(c.get("kind") or "text")} for c in d["columns"]]
        raw = list(d["rows"])
        if not 0 < len(columns) <= MAX_COLS:
            raise ValueError
        rows = [_row(r, columns) for r in raw[:MAX_ROWS]]
        total = _row(d["total"], columns) if d.get("total") else None
        info = [str(x)[:500] for x in d.get("info") or []][:20]
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise serializers.ValidationError({"detail": "Hisobot ma'lumoti noto'g'ri"})
    if len(raw) > MAX_ROWS:
        raise serializers.ValidationError({"detail": f"Juda ko'p qator ({len(raw)}). Davrni yoki filtrni qisqartiring"})
    title = str(d.get("title") or "Hisobot")[:200]
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(d.get("name") or "")).strip("-.")[:80] or "hisobot"
    if d.get("fmt") == "csv":
        lines = [[_text(v) for v in r["cells"]] for r in [*rows, *([total] if total else [])]]
        return csv_response([c["label"] for c in columns], lines, name)
    info.append(timezone.localtime().strftime("%d.%m.%Y %H:%M"))
    resp = HttpResponse(_xlsx(title, info, columns, rows, total), content_type=XLSX)
    resp["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return resp
