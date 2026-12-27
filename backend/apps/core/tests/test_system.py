"""Tizim: mobil yuklash, himoyalangan fayllar, zaxira, raqamlash, tezlik, import/eksport, huquqlar daraxti, narx aniqligi."""
from .base import *  # noqa: F401,F403


class MobileDownloadTests(TestCase):
    """Mobil ilova APK saytdan yuklab olinadi (/download/<nom>.apk); boshqa fayl va yo'l berilmaydi."""

    def test_apk_download(self):
        import tempfile
        from pathlib import Path

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "akfa-erp.apk").write_bytes(b"PK-apk")
            (Path(d) / "secret.txt").write_text("x")
            with override_settings(DOWNLOADS_DIR=Path(d)):
                r = self.client.get("/download/akfa-erp.apk")
                self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/vnd.android.package-archive"))
                self.assertEqual(b"".join(r.streaming_content), b"PK-apk")
                r.close()
                self.assertEqual(self.client.get("/download/yoq.apk").status_code, 404)
                self.assertNotEqual(self.client.get("/download/secret.txt").get("Content-Type"), "text/plain")
                self.assertEqual(self.client.get("/download/..%2Fsecret.apk").status_code, 404)

    def test_site_blocks_and_short_link(self):
        """Saytdagi bloklar: APK bo'lsa — versiya va hajm, /app eng oxirgi APK'ga; APK yo'q bo'lsa — blok yo'q, /app bosh sahifaga."""
        import json
        import tempfile
        from pathlib import Path

        from django.test import override_settings

        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "mobile-config.json"
            cfg.write_text(json.dumps({"latest_version": "1.2.0", "notes": "Yangi"}), encoding="utf-8")
            with override_settings(DOWNLOADS_DIR=Path(d), MOBILE_CONFIG=cfg):
                self.assertEqual(self.client.get("/api/core/public/mobile-app/").json(), {"available": False})
                r = self.client.get("/app")
                self.assertEqual((r.status_code, r["Location"]), (302, "/"))
                (Path(d) / "akfa-erp.apk").write_bytes(b"x" * 1048576 * 2)
                j = self.client.get("/api/core/public/mobile-app/").json()
                self.assertEqual((j["available"], j["version"], j["size_mb"], j["url"]), (True, "1.2.0", 2.0, "/app"))
                for u in ("/app", "/app/"):
                    r = self.client.get(u)
                    self.assertEqual((r.status_code, r["Location"]), (302, "/download/akfa-erp.apk"))


class ProtectedFilesTests(Base):
    """Fayl faqat imzoli havola bilan ochiladi; xavfli turdagi fayl yuklanmaydi."""

    def test_signed_links_and_types(self):
        import tempfile
        from unittest import mock

        from django.core.files.uploadedfile import SimpleUploadedFile as Up

        api = APIClient()
        api.force_authenticate(self.owner)
        with tempfile.TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            url = f"/api/orders/{self.order.id}/files/"
            up = lambda name, body: api.post(url, {"file": Up(name, body)}, format="multipart").status_code  # noqa: E731
            for name, body in (("a.html", b"<script>"), ("a.svg", b"<svg/>"), ("a.exe", b"MZ"), ("a", b"x"), ("a.png", b"<script>"),
                               ("a.pdf", b"<html>")):
                self.assertEqual(up(name, body), 400, name)
            self.assertLess(up("chizma 1.pdf", b"%PDF-1.4 x"), 300)
            self.assertLess(up("hisob.xlsx", b"PK"), 300)
            files = {f["name"]: f["url"] for f in api.get(url).json()}
            link = files["chizma 1.pdf"].replace("http://testserver", "")
            anon = APIClient()
            r = anon.get(link)
            self.assertEqual((r.status_code, b"".join(r.streaming_content), r["Content-Type"]), (200, b"%PDF-1.4 x", "application/pdf"))
            self.assertEqual(r["X-Content-Type-Options"], "nosniff")
            r = anon.get(files["hisob.xlsx"].replace("http://testserver", ""))
            self.assertIn("attachment", r["Content-Disposition"])
            # fayl javobini yopish request_finished signalini yuboradi va u DB ulanishini yopadi (Postgres'da keyingi so'rov
            # "connection is closed" bilan tushadi) — test ichida yopish signalsiz bo'lsin
            from django.core.signals import request_finished
            from django.db import close_old_connections

            request_finished.disconnect(close_old_connections)
            try:
                r.close()
            finally:
                request_finished.connect(close_old_connections)
            bare, query = link.split("?")
            other = files["hisob.xlsx"].replace("http://testserver", "").split("?")[0]
            for bad in (bare, link[:-1] + ("0" if link[-1] != "0" else "1"), f"{other}?{query}", f"{bare}?e=9999999999&s={query[-64:]}",
                        f"{bare}?e=abc&s=x", "/media/../config/settings.py"):
                self.assertIn(anon.get(bad).status_code, (403, 404), bad)
            with mock.patch("apps.core.files.time.time", return_value=__import__("time").time() + 13 * 3600):
                self.assertEqual(anon.get(link).status_code, 403)  # muddati o'tgan
            ok = api.patch("/api/auth/me/", {"avatar": Up("a.svg", b"<svg/>", content_type="image/svg+xml")}, format="multipart")
            self.assertEqual(ok.status_code, 400)


class BackupTests(TestCase):
    def test_retention_touches_only_own_files(self):
        import tempfile
        import zipfile
        from pathlib import Path
        from unittest import mock

        from django.core.management import call_command
        from django.core.management.base import CommandError

        def fake_dump(self, tmp):
            (tmp / "baza.dump").write_bytes(b"baza")
            return tmp / "baza.dump"

        cmd = "apps.core.management.commands.backup.Command._dump"
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as media, self.settings(MEDIA_ROOT=media):
            d = Path(a)
            (Path(media) / "orders").mkdir()
            (Path(media) / "orders" / "x.pdf").write_bytes(b"x")
            old = [f"akfa-2020-01-{i:02d}.zip" for i in range(1, 6)]
            for n in [*old, "akfa-muhim.zip", "boshqa.zip"]:
                (d / n).write_bytes(b"1")
            with mock.patch(cmd, side_effect=CommandError("xato")), self.assertRaises(CommandError):
                call_command("backup", dir=a, keep=3)
            self.assertEqual(len(list(d.iterdir())), 7)  # nusxa olinmasa, eskilari o'chmaydi
            with mock.patch(cmd, fake_dump):
                call_command("backup", dir=a, keep=3, stdout=mock.Mock())
                call_command("backup", dir=a, keep=3, stdout=mock.Mock())  # bir kunda ikki marta — bitta fayl
            today = f"akfa-{timezone.localdate():%Y-%m-%d}.zip"
            self.assertEqual({f.name for f in d.iterdir()}, {*old[-2:], today, "akfa-muhim.zip", "boshqa.zip"})
            with zipfile.ZipFile(d / today) as z:
                self.assertEqual(set(z.namelist()), {"baza.dump", "media/orders/x.pdf"})


