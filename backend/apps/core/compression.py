"""API javoblari, skript va uslublarni siqib yuborish (sekin internetda sahifa tezroq ochiladi)."""
from django.middleware.gzip import GZipMiddleware


class CompressMiddleware(GZipMiddleware):
    """Kirish javoblari (tokenlar) va yuklangan fayllar (rasm, PDF — siqilgan) siqilmaydi."""

    def process_response(self, request, response):
        path = request.path
        if (path.startswith("/api/") and not path.startswith("/api/auth/")) or path.startswith("/assets/"):
            return super().process_response(request, response)
        return response
