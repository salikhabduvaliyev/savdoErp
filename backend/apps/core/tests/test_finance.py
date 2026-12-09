"""Moliya: o'zaro hisob-kitoblar, akt-sverka, qarzlar, foyda huquqi, hujjat vaqti, foyda-zarar."""
from .base import *  # noqa: F401,F403


class SettlementsKpiVaultTests(Base):
    """O'zaro hisob-kitob, korrektirovka, ish haqi to'lovi, avtomatik KPI, parol saqlash, kalendar rejimi."""

    def test_settlements_adjustment_and_salary(self):
        from apps.finance.models import Adjustment
        from apps.finance.services import account_balance
        from apps.finance.settlements import balance, settlements
        from apps.hr.models import Employee
        from apps.hr.services import payroll

        acc = Account.objects.create(name="Kassa", currency="USD", opening_balance=0)
        # buyurtma (USD 4200) — mijoz qarzdor; to'lov 1000
        Transaction.objects.create(account=acc, kind="client_payment", amount=1000, order=self.order, date=T)
        self.assertEqual(D(balance(self.client_obj.id)["USD"]), D("-3200"))
        # korrektirovka: kontragent foydasiga +200
        Adjustment.objects.create(kind="counterparty", counterparty=self.client_obj, amount=200, currency="USD", date=T)
        rows = settlements(T - timedelta(days=30), T)["rows"]
        r = [x for x in rows if x["counterparty"] == self.client_obj.id][0]
        self.assertEqual((D(r["income"]), D(r["outcome"]), D(r["closing"])), (D("1200"), D("4200"), D("-3000")))
        # hisob korrektirovkasi qoldiqni o'zgartiradi
        Adjustment.objects.create(kind="account", account=acc, amount=-50, date=T)
        self.assertEqual(account_balance(acc), D("950"))
        # ish haqi kassadan → vedomostda "to'langan"
        emp = Employee.objects.create(full_name="Usta", pay_system="salary", base_salary=1000000)
        uzs = Account.objects.create(name="Kassa so'm", currency="UZS", opening_balance=0)
        Transaction.objects.create(account=uzs, kind="salary", amount=300000, employee=emp, date=T)
        row = [x for x in payroll(T.replace(day=1))["rows"] if x["employee"] == emp.id][0]
        self.assertEqual(D(row["paid"]), D("300000"))
        with self.assertRaises(ValidationError):
            Transaction(account=uzs, kind="expense", amount=1, employee=emp, category=ExpenseCategory.objects.create(name="X")).clean()

    def test_kpi_auto_fact_from_piecework(self):
        from apps.hr.kpi_auto import refresh_month
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.models import ProductionTask

        emp = Employee.objects.create(full_name="Ishchi", pay_system="piece")
        task = ProductionTask.objects.create(order=self.order, operation=self.op_cut, department=self.dep, plan_qty=10)
        PieceworkEntry.objects.create(employee=emp, task=task, qty=4, rate=25000, date=T)
        tpl = KpiTemplate.objects.create(name="Ishbay", unit="so'm", source="piece_amount")
        r = KpiResult.objects.create(template=tpl, month=T.replace(day=1), employee=emp, plan=200000)
        refresh_month(T.replace(day=1))
        r.refresh_from_db()
        self.assertEqual(r.fact, D("100000"))
        self.assertEqual(r.achievement_pct, D("50.0"))

    def test_password_vault_and_calendar_plan_mode(self):
        from apps.accounts.vault import unseal

        set_context(None, None)
        u = User.objects.get(username="owner")
        u.set_password("Yangi12345!")
        u.save()
        self.assertEqual(unseal(u.password_vault), "Yangi12345!")
        self.assertNotIn("Yangi12345!", u.password_vault)
        api = APIClient()
        r = api.post("/api/auth/login/", {"username": "owner", "password": "Yangi12345!"}, format="json")
        self.assertEqual(r.status_code, 200)
        api.force_authenticate(u)
        cal = api.get("/api/orders/calendar/", {"by": "plan", "start": str(self.order.plan_date)}).json()
        self.assertEqual(cal["days"][0]["cards"][0]["id"], self.order.id)
        self.assertEqual(api.post(f"/api/orders/{self.order.id}/move/", {"plan_date": str(T)}, format="json").status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.plan_date, T)


