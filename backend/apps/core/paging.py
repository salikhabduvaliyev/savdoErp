"""Ro'yxatlarni sahifalab berish: ?page=1&page_size=50. `page` yuborilmasa — avvalgidek hammasi (tanlash oynalari uchun)."""

MAX_SIZE = 200


def _int(value, default):
    return int(value) if value and str(value).isascii() and str(value).isdecimal() and len(str(value)) < 10 else default


def page_slice(request, total):
    """So'ralgan sahifa chegarasi (slice). Oxirgi sahifadan keyingisi so'ralsa (yozuv o'chirilgan) — oxirgisi."""
    p = request.query_params
    if "page" not in p:
        return slice(None)
    size = min(max(_int(p.get("page_size"), 50), 1), MAX_SIZE)
    page = min(max(_int(p["page"], 1), 1), max(1, -(-total // size)))
    return slice((page - 1) * size, page * size)