class NumberingRaceTests(TransactionTestCase):
    """Bir vaqtda saqlangan hujjatlar raqami takrorlanmaydi (haqiqiy parallel so'rovlar — faqat PostgreSQL'da)."""

    @skipUnless(connection.vendor == "postgresql", "parallel yozish PostgreSQL'da tekshiriladi")
    def test_parallel_saves(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        company, _ = register_company(company_name="Poyga", full_name="A", phone="1", username="race", password="Parol12345!")
        with tenant_context(company):
            cp = Counterparty.objects.create(name="M")
            acc = Account.objects.create(name="K", currency="UZS", opening_balance=0)
        n, gate = 8, Barrier(8)

        def work(i):
            try:
                with tenant_context(company):
                    gate.wait()
                    Order.objects.create(client=cp, currency="UZS", amount=1, plan_date=T, date=T)
                    gate.wait()
                    Transaction.objects.create(account=acc, kind="client_payment", direction="in", amount=1, currency="UZS", date=T, client=cp)
            finally:
                connection.close()

        with ThreadPoolExecutor(n) as ex:
            list(ex.map(work, range(n)))
        with tenant_context(company):
            for qs in (Order.objects.all(), Transaction.objects.all()):
                numbers = list(qs.values_list("number", flat=True))
                self.assertEqual((len(numbers), len(set(numbers))), (n, n))


class PerformanceTests(Base):
    """So'rovlar soni yozuvlar soniga bog'liq emas; sahifalash va umumiy yuklash natijani o'zgartirmaydi."""

    def setUp(self):
        super().setUp()
        from apps.core.models import CustomField
        from apps.hr.models import Employee
        from apps.production.models import TechProcess, TechProcessStage

        Order.objects.all().delete()
        self.acc = Account.objects.create(name="Kassa P", currency="UZS", opening_balance=0)
        self.cat = ExpenseCategory.objects.create(name="Yo'l haqi P", affects_profit=True)
        self.op_cut.piece_rate = 5000
        self.op_cut.save()
        self.worker = Employee.objects.create(full_name="Usta P", pay_system="salary", base_salary=1000000)
        self.op_cut.employees.set([self.worker])
        self.proc = TechProcess.objects.create(name="Jarayon P")
        TechProcessStage.objects.create(process=self.proc, operation=self.op_cut, position=0)
        CustomField.objects.filter(entity="order", production=True).delete()
        self.field = CustomField.objects.create(entity="order", key="pkv", name="PKV", type="number", production=True, process=self.proc)
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=1000, price=1000))
        self.n = 0

    def make(self, count):
        """Har xil holatdagi buyurtmalar: sotilgan, ishda (bajarilgan ish, material bilan) va yangi."""
        from apps.production.models import ProductionOrder, ProductionOrderItem
        from apps.production.services import _issue, _job_from_stages, complete_stage

        for _ in range(count):
            self.n += 1
            o = Order.objects.create(client=self.client_obj, currency="USD" if self.n % 4 == 0 else "UZS", amount=100000 * self.n, plan_date=T,
                                     date=T - timedelta(days=self.n % 5), extra={"pkv": str(self.n + 1)})
            est = Estimate.objects.create(order=o, version=1)
            EstimateMaterial.objects.create(estimate=est, material=self.oyna, qty=2, waste_pct=5, price=1000)
            EstimateService.objects.create(estimate=est, operation=self.op_cut, qty=1, rate=700, currency="UZS", employee=self.worker)
            Transaction.objects.create(account=self.acc, kind="expense", category=self.cat, amount=1500, order=o, date=T)
            Transaction.objects.create(account=self.acc, kind="client_payment", amount=2500 * self.n, order=o, client=self.client_obj, date=T)
            if self.n % 3:
                manual = self.n % 2 == 0
                po = ProductionOrder.objects.create(client_order=o, manual_number=self.n if manual else None,
                                                    linked_at=timezone.now() if manual else None)
                item = ProductionOrderItem.objects.create(production_order=po, name="PKV", field_key="pkv", qty=self.n + 1)
                job = _job_from_stages(o, self.proc, [(self.op_cut, D("1"), self.worker)], production_order=po)
                job.po_item = item
                job.save()
                complete_stage(job.tasks.get(), 1)
                _issue(self.oyna, D("3"), job=None, order=o, warehouse=self.wh)
            if self.n % 3 == 1:
                ProductionOrder.objects.filter(client_order=o).update(status="done")
                o.jobs.update(status="done")
                sales.complete_sale(sales.sale_from_order(o, self.owner)[0])

    def count(self, url):
        from django.test.utils import CaptureQueriesContext

        api = APIClient()
        api.force_authenticate(User.objects.get(pk=self.owner.pk))
        with CaptureQueriesContext(connection) as q:
            r = api.get(url)
        self.assertEqual(r.status_code, 200, (url, r.content[:300]))
        set_context(self.company.pk, None)
        return len(q)

    def test_query_count_does_not_grow(self):
        from apps.hr.models import Employee

        urls = ["/api/orders/", "/api/orders/?has_debt=true", "/api/orders/?negative_profit=1", "/api/orders/profit/", "/api/dashboard/director/",
                "/api/dashboard/production/?boss=1", "/api/finance/pnl/", "/api/finance/settlements/", "/api/sales/", "/api/finance/transactions/",
                "/api/production/tasks/", "/api/production/jobs/", "/api/production/orders/", "/api/production/status/", "/api/hr/payroll/"]
        self.make(6)
        for url in urls:
            self.count(url)  # birinchi ochilishda yaratiladigan standart yozuvlar
        before = {u: self.count(u) for u in urls}
        self.make(12)
        for i in range(5):
            Employee.objects.create(full_name=f"Xodim {i}", pay_system="salary", base_salary=1000000)
        for url in urls:
            self.assertLessEqual(self.count(url), before[url] + 1, url)

    def test_batch_equals_single(self):
        from apps.core.models import SystemSettings
        from apps.orders.costing_data import iter_costings
        from apps.warehouse.models import PriceType, ProductPrice

        self.make(9)
        pt = PriceType.objects.filter(is_default=True).first() or PriceType.objects.create(name="Chakana P", currency="UZS", is_default=True)
        ProductPrice.objects.create(product=self.oyna, price_type=pt, price=4000)
        for source in ("cost", "sale"):
            SystemSettings.objects.update(production_price_source=source)
            batch = {o.pk: c for o, c in iter_costings(Order.objects.all())}
            self.assertEqual(len(batch), 9)
            for o in Order.objects.all():
                self.assertEqual(batch[o.pk], order_costing(o), (source, o.number))
            self.assertEqual({c["price_source"] for c in batch.values()}, {source})
        # bitta obyektda qayta hisoblansa — yangi ma'lumot (eski kesh emas)
        o = Order.objects.filter(sales__isnull=True).first()
        cost = D(order_costing(o)["summary"]["expenses"])
        Transaction.objects.create(account=self.acc, kind="expense", category=self.cat, amount=9000, order=o, date=T)
        self.assertGreater(D(order_costing(o)["summary"]["expenses"]), cost)

    def test_paging(self):
        self.make(7)
        api = APIClient()
        api.force_authenticate(self.owner)
        for url in ("/api/orders/", "/api/sales/", "/api/finance/transactions/", "/api/warehouse/moves/"):
            full = api.get(url).json()
            rows = full if isinstance(full, list) else full["results"]
            got = []
            pages = -(-len(rows) // 2)
            for page in range(1, pages + 1):
                part = api.get(url, {"page": page, "page_size": 2}).json()
                self.assertEqual(part["count"], len(rows), url)
                self.assertLessEqual(len(part["results"]), 2)
                got += part["results"]
                for k in ("totals", "in", "out"):  # jami — hamma qatordan
                    if isinstance(full, dict) and k in full:
                        self.assertEqual(part[k], full[k], (url, k))
            self.assertEqual([r["id"] for r in got], [r["id"] for r in rows], url)
            last = api.get(url, {"page": 999, "page_size": 2}).json()["results"]
            self.assertEqual([r["id"] for r in last], [r["id"] for r in got[-len(last):]], url)  # ortiq sahifa — oxirgisi
            for bad in ({"page": "abc"}, {"page": "-1", "page_size": "0"}, {"page": "1", "page_size": "99999999999"}, {"page": "²"}):
                self.assertEqual(api.get(url, bad).status_code, 200, (url, bad))
        debt = api.get("/api/orders/", {"has_debt": "true", "page": 1, "page_size": 1}).json()
        self.assertEqual(debt["count"], sum(D(r["debt"]) > 0 for r in api.get("/api/orders/").json()["results"]))

    def test_paid_not_multiplied_by_department_filter(self):
        self.make(2)
        o = Order.objects.get(amount=100000)
        for _ in range(2):
            ProductionTask.objects.create(order=o, operation=self.op_cut, plan_qty=1)
        api = APIClient()
        api.force_authenticate(self.owner)
        row = next(r for r in api.get("/api/orders/", {"department": self.dep.id}).json()["results"] if r["id"] == o.id)
        self.assertEqual(D(row["paid"]), D("2500"))

    def test_rates_by_date(self):
        from apps.core.money import get_rate, reset_rate_cache

        ExchangeRate.objects.all().delete()
        for back, rate in ((40, 100), (30, 200), (10, 300)):
            ExchangeRate.objects.create(date=T - timedelta(days=back), usd_uzs=rate)
        days = [T - timedelta(days=b) for b in (60, 41, 40, 39, 31, 30, 29, 11, 10, 9, 0)]
        plain = [get_rate(d) for d in days]
        self.assertEqual(plain, [D(x) for x in (100, 100, 100, 100, 100, 200, 200, 200, 300, 300, 300)])
        reset_rate_cache()
        try:
            self.assertEqual([get_rate(d) for d in days], plain)
            ExchangeRate.objects.create(date=T, usd_uzs=400)  # yangi kurs darhol hisobga olinadi
            self.assertEqual((get_rate(T), get_rate(T - timedelta(days=1))), (D("400"), D("300")))
        finally:
            reset_rate_cache(False)

    def test_tenant_filter_is_not_shared(self):
        """Tayyor so'rov nusxalanadi: bir kompaniya yoki filtr boshqasiga o'tmaydi."""
        other, _ = register_company(company_name="Boshqa MChJ", full_name="B", phone="2", username="other_p", password="Parol12345!")
        with tenant_context(other):
            Counterparty.objects.create(name="Begona")
            self.assertEqual([c.name for c in Counterparty.objects.filter(name="Begona")], ["Begona"])
            self.assertFalse(Counterparty.objects.filter(name="Mijoz B").exists())
        for _ in range(2):
            self.assertEqual(Counterparty.objects.filter(name="Yo'q").count(), 0)
            self.assertEqual([c.name for c in Counterparty.objects.exclude(name="Yo'q").order_by("-name")[:1]], ["Mijoz B"])
            self.assertEqual(set(Counterparty.objects.values_list("company_id", flat=True)), {self.company.pk})
            self.assertEqual({o.company_id for o in self.client_obj.orders.all()} - {self.company.pk}, set())
        set_context(None, None)
        self.assertTrue(Counterparty.objects.filter(name="Begona").exists())  # kontekstsiz — filtrsiz (admin, buyruqlar)
        set_context(self.company.pk, None)

    def test_compression(self):
        self.make(6)
        api = APIClient(HTTP_ACCEPT_ENCODING="gzip")
        api.force_authenticate(self.owner)
        self.assertEqual(api.get("/api/orders/").get("Content-Encoding"), "gzip")
        self.assertIsNone(api.get("/api/auth/me/").get("Content-Encoding"))  # kirish ma'lumotlari siqilmaydi
        self.assertIsNone(api.get("/media/yoq.png").get("Content-Encoding"))


class ImportExportTests(Base):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def sheet(self, response):
        import io

        from openpyxl import load_workbook

        self.assertEqual(response.status_code, 200, response.content[:300])
        return [list(r) for r in load_workbook(io.BytesIO(response.content)).worksheets[0].iter_rows(values_only=True)]

    def upload(self, url, rows, **data):
        import io

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook

        wb = Workbook()
        for r in rows:
            wb.active.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return self.api.post(f"{url}import_file/", {"file": SimpleUploadedFile("a.xlsx", buf.getvalue()), **data}, format="multipart")

    def test_counterparties(self):
        from apps.core.models import CustomField
        from apps.crm.models import CounterpartyGroup

        url = "/api/crm/counterparties/"
        CustomField.objects.create(entity="counterparty", key="hudud", name="Hudud", type="select", options=["Toshkent", "Buxoro"])
        rows = [["Номи", "Телефон", "Тури", "Гуруҳлар", "СТИР", "Hudud", "Begona ustun", "Email"],
                ["Ali", "+998 90 111-22-33", "Жисмоний шахс", "Mijozlar; VIP", None, "Toshkent", "x", None],
                ["Vali MChJ", 998901234567, "Юридическое лицо", None, 301234567, None, None, None],
                ["Xato", None, "noma'lum tur", None, None, None, None, None],
                ["Xato 2", None, None, "Yangi guruh", None, None, None, "email-emas"],
                [None, "+99890", None, None, None, None, None, None]]
        before = Counterparty.objects.count()
        r = self.upload(url, rows).json()
        self.assertEqual((r["create"], r["update"], r["errors_count"], r["saved"], r["unknown"]), (2, 0, 3, False, ["Begona ustun"]))
        self.assertEqual(Counterparty.objects.count(), before)  # tekshirish hech narsani saqlamaydi
        self.assertFalse(CounterpartyGroup.objects.filter(name="VIP").exists())
        r = self.upload(url, rows, commit="1").json()
        self.assertEqual((r["create"], Counterparty.objects.count()), (2, before + 2))
        self.assertFalse(CounterpartyGroup.objects.filter(name="Yangi guruh").exists())  # xato qator guruhi ham qolmaydi
        ali, vali = Counterparty.objects.get(name="Ali"), Counterparty.objects.get(name="Vali MChJ")
        self.assertEqual((ali.extra, ali.owner, set(ali.groups.values_list("name", flat=True))), ({"hudud": "Toshkent"}, self.owner, {"Mijozlar", "VIP"}))
        self.assertEqual((vali.kind, vali.phone, vali.inn), ("legal", "998901234567", "301234567"))
        # qayta yuklansa takror yaratilmaydi; bo'sh katak o'chirmaydi; faqat farqi yoziladi
        self.assertEqual({k: self.upload(url, rows[:3], commit="1").json()[k] for k in ("create", "update", "same")}, {"create": 0, "update": 0, "same": 2})
        r = self.upload(url, [["Nomi", "STIR", "Manzil", "Hudud"], ["Vali Group", "301234567", "Chilonzor", "Buxoro"], ["Ali", None, None, None]],
                        commit="1").json()
        self.assertEqual((r["update"], r["same"]), (1, 1))
        self.assertEqual(r["rows"][0]["changes"], [["Nomi", "Vali MChJ", "Vali Group"], ["Manzil", "", "Chilonzor"], ["Hudud", "", "Buxoro"]])
        self.assertEqual(Counterparty.objects.get(pk=vali.pk).phone, "998901234567")
        self.assertEqual(self.upload(url, [["Nomi", "Telefon"], ["Ali", "+998 99 000-00-00"]], commit="1").json()["create"], 1)  # boshqa odam
        self.assertEqual(self.upload(url, [["Nomi"], ["Ali"]]).json()["errors_count"], 1)  # endi ikkita Ali bor
        r = self.upload(url, [["STIR", "Nomi", "Bank"], ["301234567", "Vali Group", "NBU"]], commit="1", update="0").json()
        self.assertEqual((r["skip"], Counterparty.objects.get(pk=vali.pk).bank_name), (1, ""))
        # eksport fayli o'zgarishsiz qaytib import bo'ladi
        out = self.sheet(self.api.get(url + "export_file/", {"search": "Vali"}))
        self.assertEqual((len(out), out[1][0]), (2, "Vali Group"))
        self.assertEqual({k: self.upload(url, out, commit="1").json()[k] for k in ("create", "update", "same", "errors_count")},
                         {"create": 0, "update": 0, "same": 1, "errors_count": 0})
        # o'zimiz eksport qilgan faylda nomi va telefoni o'zgarsa ham takror yozuv yaratilmaydi (ID bo'yicha)
        edited = list(out[1])
        edited[0], edited[out[0].index("Telefon")], edited[out[0].index("STIR")] = "Vali Yangi", "+998 95 555-55-55", None
        r = self.upload(url, [out[0], edited], commit="1").json()
        self.assertEqual((r["create"], r["update"], Counterparty.objects.get(pk=vali.pk).name), (0, 1, "Vali Yangi"))
        edited[0], edited[-1] = "Vali Soxta", edited[-1][:-1] + ("0" if edited[-1][-1] != "0" else "1")  # imzosi buzilgan ID e'tiborga olinmaydi
        self.assertEqual(self.upload(url, [out[0], edited]).json()["create"], 1)
        Counterparty.objects.filter(pk=vali.pk).update(name="Vali Group")
        self.assertIn("Vali Group", self.api.get(url + "export_file/", {"fmt": "csv"}).content.decode("utf-8-sig"))
        self.assertEqual(self.sheet(self.api.get(url + "import_template/"))[0][0], "Nomi*")

    def test_import_mapping(self):
        """MoySklad uslubi: fayl ochib ko'rsatiladi, ustunlar qo'lda moslanadi, varaq/sarlavha qatori, qidirish kaliti tanlanadi."""
        import io
        import json

        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook

        from apps.warehouse.models import Material

        def book(*sheets):
            wb = Workbook()
            wb.remove(wb.active)
            for title, rows in sheets:
                ws = wb.create_sheet(title)
                for r in rows:
                    ws.append(r)
            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue()

        url = "/api/warehouse/products/"
        data = book(("Bo'sh", [["izoh"]]),
                    ("Narxlar", [["Prays-list 2026"], [], ["Mahsulot nomi", "Ichki kod", "Narxi (so'm)", "Keraksiz"],
                                 ["Profil A", "A-1", 15000, "x"], ["Profil B", "B-2", 22000, "y"]]))
        post = lambda action, **d: self.api.post(f"{url}{action}/", {"file": SimpleUploadedFile("p.xlsx", data), **d}, format="multipart")  # noqa: E731
        r = post("import_inspect", sheet="1", header_row="3").json()
        self.assertEqual((r["sheets"], r["sheet"], r["header_row"], r["total"]), (["Bo'sh", "Narxlar"], 1, 3, 2))
        self.assertEqual([c["header"] for c in r["columns"]], ["Mahsulot nomi", "Ichki kod", "Narxi (so'm)", "Keraksiz"])
        self.assertEqual(r["preview"][0], {"row": 4, "cells": ["Profil A", "A-1", "15000", "x"]})
        self.assertTrue(any(f["key"] == "name" and f["required"] for f in r["fields"]))
        self.assertIn(["sku", "Artikul"], r["match_keys"])
        # tanilmagan sarlavhalar — qo'lda moslash
        mapping = json.dumps({"name": 0, "sku": 1, "purchase_price": 2})
        r = post("import_file", sheet="1", header_row="3", mapping=mapping, commit="1").json()
        self.assertEqual((r["create"], r["errors_count"], r["unknown"]), (2, 0, ["Keraksiz"]))
        self.assertEqual(Material.objects.get(sku="A-1").purchase_price, 15000)
        # bitta ustun ikki maydonga — xato; majburiy maydonsiz — xato
        self.assertEqual(post("import_file", sheet="1", header_row="3", mapping=json.dumps({"name": 0, "sku": 0})).status_code, 400)
        self.assertEqual(post("import_file", sheet="1", header_row="3", mapping=json.dumps({"sku": 1})).status_code, 400)
        # artikul bo'yicha qidirish: nomi o'zgargan bo'lsa ham shu tovar yangilanadi; yangilarini qo'shmaslik
        data = book(("S", [["Nom", "Art", "Narx"], ["Profil A yangi", "A-1", 16000], ["Profil C", "C-3", 1000]]))
        r = post("import_file", mapping=json.dumps({"name": 0, "sku": 1, "purchase_price": 2}), match="sku", create="0", commit="1").json()
        self.assertEqual((r["update"], r["create"], r["new_skip"]), (1, 0, 1))
        a = Material.objects.get(sku="A-1")
        self.assertEqual((a.name, a.purchase_price), ("Profil A yangi", 16000))
        self.assertFalse(Material.objects.filter(sku="C-3").exists())
        # qidirish maydoni moslanmagan bo'lsa — xato
        self.assertEqual(post("import_file", mapping=json.dumps({"name": 0}), match="sku").status_code, 400)

    def test_debt_export(self):
        Order.objects.create(client=Counterparty.objects.create(name="Qarzdor"), currency="UZS", amount=70000, plan_date=T)
        out = self.sheet(self.api.get("/api/crm/counterparties/export_file/", {"debt": "1"}))
        row = next(r for r in out if r[0] == "Qarzdor")
        self.assertEqual(row[out[0].index("Bizga qarzi")], "70000.00 UZS")

    def test_products(self):
        from apps.warehouse.models import MaterialGroup, PriceType

        url = "/api/warehouse/products/"
        PriceType.objects.all().delete()
        pt = PriceType.objects.create(name="Chakana", currency="UZS", is_default=True)
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=10, price=1000))
        top = max(int(c) for c in Material.objects.values_list("code", flat=True))
        rows = [["Код", "Наименование", "Тип", "Группа", "Ед. изм.", "Закупочная цена", "Валюта", "Цена продажи", "Фаол"],
                [None, "Ручка", "Товар", "Furnitura", "шт", "12 500,50", "сум", 20000, None],
                [None, "Montaj ishi", "Услуга", None, "м2", 5000, None, None, "ha"],
                [top + 5, "Kodli tovar", None, "furnitura", None, None, None, None, None],
                [None, "Yomon narx", None, None, None, "abc", None, None, None],
                [None, "Manfiy", None, None, None, -5, None, None, None],
                [None, "Ручка", None, None, None, 1, None, None, None]]
        r = self.upload(url, rows).json()
        self.assertEqual((r["create"], r["errors_count"]), (3, 3), r["errors"])
        self.assertFalse(Material.objects.filter(name="Ручка").exists())
        self.upload(url, rows, commit="1")
        ruchka = Material.objects.get(name="Ручка")
        self.assertEqual((ruchka.purchase_price, ruchka.unit, ruchka.type, ruchka.price_for(pt)), (D("12500.5"), "pcs", "goods", D("20000")))
        self.assertEqual(MaterialGroup.objects.filter(name__iexact="furnitura").count(), 1)
        self.assertEqual(Material.objects.get(name="Kodli tovar").code, str(top + 5).zfill(5))
        self.assertEqual(len(set(Material.objects.values_list("code", flat=True))), Material.objects.count())
        # kod bo'yicha yangilanadi (Excel oldidagi nollarni olib tashlagan bo'lsa ham)
        r = self.upload(url, [["Kod", "Nomi", "Sotuv narxi: Chakana", "Xarid narxi"], [int(ruchka.code), "Ручка оқ", 21000, None]], commit="1").json()
        self.assertEqual(r["rows"][0]["changes"], [["Nomi", "Ручка", "Ручка оқ"], ["Sotuv narxi: Chakana (UZS)", "20000", "21000"]])
        self.assertEqual(Material.objects.get(pk=ruchka.pk).purchase_price, D("12500.5"))
        # harakati bor tovarning birligi va valyutasi, tizim xizmatining turi o'zgarmaydi
        r = self.upload(url, [["Nomi", "Valyuta"], ["Oyna", "USD"]], commit="1").json()
        self.assertEqual((r["errors_count"], Material.objects.get(pk=self.oyna.pk).currency), (1, "UZS"))
        from apps.warehouse.services import production_service

        svc = production_service()
        r = self.upload(url, [["Nomi", "Turi", "Xarid narxi"], [svc.name, "Tovar", 5], ["Oyna", None, 1500]], commit="1").json()
        self.assertEqual((r["errors_count"], r["update"], Material.objects.get(pk=svc.pk).type), (1, 1, "service"))
        self.assertEqual(self.upload(url, [["Kod", "Nomi"], ["99999", "Oyna"]]).json()["errors_count"], 1)  # nomi bor, kodi boshqa
        out = self.sheet(self.api.get(url + "export_file/"))
        self.assertEqual(len(out) - 1, Material.objects.count())
        r = self.upload(url, out, commit="1").json()
        self.assertEqual((r["create"], r["update"], r["same"], r["errors_count"]), (0, 0, len(out) - 1, 0), r["errors"])
        self.assertEqual(self.upload(url, [["Kod"], ["1"]]).status_code, 400)  # "Nomi" ustuni yo'q

    def test_bad_file_rights_and_tenant(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        url = "/api/crm/counterparties/"
        r = self.api.post(url + "import_file/", {"file": SimpleUploadedFile("a.xlsx", b"salom")}, format="multipart")
        self.assertEqual(r.status_code, 400)
        set_context(self.company.pk, None)
        role = Role.objects.create(name="Ko'ruvchi X", permissions={"counterparties": {"view": True, "export": True}})
        worker = User.objects.create_user("w1", password="x", company=self.company, role=role)
        self.api.force_authenticate(User.objects.get(pk=worker.pk))
        self.assertEqual(self.upload(url, [["Nomi"], ["Yangi"]], commit="1").status_code, 403)
        self.assertEqual(self.api.get(url + "export_file/").status_code, 200)
        self.assertEqual(self.api.get("/api/warehouse/products/export_file/").status_code, 403)  # tanlash ro'yxati ochiq, eksport emas
        set_context(self.company.pk, None)
        role.permissions = {"counterparties": {"view": True, "create": True, "import": True}}
        role.save()
        self.api.force_authenticate(User.objects.get(pk=worker.pk))
        r = self.upload(url, [["Nomi", "Manzil"], ["Yangi", "A"], ["Mijoz B", "O'zgardi"]], commit="1").json()
        self.assertEqual((r["create"], r["skip"]), (1, 1))  # tahrirlash huquqi yo'q — mavjudiga tegilmaydi
        other, owner2 = register_company(company_name="Boshqa", full_name="B", phone="2", username="other_i", password="Parol12345!")
        api = APIClient()
        api.force_authenticate(owner2)
        self.assertNotIn("Mijoz B", api.get(url + "export_file/", {"fmt": "csv"}).content.decode("utf-8-sig"))
        set_context(self.company.pk, None)

    def test_report_export(self):
        import io

        from openpyxl import load_workbook

        body = {"fmt": "xlsx", "name": "buyurtmalar foydasi/../x", "title": "Фойда: ҳисобот [1]", "info": ["01.11.2026 — 30.11.2026"],
                "columns": [{"label": "Nomi"}, {"label": "Sana", "kind": "date"}, {"label": "Summa", "kind": "money"}, {"label": "%", "kind": "pct"}],
                "rows": [["=HYPERLINK(1)", "2026-11-30T20:49", "1200000.00", "12.5"],
                         {"cells": ["Ichki", "2026-11-30", "-5", None], "bold": True, "indent": 1}], "total": ["Jami", None, "1199995", None]}
        r = self.api.post("/api/core/export/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content[:200])
        self.assertIn('filename="buyurtmalar-foydasi-..-x.xlsx"', r["Content-Disposition"])
        ws = load_workbook(io.BytesIO(r.content)).active
        rows = [c for c in ws.iter_rows() if c[0].value == "=HYPERLINK(1)"]
        self.assertEqual((rows[0][0].data_type, rows[0][2].value, rows[0][2].number_format, rows[0][1].number_format),
                         ("s", 1200000, "#,##0", "dd.mm.yyyy hh:mm"))
        csv = self.api.post("/api/core/export/", {**body, "fmt": "csv"}, format="json").content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1);30.11.2026 20:49;1200000,00", csv)
        for bad in ({}, {**body, "columns": []}, {**body, "rows": 5}, {**body, "rows": [[]] * 20001}):
            self.assertEqual(self.api.post("/api/core/export/", bad, format="json").status_code, 400)
        self.assertEqual(APIClient().post("/api/core/export/", body, format="json").status_code, 401)
        Company.objects.filter(pk=self.company.pk).update(status="trial", trial_ends=T - timedelta(days=1), paid_until=None)
        self.api.force_authenticate(User.objects.get(pk=self.owner.pk))
        self.assertEqual(self.api.post("/api/core/export/", body, format="json").status_code, 200)  # muddat tugasa ham ko'rish va yuklab olish ochiq
        self.assertEqual(self.upload("/api/crm/counterparties/", [["Nomi"], ["A"]]).status_code, 402)


class AccessTreeTests(Base):
    """Rollar: dasturning o'z bo'limlari, ichki sahifalari va qismlari bo'yicha."""

    def setUp(self):
        super().setUp()
        self.n = 0
        self.acc = Account.objects.create(name="Kassa A", currency="UZS", opening_balance=1000)
        self.acc2 = Account.objects.create(name="Kassa B", currency="UZS", opening_balance=5000)
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=1000))
        # rollar testi uchun ko'p login kerak — o'rinlar yetarli bo'lsin (avtomatik rejim o'zidan kattalashmaydi)
        Company.objects.filter(pk=self.company.pk).update(max_users=0, plan=Plan.objects.get(name="Korporativ"), extra_users=20)

    def user(self, *roles, **kw):
        """roles: {"kalit": "vce:own"} ko'rinishida (bir nechta — asosiy va qo'shimcha rollar)."""
        from apps.accounts.access import letters

        set_context(self.company.pk, None)
        made = []
        for spec in roles:
            self.n += 1
            made.append(spec if isinstance(spec, Role) else Role.objects.create(
                code=f"t{self.n}", name=f"T{self.n}", permissions={k: letters(v) for k, v in spec.items()}))
        self.n += 1
        u = User.objects.create_user(f"user{self.n}", password="Parol12345!", company=self.company, role=made[0], **kw)
        u.extra_roles.set(made[1:])
        return u

    def api(self, user):
        api = APIClient()
        api.force_authenticate(User.objects.get(pk=user.pk))
        return api

    def ctx(self):
        set_context(self.company.pk, None)

    # --- tuzilma
    def test_every_endpoint_has_valid_permission(self):
        """Har bir API manzili himoyalangan va faqat daraxtda bor kalit-amallarni ishlatadi."""
        from django.urls import get_resolver
        from rest_framework.permissions import AllowAny, IsAuthenticated

        from apps.accounts.access import ACTIONS, NODES
        from apps.accounts.permissions import CompanyAdmin, IsPlatformAdmin, ModulePermission, TenantUser

        def walk(patterns, prefix=""):
            for pt in patterns:
                route = prefix + str(pt.pattern)
                if hasattr(pt, "url_patterns"):
                    yield from walk(pt.url_patterns, route)
                else:
                    yield route, pt.callback

        def check(spec, where, need_act=False):
            for one in (spec,) if isinstance(spec, str) else spec:
                key, _, act = one.partition(":")
                self.assertIn(key, NODES, where)
                if need_act or act:
                    self.assertIn(act, ACTIONS, where)
                    node = NODES[key]
                    ok = act in node.acts or (act == "view" and "view" not in node.acts) or (node.whole and act in ("create", "delete"))
                    self.assertTrue(ok, (where, one))

        # huquq bo'limiga bog'lanmagan manzillar: kirish, o'z profili, tanlash ro'yxatlari, platforma, hisobotni faylga aylantirish
        free = {"me", "my_preferences", "change_own_password", "my_work",  # my_work — faqat o'zining ishbayi (mobil ilova)
                "register", "LoginView", "ThrottledLogin", "TokenRefreshView", "RoleViewSet",
                "UserViewSet", "modules", "user_lookup", "employee_lookup", "PlatformCompanyViewSet", "public_info", "meta", "export_table",
                "APIRootView",
                "guide_view",  # qo'llanma — har xodimga, boblar o'z huquqlari bo'yicha filtrlanadi (guide.for_user)
                # tarif va to'lov: platforma admini (IsPlatformAdmin), kompaniya egasi/Direktor (BillingAdmin — muddat tugaganda ham
                # to'lay olishi uchun), ochiq sayt narxlari va to'lov tizimlari webhooklari (o'z imzosi bilan tekshiriladi)
                "PlanViewSet", "public_plans", "public_mobile_app", "summary", "change_plan", "history", "platform_balance", "CompanyInvoiceViewSet",
                "PlatformInvoiceViewSet", "payme_webhook", "click_webhook"}
        seen = 0
        for route, view in walk(get_resolver().url_patterns):
            cls = getattr(view, "cls", None) or getattr(view, "view_class", None)
            if not route.startswith("api/") or cls is None:
                continue
            name = cls.__name__
            perms = getattr(cls, "permission_classes", [])
            if name in free:
                continue
            self.assertTrue(perms, route)
            seen += 1
            names = [x.__name__ for x in perms]
            if any(n.startswith("ModulePermission_") for n in names):
                continue  # module_perm(...) kaliti pastda, matn bo'yicha tekshiriladi
            self.assertTrue(any(issubclass(x, (ModulePermission, CompanyAdmin, TenantUser, IsPlatformAdmin)) for x in perms)
                            and AllowAny not in perms and IsAuthenticated not in perms, (route, names))
            module = cls.__dict__.get("module") if isinstance(cls.__dict__.get("module"), property) else getattr(cls, "module", None)
            if isinstance(module, property):
                continue  # ombor hujjatlari: turiga qarab
            self.assertTrue(module, route)
            check(module, route)
            check(getattr(cls, "read_also", ()), route)
            for act, spec in (getattr(cls, "action_perms", None) or {}).items():
                for one in spec.values() if isinstance(spec, dict) else [spec]:
                    if isinstance(one, tuple) or ":" in one:
                        check(one, (route, act), need_act=True)
                    else:
                        self.assertIn(one, ACTIONS, (route, act))
        self.assertGreater(seen, 100)

        import re
        from pathlib import Path

        root = Path(__file__).resolve().parents[2]
        for f in root.rglob("*.py"):
            if "migrations" in f.parts or "tests" in f.parts or f.name in ("tests.py", "access.py"):
                continue
            text = f.read_text(encoding="utf-8")
            for m in re.finditer(r"(?:module_perm|can_view|can_edit|\.scope|\.can)\(\(?((?:\"[a-z_.]+\"(?:, )?)+)", text):
                for key in re.findall(r"\"([a-z_.]+)\"", m.group(1)):
                    self.assertTrue(key in NODES or key in ACTIONS, (f.name, m.group(0)))

    def test_frontend_uses_known_keys(self):
        """Frontenddagi can*/guard/NAV kalitlari ham shu daraxtdan."""
        import re
        from pathlib import Path

        from apps.accounts.access import NODES

        src = Path(__file__).resolve().parents[4] / "frontend" / "src"
        if not src.exists():
            self.skipTest("frontend yo'q")
        found = set()
        for f in src.rglob("*.jsx"):
            text = f.read_text(encoding="utf-8")
            for m in re.finditer(r"\b(?:can|canCreate|canEdit|canDelete|canPost|canDo|scopeOf)\(user, (\[[^\]]*\]|'[^']+')", text):
                found |= {(k, f.name) for k in re.findall(r"'([a-z_.]+)'", m.group(1))}
            for m in re.finditer(r"\b(?:perm|module): (\[[^\]]*\]|'[^']+')", text):
                found |= {(k, f.name) for k in re.findall(r"'([a-z_.]+)'", m.group(1))}
        self.assertEqual([x for x in found if x[0] not in NODES], [])
        self.assertGreater(len(found), 40)

    def test_normalize_and_merge(self):
        from apps.accounts.access import PROFIT_KEYS, letters, merge, normalize
        from apps.accounts.sample_roles import sample_roles

        p = normalize({"orders": letters("e"), "orders.materials": letters("ve"), "yoq": letters("v"), "sales": letters("vcx:branch"),
                       "production.start": letters("e"), "production.orders": letters("v"), "settings.refs": letters("ve")})
        self.assertFalse(p["orders"]["edit"] or p["orders.materials"]["view"])  # ko'rish yo'q — sahifa ham, qismlari ham yopiq
        self.assertNotIn("yoq", p)
        self.assertEqual((p["sales"]["create"], p["sales"]["export"], p["sales"]["scope"]), (True, False, "branch"))  # sotuvda export yo'q
        self.assertTrue(p["production.start"]["view"] and p["settings.refs"]["create"] and p["settings.refs"]["delete"])
        self.assertEqual(normalize(p), p)
        a, b = normalize({"orders": letters("v:own")}), normalize({"orders": letters("ve:department"), "orders.files": letters("v")})
        m = merge([a, b])
        self.assertEqual((m["orders"]["edit"], m["orders"]["scope"], m["orders.files"]["view"]), (True, "department", True))
        self.assertEqual(merge([a, normalize({})])["orders"]["scope"], "own")  # sahifani ko'rsatmaydigan rol doirani kengaytirmaydi
        self.assertFalse([c for c, _n, _d, x in sample_roles() if any(x[k]["view"] for k in PROFIT_KEYS)])

    def test_old_roles_keep_abilities(self):
        from apps.accounts.access import normalize

        old = {"orders": {"view": True, "edit": True, "scope": "own"}, "production": {"view": True, "create": True, "edit": True},
               "finance": {"view": True}, "warehouse": {"view": True, "edit": True}, "profit": {"view": False}, "settings": {"view": False}}
        p = normalize(old)
        self.assertEqual((p["orders"]["edit"], p["orders"]["create"], p["orders"]["scope"]), (True, False, "own"))
        self.assertTrue(p["orders.materials"]["edit"] and p["orders.files"]["create"] and p["orders.payments"]["view"] and p["orders.status"]["edit"])
        self.assertFalse(p["orders.payments"]["create"] or p["finance.pnl"]["view"] or p["orders.profit"]["view"])
        self.assertTrue(p["production.start"]["edit"] and p["production.board"]["edit"] and p["finance.settlements"]["view"])
        self.assertTrue(p["stock_loss"]["edit"] and p["stock_loss"]["post"])  # eski rolda post = edit
        self.assertEqual(normalize({**old, "profit": {"view": True}})["finance.pnl"]["view"], True)
        w = normalize(old, own_only=True)
        self.assertEqual((w["production.board"]["scope"], w["production.board"]["edit"], w["production.labor"]["view"], w["production.jobs"]["view"]),
                         ("own", True, False, False))

    # --- buyurtma ichki qismlari
    def test_storekeeper_gives_materials_only(self):
        from apps.core.models import CustomField

        CustomField.objects.filter(entity="order").delete()
        CustomField.objects.create(entity="order", key="contract", name="Shartnoma summasi", type="number")
        self.order.extra = {"contract": "4200", "izoh": "x"}
        self.order.save()
        from apps.orders.models import OrderItem

        OrderItem.objects.create(order=self.order, product=self.oyna, qty=1, price=7777)
        api = self.api(self.user(create_sample_roles()["storekeeper"]))
        url = f"/api/orders/{self.order.id}/"
        for data in (api.get(url).json(), api.get("/api/orders/").json()["results"][0]):
            self.assertEqual([data[k] for k in ("amount", "paid", "debt", "items")], [None, None, None, []])
            self.assertNotIn("contract", data["extra"])
        self.assertNotIn("7777", api.get(url).content.decode())
        lst = api.get("/api/orders/").json()
        self.assertIsNone(lst["totals"])
        self.assertTrue(all(c["total"] is None for c in api.get("/api/orders/kanban/").json()))
        for bad in ("/api/orders/?has_debt=true", "/api/orders/?ordering=amount", url + "costing/", url + "files/",
                    f"/api/finance/transactions/?order={self.order.id}", "/api/orders/estimate-materials/", "/api/orders/profit/",
                    f"/api/finance/settlements/balance/?counterparty={self.client_obj.id}", "/api/finance/summary/"):
            self.assertEqual(api.get(bad).status_code, 403, bad)
        # material: beradi, ortig'ini qaytaradi; smetasiz ham (qo'shimcha), kim bergani jurnalda
        r = api.post(url + "material_adjust/", {"material": self.oyna.id, "qty": 5}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(D(r.json()["rows"][0]["extra"]), D("5"))
        self.assertEqual(api.post(url + "material_adjust/", {"material": self.oyna.id, "qty": -2}, format="json").status_code, 200)
        self.assertIn("user", api.get("/api/warehouse/moves/").json()[0]["created_by_name"])
        # boshqa hech narsani o'zgartira olmaydi
        for path, body in (("set_status/", {"status": "ready"}), ("reserve/", {"reserve": True}), ("send_to_production/", {}), ("new_estimate/", {})):
            self.assertEqual(api.post(url + path, body, format="json").status_code, 403, path)
        self.assertEqual(api.patch(url, {"note": "x"}, format="json").status_code, 403)
        self.assertEqual(api.post("/api/orders/bulk/", {"ids": [self.order.id], "action": "status", "status": "ready"}, format="json").status_code, 403)
        card = api.get(f"/api/crm/counterparties/{self.client_obj.id}/card/").json()
        self.assertEqual((card["orders"], card["transactions"], card["order_totals"]), ([], [], None))

    def test_closed_parts_are_not_overwritten(self):
        """Summa va pozitsiyalarni ko'rmaydigan xodim buyurtmani tahrirlasa, ular o'zgarmaydi."""
        from apps.core.models import CustomField
        from apps.orders.models import OrderItem

        CustomField.objects.filter(entity="order").delete()
        CustomField.objects.create(entity="order", key="contract", name="Shartnoma summasi", type="number")
        CustomField.objects.create(entity="order", key="hudud", name="Hudud", type="text")
        o = Order.objects.create(client=self.client_obj, currency="UZS", amount=500, plan_date=T, extra={"contract": "500", "hudud": "A"})
        OrderItem.objects.create(order=o, product=self.oyna, qty=1, price=500)
        api = self.api(self.user({"orders": "ve"}))
        r = api.patch(f"/api/orders/{o.id}/", {"note": "yangi", "items": [], "amount": "1", "currency": "USD", "status": "cancelled", "reserve": True,
                                               "extra": {"contract": "9", "hudud": "B"}}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.ctx()
        o = Order.objects.get(pk=o.pk)
        self.assertEqual((o.note, o.amount, o.currency, o.status, o.reserve, o.items.count(), o.extra),
                         ("yangi", D("500"), "UZS", "new", False, 1, {"contract": "500", "hudud": "B"}))
        # faqat kerakli qism ochilsa — o'sha ishlaydi
        st = self.api(self.user({"orders": "v", "orders.status": "e", "orders.reserve": "e"}))
        self.assertEqual(st.post(f"/api/orders/{o.id}/set_status/", {"status": "confirmed"}, format="json").status_code, 200)
        self.assertTrue(st.post(f"/api/orders/{o.id}/reserve/", {"reserve": True}, format="json").json()["reserve"])
        self.assertEqual(st.patch(f"/api/orders/{o.id}/", {"note": "z"}, format="json").status_code, 403)

    # --- ko'rish doirasi
    def test_scopes(self):
        from apps.hr.models import Employee

        dep2 = Department.objects.create(name="Boshqa bo'lim")
        branch = Branch.objects.create(name="Filial 2")
        Order.objects.all().delete()
        me = self.user({"orders": "v:own", "orders.estimate": "ve"}, department=self.dep)
        mate, far = self.user({}, department=self.dep), self.user({}, department=dep2)
        mk = lambda **kw: Order.objects.create(client=self.client_obj, plan_date=T, currency="UZS", amount=1, **kw)  # noqa: E731
        mine, team, alien = mk(manager=me), mk(operator=mate), mk(created_by=far, branch=branch)
        est = Estimate.objects.create(order=team, version=1)
        row = EstimateMaterial.objects.create(estimate=est, material=self.oyna, qty=1, price=1)
        own_est = Estimate.objects.create(order=mine, version=1)
        ids = lambda: {o["id"] for o in self.api(me).get("/api/orders/").json()["results"]}  # noqa: E731
        self.assertEqual(ids(), {mine.id})
        # begona smeta ham ko'rinmaydi va o'zgarmaydi
        api = self.api(me)
        self.assertEqual(api.get("/api/orders/estimate-materials/", {"estimate": est.id}).json(), [])
        self.assertEqual(api.patch(f"/api/orders/estimate-materials/{row.id}/", {"qty": 9}, format="json").status_code, 404)
        body = {"estimate": est.id, "material": self.oyna.id, "qty": 1}
        self.assertEqual(api.post("/api/orders/estimate-materials/", body, format="json").status_code, 400)
        r = api.post("/api/orders/estimate-materials/", {**body, "estimate": own_est.id}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(api.patch(f"/api/orders/estimate-materials/{r.json()['id']}/", {"estimate": est.id}, format="json").status_code, 400)
        self.assertEqual(api.post(f"/api/orders/estimates/{est.id}/activate/").status_code, 404)

        def scope(value):
            self.ctx()
            role = Role.objects.get(pk=me.role_id)
            role.permissions["orders"]["scope"] = value
            role.save()
            return ids()

        self.assertEqual(scope("department"), {mine.id, team.id})
        self.assertEqual(scope("branch"), {mine.id})  # filiali yo'q — kengaymaydi
        self.ctx()
        Employee.objects.create(full_name="Men", user=me, branch=branch)
        self.assertEqual(scope("branch"), {mine.id, alien.id})
        self.assertEqual(scope("all"), {mine.id, team.id, alien.id})
        # kontragentlar doirasi: faqat mas'uli o'zi bo'lganlar
        self.ctx()
        Counterparty.objects.create(name="Meniki", owner=me)
        Role.objects.filter(pk=me.role_id).update(permissions={"counterparties": {"view": True, "scope": "own"}})
        self.assertEqual([c["name"] for c in self.api(me).get("/api/crm/counterparties/").json()], ["Meniki"])
        self.assertEqual(self.api(me).get(f"/api/crm/counterparties/{self.client_obj.id}/card/").status_code, 404)
        self.assertEqual(self.api(me).post("/api/crm/notes/", {"counterparty": self.client_obj.id, "text": "x"}).status_code, 403)

    def test_brief_lookups(self):
        """Bo'lim yopiq bo'lsa, tanlash ro'yxatida faqat kerakli ma'lumot: rekvizit, izoh, oklad va login yo'q."""
        from apps.hr.models import Employee

        Counterparty.objects.filter(pk=self.client_obj.pk).update(inn="123", note="sir", bank_account="999")
        Employee.objects.create(full_name="Usta", phone="+998", base_salary=100, department=self.dep)
        api = self.api(self.user({"orders": "v", "production.board": "v"}))
        cp = next(c for c in api.get("/api/crm/counterparties/").json() if c["id"] == self.client_obj.id)
        self.assertFalse({"inn", "note", "bank_account", "extra", "orders_count"} & set(cp))
        self.assertEqual(api.get(f"/api/crm/counterparties/{self.client_obj.id}/").status_code, 403)
        emp = next(e for e in api.get("/api/hr/employees/").json() if e["full_name"] == "Usta")
        self.assertFalse({"phone", "base_salary", "access", "note"} & set(emp))
        hr = self.api(self.user({"company.employees": "ve"}))
        emp = next(e for e in hr.get("/api/hr/employees/").json() if e["full_name"] == "Usta")
        self.assertEqual((emp["phone"], emp["base_salary"]), ("+998", None))
        self.assertEqual(hr.patch(f"/api/hr/employees/{emp['id']}/", {"base_salary": 5, "phone": "1"}, format="json").status_code, 200)
        self.ctx()
        self.assertEqual(Employee.objects.get(pk=emp["id"]).base_salary, D("100"))
        # Davomat: kunlar bor, summalar yo'q
        t = self.api(self.user({"hr.timesheet": "ve"})).get("/api/hr/payroll/").json()
        self.assertIsNone(t["totals"])
        self.assertFalse({"salary", "piece", "net", "base_salary"} & set(t["rows"][0]))

    # --- moliya
    def test_accounts_assigned_to_user(self):
        cashier = self.user({"finance.payments": "ved", "finance.income": "c", "finance.expense": "c", "finance.transfer": "c",
                             "finance.cashflow": "v", "finance.summary": "v", "finance.adjustments": "vced", "dashboard": "v", "dashboard.money": "v"})
        mk = lambda acc: Transaction.objects.create(account=acc, kind="other_income", amount=100, date=T)  # noqa: E731
        t1, t2 = mk(self.acc), mk(self.acc2)
        self.assertEqual(len(self.api(cashier).get("/api/finance/transactions/").json()["results"]), 2)  # biriktirilmagan — hammasi
        self.ctx()
        cashier.accounts.set([self.acc])
        api = self.api(cashier)
        self.assertEqual([a["name"] for a in api.get("/api/finance/accounts/").json()], ["Kassa A"])
        self.assertEqual([x["id"] for x in api.get("/api/finance/transactions/").json()["results"]], [t1.id])
        self.assertEqual(api.get(f"/api/finance/transactions/{t2.id}/").status_code, 404)
        self.assertEqual(D(api.get("/api/finance/summary/").json()["balances"]["total"]["UZS"]), D("1100"))
        self.assertEqual(D(api.get("/api/dashboard/director/").json()["cash"]["UZS"]), D("1100"))
        self.assertEqual(D(api.get("/api/finance/cash-flow/").json()["closing"]["UZS"]), D("1100"))
        pay = lambda acc: api.post("/api/finance/transactions/", {"account": acc.id, "kind": "other_income", "amount": 5, "date": str(T)},  # noqa: E731
                                   format="json").status_code
        self.assertEqual((pay(self.acc), pay(self.acc2)), (201, 400))
        self.assertEqual(api.patch(f"/api/finance/transactions/{t1.id}/", {"account": self.acc2.id}, format="json").status_code, 400)
        self.assertEqual(api.post("/api/finance/transactions/transfer/", {"from_account": self.acc2.id, "to_account": self.acc.id, "amount": 1},
                                  format="json").status_code, 400)
        self.assertEqual(api.post("/api/finance/adjustments/", {"kind": "account", "account": self.acc2.id, "amount": 1, "date": str(T)},
                                  format="json").status_code, 400)

    def test_payment_rights(self):
        """Kirim va chiqim alohida; buyurtma ichidan to'lov — Moliya yopiq bo'lsa ham, faqat o'sha buyurtmaga."""
        cat = ExpenseCategory.objects.create(name="X")
        body = lambda kind, **kw: {"account": self.acc.id, "kind": kind, "amount": 5, "date": str(T), **kw}  # noqa: E731
        post = lambda api, data: api.post("/api/finance/transactions/", data, format="json").status_code  # noqa: E731
        inc = self.api(self.user({"finance.payments": "v", "finance.income": "c"}))
        self.assertEqual((post(inc, body("other_income")), post(inc, body("expense", category=cat.id))), (201, 403))
        self.assertEqual(inc.post("/api/finance/transactions/transfer/", {}, format="json").status_code, 403)
        seller = self.user({"orders": "v:own", "orders.payments": "vc"})
        api = self.api(seller)
        mine = Order.objects.create(client=self.client_obj, plan_date=T, currency="UZS", amount=100, manager=seller)
        self.assertEqual(post(api, body("client_payment", order=mine.id)), 201)
        self.assertEqual(post(api, body("expense", order=mine.id, category=cat.id)), 201)
        self.assertEqual(post(api, body("client_payment", order=self.order.id)), 403)  # begona buyurtma
        self.assertEqual(post(api, body("other_income")), 403)
        self.assertEqual(len(api.get("/api/finance/transactions/", {"order": mine.id}).json()["results"]), 2)
        self.assertEqual(api.get("/api/finance/transactions/", {"order": self.order.id}).status_code, 403)
        self.assertEqual(api.get("/api/finance/transactions/").status_code, 403)
        self.assertIsNone(api.get("/api/finance/accounts/").json()[0]["balance"])  # kassa tanlanadi, qoldig'i ko'rinmaydi
        # Foyda va zarar alohida: buyurtma va savdo foydasini ochmaydi
        pnl = self.api(self.user({"finance.pnl": "v"}))
        codes = [pnl.get(u).status_code for u in ("/api/finance/pnl/?currency=UZS", "/api/orders/profit/", "/api/sales/profitability/",
                                                  "/api/finance/settlements/", "/api/finance/cash-flow/")]
        self.assertEqual(codes, [200, 403, 403, 403, 403])

    # --- ishlab chiqarish
    def test_worker_department_and_labor(self):
        from apps.hr.models import Employee
        from apps.production.services import _job_from_stages

        dep2 = Department.objects.create(name="Bo'yash 9")
        op2 = Operation.objects.create(name="Bo'yash op", department=dep2, unit="m2", piece_rate=700)
        self.op_cut.piece_rate = 500
        self.op_cut.save()
        worker = self.user(create_sample_roles()["worker"], department=self.dep)
        head = self.user(Role.objects.get(code="dept_head"), department=self.dep)
        me = Employee.objects.create(full_name="Men", user=worker, department=self.dep)
        mate = Employee.objects.create(full_name="Hamkasb", department=self.dep)
        painter = Employee.objects.create(full_name="Bo'yoqchi", department=dep2)
        job = _job_from_stages(self.order, None, [(self.op_cut, D("5"), me)])
        t_me, t_mate = job.tasks.get(), _job_from_stages(self.order, None, [(self.op_cut, D("5"), mate)]).tasks.get()
        t_far = _job_from_stages(self.order, None, [(op2, D("5"), painter)]).tasks.get()
        boss = self.api(self.owner)
        for t in (t_me, t_mate, t_far):
            self.assertEqual(boss.post(f"/api/production/tasks/{t.id}/complete/", {"qty": 1}, format="json").status_code, 200)
        ids = lambda u: {x["id"] for x in self.api(u).get("/api/production/tasks/").json()}  # noqa: E731
        self.assertEqual((ids(worker), ids(head)), ({t_me.id}, {t_me.id, t_mate.id}))
        w, h = self.api(worker), self.api(head)
        self.assertEqual([r["name"] for r in w.get("/api/production/labor/").json()["rows"]], ["Men"])  # faqat o'z haqi
        self.assertEqual({c["employee_name"] for c in w.get("/api/production/completions/").json()}, {"Men"})
        self.assertEqual({c["employee_name"] for c in h.get("/api/production/completions/").json()}, {"Men", "Hamkasb"})
        self.assertEqual(h.get("/api/production/labor/").status_code, 403)
        for url in ("/api/production/jobs/", "/api/production/orders/", "/api/production/status/", "/api/production/processes/",
                    "/api/dashboard/production/", "/api/production/techcards/", "/api/core/audit/"):
            self.assertEqual(w.get(url).status_code, 403, url)
        self.assertEqual(w.post(f"/api/production/tasks/{t_mate.id}/complete/", {"qty": 1}, format="json").status_code, 404)
        # qo'shimcha material — alohida huquq
        noextra = self.user({"production.board": "ve:all"})
        data = {"qty": 1, "extra_materials": [{"material": self.oyna.id, "qty": 1}]}
        self.assertEqual(self.api(noextra).post(f"/api/production/tasks/{t_me.id}/complete/", data, format="json").status_code, 403)
        self.assertEqual(w.post(f"/api/production/tasks/{t_me.id}/complete/", data, format="json").status_code, 200)
        # buyurtma ichidagi "Ishlab chiqarish": ko'radi, bajara olmaydi
        viewer = self.api(self.user({"orders": "v", "orders.tasks": "v"}))
        self.assertEqual(len(viewer.get("/api/production/tasks/", {"order": self.order.id}).json()), 3)
        self.assertEqual(viewer.post(f"/api/production/tasks/{t_me.id}/complete/", {"qty": 1}, format="json").status_code, 403)
        self.assertEqual(len(viewer.get("/api/production/jobs/").json()), 3)
        self.assertEqual(viewer.get(f"/api/production/jobs/{job.id}/").status_code, 403)

    # --- bir nechta rol, rollarni boshqarish
    def test_multiple_roles(self):
        u = self.user({"orders": "v:own", "orders.materials": "ve"}, {"sales": "vc", "orders": "v:all"})
        api = self.api(u)
        self.assertEqual([api.get(x).status_code for x in ("/api/orders/", "/api/sales/", "/api/finance/transactions/")], [200, 200, 403])
        self.assertEqual(len(api.get("/api/orders/").json()["results"]), 1)  # eng keng doira
        me = api.get("/api/auth/me/").json()
        self.assertTrue(me["permissions"]["orders.materials"]["edit"] and me["permissions"]["sales"]["create"])
        self.assertFalse(me["is_company_admin"])
        self.assertEqual(len(me["extra_role_names"]), 1)
        self.ctx()
        extra = u.extra_roles.get()
        r = self.api(self.owner).delete(f"/api/auth/roles/{extra.id}/")
        self.assertEqual(r.status_code, 400)  # qo'shimcha rol sifatida ishlatilayotgani o'chmaydi
        self.ctx()
        u.extra_roles.clear()
        self.assertEqual(self.api(u).get("/api/sales/").status_code, 403)

    def test_only_director_is_standard(self):
        """Yangi kompaniyada bitta standart rol — Direktor; u o'chmaydi, qolganini kompaniya yaratadi va o'chiradi."""
        from importlib import import_module

        from django.apps import apps as django_apps

        self.assertEqual([(r.code, r.is_system) for r in Role.objects.all()], [("director", True)])
        self.assertEqual(self.owner.role.code, "director")
        director, api = Role.objects.get(), self.api(self.owner)
        self.assertNotIn("templates", api.get("/api/auth/modules/").json())
        self.assertEqual(api.delete(f"/api/auth/roles/{director.id}/").status_code, 400)
        r = api.post("/api/auth/roles/", {"name": "Omborchi", "code": "admin"}, format="json")
        self.assertEqual((r.status_code, r.json()["code"], r.json()["is_system"]), (201, "role1", False))  # kodni qo'lda berib bo'lmaydi
        self.assertEqual(api.delete(f"/api/auth/roles/{r.json()['id']}/").status_code, 204)
        # nusxa: huquqlar bir xil, lekin standart emas va rollarni boshqarmaydi; bir xil nom — tushunarli xato
        src = api.get(f"/api/auth/roles/{director.id}/").json()
        r = api.post("/api/auth/roles/", {"name": "Direktor (nusxa)", "permissions": src["permissions"]}, format="json")
        self.assertEqual((r.status_code, r.json()["permissions"], r.json()["is_system"]), (201, src["permissions"], False))
        self.ctx()
        copy = Role.objects.get(pk=r.json()["id"])
        self.assertEqual(self.api(self.user(copy)).get("/api/auth/roles/").status_code, 403)
        self.ctx()
        User.objects.filter(role=copy).delete()
        r = api.post("/api/auth/roles/", {"name": "Direktor (nusxa)"}, format="json")
        self.assertEqual((r.status_code, "allaqachon" in r.content.decode()), (400, True))
        self.assertEqual(api.delete(f"/api/auth/roles/{copy.id}/").status_code, 204)
        # mavjud kompaniya: ishlatilmagan standart rollar ketadi, xodimdagi va nomi o'zgartirilgani qoladi
        self.ctx()
        old = import_module("apps.accounts.migrations.0011_only_director").OLD
        made = {c: Role.objects.create(code=c, name=n, is_system=True) for c, n in old.items()}
        User.objects.filter(pk=self.owner.pk).update(role=made["admin"])
        self.user(made["cashier"])
        self.user({"orders": "v"}, made["worker"])
        Role.objects.filter(code="manager").update(name="Bosh menejer")
        own = Role.objects.create(code="role9", name="O'zimizniki")
        set_context(None, None)
        import_module("apps.accounts.migrations.0011_only_director").forwards(django_apps, None)
        self.ctx()
        left = {r.code: r.is_system for r in Role.objects.exclude(code__regex=r"^t[0-9]")}
        self.assertEqual(left, {"director": True, "cashier": False, "worker": False, "manager": False, own.code: False})
        self.assertEqual(User.objects.get(pk=self.owner.pk).role.code, "director")

    def test_only_owner_and_director_manage_roles(self):
        roles = create_sample_roles()
        admin, plain2 = self.user(roles["director"]), self.user(roles["accountant"])
        second = self.user({"orders": "v"}, roles["director"])  # Direktor qo'shimcha rol bo'lsa ham
        plain = self.user({"settings.general": "ve", "company.employees": "vced"})
        for u, code in ((self.owner, 200), (admin, 200), (second, 200), (plain2, 403), (plain, 403)):
            for url in ("/api/auth/roles/", "/api/auth/users/", "/api/auth/modules/"):
                self.assertEqual(self.api(u).get(url).status_code, code, (u.username, url))
        from apps.hr.models import Employee

        self.ctx()
        emp = Employee.objects.create(full_name="Yangi")
        body = {"username": "yangi9", "password": "Yangi12345!", "role": roles["cashier"].id, "extra_roles": [roles["storekeeper"].id],
                "accounts": [self.acc.id]}
        self.assertEqual(self.api(plain).post(f"/api/hr/employees/{emp.id}/access/", body, format="json").status_code, 403)
        a = self.api(admin)
        r = a.post(f"/api/hr/employees/{emp.id}/access/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        new = User.objects.get(username__startswith="yangi9@")  # login firmaning qo'shimchasi bilan
        self.assertEqual((new.role.code, [x.code for x in new.all_roles()], new.account_ids()), ("cashier", ["cashier", "storekeeper"], [self.acc.id]))
        self.assertEqual(a.patch(f"/api/auth/users/{new.id}/", {"extra_roles": [], "accounts": []}, format="json").status_code, 200)
        # hech kim o'z rolini o'zgartirmaydi; telefon kabi ma'lumotni o'zgartiradi
        self.assertEqual(a.patch(f"/api/auth/users/{admin.id}/", {"extra_roles": [roles["cashier"].id]}, format="json").status_code, 400)
        self.assertEqual(a.patch(f"/api/auth/users/{admin.id}/", {"phone": "77", "role": roles["director"].id}, format="json").status_code, 200)
        # eski kalitlar bilan yuborilsa — e'tiborga olinmaydi; kod o'zi beriladi va o'zgarmaydi
        r = a.post("/api/auth/roles/", {"name": "Yangi rol", "permissions": {"profit": {"view": True}, "settings": {"view": True, "edit": True},
                                                                            "orders": {"view": True}}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        perms = r.json()["permissions"]
        self.assertFalse(perms["orders.profit"]["view"] or perms["settings.general"]["view"] or perms["orders.amount"]["view"])
        self.assertTrue(perms["orders"]["view"])
        self.assertEqual(a.patch(f"/api/auth/roles/{r.json()['id']}/", {"code": "admin"}, format="json").json()["code"], r.json()["code"])
        other, _ = register_company(company_name="Boshqa R", full_name="B", phone="2", username="other_r", password="Parol12345!")
        with tenant_context(other):
            foreign_role, foreign_acc = Role.objects.get(code="director"), Account.objects.first()
        for data in ({"extra_roles": [foreign_role.id]}, {"accounts": [foreign_acc.id]}):
            self.assertEqual(a.patch(f"/api/auth/users/{new.id}/", data, format="json").status_code, 400)

    def test_limited_branches_without_header(self):
        """Filiali cheklangan xodim filial tanlamasa ham boshqa filialni ko'rmaydi."""
        b1, b2 = Branch.objects.create(name="F1"), Branch.objects.create(name="F2")
        Order.objects.all().delete()
        mk = lambda b: Order.objects.create(client=self.client_obj, plan_date=T, currency="UZS", amount=1, branch=b)  # noqa: E731
        o1, o2, _o3 = mk(b1), mk(b2), mk(Branch.objects.get(is_main=True))
        u = self.user({"orders": "v"})
        u.branches.set([b1, b2])
        api = self.api(u)
        self.assertEqual([x["id"] for x in api.get("/api/orders/").json()["results"]], [o1.id])
        self.assertEqual([x["id"] for x in api.get("/api/orders/", HTTP_X_BRANCH=str(b2.id)).json()["results"]], [o2.id])
        self.assertTrue(api.get("/api/auth/me/").json()["branch_limited"])

    def test_settings_pages_are_separate(self):
        api = self.api(self.user({"settings.fields": "ve"}))
        r = api.patch("/api/core/settings/", {"field_config": {"order": {"note": {"hidden": True}}}, "defect_norm_pct": "9"}, format="json")
        self.assertEqual((r.status_code, r.json()["field_config"]["order"]["note"], D(r.json()["defect_norm_pct"])), (200, {"hidden": True}, D("3")))
        g = self.api(self.user({"settings.general": "ve"}))
        r = g.patch("/api/core/settings/", {"field_config": {}, "defect_norm_pct": "5"}, format="json")
        self.assertEqual((bool(r.json()["field_config"]), D(r.json()["defect_norm_pct"])), (True, D("5")))
        self.assertEqual(g.post("/api/core/custom-fields/", {"entity": "order", "name": "X", "type": "text"}, format="json").status_code, 403)
        self.assertEqual(api.post("/api/core/custom-fields/", {"entity": "order", "name": "X", "type": "text"}, format="json").status_code, 201)
        self.assertEqual(api.post("/api/finance/categories/", {"name": "Z"}, format="json").status_code, 403)


class PricePrecisionTests(Base):
    """Narxlar: valyuta almashganda siljimaydi, hujjat sanasidagi kurs, oxirgi xarid narxi buzilmaydi."""

    def setUp(self):
        super().setUp()
        ExchangeRate.objects.create(currency="USD", date=T, usd_uzs=D("12029.22"))
        self.p = Material.objects.create(name="Termo 70", type="goods", unit="pcs", currency="UZS", purchase_price=50000)
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _supply(self, price, currency="USD", day=T, qty="100", **item):
        r = self.api.post("/api/warehouse/docs/?type=supply", {
            "type": "supply", "warehouse": self.wh.id, "counterparty": self.client_obj.id, "currency": currency, "date": str(day),
            "posted": True, "items": [{"material": self.p.id, "qty": qty, "price": price, **item}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _card(self):
        with tenant_context(self.company):
            return Material.objects.get(pk=self.p.pk).purchase_price

    def test_rates_follow_document_date(self):
        get = lambda d: self.api.get("/api/core/currencies/rates/", {"date": d}).json()  # noqa: E731
        self.assertEqual(D(get(str(T))["USD"]), D("12029.22"))
        self.assertEqual(D(get(str(T - timedelta(days=5)))["USD"]), D("12500"))
        self.assertEqual(get("xato")["UZS"], "1")

    def test_card_price_does_not_drift(self):
        d = self._supply("4.16")  # 50 000 so'm ning o'zi (narx 2 xona)
        self.assertEqual(D(d["items"][0]["amount"]), D("416.00"))
        self.assertEqual(self._card(), D("50000"))
        r = self.api.patch(f"/api/warehouse/docs/{d['id']}/?type=supply", {
            "type": "supply", "items": [{"material": self.p.id, "qty": "100", "price": "4.16"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._card(), D("50000"))  # qayta saqlansa ham
        with tenant_context(self.company):
            self.assertEqual(StockMove.objects.get(material=self.p).price, D("50041.5552"))  # qarz bilan teng tannarx
        self._supply("4.20")  # narx chindan o'zgardi
        self.assertEqual(self._card(), D("50522.72"))  # kartada 2 xona

    def test_old_document_keeps_last_price(self):
        old = self._supply("48000", "UZS", T - timedelta(days=5))
        self.assertEqual(self._card(), D("48000"))
        self._supply("52000", "UZS")
        r = self.api.patch(f"/api/warehouse/docs/{old['id']}/?type=supply", {
            "type": "supply", "items": [{"material": self.p.id, "qty": "100", "price": "47000"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._card(), D("52000"))
        # mijoz qaytargan tovar o'rtacha tannarxda kiradi — xarid narxini almashtirmaydi
        r = self.api.post("/api/warehouse/docs/?type=sales_return", {
            "type": "sales_return", "warehouse": self.wh.id, "counterparty": self.client_obj.id, "currency": "UZS", "date": str(T),
            "posted": True, "items": [{"material": self.p.id, "qty": "1", "price": "90000"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self._card(), D("52000"))

    def test_sale_and_order_accept_four_decimals(self):
        item = {"product": self.p.id, "qty": "100", "price": "4.1565"}
        r = self.api.post("/api/sales/", {"client": self.client_obj.id, "currency": "USD", "date": str(T),
                                          "warehouse": self.wh.id, "items": [item]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(D(r.json()["total"]), D("415.65"))
        r = self.api.post("/api/orders/", {"client": self.client_obj.id, "currency": "USD", "date": str(T),
                                           "plan_date": str(T), "items": [{**item, "name": "Termo"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(D(r.json()["items"][0]["price"]), D("4.1565"))

    def test_list_column_filters_and_ordering(self):
        """Ustun sarlavhasidan: summa oralig'i, matn bo'yicha qidiruv va saralash (sotuv va buyurtma)."""
        for price in ("10", "30"):
            r = self.api.post("/api/sales/", {"client": self.client_obj.id, "currency": "USD", "date": str(T), "warehouse": self.wh.id,
                                              "items": [{"product": self.p.id, "qty": "1", "price": price}]}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
            r = self.api.post("/api/orders/", {"client": self.client_obj.id, "currency": "USD", "date": str(T), "plan_date": str(T),
                                               "amount": price, "items": []}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
        totals = lambda q: [D(x["total"]) for x in self.api.get("/api/sales/", q).json()["results"]]  # noqa: E731
        self.assertEqual(totals({"total_min": "20"}), [D("30")])
        self.assertEqual(totals({"total_max": "20", "debt_min": "5"}), [D("10")])
        self.assertEqual(totals({"ordering": "_total"}), [D("10"), D("30")])
        self.assertEqual(totals({"ordering": "-_total"}), [D("30"), D("10")])
        self.assertEqual(len(totals({"client_name": self.client_obj.name[:3]})), 2)
        self.assertEqual(totals({"client_name": "yo'q-bunday"}), [])
        amounts = lambda q: [D(x["amount"]) for x in self.api.get("/api/orders/", q).json()["results"]]  # noqa: E731
        self.assertEqual(amounts({"amount_min": "20", "amount_max": "100"}), [D("30")])
        self.assertEqual(amounts({"amount_max": "100", "ordering": "amount"}), [D("10"), D("30")])
        self.assertEqual(amounts({"amount_max": "100", "ordering": "-amount"}), [D("30"), D("10")])
        self.assertEqual(self.api.get("/api/orders/", {"ordering": "client__name"}).status_code, 200)

    def test_moves_and_payments_column_filters(self):
        self._supply("4.16", qty="100")
        self._supply("5", qty="3")
        get = lambda q: self.api.get("/api/warehouse/moves/", {"page": 1, **q}).json()["results"]  # noqa: E731
        self.assertEqual([D(m["qty"]) for m in get({"qty_min": "50"})], [D("100")])
        self.assertEqual([D(m["qty"]) for m in get({"ordering": "qty"})], [D("3"), D("100")])
        self.assertEqual(len(get({"material_name": self.p.name[:3], "date_from": str(T)})), 2)
        self.assertEqual(get({"party": "yo'q-bunday"}), [])
        for q in ({"number": "00001"}, {"number": "abc"}, {"cp_name": "x"}, {"basis": "1"}, {"purpose": "x"},
                  {"in_min": "1", "out_max": "5"}, {"ordering": "-amount"}, {"ordering": "account__name"}):
            self.assertEqual(self.api.get("/api/finance/transactions/", {"page": 1, **q}).status_code, 200, q)

    def test_price_helpers(self):
        from apps.core.money import price_q, price_str

        self.assertEqual([price_str(x) for x in (D("18"), D("4.1565"), D("0.005"), None)], ["18.00", "4.16", "0.01", "0.00"])
        self.assertEqual((price_q("49999.455", "UZS"), price_q("4.15645", "USD")), (D("49999.46"), D("4.16")))
