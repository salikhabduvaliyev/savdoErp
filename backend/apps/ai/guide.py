"""Qo'llanmadan qidirish (help_search). Matn saytdagi Qo'llanma bilan bitta fayldan: frontend/src/pages/guide/chapters.json."""
import json
import re
from functools import lru_cache

from django.conf import settings

GUIDE_FILE = settings.BASE_DIR.parent / "frontend" / "src" / "pages" / "guide" / "chapters.json"


@lru_cache(maxsize=1)
def chapters():
    try:
        return json.loads(GUIDE_FILE.read_text(encoding="utf-8"))["chapters"]
    except (OSError, ValueError, KeyError):
        return []


def _allowed(user, item):
    if item.get("admin"):
        return bool(user.is_company_admin)
    need = item.get("need")
    return not need or any(user.can(k) for k in need)


_WORD = re.compile(r"[\w'ʻʼ‘’]+", re.U)


def _words(text):
    return {w.lower().replace("ʻ", "'").replace("’", "'").replace("‘", "'").replace("ʼ", "'") for w in _WORD.findall(text or "") if len(w) > 2}


def _stem(w):
    return w[:5]


def search(user, query, limit=3):
    """Eng mos bo'limlar: sarlavha, kirish matni va izohlar bo'yicha so'z mosligi. Xodimga ko'rinmaydigan bob chiqmaydi."""
    q = {_stem(w) for w in _words(query)}
    if not q:
        return []
    found = []
    for ch in chapters():
        if not _allowed(user, ch):
            continue
        for sec in ch.get("sections", []):
            if not _allowed(user, sec):
                continue
            head = _words(" ".join([ch["title"], sec.get("h", "")]))
            body = _words(" ".join([ch.get("intro", ""), *sec.get("points", []), sec.get("tip") or ""]))
            score = 3 * len(q & {_stem(w) for w in head}) + len(q & {_stem(w) for w in body})
            if score:
                found.append((score, ch, sec))
    found.sort(key=lambda x: -x[0])
    return [{
        "chapter": ch["title"], "section": sec.get("h"), "page": ch.get("page"), "guide_link": f"/guide/{ch['id']}",
        "points": sec.get("points", []), "tip": sec.get("tip"),
    } for _s, ch, sec in found[:limit]]
