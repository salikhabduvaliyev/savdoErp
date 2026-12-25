"""Xodimlar: avtomatik oylik, xodim qidirish, KPI turlari, oyni yopish."""
from .base import *  # noqa: F401,F403


class AutoPayrollTests(Base):
    """Oylik avtomatik: oklad — ish kunlaridan, hajmga ishlaganlarga ish kuni ta'sir qilmaydi."""

    def test_salary_by_days_piece_by_volume(self):
        from datetime import date
        from unittest import mock

        from apps.core.models import SystemSettings
        from apps.hr.models import Employee, PieceworkEntry, Timesheet
        from apps.hr.services import payroll

        s = SystemSettings.load()
        s.week_days, s.holidays = [1, 2, 3, 4, 5], [{"date": "2026-09-01", "name": "Mustaqillik", "yearly": True}]
        s.save()
        old = date(2025, 1, 1)
        oklad = Employee.objects.create(full_name="Okladli", pay_system="salary", base_salary=2100000, hired_at=old)
        both = Employee.objects.create(full_name="Oklad va ish", pay_system="salary_plan", base_salary=2100000, hired_at=date(2026, 9, 14))
        piece = Employee.objects.create(full_name="Ishbay", pay_system="piece", base_salary=9999999, hired_at=old)
        gone = Employee.objects.create(full_name="Ketgan", pay_system="piece", is_active=False)
        idle = Employee.objects.create(full_name="Ketgan oklad", pay_system="salary", base_salary=2100000, is_active=False, hired_at=old)
        sep = date(2026, 9, 1)
        for e in (both, piece, gone):
            PieceworkEntry.objects.create(employee=e, date=date(2026, 9, 15), qty=10, rate=40000)
        Timesheet.objects.create(employee=piece, month=sep, days_worked=3, working_days=21)  # ishbayga ta'sir qilmaydi

        def rows(today, month=sep):
            with mock.patch("django.utils.timezone.localdate", return_value=today):
                return {r["employee"]: r for r in payroll(month)["rows"]}

        r = rows(date(2026, 9, 18))  # sentabr: 22 ish kuni − 1 bayram = 21; 18-sanagacha 13 kun
        self.assertEqual((r[oklad.id]["days"], r[oklad.id]["norm"], D(r[oklad.id]["accrued"])), (13, 21, D("1300000")))
        self.assertEqual((r[both.id]["days"], D(r[both.id]["salary"]), D(r[both.id]["piece"]), D(r[both.id]["accrued"])),
                         (5, D("500000"), D("400000"), D("900000")))  # 14-sanadan ishlaydi; bajargan ishi ustiga
        for e in (piece, gone):
            self.assertEqual((r[e.id]["days"], D(r[e.id]["salary"]), D(r[e.id]["accrued"])), (None, D("0"), D("400000")))
        self.assertNotIn(idle.id, r)
        # oy tugagach — to'liq oklad; kelasi oy va ishga kirishdan oldingi oy — 0
        self.assertEqual(D(rows(date(2026, 10, 20))[oklad.id]["salary"]), D("2100000"))
        self.assertEqual(D(rows(date(2026, 9, 18), date(2026, 10, 1))[oklad.id]["salary"]), D("0"))
        self.assertEqual(D(rows(date(2026, 9, 18), date(2026, 8, 1))[both.id]["salary"]), D("0"))
        # tabelda qo'lda kiritilgani ustun; o'chirilsa yana avtomatik
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        body = {"employee": oklad.id, "month": "2026-09-01"}
        self.assertEqual(api.post("/api/hr/timesheets/", {**body, "days_worked": 40}, format="json").status_code, 400)
        ts = api.post("/api/hr/timesheets/", {**body, "days_worked": 10}, format="json").json()
        with tenant_context(self.company):
            row = rows(date(2026, 9, 18))[oklad.id]
            self.assertEqual((row["days"], row["timesheet"], D(row["salary"])), (10, ts["id"], D("1000000")))
        self.assertEqual(api.delete(f"/api/hr/timesheets/{ts['id']}/").status_code, 204)
        with tenant_context(self.company):
            self.assertEqual(rows(date(2026, 9, 18))[oklad.id]["days"], 13)

    def test_stage_wage_goes_to_payroll_of_salaried_worker(self):
        """Ishlab chiqarishda bosqich bajarilsa — okladli xodimga ham haq o'zi yoziladi va vedomostga tushadi."""
        from apps.hr.models import Employee
        from apps.hr.services import payroll

        emp = Employee.objects.create(full_name="Okladli usta", pay_system="salary", base_salary=0)
        self.op_cut.piece_rate = 40000
        self.op_cut.save()
        self.op_cut.employees.set([emp])
        from apps.core.models import CustomField

        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", production=True)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        po = api.post("/api/production/orders/manual/", {"fields": {"pvx": "37"}}, format="json").json()
        r = api.post(f"/api/production/orders/{po['id']}/start/", {"items": [{"item": po["items"][0]["id"], "qty": "37",
                     "stages": [{"operation": self.op_cut.id, "qty": "37"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with tenant_context(self.company):
            task = ProductionTask.objects.get(job_id=r.json()["jobs"][0])
        r = api.post(f"/api/production/tasks/{task.id}/complete/", {"qty": "37"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with tenant_context(self.company):
            row = [x for x in payroll(T.replace(day=1))["rows"] if x["employee"] == emp.id][0]
        self.assertEqual((D(row["piece"]), D(row["accrued"]), D(row["net"])), (D("1480000"),) * 3)
        labor = api.get("/api/production/labor/").json()
        self.assertEqual(D([x for x in labor["rows"] if x["employee"] == emp.id][0]["amount"]), D("1480000"))


class EmployeeLookupTests(Base):
    def test_seller_sees_names_without_salary(self):
        """Kadrlar huquqi yo'q sotuvchi ham montaj komandasini tanlay oladi; maosh va boshqa kompaniya ko'rinmaydi."""
        from apps.hr.models import Employee

        Employee.objects.create(full_name="Montajchi", position="Usta", base_salary=5000000)
        Employee.objects.create(full_name="Ketgan", is_active=False)
        role = Role.objects.create(code="seller9", name="Sotuvchi 9", permissions={"orders": {"view": True, "edit": True}})
        user = User.objects.create_user(username="sotuvchi9", password="Parol12345!", company=self.company, role=role)
        other, _ = register_company(company_name="Boshqa2", full_name="B", phone="9", username="boshqa2", password="Parol12345!")
        with tenant_context(other):
            Employee.objects.create(full_name="Begona")
        set_context(None, None)
        api = APIClient()
        self.assertIn(api.get("/api/hr/employees-lookup/").status_code, (401, 403))
        api.force_authenticate(user)
        self.assertEqual(api.get("/api/hr/employees/").status_code, 403)
        rows = {r["full_name"]: r for r in api.get("/api/hr/employees-lookup/").json()}
        self.assertNotIn("Begona", rows)
        self.assertEqual((rows["Montajchi"]["position"], rows["Montajchi"]["active"], rows["Ketgan"]["active"]), ("Usta", True, False))
        self.assertEqual(set(rows["Montajchi"]), {"id", "full_name", "position", "active"})


class SaleServiceTariffKpiTests(Base):
    def test_service_auto_kv_and_montaj_tariff(self):
        """Sotuvda: Ishlab chiqarish xizmati = kv × ((shartnoma − materiallar) / kv); montaj tarifi × kv xodimlarga teng."""
        from apps.core.models import CustomField, FieldTariff
        from apps.hr.models import Employee, PieceworkEntry
        from apps.hr.services import payroll
        from apps.warehouse.services import production_service

        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", main=True, production=True)
        montaj = CustomField.objects.create(entity="order", key="montaj", name="Montaj komandasi", type="employees", main=True)
        FieldTariff.objects.create(field=montaj, rate=D("10000"))
        a = Employee.objects.create(full_name="Montajchi A", base_salary=0)
        b = Employee.objects.create(full_name="Montajchi B", pay_system="piece")
        self.order.extra = {"pvx": "20", "montaj": [a.id, b.id]}
        self.order.amount = D("1000000")
        self.order.currency = "UZS"
        self.order.save()
        svc = production_service()
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        pre = api.get(f"/api/orders/{self.order.id}/sale_preset/").json()
        self.assertEqual((pre["service"]["product"], D(pre["service"]["qty"]), D(pre["service"]["price"])), (svc.id, D("20"), D("50000")))
        r = api.post("/api/sales/from_order/", {"order": self.order.id, "warehouse": self.wh.id,
                                                "items": [{"product": svc.id, "qty": "20", "price": "50000"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        with tenant_context(self.company):
            rows = {p.employee_id: p.amount for p in PieceworkEntry.objects.filter(order=self.order)}
            self.assertEqual(rows, {a.id: D("100000.00"), b.id: D("100000.00")})  # 10 000 × 20 kv, teng bo'lingan
            pr = {r["employee"]: D(r["accrued"]) for r in payroll(T.replace(day=1))["rows"]}
            self.assertEqual((pr[a.id], pr[b.id]), (D("100000.00"), D("100000.00")))  # okladli va ishbay ikkalasiga ham

    def test_glass_crew_tariff_by_glass_kv(self):
        """Oyna ustalari: tarif ОЙНА kv bo'yicha (ishlab chiqarishga berilmaydi, jami kv'ga kirmaydi); montaj — jami kv. Kv asosi — faqat son maydoni."""
        from apps.core.models import CustomField, FieldTariff
        from apps.hr.models import Employee, PieceworkEntry

        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", main=True, production=True)
        # ОЙНА ishlab chiqarishga berilmaydi — oddiy son maydoni: kv yoziladi, xodim tanlanadi, sotilganda haq
        glass = CustomField.objects.create(entity="order", key="oyna", name="ОЙНА, m²", type="number", main=True, in_total=False)
        note = CustomField.objects.create(entity="order", key="izoh2", name="Izoh", type="text")
        montaj = CustomField.objects.create(entity="order", key="montaj", name="Montaj komandasi", type="employees", main=True)
        crew = CustomField.objects.create(entity="order", key="oyna_ustalari", name="Oyna ustalari", type="employees", main=True)
        FieldTariff.objects.create(field=montaj, rate=D("10000"))
        a = Employee.objects.create(full_name="Montajchi A", base_salary=0)
        g1 = Employee.objects.create(full_name="Oynachi 1", pay_system="piece")
        g2 = Employee.objects.create(full_name="Oynachi 2", pay_system="piece")
        self.order.extra = {"pvx": "20", "oyna": "8", "montaj": [a.id], "oyna_ustalari": [g1.id, g2.id]}
        self.order.currency = "UZS"
        self.order.save()
        svc = Material.objects.create(name="Xizmat", type="service", currency="UZS")
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        bad = api.post("/api/core/field-tariffs/", {"field": crew.id, "kv_field": note.id, "rate": "5000"}, format="json")
        self.assertEqual(bad.status_code, 400, bad.content)
        r = api.post("/api/core/field-tariffs/", {"field": crew.id, "kv_field": glass.id, "rate": "5000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        cost = api.get(f"/api/orders/{self.order.id}/costing/").json()
        planned = {x["name"]: (D(x["kv"]), D(x["amount"])) for x in cost["crews"]}
        # sotilmagan buyurtmada rejadagi haq ham shu kv bo'yicha
        self.assertEqual(planned["Oyna ustalari"], (D("8"), D("40000")))
        self.assertEqual(planned["Montaj komandasi"], (D("20"), D("200000")))
        r = api.post("/api/sales/from_order/", {"order": self.order.id, "warehouse": self.wh.id,
                                                "items": [{"product": svc.id, "qty": "1", "price": "1000000"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        with tenant_context(self.company):
            rows = {p.employee_id: p.amount for p in PieceworkEntry.objects.filter(order=self.order)}
        # montaj: 10 000 × 20 (ОЙНА kirmaydi); oyna: 5 000 × 8 = 40 000, ikkiga teng
        self.assertEqual(rows, {a.id: D("200000.00"), g1.id: D("20000.00"), g2.id: D("20000.00")})
        sold = {x["name"]: D(x["kv"]) for x in api.get(f"/api/orders/{self.order.id}/costing/").json()["crews"]}
        self.assertEqual(sold, {"Montaj komandasi": D("20"), "Oyna ustalari": D("8")})

    def test_kpi_assign_sales_percent_bonus(self):
        from apps.hr.models import Employee, KpiResult

        emp = Employee.objects.get(user=self.owner)  # ro'yxatdan o'tishda yaratilgan
        s = Sale.objects.create(client=self.client_obj, warehouse=self.wh, currency="UZS", seller=self.owner)
        svc = Material.objects.create(name="Xizmat", type="service", currency="UZS")
        SaleItem.objects.create(sale=s, product=svc, qty=1, price=11_000_000)
        sales.complete_sale(s)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        r = api.post("/api/hr/kpi-results/assign/", {"month": str(T.replace(day=1)), "name": "Sotuv rejasi", "source": "sales_amount",
                                                     "rows": [{"employee": emp.id, "plan": "10000000"}],
                                                     "scale": [{"min_pct": 0, "rate_pct": 0}, {"min_pct": 100, "rate_pct": 2},
                                                               {"min_pct": 110, "rate_pct": 2.5}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        row = r.json()[0]
        self.assertEqual((D(row["fact"]), D(row["achievement_pct"]), D(row["bonus_rate_pct"]), D(row["bonus_amount"])),
                         (D("11000000"), D("110.0"), D("2.5"), D("275000")))
        with tenant_context(self.company):
            self.assertIsNone(KpiResult.objects.get(pk=row["id"]).template_id)


class KpiKindsTests(Base):
    """KPI turlari: sotuvchi (pastki chegara + foiz), operator (koeffitsiyent %), ishlab chiqarish (oylikka koeffitsiyent)."""

    def setUp(self):
        super().setUp()
        from apps.hr.models import Employee

        self.emp = Employee.objects.get(user=self.owner)
        ExchangeRate.objects.create(currency="USD", date=T, usd_uzs=D("12000"))
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _order(self, amount, **who):
        with tenant_context(self.company):
            return Order.objects.create(client=self.client_obj, currency="UZS", amount=amount, plan_date=T, date=T, **who)

    def _give(self, kind, plan, scale, **kw):
        r = self.api.post("/api/hr/kpi-results/assign/", {"month": str(T.replace(day=1)), "kind": kind,
                                                         "rows": [{"employee": self.emp.id, "plan": str(plan)}], "scale": scale, **kw}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()[0]

    def test_operator_coefficient_from_own_orders(self):
        self._order(90_000_000, operator=self.owner)
        self._order(50_000_000)  # boshqa operatorniki — hisobga kirmaydi
        scale = [{"min_pct": 50, "rate_pct": 0.8}, {"min_pct": 80, "rate_pct": 1}, {"min_pct": 100, "rate_pct": 1.1}]
        row = self._give("operator", 100_000_000, scale)
        self.assertEqual((row["name"], row["source_code"], D(row["fact"]), D(row["bonus_rate_pct"]), D(row["bonus_amount"])),
                         ("Operator rejasi", "operator_orders", D("90000000"), D("1"), D("900000")))

    def test_seller_floor(self):
        self._order(40_000_000, manager=self.owner)
        scale = [{"min_pct": 0, "rate_pct": 1}, {"min_pct": 80, "rate_pct": 2}]
        row = self._give("seller", 100_000_000, scale, floor_pct=50)
        self.assertEqual((D(row["achievement_pct"]), D(row["bonus_amount"])), (D("40.0"), D("0")))  # 40% < 50% — bonus yo'q
        self._order(20_000_000, manager=self.owner)
        r = self.api.get("/api/hr/kpi-results/", {"month": str(T.replace(day=1))}).json()
        row = r[0]
        self.assertEqual((D(row["achievement_pct"]), D(row["bonus_amount"])), (D("60.0"), D("600000")))  # ≥50% → 1%
        rules = self.api.get("/api/hr/kpi-results/rules/").json()
        self.assertEqual((rules["seller"]["floor_pct"], len(rules["seller"]["scale"])), ("50.00", 2))

    def test_production_coefficient_on_wage(self):
        from apps.hr.models import KpiResult, PieceworkEntry
        from apps.hr.services import payroll

        with tenant_context(self.company):
            self.emp.pay_system = "piece"
            self.emp.save()
            PieceworkEntry.objects.create(employee=self.emp, date=T, qty=100, rate=10000)
            KpiResult.objects.create(kind="production", month=T.replace(day=1), employee=self.emp, plan=100, fact=110, source="manual",
                                     name="Ishlab chiqarish rejasi", rate_scale=[{"min_pct": 80, "rate_pct": 1}, {"min_pct": 100, "rate_pct": 1.1}])
            row = next(r for r in payroll(T.replace(day=1))["rows"] if r["employee"] == self.emp.id)
        self.assertEqual((D(row["accrued"]), D(row["bonus"]), row["kpi"][0]["coefficient"]), (D("1000000.00"), D("100000.00"), "1.1"))

    def test_bad_input(self):
        bad = self.api.post("/api/hr/kpi-results/assign/", {"month": str(T), "kind": "seller", "rows": [{"employee": self.emp.id, "plan": "0"}],
                                                           "scale": [{"min_pct": 80, "rate_pct": 2}]}, format="json")
        self.assertEqual(bad.status_code, 400)
        dup = self.api.post("/api/hr/kpi-results/assign/", {"month": str(T), "kind": "seller", "rows": [{"employee": self.emp.id, "plan": "5"}],
                                                           "scale": [{"min_pct": 80, "rate_pct": 2}, {"min_pct": 80, "rate_pct": 3}]}, format="json")
        self.assertEqual(dup.status_code, 400)


class MonthCloseTests(Base):
    """Oyni yopish: vedomost qotiriladi, ish haqi ma'lumotlari yozilmaydi, to'lov ochiq; qayta ochish — ega/Direktor, sababi bilan."""

    def setUp(self):
        super().setUp()
        from apps.hr.models import Employee, PieceworkEntry

        self.prev = (T.replace(day=1) - timedelta(days=1)).replace(day=1)
        self.emp = Employee.objects.create(full_name="Ali", pay_system="piece")
        PieceworkEntry.objects.create(employee=self.emp, date=self.prev, qty=10, rate=50000)
        self.acc = Account.objects.create(name="Kassa", currency="UZS")
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def act(self, action, month=None, **kw):
        return self.api.post("/api/hr/month-close/action/", {"month": str(month or self.prev), "action": action, **kw}, format="json")

    def row(self):
        r = self.api.get("/api/hr/payroll/", {"month": str(self.prev)}).json()
        return next(x for x in r["rows"] if x["employee"] == self.emp.id), r

    def test_close_freeze_and_reopen(self):
        from apps.hr.models import PayrollAdjustment, PieceworkEntry

        info = self.api.get("/api/hr/month-close/", {"month": str(self.prev)}).json()
        self.assertTrue(info["can_close"])
        self.assertFalse(self.api.get("/api/hr/month-close/", {"month": str(T)}).json()["can_close"])  # joriy oy yopilmaydi
        self.assertEqual(self.act("close", T).status_code, 400)
        self.assertEqual(self.act("close").status_code, 200)
        self.assertEqual(self.act("close").status_code, 400)  # ikkinchi marta
        row, data = self.row()
        self.assertEqual((D(row["accrued"]), D(row["net"]), bool(data.get("closed"))), (D("500000"), D("500000"), True))
        with tenant_context(self.company):
            with self.assertRaises(Exception):
                PieceworkEntry.objects.create(employee=self.emp, date=self.prev, qty=1, rate=1000)
            Transaction.objects.create(account=self.acc, direction="out", kind="salary", employee=self.emp, amount=200000, currency="UZS",
                                       date=self.prev + timedelta(days=3))  # to'lov — mumkin
        r = self.api.post("/api/hr/adjustments/", {"employee": self.emp.id, "month": str(self.prev), "kind": "advance", "amount": "1"}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        row, _ = self.row()
        self.assertEqual((D(row["paid"]), D(row["net"])), (D("200000"), D("300000")))  # to'lov jonli
        self.assertEqual(self.act("reopen").status_code, 400)  # sababsiz
        self.assertEqual(self.act("reopen", reason="Tabel xato").status_code, 200)
        with tenant_context(self.company):
            PayrollAdjustment.objects.create(employee=self.emp, month=self.prev, kind="advance", amount=1000)
        lst = self.api.get("/api/hr/month-close/list/").json()
        st = next(x for x in lst if x["month"] == str(self.prev))
        self.assertEqual((st["closed"], [h["action"] for h in st["history"]]), (False, ["close", "reopen"]))

    def test_reopen_only_admin(self):
        from apps.accounts.models import Role, User

        self.assertEqual(self.act("close").status_code, 200)
        with tenant_context(self.company):
            role = Role.objects.create(name="Hisobchi X", permissions={"hr.close": {"view": True, "edit": True}})
            u = User.objects.create_user(username="hisob@x", password="Parol12345!", company=self.company, role=role)
        api = APIClient()
        api.force_authenticate(u)
        self.assertEqual(api.post("/api/hr/month-close/action/", {"month": str(self.prev), "action": "reopen", "reason": "xato"}, format="json").status_code, 403)
