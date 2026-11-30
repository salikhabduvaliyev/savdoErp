"""Yuklangan fayllar: turini tekshirish, muddatli imzoli havola va himoyalangan berish.

Fayl havolasini faqat API beradi (tizimga kirgan, huquqi bor foydalanuvchiga). Havolada muddat va imzo bor —
imzosiz, o'zgartirilgan yoki muddati o'tgan havola ishlamaydi. Havola 6–12 soat amal qiladi.
"""
import time
from urllib.parse import urlencode

from django.core.exceptions import SuspiciousOperation, ValidationError
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import FileResponse, Http404, HttpResponse
from django.utils.crypto import constant_time_compare, salted_hmac

WINDOW = 6 * 3600  # shu oraliqda havola bir xil qoladi (rasm keshlanishi uchun)

IMAGES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
# brauzer ichida ochiladigan turlar; qolgani faqat yuklab olinadi
INLINE = {**IMAGES, "pdf": "application/pdf"}
DOCUMENTS = {*INLINE, "heic", "doc", "docx", "xls", "xlsx", "csv", "txt", "dwg", "dxf", "zip", "rar"}
MAGIC = {"png": (b"\x89PNG",), "jpg": (b"\xff\xd8",), "jpeg": (b"\xff\xd8",), "gif": (b"GIF8",), "webp": (b"RIFF",), "pdf": (b"%PDF",)}


def _ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def check_upload(f, allowed=None, max_mb=20):
    """Yuklangan faylni tekshirish: hajmi, turi (kengaytma) va rasm/PDF bo'lsa — ichi ham shu turdami."""
    allowed = DOCUMENTS if allowed is None else allowed
    ext = _ext(f.name or "")
    if f.size > max_mb * 1024 * 1024:
        raise ValidationError(f"Fayl hajmi {max_mb} MB dan oshmasin")
    if ext not in allowed:
        raise ValidationError(f"Bu turdagi faylni yuklab bo'lmaydi. Mumkin: {', '.join(sorted(allowed))}")
    if ext in MAGIC:
        f.seek(0)
        head = f.read(1024)
        f.seek(0)
        ok = MAGIC[ext][0] in head if ext == "pdf" else head.startswith(MAGIC[ext])
        if not ok:
            raise ValidationError("Fayl ichi kengaytmasiga mos emas yoki fayl buzilgan")
    return f


def _sign(name, expires):
    return salted_hmac("erp.media", f"{name}|{expires}", algorithm="sha256").hexdigest()


class SignedMediaStorage(FileSystemStorage):
    def url(self, name):
        expires = (int(time.time()) // WINDOW + 2) * WINDOW
        clean = (name or "").replace("\\", "/")
        return f"{super().url(name)}?{urlencode({'e': expires, 's': _sign(clean, expires)})}"


def protected_media(request, path):
    expires, sig = request.GET.get("e", ""), request.GET.get("s", "")
    valid = expires.isascii() and expires.isdecimal() and len(expires) < 13 and constant_time_compare(sig, _sign(path, expires))
    if not valid or int(expires) < time.time():
        return HttpResponse("Havola eskirgan yoki noto'g'ri. Tizimga kirib, sahifani yangilang va faylni qayta oching.",
                            status=403, content_type="text/plain; charset=utf-8")
    try:
        full = default_storage.path(path)
        fh = open(full, "rb")
    except (SuspiciousOperation, OSError, ValueError):
        raise Http404
    ext = _ext(path)
    inline = ext in INLINE
    ctype = INLINE.get(ext) or ("image/svg+xml" if ext == "svg" else "application/octet-stream")
    resp = FileResponse(fh, as_attachment=not inline, filename=path.rsplit("/", 1)[-1], content_type=ctype)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Referrer-Policy"] = "no-referrer"
    resp["Cache-Control"] = "private, max-age=3600"
    if ext != "pdf":  # PDF ko'rgich sandbox ichida ochilmaydi
        resp["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
    return resp
