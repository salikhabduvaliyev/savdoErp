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

    def test_plans_and_auto_pricing(self):
        from apps.core.models import Plan
        admin = User.objects.create_superuser("plat", "", "x")
        # migratsiya uchta tarif yaratgan: Oddiy 3 tagacha 449k, Standart 5 ta 499k + 50k, Korporativ 10 ta 699k + 50k
        oddiy, standart, korp = (Plan.objects.get(name=n) for n in ("Oddiy", "Standart", "Korporativ"))
        self.assertEqual([int(Plan.best_for(n).monthly_fee(n)) for n in (1, 3, 4, 5, 7, 12)],
                         [449000, 449000, 499000, 499000, 599000, 799000])
        self.assertEqual(Plan.best_for(4), standart)
        self.assertEqual(Plan.best_for(11), korp)
        self.api.force_authenticate(self.owner1)
        self.assertEqual(self.api.post("/api/auth/platform/plans/", {"name": "X"}, format="json").status_code, 403)
        self.api.force_authenticate(admin)
        r = self.api.post("/api/auth/platform/plans/", {"name": "Biznes", "base_price": 300000, "included_users": 3,
                                                        "extra_user_price": 100000, "max_users": 10,
                                                        "features": "Buyurtma\n\n Ombor "}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        plan = r.json()
        self.assertEqual(plan["features"], ["Buyurtma", "Ombor"])
        r = self.api.post("/api/auth/platform/plans/", {"name": "Xato", "included_users": 5, "max_users": 3}, format="json")
        self.assertEqual(r.status_code, 400)
        self.api.post("/api/auth/platform/plans/", {"name": "Yashirin", "base_price": 1, "is_public": False}, format="json")
        # "Ko'p tanlanadi" — faqat bitta tarifda (Standart belgisi olinadi)
        self.api.patch(f"/api/auth/platform/plans/{plan['id']}/", {"featured": True}, format="json")
        self.assertEqual(list(Plan.objects.filter(featured=True).values_list("name", flat=True)), ["Biznes"])
        # saytda — faqat ochiq tariflar, kirmasdan
        self.api.force_authenticate(None)
        public = self.api.get("/api/core/public/plans/").json()
        self.assertEqual([p["name"] for p in public], ["Biznes", "Oddiy", "Standart", "Korporativ"])  # tartib 0 — birinchi
        self.assertEqual((public[2]["base_price"], public[2]["included_users"], public[2]["extra_user_price"]), (499000, 5, 50000))
        # avtomatik (tarif bo'sh): 2 faol foydalanuvchi — ochiq tariflardan eng arzoni
        self.api.force_authenticate(admin)
        r = self.api.get(f"/api/auth/platform/companies/{self.c1.id}/").json()
        self.assertEqual((r["plan"], r["plan_name"], r["active_users"], r["monthly_fee"]), (None, "Avtomatik · Biznes", 2, 300000))  # eng arzoni
        # tarif biriktirish: alohida chegara qolmaydi (o'rinlar tarifdan), oylik = asosiy + qo'shimchalar
        r = self.api.patch(f"/api/auth/platform/companies/{self.c1.id}/", {"plan": plan["id"]}, format="json")
        self.assertEqual((r.json()["max_users"], r.json()["monthly_fee"], r.json()["plan_name"]), (0, 300000, "Biznes"))
        for i in range(3):
            User.objects.create_user(f"u{i}", password="x", company=self.c1)
        self.assertEqual(self.api.get(f"/api/auth/platform/companies/{self.c1.id}/").json()["monthly_fee"], 500000)
        self.assertEqual(self.api.delete(f"/api/auth/platform/plans/{plan['id']}/").status_code, 400)  # ishlatilgan
        r = self.api.patch(f"/api/auth/platform/companies/{self.c1.id}/", {"plan": None}, format="json").json()
        self.assertEqual((r["max_users"], r["plan_name"], r["monthly_fee"]), (0, "Avtomatik · Standart", 499000))

    def test_billing(self):
        from apps.billing import services
        from apps.billing.models import BalanceEntry, Invoice
        from apps.core.models import Plan
        admin = User.objects.create_superuser("plat", "", "x")
        today = timezone.localdate()
        oddiy, standart, korp = (Plan.objects.get(name=n) for n in ("Oddiy", "Standart", "Korporativ"))
        for i in range(4):
            User.objects.create_user(f"u{i}", password="x", company=self.c1)  # jami 6 faol
        # oddiy xodim ko'rmaydi
        self.api.force_authenticate(self.op)
        self.assertEqual(self.api.get("/api/billing/").status_code, 403)
        self.api.force_authenticate(self.owner1)
        r = self.api.get("/api/billing/").json()
        self.assertEqual((r["auto"], r["active_users"], r["plan"]["name"], r["monthly_fee"], r["balance"]), (True, 6, "Standart", 549000, 0))
        self.assertEqual(r["packages"][1], {"months": 3, "discount_pct": 5, "amount": 1564650, "credit": 1647000})
        self.assertFalse(any(p["enabled"] for p in r["providers"]))
        cards = {p["name"]: p for p in r["plans"]}
        self.assertEqual((cards["Oddiy"]["fits"], cards["Standart"]["min_extra"], cards["Standart"]["max_extra"]), (False, 1, 5))

        # tarifni o'zi tanlaydi: o'rinlar faol foydalanuvchilardan kam bo'lmasin
        self.assertEqual(self.api.post("/api/billing/plan/", {"plan": oddiy.id}, format="json").status_code, 400)
        self.assertEqual(self.api.post("/api/billing/plan/", {"plan": standart.id, "extra_users": 0}, format="json").status_code, 400)
        self.assertEqual(self.api.post("/api/billing/plan/", {"plan": standart.id, "extra_users": 6}, format="json").status_code, 400)  # 11 > 10
        # qimmatroq (549 000 → 599 000), balans 0 — sinovda ham to'lovsiz qo'llanmaydi: hisob-faktura yoziladi
        r = self.api.post("/api/billing/plan/", {"plan": standart.id, "extra_users": 2}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = r.json()
        self.assertEqual((r["applied"], r["invoice"]["credit"], r["invoice"]["target_plan_name"], r["invoice"]["target_extra"]),
                         ("payment", "599000", "Standart", 2))
        self.assertEqual((r["summary"]["auto"], r["summary"]["user_limit"]), (True, 6))  # avtomatik — o'zidan kattalashmaydi
        Invoice.objects.filter(pk=r["invoice"]["id"]).update(status="cancelled")
        services.change_plan(self.c1, standart, 2, paid=True)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.seats, self.c1.user_limit), (7, 7))

        # bepul oy tugadi, balans bo'sh — faqat ko'rish
        Company.objects.filter(pk=self.c1.pk).update(trial_ends=today - timedelta(days=3), charged_through=today - timedelta(days=3), settled_on=None)
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        self.assertEqual(self.api.post("/api/crm/counterparties/", {"name": "Y"}, format="json").status_code, 402)
        # to'ldirish: faqat tarif paketi (ixtiyoriy summa yo'q); bitta ochiq hisob-faktura
        self.assertEqual(self.api.post("/api/billing/invoices/", {"months": 2}, format="json").status_code, 400)
        self.assertEqual(self.api.post("/api/billing/invoices/", {"amount": 200000}, format="json").status_code, 400)
        first = self.api.post("/api/billing/invoices/", {"months": 1}, format="json").json()
        self.assertEqual((first["months"], first["credit"]), (1, "599000"))
        inv = self.api.post("/api/billing/invoices/", {"months": 3}, format="json")
        self.assertEqual(inv.status_code, 201, inv.content)
        inv = inv.json()
        self.assertEqual(Invoice.objects.get(pk=first["id"]).status, "cancelled")
        self.assertEqual((inv["plan_name"], D(inv["amount"]), D(inv["credit"])), ("Standart", D(1707150), D(1797000)))  # 5% bonus
        r = self.api.post(f"/api/billing/invoices/{inv['id']}/checkout/", {"method": "payme"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ulanmagan", str(r.json()))
        # boshqa kompaniya ko'rmaydi
        self.api.force_authenticate(self.owner2)
        self.assertEqual(self.api.post(f"/api/billing/invoices/{inv['id']}/cancel/").status_code, 404)
        self.assertEqual(self.api.get("/api/billing/invoices/").json(), [])

        # pul tushdi — darhol ishlaydi; faqat ko'rish rejimida o'tgan kunlar uchun yechilmaydi, bugun uchun yechiladi
        self.api.force_authenticate(self.owner1)
        self.assertEqual(self.api.post(f"/api/billing/platform/invoices/{inv['id']}/mark_paid/").status_code, 403)
        self.api.force_authenticate(admin)
        r = self.api.post(f"/api/billing/platform/invoices/{inv['id']}/mark_paid/", {"method": "bank", "note": "P/t 12"}, format="json")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "paid"))
        self.c1.refresh_from_db()
        day = services.daily_fee(599000)
        self.assertEqual(day, D("19693.15"))
        self.assertEqual((self.c1.status, self.c1.charged_through, self.c1.balance), (Company.Status.ACTIVE, today, D(1797000) - day))
        self.assertEqual(self.c1.paid_until, today + timedelta(days=int((D(1797000) - day) // day)))
        self.assertFalse(self.c1.read_only)
        # takror belgilansa — ikki marta tushmaydi
        self.api.post(f"/api/billing/platform/invoices/{inv['id']}/mark_paid/", {"method": "bank"}, format="json")
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.balance, D(1797000) - day)
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        self.assertEqual(self.api.post("/api/crm/counterparties/", {"name": "Y"}, format="json").status_code, 201)

        # arzonroq tarif — keyingi oyning 1-kunidan; qimmatroq — darhol
        r = self.api.post("/api/billing/plan/", {"plan": standart.id, "extra_users": 1}, format="json").json()
        nxt = services.first_of_next_month(today)
        self.assertEqual((r["applied"], r["on"]), ("scheduled", str(nxt)))
        self.assertEqual(r["summary"]["scheduled"]["fee"], 549000)
        services.settle(self.c1, nxt)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.extra_users, self.c1.next_change_on, self.c1.charged_through), (1, None, nxt))
        r = self.api.post("/api/billing/plan/", {"plan": korp.id, "extra_users": 0}, format="json").json()
        self.assertEqual((r["applied"], r["summary"]["plan"]["name"], r["summary"]["monthly_fee"]), ("now", "Korporativ", 699000))

        # tarix: to'ldirish alohida, yechishlar oy bo'yicha
        rows = self.api.get("/api/billing/history/").json()
        self.assertEqual(sum(1 for x in rows if x["kind"] == "topup"), 1)
        self.assertTrue(any(x["kind"] == "charge" and x["days"] >= 1 for x in rows))
        # platforma admini: bonus qo'shadi
        self.api.force_authenticate(admin)
        before = Company.objects.get(pk=self.c1.pk).balance
        r = self.api.post(f"/api/billing/platform/companies/{self.c1.id}/balance/", {"amount": 100000, "kind": "bonus", "note": "Aksiya"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(D(str(r.json()["balance"])), before + 100000)
        self.assertEqual(self.api.post(f"/api/billing/platform/companies/{self.c1.id}/balance/", {"amount": -5, "kind": "bonus"}, format="json").status_code, 400)
        self.assertEqual(BalanceEntry.objects.filter(company=self.c1, kind="bonus").count(), 1)

    def test_balance_lapse(self):
        """Balans tugasa — faqat ko'rish; to'langach o'tgan kunlar uchun yechilmaydi."""
        from apps.billing import services
        today = timezone.localdate()
        c = self.c1
        Company.objects.filter(pk=c.pk).update(status="active", paid_until=today - timedelta(days=10),
                                                charged_through=today - timedelta(days=10), trial_ends=today - timedelta(days=40))
        c.refresh_from_db()
        fee = services.daily_fee(c.monthly_fee())
        services.settle(c, today)
        c.refresh_from_db()
        self.assertTrue(c.read_only)
        services.credit(c, fee * 3, "topup")
        c.refresh_from_db()
        self.assertEqual((c.charged_through, c.balance, c.paid_until), (today, fee * 2, today + timedelta(days=2)))
        services.settle(c, today + timedelta(days=5))  # 2 kun yetdi, keyin tugadi
        c.refresh_from_db()
        self.assertEqual((c.charged_through, c.balance), (today + timedelta(days=2), 0))

    def test_seats_need_payment(self):
        """Tarifni oshirish/o'rin sotib olish to'lovsiz o'rin ochmaydi; login yoqishning barcha yo'llari chegarani tekshiradi."""
        from apps.billing.models import Invoice
        from apps.core.models import Plan
        from apps.hr.models import Employee
        admin = User.objects.create_superuser("plat", "", "x")
        today = timezone.localdate()
        standart, korp = (Plan.objects.get(name=n) for n in ("Standart", "Korporativ"))
        self.api.force_authenticate(self.owner1)

        def give(name):
            with tenant_context(self.c1):
                emp = Employee.objects.create(full_name=name)
            return self.api.post(f"/api/hr/employees/{emp.id}/access/",
                                 {"username": name, "password": "Parol12345!", "role": self.op.role_id}, format="json")

        def active(name, on):
            u = User.objects.get(username__startswith=f"{name}@")
            return self.api.patch(f"/api/auth/users/{u.id}/", {"is_active": on}, format="json")

        # avtomatik rejim (2 faol, Oddiy — 3 o'rin): tarif o'zidan o'zi kattalashmaydi
        self.assertEqual(give("a1").status_code, 200)
        r = give("a2")
        self.assertEqual(r.status_code, 400)
        self.assertIn("o'rinlar tugadi", str(r.json()))
        # narxi teng, lekin o'rinlari ko'p tarif — baribir to'lov (aks holda bepul o'rin)
        teng = Plan.objects.create(name="Teng", base_price=449000, included_users=5, extra_user_price=0, max_users=5, order=99)
        r = self.api.post("/api/billing/plan/", {"plan": teng.id, "extra_users": 0}, format="json").json()
        self.assertEqual((r["applied"], r["summary"]["user_limit"]), ("payment", 3))
        teng.delete()
        # qimmatroq tarifga o'tish — balans 0: hisob-faktura, o'rin ochilmaydi
        r = self.api.post("/api/billing/plan/", {"plan": korp.id, "extra_users": 0}, format="json").json()
        self.assertEqual((r["applied"], r["invoice"]["credit"], r["summary"]["auto"], r["summary"]["user_limit"]), ("payment", "699000", True, 3))
        self.assertEqual(give("a2").status_code, 400)
        # davrni almashtirish (3 oy, bonus bilan) — maqsad tarif saqlanadi; keyin yana 1 oyga
        self.assertEqual([x["credit"] for x in self.api.get("/api/billing/").json()["pending_packages"]], [699000, 2097000, 4194000, 8388000])
        inv3 = self.api.post("/api/billing/invoices/", {"months": 3, "keep_target": True}, format="json").json()
        self.assertEqual((inv3["target_plan_name"], inv3["credit"], inv3["discount_pct"]), ("Korporativ", "2097000", 5))
        r["invoice"] = self.api.post("/api/billing/invoices/", {"months": 1, "keep_target": True}, format="json").json()
        self.assertEqual((r["invoice"]["target_plan_name"], r["invoice"]["credit"]), ("Korporativ", "699000"))
        # pul tushdi — tarif avtomatik qo'llanadi
        self.api.force_authenticate(admin)
        self.assertEqual(self.api.post(f"/api/billing/platform/invoices/{r['invoice']['id']}/mark_paid/", {"method": "bank"}, format="json").status_code, 200)
        self.c1.refresh_from_db()
        self.assertEqual((self.c1.plan_id, self.c1.user_limit, self.c1.balance), (korp.id, 10, D(699000)))
        self.api.force_authenticate(User.objects.get(pk=self.owner1.pk))
        self.assertEqual(give("a2").status_code, 200)
        # balans yangi narxni qoplamaydi (699 000 < 749 000) — yana to'lov
        r = self.api.post("/api/billing/plan/", {"plan": korp.id, "extra_users": 1}, format="json").json()
        self.assertEqual((r["applied"], r["invoice"]["target_extra"]), ("payment", 1))
        Invoice.objects.filter(pk=r["invoice"]["id"]).update(status="cancelled")

        # to'langan oy, arzonroq tarif rejalashtirildi (5 o'rin) — o'tish kunigacha ham 5 tadan oshmaydi
        Company.objects.filter(pk=self.c1.pk).update(status="active", trial_ends=today - timedelta(days=1), charged_through=today,
                                                      paid_until=today + timedelta(days=30), settled_on=today)
        r = self.api.post("/api/billing/plan/", {"plan": standart.id, "extra_users": 0}, format="json").json()
        self.assertEqual((r["applied"], r["summary"]["user_limit"]), ("scheduled", 5))
        self.assertEqual(give("a3").status_code, 200)  # 5-o'rin
        r = give("a4")
        self.assertEqual(r.status_code, 400)
        self.assertIn("rejalashtirilgan", str(r.json()))
        # bloklangan loginni qayta yoqish (Sozlamalar → Foydalanuvchilar) ham o'rin talab qiladi
        self.assertEqual(active("a3", False).status_code, 200)
        self.assertEqual(give("a4").status_code, 200)
        r = active("a3", True)
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(User.objects.filter(company=self.c1, is_active=True).count(), 5)
        # rejani bekor qilsa — Korporativ o'rinlari qaytadi
        self.assertEqual(self.api.delete("/api/billing/plan/").json()["user_limit"], 10)
        self.assertEqual(active("a3", True).status_code, 200)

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
            prod = Material.objects.create(name="Rom 1200x1400", type="product", unit="pcs")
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
        self.assertEqual(r.json()["status"], "active")
        self.assertEqual(r.json()["days_left"], 30)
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
            self.m = Material.objects.create(name="Profil", type="raw", unit="m", currency="UZS")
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
            prod = Material.objects.create(name="Deraza", type="product", unit="pcs", currency="UZS")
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
            prod = Material.objects.create(name="Eshik-G", type="product", unit="pcs", currency="UZS")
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
            prod = Material.objects.create(name="Deraza-R", type="product", unit="pcs", currency="UZS")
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
            prod = Material.objects.create(name="Deraza2", type="product", unit="pcs", currency="UZS")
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
            prod = Material.objects.create(name="Rom", type="product", unit="pcs", currency="UZS")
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
            prod = Material.objects.create(name="Deraza", type="product", unit="pcs", currency="UZS")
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