class AccrualDateTests(Base):
    def test_expense_accrual_date_moves_pnl_period(self):
        from apps.finance.services import pnl_report

        acc = Account.objects.create(name="Kassa", currency="UZS", opening_balance=0)
        rent, _ = ExpenseCategory.objects.get_or_create(name="Ijara", defaults={"affects_profit": True})
        Transaction.objects.create(account=acc, kind="expense", category=rent, amount=500000, date=T,
                                   accrual_date=T - timedelta(days=40))
        def opex(d1, d2):
            rows = pnl_report(d1, d2, "UZS")["rows"]
            return [D(r["amount"]) for r in rows if r.get("label") == "Ijara"]
        self.assertEqual(opex(T - timedelta(days=45), T - timedelta(days=35)), [D("500000.00")])
        self.assertEqual(opex(T - timedelta(days=5), T), [D("0.00")])  # modda ko'rinadi (MoySklad), summasi 0


class AllocateTests(TestCase):
    def test_payment_split_across_documents(self):
        c, owner = register_company(company_name="Taqsim", full_name="A", phone="5", username="tq", password="Parol12345!")
        with tenant_context(c):
            cli = Counterparty.objects.create(name="Mijoz")
            acc = Account.objects.create(name="Kassa", currency="UZS", opening_balance=0)
            o1 = Order.objects.create(client=cli, currency="UZS", amount=6000, plan_date=T)
            o2 = Order.objects.create(client=cli, currency="UZS", amount=3000, plan_date=T)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(owner)
        body = {"account": acc.id, "kind": "client_payment", "client": cli.id, "date": str(T), "amount": "10000",
                "allocations": [{"type": "order", "id": o1.id, "amount": "6000"}, {"type": "order", "id": o2.id, "amount": "3000"}]}
        r = api.post("/api/finance/transactions/allocate/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()["allocated"], r.json()["rest"]), ("9000", "1000"))
        with tenant_context(c):
            self.assertEqual(Transaction.objects.count(), 3)  # 2 hujjat + 1 avans
            self.assertEqual((o1.debt, o2.debt), (D("0"), D("0")))
        # to'liq to'langan hujjatlar ro'yxatda chiqmaydi
        docs = api.get("/api/finance/transactions/open_documents/", {"counterparty": cli.id, "direction": "in"}).json()
        self.assertEqual(docs, [])
        bad = dict(body, amount="100")
        self.assertEqual(api.post("/api/finance/transactions/allocate/", bad, format="json").status_code, 400)


class SoldDebtTests(Base):
    """Sotilgan buyurtma qarzi ro'yxat, filtr va jamida ko'rinadi; mijoz balansida ikki marta sanalmaydi."""

    def test_sold_order_debt(self):
        from apps.finance.services import client_debts

        Order.objects.all().delete()
        acc = Account.objects.create(name="Kassa 8", currency="UZS", opening_balance=0)
        o = Order.objects.create(client=self.client_obj, currency="UZS", amount=1000000, plan_date=T, date=T)
        pay = lambda amount: Transaction.objects.create(  # noqa: E731
            account=acc, kind="client_payment", direction="in", amount=amount, currency="UZS", date=T, client=self.client_obj, order=o)
        pay(300000)
        sale = sales.sale_from_order(o, self.owner)[0]
        sales.complete_sale(sale)
        api = APIClient()
        api.force_authenticate(self.owner)

        def check(debt):
            rows = {str(x["id"]): x for x in self._rows(api.get("/api/orders/"))}
            self.assertEqual(D(rows[str(o.id)]["debt"]), D(debt))
            self.assertEqual(D(api.get(f"/api/orders/{o.id}/").json()["debt"]), D(debt))
            with_debt = {x["id"] for x in self._rows(api.get("/api/orders/", {"has_debt": "true"}))}
            self.assertEqual(o.id in with_debt, D(debt) > 0)
            with tenant_context(self.company):
                fresh = Order.objects.get(pk=o.pk)
                self.assertEqual((fresh.debt, fresh.open_debt), (D("0"), D(debt)))
                total = sum((D(r["debt"].get("UZS", "0")) for r in client_debts()["rows"]), D("0"))
                self.assertEqual(total, D(debt))  # bir marta

        check("700000")
        with tenant_context(self.company):
            pay(700000)
        check("0")

    @staticmethod
    def _rows(resp):
        data = resp.json()
        return data if isinstance(data, list) else data["results"]


class ProfitPermissionTests(Base):
    """Foyda va tannarxni faqat rahbar ko'radi; huquqni o'ziga berib olish yopiq."""

    def setUp(self):
        super().setUp()
        # "boshqaruvchi": eski Administrator roli (foydasiz) — xodimga berilgan kompaniyalarda saqlanadi
        from apps.accounts.access import PROFIT_KEYS, default_roles, empty

        no_profit = {**default_roles()[0][3], **{k: empty() for k in PROFIT_KEYS}}
        Role.objects.create(code="admin", name="Administrator", permissions=no_profit)
        self.roles = {r.code: r for r in Role.objects.all()}
        mk = lambda name, code: User.objects.create_user(name, password="Parol12345!", company=self.company, role=self.roles[code])  # noqa: E731
        self.admin, self.admin2, self.director = mk("adm", "admin"), mk("adm2", "admin"), mk("dir", "director")
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=10, price=1000))
        self.sale = Sale.objects.create(client=self.client_obj, warehouse=self.wh, currency="UZS", date=T)
        SaleItem.objects.create(sale=self.sale, product=self.oyna, qty=2, price=3000)
        sales.complete_sale(self.sale)

    def api(self, user):
        api = APIClient()
        api.force_authenticate(User.objects.get(pk=user.pk))
        return api

    def test_visibility(self):
        urls = ("/api/orders/profit/", "/api/sales/profitability/", "/api/finance/pnl/", "/api/orders/?negative_profit=1")
        for user, code in ((self.owner, 200), (self.director, 200), (self.admin, 403)):
            for url in urls:
                self.assertEqual(self.api(user).get(url).status_code, code, (user.username, url))
        full = self.api(self.director).get(f"/api/orders/{self.order.id}/costing/").json()
        cut = self.api(self.admin).get(f"/api/orders/{self.order.id}/costing/").json()
        self.assertIn("profit", full)
        self.assertTrue(cut["restricted"])
        self.assertFalse({"profit", "cost", "total", "summary", "works", "crews", "margin_pct"} & set(cut))
        self.assertEqual(set(cut["blocks"]), {"A", "B", "X"})
        cost = lambda u: self.api(u).get(f"/api/sales/{self.sale.id}/").json()["items"][0]["cost_amount"]  # noqa: E731
        self.assertEqual((D(cost(self.director)), cost(self.admin)), (D("2000"), None))
        d = self.api(self.director).get("/api/dashboard/director/").json()
        a = self.api(self.admin).get("/api/dashboard/director/").json()
        self.assertEqual((d["restricted"], D(d["profit"]["UZS"])), (False, D("4000")))
        self.assertEqual((a["restricted"], a["profit"], a["cost"], a["margin_pct"]), (True, None, None, None))
        self.assertEqual(a["revenue"], d["revenue"])
        self.assertNotIn("profit", a["pending"])
        self.assertTrue(a["top_products"] and all("profit" not in x for x in a["top_products"]))
        self.assertTrue(all(D(v) == 0 for m in a["monthly"] for v in m["profit"].values()))
        # davr diagrammasi va bitta valyutadagi kartochkalar ham foydani yashiradi
        a2 = self.api(self.admin).get("/api/dashboard/director/", {"display": "UZS"}).json()
        d2 = self.api(self.director).get("/api/dashboard/director/", {"display": "UZS"}).json()
        self.assertTrue(all(D(v) == 0 for pt in a2["series"]["points"] for v in pt["profit"].values()))
        self.assertEqual((a2["in_display"]["profit"], a2["in_display"]["cost"], a2["in_display"]["margin_pct"]), (None, None, None))
        self.assertEqual(D(d2["in_display"]["profit"]), D(d["profit"]["UZS"]))
        self.assertEqual(D(sum(D(pt["revenue"].get("UZS", 0)) for pt in d2["series"]["points"])), D(d["revenue"]["UZS"]))

    def test_cannot_grant_to_self(self):
        api, own = self.api(self.admin), self.roles["admin"]
        perms = {**own.permissions, "orders.profit": {"view": True}, "finance.pnl": {"view": True}}
        self.assertEqual(api.patch(f"/api/auth/roles/{own.id}/", {"permissions": perms}, format="json").status_code, 400)
        self.assertEqual(api.post("/api/auth/roles/", {"code": "x1", "name": "X1", "permissions": perms}, format="json").status_code, 400)
        director_role = self.roles["director"]
        self.assertEqual(api.patch(f"/api/auth/users/{self.admin2.id}/", {"extra_roles": [director_role.id]}, format="json").status_code, 403)
        for target in (self.admin, self.admin2):
            r = api.patch(f"/api/auth/users/{target.id}/", {"role": director_role.id}, format="json")
            self.assertIn(r.status_code, (400, 403), r.content)  # 400 — o'z rolini o'zgartirish ham yopiq
        # rahbar hisobiga tegib bo'lmaydi
        for target in (self.director, self.owner):
            self.assertEqual(api.post(f"/api/auth/users/{target.id}/set_password/", {"password": "Yangi12345!"}, format="json").status_code, 403)
            self.assertEqual(api.patch(f"/api/auth/users/{target.id}/", {"phone": "1"}, format="json").status_code, 403)
        self.assertEqual(api.delete(f"/api/auth/users/{self.director.id}/").status_code, 403)
        # xodim kartochkasi orqali ham
        from apps.hr.models import Employee

        with tenant_context(self.company):
            boss = Employee.objects.create(full_name="Rahbar", user=self.director)
            new = Employee.objects.create(full_name="Yangi xodim")
        body = {"username": "dir", "password": "Yangi12345!", "role": director_role.id, "is_active": True}
        self.assertEqual(api.post(f"/api/hr/employees/{boss.id}/access/", body, format="json").status_code, 403)
        self.assertEqual(api.post(f"/api/hr/employees/{new.id}/access/", {**body, "username": "yangi"}, format="json").status_code, 403)
        self.assertFalse(User.objects.filter(username="yangi").exists())
        self.assertTrue(User.objects.get(pk=self.director.pk).check_password("Parol12345!"))
        # boshqa ishlar ishlaydi; rahbar esa huquqni bera oladi
        self.assertEqual(api.patch(f"/api/auth/roles/{own.id}/", {"permissions": own.permissions, "name": "Admin"}, format="json").status_code, 200)
        self.assertEqual(api.post(f"/api/auth/users/{self.admin2.id}/set_password/", {"password": "Yangi12345!"}, format="json").status_code, 200)
        # Direktor rollarni boshqaradi, lekin egasining hisobiga tega olmaydi
        d = self.api(self.director)
        self.assertEqual(d.get("/api/auth/roles/").status_code, 200)
        self.assertEqual(d.post(f"/api/auth/users/{self.owner.id}/set_password/", {"password": "Yangi12345!"}, format="json").status_code, 403)
        self.assertEqual(d.patch(f"/api/auth/users/{self.owner.id}/", {"phone": "1"}, format="json").status_code, 403)
        self.assertEqual(self.api(self.owner).patch(f"/api/auth/users/{self.owner.id}/", {"phone": "1"}, format="json").status_code, 200)
        with tenant_context(self.company):
            own_emp = Employee.objects.get(user=self.owner)
        body = {"username": "owner", "password": "Yangi12345!", "role": director_role.id, "is_active": True}
        self.assertEqual(d.post(f"/api/hr/employees/{own_emp.id}/access/", body, format="json").status_code, 403)
        self.assertTrue(User.objects.get(pk=self.owner.pk).check_password("Parol12345!"))
        r = self.api(self.owner).patch(f"/api/auth/roles/{own.id}/", {"permissions": {**perms, "orders.profit": {"view": True, "edit": True}}},
                                       format="json")
        self.assertEqual((r.status_code, r.json()["permissions"]["orders.profit"]["view"], r.json()["permissions"]["orders.profit"]["edit"]),
                         (200, True, False))
        self.assertEqual(self.api(self.admin).get("/api/orders/profit/").status_code, 200)


