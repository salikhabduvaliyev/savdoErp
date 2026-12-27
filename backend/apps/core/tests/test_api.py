"""API: ko'p kompaniyalik, huquqlar, ombor hujjatlari, platforma foydalanuvchilari."""
from .base import *  # noqa: F401,F403


class ApiTests(TestCase):
    """HTTP orqali: huquqlar, kompaniyalar izolyatsiyasi, obuna."""

    def setUp(self):
        self.c1, self.owner1 = register_company(company_name="Birinchi", full_name="A", phone="1", username="o1", password="Parol12345!")
        self.c2, self.owner2 = register_company(company_name="Ikkinchi", full_name="B", phone="2", username="o2", password="Parol12345!")
        with tenant_context(self.c1):
            Counterparty.objects.create(name="C1 mijozi")
            self.op = User.objects.create_user("op", password="x", company=self.c1, role=create_sample_roles()["operator"])
        with tenant_context(self.c2):
            Counterparty.objects.create(name="C2 mijozi")
        set_context(None, None)
        self.api = APIClient()

    def test_unlimited_users_and_extend(self):
        """Oylik tarif yo'q: foydalanuvchilar cheklanmagan, muddatni platforma admini uzaytiradi."""
        from apps.hr.models import Employee
        today = timezone.localdate()
        Company.objects.filter(pk=self.c1.pk).update(max_users=1)  # eski chegara ham ta'sir qilmaydi
        self.api.force_authenticate(self.owner1)
        for i in range(12):
            with tenant_context(self.c1):
                emp = Employee.objects.create(full_name=f"X{i}")
            r = self.api.post(f"/api/hr/employees/{emp.id}/access/",
                              {"username": f"x{i}", "password": "Parol12345!", "role": self.op.role_id}, format="json")
            self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.api.get("/api/billing/").status_code, 404)
        self.assertEqual(self.api.get("/api/core/public/plans/").status_code, 404)
        self.assertEqual(self.api.post(f"/api/auth/platform/companies/{self.c1.id}/extend/", {"days": 30}, format="json").status_code, 403)

        admin = User.objects.create_superuser("plat", "", "x")
        self.api.force_authenticate(admin)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.status, self.c1.trial_ends), ("trial", today + timedelta(days=30)))
        r = self.api.post(f"/api/auth/platform/companies/{self.c1.id}/extend/", {"days": 15}, format="json").json()
        self.assertEqual((r["status"], r["trial_ends"], r["days_left"]), ("trial", str(today + timedelta(days=45)), 45))
        self.assertNotIn("monthly_fee", r)
        # tugagan muddat bugundan uzayadi
        Company.objects.filter(pk=self.c1.pk).update(status="active", paid_until=today - timedelta(days=5))
        r = self.api.post(f"/api/auth/platform/companies/{self.c1.id}/extend/", {"days": 30}, format="json").json()
        self.assertEqual((r["status"], r["paid_until"], r["is_accessible"]), ("active", str(today + timedelta(days=30)), True))
        r = self.api.post(f"/api/auth/platform/companies/{self.c1.id}/extend/", {"until": str(today + timedelta(days=100))}, format="json").json()
        self.assertEqual(r["days_left"], 100)
        self.assertEqual(self.api.post(f"/api/auth/platform/companies/{self.c1.id}/extend/", {"days": 0}, format="json").status_code, 400)

    def test_tenant_isolation(self):
        self.api.force_authenticate(self.owner1)
        names = [r["name"] for r in self.api.get("/api/crm/counterparties/").json()]
        self.assertEqual(names, ["C1 mijozi"])
        with tenant_context(self.c2):
            other = Counterparty.objects.get().id
        self.assertEqual(self.api.get(f"/api/crm/counterparties/{other}/").status_code, 404)

    def test_operator_permissions(self):
        self.api.force_authenticate(self.op)
        self.assertEqual(self.api.get("/api/finance/transactions/").status_code, 403)
        self.assertEqual(self.api.get("/api/auth/roles/").status_code, 403)
        self.assertEqual(self.api.get("/api/orders/").status_code, 200)
        self.assertEqual(self.api.post("/api/production/departments/", {"name": "X"}).status_code, 403)

    def test_granular_actions(self):
        with tenant_context(self.c1):
            role = Role.objects.get(code="operator")
            role.permissions["counterparties"] = {"view": True, "create": True, "edit": False, "delete": False, "scope": "all"}
            role.save()
            cp = Counterparty.objects.get()
        set_context(None, None)
        self.op.refresh_from_db()
        self.api.force_authenticate(self.op)
        self.assertEqual(self.api.post("/api/crm/counterparties/", {"name": "Yangi"}, format="json").status_code, 201)
        self.assertEqual(self.api.patch(f"/api/crm/counterparties/{cp.id}/", {"name": "X"}).status_code, 403)
        self.assertEqual(self.api.delete(f"/api/crm/counterparties/{cp.id}/").status_code, 403)

    def test_order_positions(self):
        """Buyurtma pozitsiyalari: summa = pozitsiyalar yig'indisi (chegirma bilan)."""
        from apps.warehouse.models import Material

        with tenant_context(self.c1):
            cp = Counterparty.objects.get()
            prod = Material.objects.create(name="Rom 1200x1400", type="goods", unit="pcs")
        set_context(None, None)
        self.api.force_authenticate(self.owner1)
        payload = {"client": cp.id, "currency": "UZS", "plan_date": "2026-12-01", "items": [
            {"product": prod.id, "qty": "2", "price": "1000000", "discount_pct": "10"},
            {"name": "O'rnatish", "qty": "1", "price": "200000"},
        ]}
        r = self.api.post("/api/orders/", payload, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        o = r.json()
        self.assertEqual(D(o["amount"]), D("2000000"))
        self.assertEqual(o["items"][0]["name"], "Rom 1200x1400")
        r = self.api.patch(f"/api/orders/{o['id']}/", {"items": [{"name": "X", "qty": "3", "price": "5"}]}, format="json")
        self.assertEqual(D(r.json()["amount"]), D("15"))
        # pozitsiyasiz va summasiz ham saqlanadi (summa 0 — keyin kiritiladi)
        r = self.api.post("/api/orders/", {"client": cp.id, "currency": "UZS", "plan_date": "2026-12-01"}, format="json")
        self.assertEqual((r.status_code, D(r.json()["amount"])), (201, D("0")))

    def test_expired_is_read_only_and_blocked_is_closed(self):
        Company.objects.filter(pk=self.c1.pk).update(trial_ends=T - timedelta(days=1))
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        # kiradi va ko'radi
        self.assertEqual([r["name"] for r in self.api.get("/api/crm/counterparties/").json()], ["C1 mijozi"])
        me = self.api.get("/api/auth/me/").json()
        self.assertEqual((me["company"]["is_accessible"], me["company"]["read_only"]), (False, True))
        # amal bajarib bo'lmaydi, sababi yoziladi
        cp = Counterparty.all_objects.get(company=self.c1)
        for r in (self.api.post("/api/crm/counterparties/", {"name": "Yangi"}, format="json"),
                  self.api.patch(f"/api/crm/counterparties/{cp.id}/", {"name": "X"}, format="json"),
                  self.api.delete(f"/api/crm/counterparties/{cp.id}/")):
            self.assertEqual(r.status_code, 402)
            self.assertIn("Sinov muddati tugagan", r.json()["detail"])
        self.assertEqual([c.name for c in Counterparty.all_objects.filter(company=self.c1)], ["C1 mijozi"])
        Company.objects.filter(pk=self.c1.pk).update(status="active", paid_until=T - timedelta(days=1))
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        r = self.api.post("/api/crm/counterparties/", {"name": "Yangi"}, format="json")
        self.assertIn("Obuna muddati tugagan", r.json()["detail"])
        # bloklangan kompaniyada ko'rish ham yopiq
        Company.objects.filter(pk=self.c1.pk).update(status="blocked")
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        self.assertEqual(self.api.get("/api/crm/counterparties/").status_code, 402)
        self.assertFalse(self.api.get("/api/auth/me/").json()["company"]["read_only"])

    def test_login_attempt_limit(self):
        from apps.accounts.models import LoginFailure

        def login(username, password, ip="10.0.0.1"):
            return APIClient(REMOTE_ADDR=ip).post("/api/auth/login/", {"username": username, "password": password}, format="json")

        for _ in range(4):
            self.assertEqual(login("o1", "xato").status_code, 401)
        self.assertEqual(login("o1", "Parol12345!").status_code, 200)  # to'g'ri kirish hisobni tozalaydi
        for _ in range(5):
            self.assertEqual(login("O1", "xato").status_code, 401)
        r = login("o1", "Parol12345!")
        self.assertEqual(r.status_code, 429)
        self.assertIn("daqiqadan keyin", r.json()["detail"])
        self.assertEqual(LoginFailure.objects.count(), 5)  # yopiq paytdagi urinish muddatni uzaytirmaydi
        self.assertEqual(login("o2", "Parol12345!").status_code, 200)  # boshqa foydalanuvchi bemalol kiradi
        self.assertEqual(login("o1", "Parol12345!", ip="10.0.0.2").status_code, 200)  # boshqa kompyuterdan ham
        self.assertEqual(login("o1", "Parol12345!").status_code, 429)
        self.assertFalse(self.client.login(username="o1", password="x"))  # IP'siz kirish (masalan, konsol) ham sanaladi
        LoginFailure.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(login("o1", "Parol12345!").status_code, 200)
        # turli IP'lardan bitta login
        LoginFailure.objects.bulk_create([LoginFailure(username="o1", ip=f"10.1.0.{i}") for i in range(30)])
        self.assertEqual(login("o1", "Parol12345!", ip="10.9.9.9").status_code, 429)
        # /admin/ ham himoyalangan
        LoginFailure.objects.all().delete()
        User.objects.create_superuser("plat9", "", "Parol12345!")
        for _ in range(5):
            self.client.post("/admin/login/", {"username": "plat9", "password": "xato"})
        self.client.post("/admin/login/", {"username": "plat9", "password": "Parol12345!"})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_register_and_platform(self):
        r = self.api.post("/api/auth/register/", {"company_name": "Uchinchi", "full_name": "C D", "phone": "3",
                                                  "username": "owner3", "password": "Parol12345!"}, format="json")
        self.assertEqual(r.status_code, 400)  # email majburiy
        self.assertIn("email", r.json())
        r = self.api.post("/api/auth/register/", {"company_name": "Uchinchi", "full_name": "C D", "phone": "3", "email": "c@d.uz",
                                                  "username": "owner3", "password": "Parol12345!"}, format="json")
        self.assertEqual(r.status_code, 201)
        c3 = Company.objects.get(name="Uchinchi")
        self.assertEqual(c3.status, "pending")
        self.assertFalse(c3.is_accessible)
        self.assertTrue(Branch.all_objects.filter(company=c3, is_main=True).exists())
        # tasdiqlanmaguncha kirib bo'lmaydi
        r = self.api.post("/api/auth/login/", {"username": "owner3", "password": "Parol12345!"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ko'rib chiqilmoqda", str(r.json()))
        owner3 = User.objects.get(username="owner3")
        self.api.force_authenticate(owner3)
        self.assertEqual(self.api.get("/api/orders/").status_code, 402)
        self.api.force_authenticate(None)

        admin = User.objects.create_superuser("plat", "", "x")
        self.api.force_authenticate(admin)
        self.assertEqual(self.api.get("/api/orders/").status_code, 403)  # biznes ma'lumotlari yopiq
        r = self.api.post(f"/api/auth/platform/companies/{c3.id}/approve/", format="json")
        self.assertEqual(r.json()["status"], "trial")
        self.assertEqual(r.json()["days_left"], 30)  # birinchi oy bepul, tasdiqlangan kundan
        self.assertEqual(self.api.post(f"/api/auth/platform/companies/{c3.id}/approve/").status_code, 400)
        self.api.force_authenticate(None)
        r = self.api.post("/api/auth/login/", {"username": "owner3", "password": "Parol12345!"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.api.force_authenticate(admin)
        r = self.api.post(f"/api/auth/platform/companies/{c3.id}/extend/", {"days": 30}, format="json")
        self.assertEqual(r.json()["status"], "trial")
        self.assertEqual(r.json()["days_left"], 60)  # sinov muddati uzayadi
        c4, _ = register_company(company_name="Spam", full_name="X", phone="1", username="spam1", password="Parol12345!", pending=True)
        r = self.api.post(f"/api/auth/platform/companies/{c4.id}/reject/", {"reason": "test"}, format="json")
        self.assertEqual(r.json()["status"], "blocked")
        self.assertIn("Ariza rad etildi: test", r.json()["platform_note"])


class StockDocTests(TestCase):
    """MoySklad uslubidagi hujjatlar: qabul qilish, qaytarish, kirim, chiqim, ko'chirish, inventarizatsiya."""

    def setUp(self):
        self.c, self.owner = register_company(company_name="Ombor", full_name="A", phone="9", username="wh", password="Parol12345!")
        with tenant_context(self.c):
            from apps.core.models import CurrencyDef

            self.sup = Counterparty.objects.create(name="Yetkazuvchi")
            self.cli = Counterparty.objects.create(name="Mijoz")
            self.m = Material.objects.create(name="Profil", type="goods", unit="m", currency="UZS")
            self.w1 = Warehouse.objects.order_by("id").first()
            self.w2 = Warehouse.objects.create(name="Ikkinchi")
            CurrencyDef.objects.create(code="EUR", name="Evro", auto_update=False)
            ExchangeRate.objects.create(currency="USD", date=T, usd_uzs=D("12000"))
            ExchangeRate.objects.create(currency="EUR", date=T, usd_uzs=D("13000"))
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def stock(self, w=None):
        from apps.warehouse.models import Stock

        with tenant_context(self.c):
            s = Stock.objects.filter(material=self.m, warehouse=w or self.w1).first()
            return (s.qty, s.avg_cost) if s else (D("0"), D("0"))

    def doc(self, type_, items, **kw):
        body = {"type": type_, "warehouse": self.w1.id, "currency": "UZS", "date": str(T), "items": items, **kw}
        r = self.api.post(f"/api/warehouse/docs/?type={type_}", body, format="json")
        self.assertIn(r.status_code, (200, 201), r.content)
        return r.json()

    def test_product_packs_in_documents(self):
        """Upakovka (MoySklad): quti = 12 dona. Kirim qutida, sotuv donada va qutida; qoldiq va tannarx asosiy birlikda."""
        with tenant_context(self.c):
            prod = Material.objects.create(name="Shurup", type="goods", unit="pcs", currency="UZS")
            other = Material.objects.create(name="Boshqa", type="goods", unit="pcs", currency="UZS")
        set_context(None, None)
        r = self.api.patch(f"/api/warehouse/products/{prod.id}/", {"packs": [{"name": "quti", "factor": "12", "barcode": "478"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        box = r.json()["packs"][0]
        self.assertEqual((box["name"], D(box["factor"])), ("quti", D("12")))
        # noto'g'ri koeffitsiyent va takror nom — rad
        self.assertEqual(self.api.patch(f"/api/warehouse/products/{prod.id}/", {"packs": [{"name": "x", "factor": "0"}]}, format="json").status_code, 400)
        # upakovka shtrix-kodi bo'yicha qidiruv
        found = self.api.get("/api/warehouse/products/", {"search": "478"}).json()
        self.assertEqual([p["id"] for p in (found["results"] if isinstance(found, dict) else found)], [prod.id])
        # kirim: 2 quti × 120 000 → 24 dona × 10 000
        d = self.doc("enter", [{"material": prod.id, "pack": box["id"], "pack_qty": "2", "pack_price": "120000"}], posted=True)
        it = d["items"][0]
        self.assertEqual((D(it["qty"]), D(it["price"]), D(it["amount"]), it["pack_name"]), (D("24"), D("10000"), D("240000"), "quti"))
        self.assertEqual([p["name"] for p in it["packs"]], ["quti"])
        with tenant_context(self.c):
            from apps.warehouse.models import Stock

            s = Stock.objects.get(material=prod, warehouse=self.w1)
            self.assertEqual((s.qty, s.avg_cost), (D("24"), D("10000")))
        set_context(None, None)
        # boshqa tovarning upakovkasi — rad
        r = self.api.post("/api/warehouse/docs/?type=enter", {"type": "enter", "warehouse": self.w1.id, "currency": "UZS", "date": str(T),
                          "items": [{"material": other.id, "pack": box["id"], "pack_qty": "1", "pack_price": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        # sotuv: 1 quti × 100 000 (3 ga bo'linmaydigan narx ham aniq) + 5 dona × 9 000
        s = self.api.post("/api/sales/", {"client": self.cli.id, "warehouse": self.w1.id, "currency": "UZS", "items": [
            {"product": prod.id, "pack": box["id"], "pack_qty": "1", "pack_price": "100000"},
            {"product": prod.id, "qty": "5", "price": "9000"}]}, format="json")
        self.assertEqual(s.status_code, 201, s.content)
        s = s.json()
        self.assertEqual([D(i["amount"]) for i in s["items"]], [D("100000"), D("45000")])
        self.assertEqual((D(s["items"][0]["qty"]), D(s["items"][0]["pack_qty"])), (D("12"), D("1")))
        self.api.post(f"/api/sales/{s['id']}/complete/")
        with tenant_context(self.c):
            self.assertEqual(Stock.objects.get(material=prod, warehouse=self.w1).qty, D("7"))
            # sotuv tannarxi asosiy birlikda: 17 × 10 000
            self.assertEqual(sum(i.cost_amount for i in Sale.objects.get(pk=s["id"]).items.all()), D("170000"))
        set_context(None, None)
        # sotuvdan qaytarish — upakovka ko'chadi
        ret = self.api.post("/api/warehouse/docs/from_sale/?type=sales_return", {"sale": s["id"]}, format="json").json()
        self.assertEqual([(i["pack_name"], i["pack_qty"] and D(i["pack_qty"]), D(i["qty"])) for i in ret["items"]],
                         [("quti", D("1"), D("12")), (None, None, D("5"))])
        # upakovka o'chirilsa — hujjat qatori asosiy birlikda qoladi
        self.api.patch(f"/api/warehouse/products/{prod.id}/", {"packs": []}, format="json")
        it = self.api.get(f"/api/warehouse/docs/{d['id']}/?type=enter").json()["items"][0]
        self.assertEqual((it["pack"], D(it["qty"]), D(it["amount"])), (None, D("24"), D("240000")))

    def test_price_type_currency_roundtrip(self):
        """Narx turi valyutasi: so'm → $ (kurs bo'yicha) → so'm — asl narx aynan tiklanadi; qo'lda o'zgartirilgan narx yangi asl bo'ladi."""
        from apps.warehouse.models import PriceType, ProductPrice

        with tenant_context(self.c):
            pt = PriceType.objects.create(name="Diler", currency="UZS")
            prod = Material.objects.create(name="Eshik", type="goods", unit="pcs", currency="UZS")
            ProductPrice.objects.create(product=prod, price_type=pt, price=D("100000"))
        set_context(None, None)
        price = lambda: ProductPrice.all_objects.get(product=prod, price_type=pt).price  # noqa: E731
        r = self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "USD"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(price(), D("8.3333"))  # 100 000 / 12 000
        self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "EUR"}, format="json")
        self.assertEqual(price(), D("7.6923"))  # 100 000 / 13 000 — har doim asl narxdan
        self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "UZS"}, format="json")
        self.assertEqual(price(), D("100000"))
        # USD da qo'lda 10 qo'yildi → asl narx $10; so'mga o'tsa 120 000, qaytsa yana $10
        self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "USD"}, format="json")
        self.api.patch(f"/api/warehouse/products/{prod.id}/", {"prices": {str(pt.id): "10"}}, format="json")
        self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "UZS"}, format="json")
        self.assertEqual(price(), D("120000"))
        self.api.patch(f"/api/warehouse/price-types/{pt.id}/", {"currency": "USD"}, format="json")
        self.assertEqual(price(), D("10"))

    def test_units_catalog(self):
        """O'lchov birliklari: standartlar ro'yxatda, yangisi qo'shiladi va tovarda ishlatiladi, nomi o'zgarsa tovar ham yangi nomda."""
        units = self.api.get("/api/warehouse/units/").json()
        self.assertEqual([u["code"] for u in units], ["pcs", "m", "m2", "kg", "set"])
        r = self.api.post("/api/warehouse/units/", {"name": "litr"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        code = r.json()["code"]
        self.assertEqual(self.api.post("/api/warehouse/units/", {"name": "Litr"}, format="json").status_code, 400)
        p = self.api.post("/api/warehouse/products/", {"name": "Kley", "type": "goods", "unit": code, "currency": "UZS"}, format="json")
        self.assertEqual(p.status_code, 201, p.content)
        self.assertEqual(p.json()["unit_display"], "litr")
        self.assertEqual(self.api.post("/api/warehouse/products/", {"name": "X", "unit": "yoq", "currency": "UZS"}, format="json").status_code, 400)
        uid = r.json()["id"]
        self.api.patch(f"/api/warehouse/units/{uid}/", {"name": "l"}, format="json")
        self.assertEqual(self.api.get(f"/api/warehouse/products/{p.json()['id']}/").json()["unit_display"], "l")
        # ishlatilgan birlik o'chmaydi
        self.assertEqual(self.api.delete(f"/api/warehouse/units/{uid}/").status_code, 400)
        self.assertEqual(next(u for u in self.api.get("/api/warehouse/units/").json() if u["id"] == uid)["used"], 1)

    def test_response_shows_real_posted_state(self):
        """Yaratish va qoralamani o'tkazish javobida "posted" — haqiqiy holat (mobil ilova xabari shunga qaraydi)."""
        d = self.doc("enter", [{"material": self.m.id, "qty": "3", "price": "100"}], posted=True)
        self.assertTrue(d["posted"])
        draft = self.doc("enter", [{"material": self.m.id, "qty": "2", "price": "100"}], posted=False)
        self.assertFalse(draft["posted"])
        r = self.api.patch(f"/api/warehouse/docs/{draft['id']}/?type=enter", {"posted": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["posted"])
        self.assertEqual(self.stock()[0], D("5"))

    def test_company_base_currency(self):
        cur = {c["code"]: c for c in self.api.get("/api/core/currencies/").json()}
        self.assertTrue(cur["UZS"]["is_base"])
        r = self.api.post(f"/api/core/currencies/{cur['USD']['id']}/make_base/")
        self.assertEqual(r.status_code, 200, r.content)
        cur = {c["code"]: c for c in self.api.get("/api/core/currencies/").json()}
        self.assertTrue(cur["USD"]["is_base"])
        self.assertFalse(cur["UZS"]["is_base"])
        self.assertEqual(cur["UZS"]["rate"], "1")  # kurslar so'mga nisbatan qoladi
        self.assertEqual(cur["USD"]["rate"], "12000.0000")
        self.assertEqual(D(cur["EUR"]["base_rate"]), (D("13000") / D("12000")).quantize(D("0.000001")))
        self.assertEqual(self.api.get("/api/sales/profitability/").json()["currency"], "USD")
        # asosiy valyutani o'chirib bo'lmaydi
        self.assertEqual(self.api.delete(f"/api/core/currencies/{cur['USD']['id']}/").status_code, 400)

    def test_stock_as_of_date_export_and_excel_import(self):
        import io
        from datetime import timedelta

        from openpyxl import Workbook, load_workbook

        past = T - timedelta(days=10)
        self.doc("enter", [{"material": self.m.id, "qty": "10", "price": "100"}], date=str(past))
        self.doc("enter", [{"material": self.m.id, "qty": "10", "price": "200"}])
        self.doc("loss", [{"material": self.m.id, "qty": "5"}])
        r = self.api.get("/api/warehouse/stock/", {"material": self.m.id}).json()["results"]
        self.assertEqual(D(r[0]["qty"]), D("15"))
        # o'tgan sanaga qoldiq: faqat birinchi kirim
        r = self.api.get("/api/warehouse/stock/", {"material": self.m.id, "date": str(T - timedelta(days=1))}).json()["results"]
        self.assertEqual(D(r[0]["qty"]), D("10"))
        self.assertEqual(D(r[0]["avg_cost"]), D("100"))
        self.assertEqual(self.api.get("/api/warehouse/stock/", {"stock": "negative"}).json()["count"], 0)
        # yuklab olish
        x = self.api.get("/api/warehouse/stock/export/", {"fmt": "xlsx"})
        self.assertEqual(x.status_code, 200)
        ws = load_workbook(io.BytesIO(x.content)).active
        self.assertEqual(ws.cell(2, 3).value, "Profil")
        self.assertIn("Profil", self.api.get("/api/warehouse/stock/export/", {"fmt": "csv"}).content.decode("utf-8-sig"))
        # shablon va import
        tpl = self.api.get("/api/warehouse/docs/import_template/", {"type": "enter"})
        self.assertEqual(tpl.status_code, 200)
        self.assertEqual([c.value for c in load_workbook(io.BytesIO(tpl.content)).active[1]], ["Kod", "Artikul", "Nomi", "Miqdor", "Narx"])
        wb = Workbook()
        wb.active.append(["Kod", "Nomi", "Miqdor", "Narx"])
        wb.active.append([None, "profil", 3, "1 500,5"])
        wb.active.append([None, "Yo'q tovar", 1, 1])
        wb.active.append([None, "Profil", 2, None])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        buf.name = "import.xlsx"
        r = self.api.post("/api/warehouse/docs/import_items/?type=enter", {"file": buf}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        self.assertEqual(len(body["lines"]), 1)
        self.assertEqual(D(body["lines"][0]["qty"]), D("5"))
        self.assertEqual(D(body["lines"][0]["price"]), D("1500.5"))
        self.assertEqual(len(body["errors"]), 1)

    def test_supply_edit_unpost_and_debt(self):
        d = self.doc("supply", [{"material": self.m.id, "qty": "10", "price": "1000"}], counterparty=self.sup.id)
        self.assertEqual(d["number"], 1)
        self.assertEqual(self.stock()[0], D("10"))
        # tahrirlash — qayta o'tkaziladi
        r = self.api.patch(f"/api/warehouse/docs/{d['id']}/?type=supply", {"items": [{"material": self.m.id, "qty": "4", "price": "1000"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.stock()[0], D("4"))
        with tenant_context(self.c):
            from apps.finance.services import supplier_debts

            self.assertEqual(D(supplier_debts()["total"]["UZS"]), D("4000"))
        # bekor qilish
        self.api.post(f"/api/warehouse/docs/{d['id']}/unpost/?type=supply")
        self.assertEqual(self.stock()[0], D("0"))
        with tenant_context(self.c):
            self.assertEqual(D(supplier_debts()["total"]["UZS"]), D("0"))

    def test_purchase_order_to_supply_and_eur_price(self):
        po = self.doc("purchase_order", [{"material": self.m.id, "qty": "10", "price": "2"}], counterparty=self.sup.id, currency="EUR")
        self.assertEqual(self.stock()[0], D("0"))  # buyurtma qoldiqqa ta'sir qilmaydi
        r = self.api.post(f"/api/warehouse/docs/{po['id']}/derive/?type=purchase_order", {"type": "supply"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sup = r.json()
        self.assertFalse(sup["posted"])
        self.assertEqual(D(sup["items"][0]["qty"]), D("10"))
        self.api.patch(f"/api/warehouse/docs/{sup['id']}/?type=supply", {"items": [{"material": self.m.id, "qty": "6", "price": "2"}], "posted": True}, format="json")
        qty, avg = self.stock()
        self.assertEqual(qty, D("6"))
        self.assertEqual(avg, D("26000"))  # 2 EUR × 13000
        # qolgan 4 ta uchun ikkinchi qabul qilish
        r = self.api.post(f"/api/warehouse/docs/{po['id']}/derive/?type=purchase_order", {"type": "supply"}, format="json")
        self.assertEqual(D(r.json()["items"][0]["qty"]), D("4"))

    def test_loss_move_inventory(self):
        self.doc("enter", [{"material": self.m.id, "qty": "10", "price": "500"}])
        self.doc("loss", [{"material": self.m.id, "qty": "3"}])
        self.assertEqual(self.stock()[0], D("7"))
        self.doc("move", [{"material": self.m.id, "qty": "2"}], to_warehouse=self.w2.id)
        self.assertEqual(self.stock()[0], D("5"))
        self.assertEqual(self.stock(self.w2)[0], D("2"))
        inv = self.doc("inventory", [{"material": self.m.id, "qty": "4"}])
        # MoySklad: inventarizatsiya qoldiqni o'zgartirmaydi — farq "Hisobdan chiqarish" orqali
        self.assertEqual(self.stock()[0], D("5"))
        self.assertEqual(D(inv["items"][0]["book_qty"]), D("5"))
        r = self.api.post(f"/api/warehouse/docs/{inv['id']}/derive/?type=inventory", {"type": "enter"}, format="json")
        self.assertEqual(r.status_code, 400)  # ortiqcha yo'q
        # "Yaratish": hujjat saqlanmaydi — farqlar tortilgan forma ma'lumoti qaytadi, qoldiq o'zgarmaydi
        r = self.api.post(f"/api/warehouse/docs/{inv['id']}/derive/?type=inventory", {"type": "loss"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        pre = r.json()
        self.assertEqual((pre["source"], D(pre["items"][0]["qty"])), (inv["id"], D("1")))
        self.assertEqual(self.stock()[0], D("5"))
        # saqlanganda — qoldiqqa ta'sir qiladi
        self.doc("loss", [{"material": x["material"], "qty": x["qty"]} for x in pre["items"]], source=inv["id"])
        self.assertEqual(self.stock()[0], D("4"))
        rel = self.api.get(f"/api/warehouse/docs/{inv['id']}/?type=inventory").json()["related"]
        self.assertEqual([(x["type"], x["role"]) for x in rel], [("loss", "derived")])
        # takroriy — rad etiladi, qoldiq ikki marta kamaymaydi
        r = self.api.post(f"/api/warehouse/docs/{inv['id']}/derive/?type=inventory", {"type": "loss"}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api.post("/api/warehouse/docs/?type=loss", {"type": "loss", "warehouse": self.w1.id, "source": inv["id"],
                                                             "items": [{"material": self.m.id, "qty": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.stock()[0], D("4"))
        # ortiqcha hisobdan chiqarish — xato
        r = self.api.post("/api/warehouse/docs/?type=loss", {"type": "loss", "warehouse": self.w1.id, "items": [{"material": self.m.id, "qty": "100"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.stock()[0], D("4"))
        # aylanma
        t = self.api.get("/api/warehouse/turnover/", {"warehouse": self.w1.id}).json()["rows"][0]
        self.assertEqual((D(t["income"]), D(t["outcome"]), D(t["closing"])), (D("10"), D("6"), D("4")))

    def test_order_positions_shipment_and_pnl(self):
        """Pozitsiyali buyurtma → buyurtmadan sotuv: tovar ombordan chiqadi, tannarx va P&L to'g'ri."""
        with tenant_context(self.c):
            prod = Material.objects.create(name="Deraza", type="goods", unit="pcs", currency="UZS")
        set_context(None, None)
        self.doc("enter", [{"material": prod.id, "qty": "5", "price": "1000000"}])
        r = self.api.post("/api/orders/", {"client": self.cli.id, "currency": "UZS", "plan_date": str(T), "date": str(T),
                                           "items": [{"product": prod.id, "qty": "3", "price": "2000000"}]}, format="json")
        order = r.json()
        costing = self.api.get(f"/api/orders/{order['id']}/costing/").json()
        self.assertEqual(D(costing["cost"]), D("3000000"))  # o'rtacha tannarx bo'yicha
        self.api.post(f"/api/orders/{order['id']}/set_status/", {"status": "ready"}, format="json")
        sale = self.api.post("/api/sales/from_order/", {"order": order["id"]}, format="json").json()
        self.assertEqual(sale["items"][0]["product"], prod.id)
        r = self.api.post(f"/api/sales/{sale['id']}/complete/")
        self.assertEqual(r.status_code, 200, r.content)
        from apps.warehouse.models import Stock

        with tenant_context(self.c):
            self.assertEqual(Stock.objects.get(material=prod).qty, D("2"))
            from apps.finance.services import pnl_report

            rows = {x["key"]: D(x["amount"]) for x in pnl_report(T, T, "UZS")["rows"]}
        self.assertEqual(rows["revenue"], D("6000000"))  # ikki marta hisoblanmaydi
        self.assertEqual(rows["cogs"], D("3000000"))
        self.assertEqual(rows["gross"], D("3000000"))

    def test_techcard_groups_and_bulk(self):
        """Texkartalar MoySklad uslubida: guruhlar (ichki guruh bilan), guruh bo'yicha filtr, ommaviy ko'chirish/arxiv."""
        from apps.production.models import TechCard

        with tenant_context(self.c):
            prod = Material.objects.create(name="Eshik-G", type="goods", unit="pcs", currency="UZS")
            tc1 = TechCard.objects.create(name="TK-1", product=prod)
            tc2 = TechCard.objects.create(name="TK-2", product=prod)
        set_context(None, None)
        g = self.api.post("/api/production/techcard-groups/", {"name": "Eshiklar"}, format="json").json()
        sub = self.api.post("/api/production/techcard-groups/", {"name": "Balkon", "parent": g["id"]}, format="json").json()
        r = self.api.post("/api/production/techcards/bulk/", {"ids": [tc1.id], "action": "move", "group": sub["id"]}, format="json")
        self.assertEqual(r.json()["updated"], 1)
        names = lambda q: sorted(x["name"] for x in self.api.get("/api/production/techcards/", q).json())  # noqa: E731
        self.assertEqual(names({"group": g["id"]}), ["TK-1"])  # ota guruhda ichki guruh texkartalari ham
        self.assertEqual(names({"group": "none"}), ["TK-2"])
        self.api.post("/api/production/techcards/bulk/", {"ids": [tc2.id], "action": "deactivate"}, format="json")
        self.assertEqual(names({"is_active": "true"}), ["TK-1"])
        # ichida guruh bor — o'chirilmaydi; ichki guruh o'chsa texkarta guruhsiz qoladi
        self.assertEqual(self.api.delete(f"/api/production/techcard-groups/{g['id']}/").status_code, 400)
        self.assertEqual(self.api.delete(f"/api/production/techcard-groups/{sub['id']}/").status_code, 204)
        self.assertEqual(names({"group": "none"}), ["TK-1", "TK-2"])

    def test_order_reserve_checkbox(self):
        """MoySklad "Rezerv": belgilansa tovar shu buyurtma uchun band, olib tashlansa bo'shaydi; sotuvda o'zi uchun ishlatiladi."""
        from apps.warehouse.models import Stock

        with tenant_context(self.c):
            prod = Material.objects.create(name="Deraza-R", type="goods", unit="pcs", currency="UZS")
        set_context(None, None)
        self.doc("enter", [{"material": prod.id, "qty": "5", "price": "1000000"}])
        body = {"client": self.cli.id, "currency": "UZS", "plan_date": str(T), "date": str(T),
                "items": [{"product": prod.id, "qty": "3", "price": "2000000"}]}

        def reserved():
            with tenant_context(self.c):
                return Stock.objects.get(material=prod).reserved

        order = self.api.post("/api/orders/", body, format="json").json()
        self.assertEqual(reserved(), D("0"))  # belgilanmagan — band emas
        o = self.api.patch(f"/api/orders/{order['id']}/", {"reserve": True}, format="json").json()
        self.assertEqual(reserved(), D("3"))
        self.assertEqual(D(o["reserved"][0]["qty"]), D("3"))
        self.api.patch(f"/api/orders/{order['id']}/", {"reserve": False}, format="json")
        self.assertEqual(reserved(), D("0"))
        self.api.patch(f"/api/orders/{order['id']}/", {"reserve": True}, format="json")
        # boshqa sotuv band qilingan tovarni ololmaydi (5 − 3 = 2 bo'sh)
        with tenant_context(self.c):
            s = Sale.objects.create(client=self.cli, warehouse=self.w1, currency="UZS")
            SaleItem.objects.create(sale=s, product=prod, qty=3, price=1)
            with self.assertRaises(Exception):
                sales.complete_sale(s)
        set_context(None, None)
        # buyurtmaning o'z sotuvi — rezervni ishlatadi
        r = self.api.post("/api/sales/from_order/", {"order": order["id"], "warehouse": self.w1.id,
                                                     "items": [{"product": prod.id, "qty": "3", "price": "2000000"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(reserved(), D("0"))

    def test_sale_from_order_form_posts_immediately(self):
        """Buyurtmadan sotuv formasi: qiymatlar o'zgartiriladi, saqlanganda qoralamasiz o'tkaziladi."""
        with tenant_context(self.c):
            prod = Material.objects.create(name="Deraza2", type="goods", unit="pcs", currency="UZS")
        set_context(None, None)
        self.doc("enter", [{"material": prod.id, "qty": "5", "price": "1000000"}])
        order = self.api.post("/api/orders/", {"client": self.cli.id, "currency": "UZS", "plan_date": str(T), "date": str(T),
                                               "items": [{"product": prod.id, "qty": "3", "price": "2000000"}]}, format="json").json()
        r = self.api.post("/api/sales/from_order/", {"order": order["id"], "warehouse": self.w1.id, "discount": "0", "note": "x",
                                                     "items": [{"product": prod.id, "qty": "2", "price": "2100000"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sale = r.json()
        self.assertEqual(sale["status"], "completed")
        self.assertEqual(D(sale["total"]), D("4200000"))
        self.assertEqual(sale["items"][0]["order"], order["id"])
        from apps.warehouse.models import Stock

        with tenant_context(self.c):
            self.assertEqual(Stock.objects.get(material=prod).qty, D("3"))
        r = self.api.post("/api/sales/from_order/", {"order": order["id"], "items": [{"product": prod.id, "qty": "1", "price": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_order_to_job_by_process_and_files(self):
        """Mahsulotsiz buyurtma → texjarayon bosqichlari bo'yicha topshiriq (kv bilan); buyurtmaga fayl biriktiriladi."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.production.models import Department, Operation, TechProcess, TechProcessStage

        with tenant_context(self.c):
            dep = Department.objects.create(name="Kesish-T", sequence=10)
            op1 = Operation.objects.create(name="Kesish-T", department=dep, unit="m2")
            op2 = Operation.objects.create(name="Yig'ish-T", department=dep, unit="m2")
            proc = TechProcess.objects.create(name="Eshik-T")
            TechProcessStage.objects.create(process=proc, operation=op1, position=0)
            TechProcessStage.objects.create(process=proc, operation=op2, position=1)
        set_context(None, None)
        order = self.api.post("/api/orders/", {"client": self.cli.id, "currency": "UZS", "plan_date": str(T), "date": str(T),
                                               "amount": "5000000", "volume": "7.5"}, format="json").json()
        r = self.api.post(f"/api/orders/{order['id']}/to_job/", {"process": proc.id, "stages": [
            {"operation": op1.id, "qty": "7.5"}, {"operation": op2.id, "qty": "6"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        po = self.api.get(f"/api/production/orders/{r.json()['production_order']}/").json()
        self.assertEqual((po["status"], len(po["stages"]), po["client_order"]), ("new", 2, order["id"]))
        # zayavka turganda ham qayta berib bo'lmaydi
        r = self.api.post(f"/api/orders/{order['id']}/to_job/", {"stages": [{"operation": op1.id, "qty": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        # ishlab chiqarish buyurtmalarida ish boshlanadi (ombor kerak emas)
        r = self.api.post(f"/api/production/orders/{po['id']}/create_jobs/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        tasks = self.api.get("/api/production/tasks/", {"job": r.json()["jobs"][0]}).json()
        tasks = tasks.get("results", tasks) if isinstance(tasks, dict) else tasks
        self.assertEqual([(t["operation_name"], D(t["plan_qty"]), t["order_number"]) for t in tasks],
                         [("Kesish-T", D("7.5"), order["number"]), ("Yig'ish-T", D("6"), order["number"])])
        self.assertEqual(self.api.get(f"/api/orders/{order['id']}/").json()["status"], "in_production")
        # status bo'limga bog'lanadi: bosqich shu bo'limda ishlansa — buyurtma "Kesishda" statusiga o'tadi
        st = self.api.post("/api/orders/states/", {"name": "Kesishda", "color": "#123456", "kind": "new",
                                                   "trigger": "department", "department": dep.id}, format="json")
        self.assertEqual(st.status_code, 201, st.content)
        self.assertEqual(st.json()["kind"], "in_production")  # tur hodisaga qarab avtomatik
        r = self.api.post(f"/api/production/tasks/{tasks[0]['id']}/start/")
        self.assertIn(r.status_code, (200, 409), r.content)
        o = self.api.get(f"/api/orders/{order['id']}/").json()
        self.assertEqual((o["status"], o["state"]), ("in_production", st.json()["id"]))
        # ikkinchi marta — tugallanmagan topshiriq bor
        r = self.api.post(f"/api/orders/{order['id']}/to_job/", {"stages": [{"operation": op1.id, "qty": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        # fayl
        f = SimpleUploadedFile("chizma.pdf", b"%PDF-1.4 test", content_type="application/pdf")
        r = self.api.post(f"/api/orders/{order['id']}/files/", {"file": f}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()[0]["name"], "chizma.pdf")
        self.assertEqual(tasks and len(self.api.get(f"/api/production/tasks/{tasks[0]['id']}/").json()["order_files"]), 1)
        fid = r.json()[0]["id"]
        self.assertEqual(self.api.delete(f"/api/orders/{order['id']}/files/{fid}/").status_code, 204)

    def test_order_to_production_flow_audit_bulk(self):
        """Buyurtma → ishlab chiqarishga yuborish → boshlash (minusga ruxsat) → bosqichlar → buyurtma tayyor; tarix va ommaviy amallar."""
        from apps.production.models import Department, Operation, TechCard, TechCardMaterial, TechProcess, TechProcessStage

        with tenant_context(self.c):
            prod = Material.objects.create(name="Rom", type="goods", unit="pcs", currency="UZS")
            d1 = Department.objects.create(name="Kesish", sequence=1)
            d2 = Department.objects.create(name="Yig'ish", sequence=2)
            o1 = Operation.objects.create(name="Kesish", department=d1, unit="pcs")
            o2 = Operation.objects.create(name="Yig'ish", department=d2, unit="pcs")
            proc = TechProcess.objects.create(name="P")
            TechProcessStage.objects.create(process=proc, operation=o1, position=0)
            TechProcessStage.objects.create(process=proc, operation=o2, position=1)
            tc = TechCard.objects.create(name="Rom", product=prod, output_qty=1, process=proc)
            TechCardMaterial.objects.create(techcard=tc, material=self.m, qty=D("3"), operation=o1)
        set_context(None, None)
        self.doc("enter", [{"material": self.m.id, "qty": "4", "price": "100"}])  # 2 ta uchun 6 kerak — yetmaydi
        order = self.api.post("/api/orders/", {"client": self.cli.id, "currency": "UZS", "plan_date": str(T), "date": str(T),
                                               "items": [{"product": prod.id, "qty": "2", "price": "500"}]}, format="json").json()
        # faqat pozitsiyali buyurtma ishlab chiqarishga yuborilmaydi (pozitsiya ombordan sotiladi)
        self.assertFalse(self.api.get(f"/api/orders/{order['id']}/").json()["can_produce"])
        self.assertEqual(self.api.post(f"/api/orders/{order['id']}/send_to_production/").status_code, 400)
        with tenant_context(self.c):
            from apps.production.models import ProductionOrder, ProductionOrderItem

            # oldin texkarta bilan ochilgan zayavka oxirigacha ishlaydi
            legacy = ProductionOrder.objects.create(client_order_id=order["id"])
            ProductionOrderItem.objects.create(production_order=legacy, techcard=tc, product=prod, qty=D("2"))
            po = legacy.id
        req = self.api.get(f"/api/production/orders/{po}/requirements/", {"warehouse": self.w1.id}).json()
        self.assertEqual(D(req[0]["shortage"]), D("2"))
        body = {"materials_warehouse": self.w1.id, "products_warehouse": self.w1.id}
        self.assertEqual(self.api.post(f"/api/production/orders/{po}/create_jobs/", body, format="json").status_code, 409)
        r = self.api.post(f"/api/production/orders/{po}/create_jobs/", {**body, "allow_negative": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        o = self.api.get(f"/api/orders/{order['id']}/").json()
        self.assertEqual(o["stage"], "Kesish")
        tasks = sorted(self.api.get("/api/production/tasks/", {"job": r.json()["jobs"][0]}).json(), key=lambda x: x["id"])
        for tk in tasks:
            self.assertEqual(self.api.post(f"/api/production/tasks/{tk['id']}/complete/", {"qty": "2"}, format="json").status_code, 200)
        o = self.api.get(f"/api/orders/{order['id']}/").json()
        self.assertEqual(o["status"], "ready")
        self.assertEqual(self.stock()[0], D("-2"))  # minusga ketdi
        # tarix
        with tenant_context(self.c):
            from apps.core.models import AuditLog

            self.assertTrue(AuditLog.objects.filter(entity="production_order", action="start").exists())
            self.assertTrue(AuditLog.objects.filter(entity="order", action="create").exists())
        # ommaviy: nusxa va o'chirish
        r = self.api.post("/api/orders/bulk/", {"ids": [order["id"]], "action": "copy"}, format="json").json()
        self.assertEqual(len(r["created"]), 1)
        r = self.api.post("/api/orders/bulk/", {"ids": r["created"], "action": "delete"}, format="json").json()
        self.assertEqual(r["done"], 1)
        with tenant_context(self.c):
            self.assertTrue(AuditLog.objects.filter(entity="order", action="delete").exists())

    def test_payments_transfer_and_open_documents(self):
        """MoySklad to'lovlar: raqam, hisoblar orasida ko'chirish (kurs bilan), to'lanmagan hujjatlar va qabul qilishga bog'lash."""
        with tenant_context(self.c):
            uzs = Account.objects.get(currency="UZS")
            usd = Account.objects.get(currency="USD")
        set_context(None, None)
        r = self.api.post("/api/finance/transactions/", {"kind": "other_income", "account": uzs.id, "amount": "1200000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["number"], 1)
        r = self.api.post("/api/finance/transactions/transfer/", {"from_account": uzs.id, "to_account": usd.id, "amount": "1200000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        bal = {a["currency"]: D(a["balance"]) for a in self.api.get("/api/finance/accounts/").json()}
        self.assertEqual(bal["UZS"], D("0"))
        self.assertEqual(bal["USD"], D("100"))  # 1 200 000 / 12 000
        # ko'chirish o'chirilsa — ikkala yozuv ham o'chadi
        self.api.delete(f"/api/finance/transactions/{r.json()['id']}/")
        bal = {a["currency"]: D(a["balance"]) for a in self.api.get("/api/finance/accounts/").json()}
        self.assertEqual((bal["UZS"], bal["USD"]), (D("1200000"), D("0")))
        # qabul qilish → yetkazuvchiga to'lov bilan bog'lash
        sup = self.doc("supply", [{"material": self.m.id, "qty": "10", "price": "50000"}], counterparty=self.sup.id)
        docs = self.api.get("/api/finance/transactions/open_documents/", {"counterparty": self.sup.id, "direction": "out"}).json()
        self.assertEqual(D(docs[0]["debt"]), D("500000"))
        r = self.api.post("/api/finance/transactions/", {"kind": "supplier_payment", "account": uzs.id, "amount": "500000",
                                                         "supplier": self.sup.id, "stock_doc": sup["id"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        docs = self.api.get("/api/finance/transactions/open_documents/", {"counterparty": self.sup.id, "direction": "out"}).json()
        self.assertEqual(docs, [])

    def test_doc_level_permissions_and_post(self):
        """MoySklad huquqlari: hujjat turi bo'yicha; "O'tkazish" huquqisiz — qoralama; eski "purchases" kaliti meros."""
        from apps.accounts.access import normalize

        with tenant_context(self.c):
            role = Role.objects.create(code="sklad2", name="Omborchi 2", permissions={
                "supplies": {"view": True, "create": True, "edit": True, "delete": False, "post": False, "scope": "all"}})
            u = User.objects.create_user("sk2", password="x", company=self.c, role=role)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(u)
        r = api.post("/api/warehouse/docs/?type=supply", {"type": "supply", "warehouse": self.w1.id, "counterparty": self.sup.id,
                                                          "items": [{"material": self.m.id, "qty": "2", "price": "10"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertFalse(r.json()["posted"])  # o'tkazish huquqi yo'q → qoralama
        self.assertEqual(api.post(f"/api/warehouse/docs/{r.json()['id']}/post/?type=supply").status_code, 403)
        # boshqa hujjat turi (hisobdan chiqarish) — umuman ko'rinmaydi
        self.assertEqual(api.get("/api/warehouse/docs/?type=loss").status_code, 403)
        # eski format: "purchases" → yangi kalitlarga meros, post = edit
        p = normalize({"purchases": {"view": True, "create": True, "edit": True, "delete": False}})
        self.assertTrue(p["supplies"]["post"] and p["purchase_returns"]["view"])

    def test_sale_unpost_edit_delete_and_profitability(self):
        """Sotuv: o'tkazilgan sotuvni tahrirlash (qayta o'tkaziladi), qoralamaga qaytarish, o'chirish (to'lov avans bo'lib qoladi),
        foydalilik hisoboti (tovar bo'yicha, qaytarish bilan)."""
        with tenant_context(self.c):
            prod = Material.objects.create(name="Deraza", type="goods", unit="pcs", currency="UZS")
            uzs = Account.objects.get(currency="UZS")
        set_context(None, None)
        self.doc("enter", [{"material": prod.id, "qty": "10", "price": "1000"}])
        stock = lambda: D(self.api.get("/api/warehouse/stock/", {"material": prod.id}).json()["results"][0]["qty"])  # noqa: E731
        s = self.api.post("/api/sales/", {"client": self.cli.id, "warehouse": self.w1.id, "currency": "UZS",
                                          "items": [{"product": prod.id, "qty": "4", "price": "2500"}]}, format="json").json()
        self.api.post(f"/api/sales/{s['id']}/complete/")
        self.assertEqual(stock(), D("6"))
        # o'tkazilgan sotuvni tahrirlash: 4 → 3
        r = self.api.patch(f"/api/sales/{s['id']}/", {"items": [{"product": prod.id, "qty": "3", "price": "2500"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["status"], "completed")
        self.assertEqual(stock(), D("7"))
        # foydalilik: 3 × 2500 = 7500 tushum, tannarx 3000, 1 ta qaytarish (500 tannarx 1000)
        ret = self.api.post("/api/warehouse/docs/from_sale/?type=sales_return", {"sale": s["id"]}, format="json").json()
        self.api.patch(f"/api/warehouse/docs/{ret['id']}/?type=sales_return", {"items": [{"material": prod.id, "qty": "1", "price": "2500"}], "posted": True}, format="json")
        rep = self.api.get("/api/sales/profitability/", {"by": "product", "date_from": str(T), "date_to": str(T)}).json()
        row = rep["rows"][0]
        self.assertEqual((D(row["revenue"]), D(row["cost"]), D(row["ret_amount"]), D(row["ret_cost"])), (D("7500"), D("3000"), D("2500"), D("1000")))
        self.assertEqual(D(row["profit"]), D("3000"))  # (7500-2500) - (3000-1000)
        # qaytarish bor — o'chirib bo'lmaydi; qaytarishni o'chirgach — o'chadi, to'lov avans bo'lib qoladi
        self.api.post(f"/api/sales/{s['id']}/pay/", {"account": uzs.id, "amount": "1000"}, format="json")
        self.assertEqual(self.api.delete(f"/api/sales/{s['id']}/").status_code, 400)
        self.api.delete(f"/api/warehouse/docs/{ret['id']}/?type=sales_return")
        self.assertEqual(self.api.delete(f"/api/sales/{s['id']}/").status_code, 204)
        self.assertEqual(stock(), D("10"))
        with tenant_context(self.c):
            t = Transaction.objects.get(kind="client_payment", client=self.cli)
            self.assertIsNone(t.sale_id)

    def test_turnover_sums_and_material_moves(self):
        from datetime import timedelta

        past = T - timedelta(days=40)
        self.doc("enter", [{"material": self.m.id, "qty": "10", "price": "100"}], date=str(past))
        self.doc("enter", [{"material": self.m.id, "qty": "10", "price": "200"}])
        self.doc("loss", [{"material": self.m.id, "qty": "4"}])
        self.doc("move", [{"material": self.m.id, "qty": "6"}], to_warehouse=self.w2.id)
        p = {"date_from": str(T - timedelta(days=5)), "date_to": str(T)}
        r = self.api.get("/api/warehouse/turnover/", p).json()["rows"][0]
        # ko'chirish umumiy aylanmada ko'rinmaydi; chiqim o'rtacha narxda (150)
        self.assertEqual((r["opening"], r["income"], r["outcome"], r["closing"]), ("10", "10", "4", "16"))
        self.assertEqual((D(r["opening_sum"]), D(r["income_sum"]), D(r["outcome_sum"]), D(r["closing_sum"])),
                         (D("1000"), D("2000"), D("600"), D("2400")))
        r = self.api.get("/api/warehouse/turnover/", {**p, "warehouse": self.w1.id}).json()["rows"][0]
        self.assertEqual((r["income"], r["outcome"], r["closing"]), ("10", "10", "10"))
        mv = self.api.get("/api/warehouse/turnover/moves/", {**p, "material": self.m.id, "warehouse": self.w1.id}).json()
        self.assertEqual((mv["opening"], mv["closing"], len(mv["rows"])), ("10", "10", 3))
        self.assertEqual(mv["rows"][0]["ref"]["kind"], "doc")
        self.assertEqual([x["balance"] for x in mv["rows"]], ["20", "16", "10"])

    def test_techcard_norms_drive_order_materials(self):
        import io

        from openpyxl import Workbook

        from apps.orders.models import Order, OrderItem
        from apps.production.models import TechCard, TechCardMaterial

        with tenant_context(self.c):
            prod = Material.objects.create(name="Deraza", type="goods", unit="pcs", currency="UZS")
            tc = TechCard.objects.create(name="Deraza", product=prod, output_qty=D("2"), extra_cost=D("50"))
            TechCardMaterial.objects.create(techcard=tc, material=self.m, qty=D("5"))
            o = Order.objects.create(client=self.cli, currency="UZS", plan_date=T)
            OrderItem.objects.create(order=o, product=prod, name="Deraza", qty=D("3"), price=D("1000"))
        set_context(None, None)
        self.doc("enter", [{"material": self.m.id, "qty": "4", "price": "100"}])
        # texkarta yangi buyurtmada ishlatilmaydi; faqat zayavkasi texkarta bilan ochilgan eski buyurtmada
        self.assertEqual(self.api.get(f"/api/orders/{o.id}/material_plan/").json()["rows"], [])
        with tenant_context(self.c):
            from apps.production.models import ProductionOrder, ProductionOrderItem

            po = ProductionOrder.objects.create(client_order=o)
            ProductionOrderItem.objects.create(production_order=po, techcard=tc, qty=D("3"))
        plan = self.api.get(f"/api/orders/{o.id}/material_plan/").json()
        self.assertEqual(plan["products"][0]["techcard"], tc.id)
        row = plan["rows"][0]
        # me'yor 5 / 2 dona × 3 dona = 7.5; omborda 4 → 3.5 yetishmaydi
        self.assertEqual((D(row["need"]), D(row["available"]), D(row["shortage"])), (D("7.5"), D("4"), D("3.5")))
        self.assertEqual(D(row["sources"][0]["norm"]), D("2.5"))
        card = self.api.get(f"/api/production/techcards/{tc.id}/").json()
        self.assertEqual(D(card["cost"]["extra"]), D("25"))
        self.assertEqual(D(card["materials"][0]["unit_cost"]), D("100"))
        # Excel'dan materiallar me'yori
        wb = Workbook()
        wb.active.append(["Nomi", "Miqdor"])
        wb.active.append(["Profil", 1.5])
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        buf.name = "tc.xlsx"
        r = self.api.post("/api/production/techcards/import_materials/", {"file": buf}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(D(r.json()["lines"][0]["qty"]), D("1.5"))
        self.assertEqual(self.api.get("/api/production/techcards/import_template/").status_code, 200)


class PlatformUsersTests(TestCase):
    def test_list_and_reset_password(self):
        c1, o1 = register_company(company_name="P1", full_name="A", phone="1", username="p1", password="Parol12345!")
        c2, o2 = register_company(company_name="P2", full_name="B", phone="2", username="p2", password="Parol12345!")
        set_context(None, None)
        admin = User.objects.create_superuser("root", password="Root12345!")
        api = APIClient()
        api.force_authenticate(admin)
        rows = api.get(f"/api/auth/platform/companies/{c1.id}/users/").json()
        self.assertEqual([r["username"] for r in rows], ["p1"])
        self.assertEqual(rows[0]["password"], "Parol12345!")  # shifrlangan saqlanadi, faqat platforma admini ko'radi
        r = api.post(f"/api/auth/platform/companies/{c1.id}/reset_password/", {"user": o1.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        o1.refresh_from_db()
        self.assertTrue(o1.check_password(r.json()["password"]))
        # boshqa kompaniya foydalanuvchisi — yo'q
        bad = api.post(f"/api/auth/platform/companies/{c1.id}/reset_password/", {"user": o2.id}, format="json")
        self.assertEqual(bad.status_code, 400)
        # oddiy foydalanuvchi platforma API'siga kira olmaydi
        api.force_authenticate(o2)
        self.assertEqual(api.get(f"/api/auth/platform/companies/{c1.id}/users/").status_code, 403)
