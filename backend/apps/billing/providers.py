"""To'lov tizimlari (Payme, Click) — ulash uchun tayyor joy.

Ulash tartibi:
1. .env ga kalitlarni yozing (PAYME_MERCHANT_ID, PAYME_KEY / CLICK_SERVICE_ID, CLICK_MERCHANT_ID, CLICK_SECRET_KEY).
   Kalit bo'lmasa, tizim "hali ulanmagan" deb ko'rsatadi — mijoz bank o'tkazmasi bilan to'laydi.
2. checkout_url() mijozni to'lov sahifasiga yuboradi (hisob-faktura raqami bilan).
3. To'lov tizimi natijani webhook'ga yuboradi (views.payme_webhook / click_webhook) — u yerda imzo tekshiriladi va
   services.apply_payment(invoice, method, txn_id) chaqiriladi. Webhook protokollari kalitlar olingandan keyin yoziladi.
"""
import base64
from urllib.parse import urlencode

from django.conf import settings


class Provider:
    code = ""
    name = ""
    keys = ()

    def enabled(self):
        return all(getattr(settings, k, "") for k in self.keys)

    def checkout_url(self, invoice, return_url=""):
        raise NotImplementedError


class Payme(Provider):
    """Payme Checkout: https://checkout.paycom.uz/<base64(m=...;ac.invoice=...;a=tiyin;c=qaytish)>"""

    code, name, keys = "payme", "Payme", ("PAYME_MERCHANT_ID",)

    def checkout_url(self, invoice, return_url=""):
        parts = [f"m={settings.PAYME_MERCHANT_ID}", f"ac.invoice={invoice.number}", f"a={int(invoice.amount) * 100}"]
        if return_url:
            parts.append(f"c={return_url}")
        return "https://checkout.paycom.uz/" + base64.b64encode(";".join(parts).encode()).decode()


class Click(Provider):
    """Click: https://my.click.uz/services/pay?service_id=&merchant_id=&amount=&transaction_param=&return_url="""

    code, name, keys = "click", "Click", ("CLICK_SERVICE_ID", "CLICK_MERCHANT_ID")

    def checkout_url(self, invoice, return_url=""):
        q = {"service_id": settings.CLICK_SERVICE_ID, "merchant_id": settings.CLICK_MERCHANT_ID,
             "amount": int(invoice.amount), "transaction_param": invoice.number}
        if return_url:
            q["return_url"] = return_url
        return "https://my.click.uz/services/pay?" + urlencode(q)


PROVIDERS = {p.code: p for p in (Payme(), Click())}