class DocumentTimeTests(Base):
    """Hujjat soati: ombor harakati, to'lov, korrektirovka, bosqich va ish haqi yozuvi."""

    def setUp(self):
        super().setUp()
        self.acc = Account.objects.create(name="Kassa T", currency="UZS", opening_balance=1000000)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def test_moves_follow_document_time(self):
        from datetime import time

        doc = self.api.post("/api/warehouse/docs/?type=enter", {
            "type": "enter", "date": T.isoformat(), "time": "09:15", "warehouse": self.wh.id, "currency": "UZS",
            "items": [{"material": self.oyna.id, "qty": 50, "price": 1000}]}, format="json").json()
        mv = StockMove.objects.get(doc_id=doc["id"])
        self.assertEqual(mv.time, time(9, 15))
        self.assertEqual(self.api.get("/api/warehouse/moves/").json()[0]["time"], "09:15:00")
        self.api.patch(f"/api/warehouse/docs/{doc['id']}/?type=enter", {"time": "10:40"}, format="json")
        self.assertEqual(StockMove.objects.get(doc_id=doc["id"]).time, time(10, 40))
        set_context(self.company.pk, None)
        sale = Sale.objects.create(client=self.client_obj, warehouse=self.wh, currency="UZS", time=time(8, 5))
        SaleItem.objects.create(sale=sale, product=self.oyna, qty=2, price=3000)
        sales.complete_sale(sale)
        self.assertEqual(StockMove.objects.get(sale=sale).time, time(8, 5))
        # tovar tarixi soat bo'yicha, qoldiq hisobi esa yozilgan tartibda qoladi
        rows = self.api.get("/api/warehouse/turnover/moves/", {"material": self.oyna.id}).json()["rows"]
        self.assertEqual([r["time"] for r in rows], ["08:05:00", "10:40:00"])

    def test_payments_transfer_adjustment(self):
        other = Account.objects.create(name="Kassa 2", currency="UZS", opening_balance=0)
        r = self.api.post("/api/finance/transactions/transfer/", {"from_account": self.acc.id, "to_account": other.id, "amount": 1000,
                                                                  "date": T.isoformat(), "time": "11:20"}, format="json")
        self.assertEqual((r.status_code, set(Transaction.objects.values_list("time", flat=True).distinct())), (201, {r_time("11:20")}))
        bad = self.api.post("/api/finance/transactions/transfer/", {"from_account": self.acc.id, "to_account": other.id, "amount": 1, "time": "25:99"},
                            format="json")
        self.assertEqual(bad.status_code, 400)
        a = self.api.post("/api/finance/adjustments/", {"kind": "counterparty", "counterparty": self.client_obj.id, "amount": "-500", "currency": "UZS",
                                                        "date": T.isoformat(), "time": "07:30"}, format="json").json()
        self.assertEqual(a["time"], "07:30:00")
        self.api.post("/api/finance/adjustments/", {"kind": "counterparty", "counterparty": self.client_obj.id, "amount": "200", "currency": "UZS",
                                                    "date": T.isoformat(), "time": "06:10"}, format="json")
        st = self.api.get("/api/finance/settlements/statement/", {"counterparty": self.client_obj.id, "currency": "UZS"}).json()
        self.assertEqual([(x["time"], x["balance"]) for x in st["rows"]], [("06:10:00", "200.00"), ("07:30:00", "-300.00")])

    def test_settlements_consolidated_in_both_currencies(self):
        """12 000 so'm va $1 qarz (1$ = 12 000) — umumiy balans: 24 000 so'm yoki $2; akt-sverkada oborotlar."""
        ExchangeRate.objects.create(currency="USD", date=T, usd_uzs=D("12000"))
        for amount, cur in (("-12000", "UZS"), ("-1", "USD")):
            r = self.api.post("/api/finance/adjustments/", {"kind": "counterparty", "counterparty": self.client_obj.id, "amount": amount,
                                                            "currency": cur, "date": T.isoformat()}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
        q = {"date_from": T.isoformat(), "date_to": T.isoformat(), "search": self.client_obj.name}
        sep = self.api.get("/api/finance/settlements/", q).json()["rows"]  # eski rejim: valyuta bo'yicha alohida
        mine = {r["currency"]: D(r["closing"]) for r in sep if r["counterparty"] == self.client_obj.id}
        uzs_total = mine.get("UZS", D(0)) + mine.get("USD", D(0)) * 12000
        for disp, want in (("UZS", uzs_total), ("USD", uzs_total / 12000)):
            d = self.api.get("/api/finance/settlements/", {**q, "display": disp}).json()
            rows = [r for r in d["rows"] if r["counterparty"] == self.client_obj.id]
            self.assertEqual([r["currency"] for r in rows], [disp])  # bitta qator — bitta balans
            self.assertAlmostEqual(D(rows[0]["closing"]), want, delta=D("0.05"))
            r0 = rows[0]
            self.assertEqual(D(r0["opening"]) + D(r0["income"]) - D(r0["outcome"]), D(r0["closing"]))
        self.assertEqual(d["rates"]["USD"], "12000.0000")
        # akt-sverka — bitta, asosiy valyutada; $ hujjat so'mga o'giriladi, asl summasi ham qatorda
        st = self.api.get("/api/finance/settlements/statement/", {"counterparty": self.client_obj.id, "display": "UZS",
                                                                 "date_from": T.isoformat(), "date_to": T.isoformat()}).json()
        self.assertEqual(list(st["closing"]), ["UZS"])
        self.assertEqual(D(st["closing"]["UZS"]), uzs_total)
        self.assertEqual(D(st["opening"].get("UZS", "0")) + D(st["income"]["UZS"]) - D(st["outcome"]["UZS"]), uzs_total)
        usd_row = next(r for r in st["rows"] if r.get("orig"))
        self.assertEqual((usd_row["orig"]["currency"], usd_row["orig"]["outcome"], usd_row["outcome"]), ("USD", "1.00", "12000.00"))
        # kontragentlar ro'yxati va bosh sahifa qarzlari — o'sha bitta saldo
        cp = next(r for r in self.api.get("/api/crm/counterparties/", {"with_debt": 1, "display": "UZS"}).json() if r["id"] == self.client_obj.id)
        self.assertEqual((D(cp["receivable"]["UZS"]), list(cp["receivable"])), (-uzs_total, ["UZS"]))
        sm = self.api.get("/api/finance/summary/", {"display": "UZS"}).json()
        self.assertGreaterEqual(D(sm["client_debts"]["UZS"]), -uzs_total)
        self.assertEqual(list(sm["client_debts"]), ["UZS"])

    def test_stage_completion_time(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.hr.services import payroll_works
        from apps.production.services import _job_from_stages

        usta = Employee.objects.create(full_name="Usta")
        self.op_cut.piece_rate = 1000
        self.op_cut.save()
        task = _job_from_stages(self.order, None, [(self.op_cut, D("5"), usta)]).tasks.get()
        for body in ({"qty": 2, "date": T.isoformat(), "time": "09:00"}, {"qty": 1, "date": T.isoformat(), "time": "16:45"}):
            self.assertEqual(self.api.post(f"/api/production/tasks/{task.id}/complete/", body, format="json").status_code, 200)
        self.assertEqual([c["time"] for c in self.api.get("/api/production/completions/").json()], ["16:45:00", "09:00:00"])
        self.assertEqual([r["time"] for r in payroll_works(usta, T)["rows"]], ["16:45:00", "09:00:00"])
        self.assertEqual(PieceworkEntry.objects.filter(time=r_time("09:00")).get().amount, D("2000"))
        self.assertTrue(self.api.get("/api/production/jobs/").json()[0]["time"])


class LoginSuffixPnlBalanceTests(Base):
    """Xodim logini ism@firma; Foyda va zarar MoySklad tuzilmasida; kassadan pul berishda xodim balansi."""

    def setUp(self):
        super().setUp()
        from apps.accounts.models import Role
        from apps.hr.models import Employee

        self.emp = Employee.objects.create(full_name="Ali", base_salary=0, pay_system="piece")
        self.role = Role.objects.create(name="Ishchi", permissions={})
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def test_login_gets_company_suffix(self):
        from apps.accounts.models import User
        from apps.core.models import free_login_suffix, login_slug

        self.assertEqual((login_slug("Sherdor Akfa"), login_slug("Ромакс"), login_slug("  ")), ("sherdorakfa", "romaks", ""))
        self.company.refresh_from_db()
        sfx = self.company.login_suffix
        self.assertEqual(sfx, "testmchj")
        body = {"username": "Work1", "password": "Parol12345!", "role": self.role.id, "is_active": True}
        r = self.api.post(f"/api/hr/employees/{self.emp.id}/access/", body, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["access"]["username"], "work1@testmchj")
        # o'zgartirmasdan saqlansa — o'sha; eski qo'shimchasiz login ham o'zgarmaydi
        r = self.api.post(f"/api/hr/employees/{self.emp.id}/access/", {**body, "username": "work1@testmchj", "password": ""}, format="json")
        self.assertEqual(r.json()["access"]["username"], "work1@testmchj")
        User.objects.filter(username="work1@testmchj").update(username="eski")
        r = self.api.post(f"/api/hr/employees/{self.emp.id}/access/", {**body, "username": "eski", "password": ""}, format="json")
        self.assertEqual(r.json()["access"]["username"], "eski")
        self.assertEqual(self.api.post(f"/api/hr/employees/{self.emp.id}/access/", {**body, "username": "a b"}, format="json").status_code, 400)
        self.assertEqual(self.api.post("/api/auth/login/", {"username": "eski", "password": "Parol12345!"}, format="json").status_code, 200)
        with tenant_context(self.company):
            self.assertEqual(free_login_suffix("Test MChJ"), "testmchj2")  # boshqa firma shu nomda bo'lsa

    def test_pnl_moysklad_rows(self):
        from apps.finance.models import Account, ExpenseCategory

        with tenant_context(self.company):
            acc = Account.objects.create(name="Kassa", currency="UZS")
            tax = ExpenseCategory.objects.update_or_create(name="Soliqlar", defaults={"is_tax": True})[0]
            rent = ExpenseCategory.objects.get_or_create(name="Ijara")[0]
            ExpenseCategory.objects.get_or_create(name="Kommunal")
            for cat, amount in ((tax, 300), (rent, 1000)):
                Transaction.objects.create(account=acc, direction="out", kind="expense", category=cat, amount=amount, currency="UZS", date=T)
        data = self.api.get("/api/finance/pnl/", {"date_from": str(T), "date_to": str(T), "currency": "UZS"}).json()
        keys = [r["key"] for r in data["rows"]]
        self.assertEqual([k for k in keys if not k.startswith("opex:")],
                         ["revenue", "cogs", "gross", "opex", "losses", "operating", "taxes", "net"])
        rows = {r["key"]: D(r["amount"]) for r in data["rows"]}
        self.assertEqual((rows["opex:Ijara"], rows["opex:Kommunal"], rows["taxes"]), (D("1000"), D("0"), D("300")))
        self.assertNotIn("opex:Soliqlar", rows)
        self.assertEqual(rows["net"], rows["operating"] - D("300"))

    def test_employee_balance(self):
        from apps.finance.models import Account
        from apps.hr.models import PieceworkEntry

        with tenant_context(self.company):
            PieceworkEntry.objects.create(employee=self.emp, date=T, qty=10, rate=50000)
            acc = Account.objects.create(name="Kassa", currency="UZS")
            Transaction.objects.create(account=acc, direction="out", kind="salary", employee=self.emp, amount=200000, currency="UZS", date=T)
        r = self.api.get("/api/hr/payroll/balance/", {"employee": self.emp.id, "date": str(T)})
        self.assertEqual(r.status_code, 200, r.content)
        b = r.json()
        self.assertEqual((D(b["accrued"]), D(b["paid"]), D(b["balance"])), (D("500000"), D("200000"), D("300000")))
