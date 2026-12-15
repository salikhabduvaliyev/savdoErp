"""API kalitni shifrlash (parollar bilan bir xil Fernet kaliti). Xato jim o'tkazilmaydi — kalit yo'qolmasin."""
from apps.accounts.vault import _fernet


def seal(raw):
    return _fernet().encrypt(raw.encode()).decode() if raw else ""


def unseal(token):
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except Exception:  # noqa: BLE001 — server kaliti almashgan: kalitni qayta kiritish kerak
        return ""


def hint(raw):
    raw = raw.strip()
    return (raw[:7] + "…" + raw[-4:]) if len(raw) > 14 else "…"
