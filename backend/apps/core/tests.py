"""Biznes-qoidalar, huquqlar, ko'p kompaniyalik va savdo testlari."""
from datetime import timedelta
from decimal import Decimal as D
from unittest import skipUnless

from django.core.exceptions import ValidationError
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.accounts.sample_roles import create_sample_roles
from apps.accounts.services import register_company
from apps.core.models import Branch, Company, ExchangeRate, Plan
from apps.core.money import MoneyBag, convert
from apps.core.tenancy import set_context, tenant_context
from apps.crm.models import Counterparty
from apps.finance.models import Account, ExpenseCategory, Transaction
from apps.hr.models import KpiResult, KpiScale, KpiTemplate
from apps.orders.models import Estimate, EstimateMaterial, EstimateService, Order
from apps.orders.services import order_costing
from apps.production.models import Department, Operation, ProductionTask
from apps.sales import services as sales
from apps.sales.models import Sale, SaleItem
from apps.warehouse.models import Material, StockMove, Warehouse
from apps.warehouse.services import post_move, reserve_for_order

T = timezone.localdate()


class Base(TestCase):
    def setUp(self):
        self.company, self.owner = register_company(company_name="Test MChJ", full_name="Ega", phone="1",
                                                    username="owner", password="Parol12345!")
        self._ctx = tenant_context(self.company)
        self._ctx.__enter__()
        ExchangeRate.objects.create(date=T - timedelta(days=30), usd_uzs=12500)
        self.client_obj = Counterparty.objects.create(name="Mijoz B")
        self.wh = Warehouse.objects.get(name="Asosiy ombor")
        self.profil = Material.objects.create(name="Profil", unit="pcs", currency="USD", min_qty=100)
        self.oyna = Material.objects.create(name="Oyna", unit="m2", currency="UZS", min_qty=60)
        self.dep = Department.objects.create(name="Kesish", sequence=10)
        self.op_cut = Operation.objects.create(name="Oyna kesish", department=self.dep, unit="m2", default_rate=35000, rate_currency="UZS")
        self.op_mount = Operation.objects.create(name="Montaj", department=self.dep, unit="pcs", default_rate=120, rate_currency="USD")
        self.order = Order.objects.create(client=self.client_obj, currency="USD", amount=4200, plan_date=T + timedelta(days=5),
                                          date=T - timedelta(days=1))

    def tearDown(self):
        self._ctx.__exit__(None, None, None)
        set_context(None, None)


class NewFeatureRules(Base):
    """Bosqich xodimi, qo'shimcha materiallar, buyurtma statuslari, pul oqimi."""

    def test_stage_employee_and_extra_materials(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.models import TechCard, TechCardMaterial, TechProcess, TechProcessStage
        from apps.production.services import complete_stage, create_job_from_techcard

        deraza = Material.objects.create(name="Deraza", type="product", currency="UZS")
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=1000))
        post_move(StockMove(type="in", material=self.profil, warehouse=self.wh, qty=50, price=2))
        usta = Employee.objects.create(full_name="Usta")
        self.op_cut.piece_rate = 5000
        self.op_cut.employee = usta
        self.op_cut.save()
        proc = TechProcess.objects.create(name="P")
        TechProcessStage.objects.create(process=proc, operation=self.op_cut, position=0)
        tc = TechCard.objects.create(name="Deraza", product=deraza, output_qty=1, process=proc)
        TechCardMaterial.objects.create(techcard=tc, material=self.oyna, qty=2)
        job = create_job_from_techcard(tc, 2, materials_warehouse=self.wh, products_warehouse=self.wh)
        t1 = job.tasks.get()
        complete_stage(t1, 2, extra_materials=[(self.profil, D("3"))])  # ijrochi ko'rsatilmagan
        self.assertEqual(self.oyna.stocks.get().qty, D("96"))
        self.assertEqual(self.profil.stocks.get().qty, D("47"))  # qo'shimcha material chiqim qilindi
        pw = PieceworkEntry.objects.get(task=t1)
        self.assertEqual((pw.employee_id, pw.amount), (usta.id, D("10000")))  # bosqichning mas'ul xodimi

    def test_stage_multiple_employees(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.models import TechProcess
        from apps.production.services import _job_from_stages, complete_stage

        a, b = Employee.objects.create(full_name="A"), Employee.objects.create(full_name="B")
        self.op_cut.piece_rate = 1000
        self.op_cut.save()
        self.op_cut.employees.set([a, b])
        job = _job_from_stages(self.order, TechProcess.objects.create(name="P"), [(self.op_cut, D("5"))])
        t = job.tasks.get()
        self.assertEqual(set(t.employees.all()), {a, b})  # bosqich xodimlari topshiriqqa o'tdi
        with self.assertRaises(ValidationError):
            complete_stage(t, 1)  # bir nechta — ijrochini tanlash shart
        complete_stage(t, 2, employee=b)
        self.assertEqual(PieceworkEntry.objects.get(task=t).employee_id, b.id)
        job2 = _job_from_stages(self.order, None, [(self.op_cut, D("2"), a)])  # start oynasida tanlangan yagona ijrochi
        t2 = job2.tasks.get()
        self.assertEqual((list(t2.employees.all()), t2.executor), ([a], a))
        with self.assertRaises(ValidationError):
            complete_stage(t2, 1, employee=b)  # boshqaga yozilmaydi — avval ijrochi almashtiriladi
        complete_stage(t2, 1)  # avtomatik — tanlangan ijrochiga
        self.assertEqual(PieceworkEntry.objects.get(task=t2).employee_id, a.id)
        PieceworkEntry.objects.filter(task=t2).delete()
        t2.refresh_from_db()
        t2.set_executor(b)
        complete_stage(t2, 1)
        self.assertEqual(PieceworkEntry.objects.get(task=t2).employee_id, b.id)

    def test_order_material_issue_and_return(self):
        from apps.production.services import _issue, _return, order_material_plan

        post_move(StockMove(type="in", material=self.profil, warehouse=self.wh, qty=50, price=2))
        _issue(self.profil, D("10"), job=None, order=self.order, warehouse=self.wh)
        _return(self.profil, D("3"), order=self.order)
        row = next(r for r in order_material_plan(self.order)["rows"] if r["material"] == self.profil.id)
        self.assertEqual(D(row["issued"]), D("7"))  # berilgan − qaytarilgan
        self.assertEqual(D(row["stock"]), D("43"))
        with self.assertRaises(ValidationError):
            _return(self.profil, D("8"), order=self.order)  # berilganidan ko'p qaytarib bo'lmaydi

    def test_custom_order_states(self):
        from apps.orders.models import OrderState

        self.assertEqual(self.order.state.kind, "new")
        extra = OrderState.objects.create(name="O'lchov kutilmoqda", kind="new", color="#000", position=15)
        self.order.state = extra
        self.order.save()
        self.order.refresh_from_db()
        self.assertEqual(self.order.state_id, extra.id)  # bir turdagi qo'shimcha status saqlanadi
        self.order.status = "confirmed"  # tizim (masalan, ishlab chiqarishga yuborish) turini o'zgartirdi
        self.order.save()
        self.assertEqual(self.order.state.kind, "confirmed")
        self.assertEqual(self.order.state_name, "Tasdiqlandi")

    def test_cash_flow_daily(self):
        from apps.finance.models import Account, Transaction
        from apps.finance.services import cash_flow

        acc = Account.objects.create(name="Kassa", currency="UZS", opening_balance=1000)
        Transaction.objects.create(account=acc, kind="client_payment", direction="in", amount=500, currency="UZS",
                                   date=T - timedelta(days=10), client=self.client_obj)
        Transaction.objects.create(account=acc, kind="client_payment", direction="in", amount=300, currency="UZS",
                                   date=T - timedelta(days=2), client=self.client_obj)
        Transaction.objects.create(account=acc, kind="client_payment", direction="in", amount=200, currency="UZS",
                                   date=T - timedelta(days=1), client=self.client_obj)
        r = cash_flow(T - timedelta(days=3), T, account=acc.id)
        self.assertEqual(D(r["opening"]["UZS"]), D("1500"))
        # harakatsiz kunlar ham chiqadi (qoldiq bilan)
        self.assertEqual([x["key"] for x in r["rows"]], [str(T - timedelta(days=i)) for i in (3, 2, 1, 0)])
        self.assertFalse(any(D(v) for v in r["rows"][0]["in"].values()))
        self.assertEqual([D(x["balance"]["UZS"]) for x in r["rows"]], [D("1500"), D("1800"), D("2000"), D("2000")])
        self.assertEqual(D(r["closing"]["UZS"]), D("2000"))


class MoneyTests(Base):
    def test_bag_keeps_currencies_apart(self):
        bag = MoneyBag().add(13_000_000, "UZS").add(900, "USD")
        self.assertEqual(bag.as_dict(), {"UZS": "13000000.00", "USD": "900.00"})

    def test_convert_uses_previous_rate(self):
        self.assertEqual(convert(10, "USD", "UZS", T), D("125000"))


class CostingTests(Base):
    def test_smeta_3209_matches_mockup(self):
        est = Estimate.objects.create(order=self.order, version=1)
        EstimateMaterial.objects.create(estimate=est, material=self.profil, qty=24, waste_pct=3, price=18)
        EstimateMaterial.objects.create(estimate=est, material=self.oyna, qty=D("8.4"), waste_pct=5, price=210000)
        EstimateService.objects.create(estimate=est, operation=self.op_cut, qty=D("8.4"), rate=35000, currency="UZS")
        EstimateService.objects.create(estimate=est, operation=self.op_mount, qty=1, rate=120, currency="USD")
        c = order_costing(self.order)
        self.assertEqual(c["blocks"]["A"]["total"], {"UZS": "1852200.00", "USD": "444.96"})
        self.assertEqual(c["blocks"]["B"]["total"], {"UZS": "294000.00", "USD": "120.00"})
        expected_cost = D("444.96") + D("120") + (D("1852200") + D("294000")) / 12500
        self.assertAlmostEqual(D(c["cost"]), expected_cost, places=2)

    def test_expense_in_other_currency_goes_to_block_c(self):
        Estimate.objects.create(order=self.order, version=1)
        acc = Account.objects.get(name="Kassa (so'm)")
        cat = ExpenseCategory.objects.get(name="Transport")
        Transaction.objects.create(account=acc, kind="expense", category=cat, amount=450000, order=self.order, date=T)
        c = order_costing(self.order)
        self.assertEqual(c["blocks"]["C"]["converted"], "36.00")

    def test_non_profit_expense_excluded(self):
        from apps.finance.services import profit_and_loss

        Estimate.objects.create(order=self.order, version=1)
        acc = Account.objects.get(name="Kassa (so'm)")
        loan = ExpenseCategory.objects.get(name="Qarz qaytarish")
        Transaction.objects.create(account=acc, kind="expense", category=loan, amount=1_000_000, order=self.order, date=T)
        Transaction.objects.create(account=acc, kind="expense", category=loan, amount=2_000_000, date=T)
        Transaction.objects.create(account=acc, kind="expense", category=ExpenseCategory.objects.get(name="Ijara"), amount=500_000, date=T)
        self.assertEqual(order_costing(self.order)["blocks"]["C"]["converted"], "0.00")
        self.assertEqual(profit_and_loss(T - timedelta(days=5), T)["overhead"]["UZS"], "500000.00")


class ProductionRules(Base):
    def test_techcard_job_full_cycle(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.models import TechCard, TechCardMaterial, TechProcess, TechProcessStage
        from apps.production.services import complete_stage, create_job_from_techcard

        deraza = Material.objects.create(name="Deraza", type="product", currency="UZS")
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=200000))
        op2 = Operation.objects.create(name="Yig'ish", department=self.dep, unit="pcs", piece_rate=20000)
        self.op_cut.piece_rate = 10000
        self.op_cut.save()
        proc = TechProcess.objects.create(name="P")
        TechProcessStage.objects.create(process=proc, operation=self.op_cut, position=0)
        TechProcessStage.objects.create(process=proc, operation=op2, position=1)
        tc = TechCard.objects.create(name="Deraza", product=deraza, output_qty=1, process=proc)
        TechCardMaterial.objects.create(techcard=tc, material=self.oyna, qty=2)
        job = create_job_from_techcard(tc, 5, materials_warehouse=self.wh, products_warehouse=self.wh)
        t1, t2 = list(job.tasks.order_by("position"))
        emp = Employee.objects.create(full_name="Usta")
        with self.assertRaises(ValidationError):  # oldingi bosqich bajarilmagan
            complete_stage(t2, 1, employee=emp)
        complete_stage(t1, 5, employee=emp)
        self.assertEqual(self.oyna.stocks.get().qty, D("90"))  # 5 × 2 m² chiqim
        complete_stage(t2, 3, employee=emp)
        job.refresh_from_db()
        self.assertEqual(job.produced_qty, D("3"))
        self.assertEqual(job.status, "in_progress")
        # tannarx: material 10×200000 + ishbay 5×10000 + 3×20000 = 2 110 000 (3 dona kirim qilindi)
        self.assertEqual(deraza.stocks.get().qty, D("3"))
        self.assertEqual(PieceworkEntry.objects.filter(task__job=job).count(), 2)
        complete_stage(t2, 2, employee=emp)
        job.refresh_from_db()
        self.assertEqual(job.status, "done")
        self.assertEqual(job.capitalized, D("2150000.00"))
        self.assertEqual(deraza.stocks.get().qty * deraza.stocks.get().avg_cost, D("2150000"))


class OrderRules(Base):
    def test_payment_in_uzs_reduces_usd_debt(self):
        Transaction.objects.create(account=Account.objects.get(name="Kassa (so'm)"), kind="client_payment",
                                   amount=12_500_000, order=self.order, date=T)
        self.assertEqual(self.order.paid, D("1000.00"))
        self.assertEqual(self.order.debt, D("3200.00"))

    def test_overdue_days_single_formula(self):
        self.order.plan_date = T - timedelta(days=5)
        self.order.save()
        self.assertEqual(self.order.overdue_days, 5)

    def test_numbers_are_per_company(self):
        self.assertEqual(self.order.number, 3201)


class WarehouseRules(Base):
    def test_avg_cost_and_state(self):
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=40, price=200000))
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=40, price=220000))
        stock = self.oyna.stocks.get()
        self.assertEqual(stock.avg_cost, D("210000"))
        post_move(StockMove(type="out", material=self.oyna, warehouse=self.wh, qty=25))
        stock.refresh_from_db()
        self.assertEqual(stock.state, "low")

    def test_shortage_blocks_task_with_exact_qty(self):
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=5, price=1))
        est = Estimate.objects.create(order=self.order, version=1)
        EstimateMaterial.objects.create(estimate=est, material=self.oyna, qty=10, waste_pct=0, price=1)
        rows = reserve_for_order(self.order)
        self.assertEqual(rows[0]["shortage"], D("5.000"))
        task = ProductionTask.objects.create(order=self.order, operation=self.op_cut, plan_qty=10)
        self.assertFalse(task.start())
        self.assertEqual(task.status, "blocked")
        self.assertIn("kerak 10", task.blocked_reason)
        # sozlamada ruxsat berilsa — material yetishmasa ham ish boshlanadi
        from apps.core.models import SystemSettings

        cfg = SystemSettings.load()
        cfg.production_without_stock = True
        cfg.save()
        self.assertTrue(task.start())
        self.assertEqual(task.status, "in_progress")


class SalesRules(Base):
    def test_goods_sale_moves_stock_and_debt(self):
        deraza = Material.objects.create(name="Deraza", type="product", currency="UZS")
        post_move(StockMove(type="in", material=deraza, warehouse=self.wh, qty=10, price=1_000_000))
        s = Sale.objects.create(client=self.client_obj, warehouse=self.wh, currency="UZS")
        SaleItem.objects.create(sale=s, product=deraza, qty=3, price=1_500_000)
        self.assertEqual(s.debt, 0)  # qoralama — qarz yo'q
        sales.complete_sale(s)
        s.refresh_from_db()
        self.assertEqual(deraza.stocks.get().qty, D("7"))
        self.assertEqual(s.cost, D("3000000"))
        sales.register_payment(s, account=Account.objects.get(name="Kassa (so'm)"), amount=D("1000000"))
        self.assertEqual(s.debt, D("3500000"))
        with self.assertRaises(ValidationError):  # USD kassaga so'mdagi summa — valyuta xatosi
            sales.register_payment(s, account=Account.objects.get(name="Kassa (USD)"), amount=D("3500000"))
        with self.assertRaises(ValidationError):  # to'lov bor — bekor qilib bo'lmaydi
            sales.cancel_sale(s)

    def test_sale_from_order_moves_debt_without_double_counting(self):
        from apps.finance.services import client_debts

        Transaction.objects.create(account=Account.objects.get(name="Kassa (USD)"), kind="client_payment",
                                   amount=1000, order=self.order, date=T)  # avans
        from apps.production.models import ProductionOrder

        po = ProductionOrder.objects.create(client_order=self.order, status="in_progress")
        with self.assertRaises(ValidationError):
            sales.sale_from_order(self.order, self.owner)  # ishlab chiqarish tugallanmagan
        po.status = ProductionOrder.Status.DONE
        po.save()
        s, created = sales.sale_from_order(self.order, self.owner)
        self.assertTrue(created)
        self.assertEqual(s.paid, D("1000"))  # avans sotuvga o'tdi
        sales.complete_sale(s)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
        self.assertEqual(self.order.debt, 0)
        self.assertEqual(client_debts()["total"]["USD"], "3200.00")  # faqat bir marta


class KpiRules(Base):
    def test_lower_is_better_and_cap(self):
        for min_pct, coef in [(110, "1.1"), (90, "1.0"), (80, "0.9"), (0, "0")]:
            KpiScale.objects.create(min_pct=min_pct, coefficient=D(coef))
        brak = KpiTemplate.objects.create(name="Brak", direction="lower", cap_pct=120)
        r = KpiResult.objects.create(template=brak, month=T.replace(day=1), department=self.dep, plan=3, fact=D("3.6"))
        self.assertEqual(r.achievement_pct, D("83.3"))
        self.assertEqual(r.coefficient, D("0.9"))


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


class ProductionRulesNoTechcard(Base):
    def test_send_only_fields_and_start_partially(self):
        """Buyurtma → zayavkaga faqat maydonlar (pozitsiya emas); ish boshlanganda qancha beriladi; qolgani keyin beriladi,
        hammasi berilgach — berib bo'lmaydi; tugamaguncha sotilmaydi."""
        from apps.core.models import CustomField
        from apps.orders.models import OrderItem

        prod = Material.objects.create(name="Eshik (o'lchamli)", type="product", currency="USD")
        OrderItem.objects.create(order=self.order, product=prod, name=prod.name, qty=7, price=600)
        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", production=True)
        self.order.extra = {"pvx": "3"}
        self.order.save()
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        r = api.post(f"/api/orders/{self.order.id}/send_to_production/")
        self.assertEqual(r.status_code, 200, r.content)
        po_id = r.json()["production_order"]
        # takroriy yuborish — o'sha zayavka
        self.assertEqual(api.post(f"/api/orders/{self.order.id}/send_to_production/").json()["production_order"], po_id)
        po = api.get(f"/api/production/orders/{po_id}/").json()
        self.assertEqual([(i["name"], i["product"], i["techcard"], D(i["remaining"])) for i in po["items"]], [("ПВХ", None, None, D("3"))])
        item = po["items"][0]
        # texkartasiz — texjarayon/bosqichsiz boshlab bo'lmaydi
        r = api.post(f"/api/production/orders/{po_id}/start/", {"items": [{"item": item["id"], "qty": "1"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = api.post(f"/api/production/orders/{po_id}/start/", {"items": [{"item": item["id"], "qty": "2",
                     "stages": [{"operation": self.op_cut.id, "qty": "2"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        item = [i for i in api.get(f"/api/production/orders/{po_id}/").json()["items"] if i["id"] == item["id"]][0]
        self.assertEqual((D(item["started"]), D(item["remaining"])), (D("2"), D("1")))
        # qoldiqdan ko'p — rad
        r = api.post(f"/api/production/orders/{po_id}/start/", {"items": [{"item": item["id"], "qty": "2",
                     "stages": [{"operation": self.op_cut.id, "qty": "2"}]}]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = api.post(f"/api/production/orders/{po_id}/start/", {"items": [{"item": item["id"], "qty": "1",
                     "stages": [{"operation": self.op_cut.id, "qty": "1"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        item = [i for i in api.get(f"/api/production/orders/{po_id}/").json()["items"] if i["id"] == item["id"]][0]
        self.assertEqual(D(item["remaining"]), D("0"))
        # ishlab chiqarish tugamaguncha — sotuv yo'q
        with tenant_context(self.company):
            with self.assertRaises(ValidationError):
                sales.sale_from_order(Order.objects.get(pk=self.order.pk), self.owner)


class OrderVolumesFlowTests(Base):
    def test_volumes_to_production_and_delete_rules(self):
        """Akfa: buyurtmada mahsulotsiz hajm (Termo 45 kv, PVX 20 kv) → zayavka → ish boshlanadi; o'chirish qoidalari."""
        from apps.production.models import TechProcess, TechProcessStage

        termo = TechProcess.objects.create(name="Termo")
        TechProcessStage.objects.create(process=termo, operation=self.op_cut, position=0)
        pvx = TechProcess.objects.create(name="PVX")
        TechProcessStage.objects.create(process=pvx, operation=self.op_cut, position=0)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        r = api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "amount": "9000000",
                                      "volumes": [{"process": termo.id, "qty": "45"}, {"process": pvx.id, "qty": "20", "note": "oq"}]},
                     format="json")
        self.assertEqual(r.status_code, 201, r.content)
        o = r.json()
        self.assertEqual((D(o["volume"]), len(o["volumes"])), (D("65"), 2))  # kalendar hajmi — yig'indi
        # boshlanmagan zayavka bilan o'chirish mumkin; avval boshqa buyurtmada tekshiramiz
        r = api.post(f"/api/orders/{o['id']}/send_to_production/")
        self.assertEqual(r.status_code, 200, r.content)
        po = api.get(f"/api/production/orders/{r.json()['production_order']}/").json()
        names = sorted((i["name"], D(i["qty"]), i["process"]) for i in po["items"])
        self.assertEqual(names, [("PVX (oq)", D("20"), pvx.id), ("Termo", D("45"), termo.id)])
        it = [i for i in po["items"] if i["process"] == termo.id][0]
        r = api.post(f"/api/production/orders/{po['id']}/start/", {"items": [{"item": it["id"], "qty": "45", "process": termo.id,
                     "stages": [{"operation": self.op_cut.id, "qty": "45"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        # ishlab chiqarish boshlangan — o'chirib bo'lmaydi
        self.assertEqual(api.delete(f"/api/orders/{o['id']}/").status_code, 400)
        # yangi, hech narsasiz buyurtma — o'chiriladi
        o2 = api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "amount": "1"},
                      format="json").json()
        self.assertEqual(api.delete(f"/api/orders/{o2['id']}/").status_code, 204)


class OrderKvFieldsTests(Base):
    def test_kv_custom_fields_go_to_production(self):
        """Akfa: buyurtmada ПВХ/ТЕРМО kv maydonlari (pozitsiyasiz) → zayavka "ПВХ = 30 m²"; hajm — yig'indi."""
        from apps.core.models import CustomField

        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", main=True, production=True, position=10)
        CustomField.objects.create(entity="order", key="termo", name="ТЕРМО", type="number", main=True, production=True, position=11)
        CustomField.objects.create(entity="order", key="sum", name="Шартнома суммаси", type="number", main=True)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        r = api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "amount": "5000000",
                                      "extra": {"pvx": "30", "termo": "12.5", "sum": "5000000"}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        o = api.get(f"/api/orders/{r.json()['id']}/").json()
        self.assertEqual((D(o["volume"]), o["can_produce"]), (D("42.5"), True))
        r = api.post(f"/api/orders/{o['id']}/send_to_production/")
        self.assertEqual(r.status_code, 200, r.content)
        po = api.get(f"/api/production/orders/{r.json()['production_order']}/").json()
        self.assertEqual(sorted((i["name"], D(i["qty"]), i["unit"]) for i in po["items"]),
                         [("ПВХ", D("30"), "m²"), ("ТЕРМО", D("12.5"), "m²")])
        # ish boshlanganda topshiriq nomi — ishchilar uchun shablon: "Buyurtma №… · ПВХ · 30 m²"
        pvx = [i for i in po["items"] if i["name"] == "ПВХ"][0]
        r = api.post(f"/api/production/orders/{po['id']}/start/", {"items": [{"item": pvx["id"], "qty": "30",
                     "stages": [{"operation": self.op_cut.id, "qty": "30"}, {"operation": self.op_cut.id, "qty": "30"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        # ketma-ketlik: 1-bosqich bajarilmasdan 2-bosqichni boshlab bo'lmaydi
        ts = api.get("/api/production/tasks/", {"job": r.json()["jobs"][0]}).json()
        ts = sorted(ts.get("results", ts) if isinstance(ts, dict) else ts, key=lambda x: (x["position"], x["id"]))
        self.assertEqual(D(ts[1]["flow"]["ready"]), D("0"))
        self.assertEqual(api.post(f"/api/production/tasks/{ts[1]['id']}/start/").status_code, 400)
        # tahrirlash: bosqich rejasi va izoh
        jid = r.json()["jobs"][0]
        e = api.post(f"/api/production/jobs/{jid}/edit/", {"note": "ehtiyot", "stages": [{"id": ts[0]["id"], "plan_qty": "28"}]}, format="json")
        self.assertEqual((e.status_code, e.json()["note"]), (200, "ehtiyot"), e.content)
        self.assertEqual(api.post(f"/api/production/jobs/{jid}/edit/", {"stages": [{"id": ts[0]["id"], "plan_qty": "0"}]},
                                  format="json").status_code, 400)
        # o'chirish (bajarilgan ish yo'q) — zayavkada miqdor yana "qolgan"
        self.assertEqual(api.delete(f"/api/production/jobs/{jid}/").status_code, 204)
        po2 = api.get(f"/api/production/orders/{po['id']}/").json()
        self.assertEqual(D([i for i in po2["items"] if i["name"] == "ПВХ"][0]["remaining"]), D("30"))
        r = api.post(f"/api/production/orders/{po['id']}/start/", {"items": [{"item": pvx["id"], "qty": "30",
                     "stages": [{"operation": self.op_cut.id, "qty": "30"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        job = api.get(f"/api/production/jobs/{r.json()['jobs'][0]}/").json()
        self.assertEqual(job["title"], f"Buyurtma №{o['number']} · ПВХ · 30 m²")
        task = api.get("/api/production/tasks/", {"job": job["id"]}).json()
        task = (task.get("results", task) if isinstance(task, dict) else task)[0]
        self.assertEqual(task["job_title"], job["title"])
        # yangi kompaniyaga Akfa standart maydonlari
        from apps.accounts.services import ensure_akfa_order_fields

        c2, _ = register_company(company_name="Yangi", full_name="B", phone="7", username="ak2", password="Parol12345!",
                                 akfa_defaults=True)
        ensure_akfa_order_fields(c2)  # takror — dublikat yo'q
        with tenant_context(c2):
            self.assertEqual(sorted(CustomField.objects.filter(production=True).values_list("name", flat=True)),
                             sorted(["ПВХ", "ТЕРМО", "Чемпион", "АЛДОХ"]))
        set_context(None, None)
        # pozitsiyasiz, summasiz — "Шартнома суммаси" maydonidan summa olinadi
        r = api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "amount": "0",
                                      "extra": {"pvx": "10", "sum": "50000000"}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(D(r.json()["amount"]), D("50000000"))
        # kv qiymati ham, pozitsiya ham yo'q — ishlab chiqarishga berib bo'lmaydi
        o2 = api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "amount": "1"},
                      format="json").json()
        self.assertFalse(api.get(f"/api/orders/{o2['id']}/").json()["can_produce"])
        self.assertEqual(api.post(f"/api/orders/{o2['id']}/send_to_production/").status_code, 400)


class OrderSalePresetTests(Base):
    def test_sale_materials_plus_service_equals_contract(self):
        """Ish tugagach sotuv: ishlab chiqarishda sarflangan materiallar (qayta chiqimsiz) + xizmat = shartnoma summasi."""
        from apps.warehouse.models import Stock

        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=10, price=100000))
        post_move(StockMove(type="out", material=self.oyna, warehouse=self.wh, qty=4, order=self.order))  # ishlab chiqarishda
        svc = Material.objects.create(name="Ishlab chiqarish xizmati", type="service", currency="UZS")
        self.order.amount = D("1000000")
        self.order.save()
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        pre = api.get(f"/api/orders/{self.order.id}/sale_preset/").json()
        self.assertEqual([(m["product"], D(m["qty"]), D(m["issued"])) for m in pre["materials"]], [(self.oyna.id, D("4"), D("4"))])
        mat_total = D(pre["materials_total"])
        self.assertEqual(mat_total, D(pre["materials"][0]["price"]) * 4)  # tannarx, buyurtma valyutasida
        items = [{"product": self.oyna.id, "qty": "4", "price": pre["materials"][0]["price"]},
                 {"product": svc.id, "qty": "1", "price": str(D(pre["contract"]) - mat_total)}]
        r = api.post("/api/sales/from_order/", {"order": self.order.id, "warehouse": self.wh.id, "items": items}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(D(r.json()["total"]), D("1000000"))
        with tenant_context(self.company):
            self.assertEqual(Stock.objects.get(material=self.oyna, warehouse=self.wh).qty, D("6"))  # qayta chiqim yo'q


class ProfitConsistencyTests(Base):
    """Foyda hamma joyda bir xil: smeta, sotuv, Foydalilik, Dashboard, Foyda va zarar."""

    def setUp(self):
        super().setUp()
        from apps.core.models import CustomField, FieldTariff
        from apps.hr.models import Employee

        Order.objects.all().delete()
        CustomField.objects.create(entity="order", key="field", name="Шартнома суммаси", type="number", main=True)
        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", production=True)
        crew = CustomField.objects.create(entity="order", key="montaj", name="Montaj komandasi", type="employees")
        FieldTariff.objects.create(field=crew, rate=10000)
        self.usta = Employee.objects.create(full_name="Usta", pay_system="piece")
        self.montajchi = Employee.objects.create(full_name="Montajchi", pay_system="piece")
        self.op_cut.piece_rate = 40000
        self.op_cut.save()
        self.op_cut.employees.set([self.usta])
        self.kassa = Account.objects.create(name="Kassa 2", currency="UZS", opening_balance=0)
        self.transport, _ = ExpenseCategory.objects.get_or_create(name="Transport", defaults={"affects_profit": True})
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=1000))
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _order(self, contract="10000000", kv="50", items=(), crew=True):
        r = self.api.post("/api/orders/", {"client": self.client_obj.id, "currency": "UZS", "plan_date": str(T), "items": list(items),
                                           "extra": {"field": contract, "pvx": kv, "montaj": [self.montajchi.id] if crew else []}},
                          format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _produce(self, po, qty="50"):
        r = self.api.post(f"/api/production/orders/{po}/start/", {"items": [
            {"item": self.api.get(f"/api/production/orders/{po}/").json()["items"][0]["id"], "qty": qty,
             "stages": [{"operation": self.op_cut.id, "qty": qty}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with tenant_context(self.company):
            task = ProductionTask.objects.get(job_id=r.json()["jobs"][0])
        r = self.api.post(f"/api/production/tasks/{task.id}/complete/", {
            "qty": qty, "extra_materials": [{"material": self.oyna.id, "qty": "20"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def _sell(self, o):
        pre = self.api.get(f"/api/orders/{o['id']}/sale_preset/").json()
        items = [{"product": i["product"], "qty": i["qty"], "price": i["price"]} for i in o["items"]]
        items += [{"product": m["product"], "qty": m["qty"], "price": m["price"]} for m in pre["materials"]]
        items.append({"product": pre["service"]["product"], "qty": pre["service"]["qty"], "price": pre["service"]["price"]})
        r = self.api.post("/api/sales/from_order/", {"order": o["id"], "warehouse": self.wh.id, "items": items,
                                                     "discount": pre["discount"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _expense(self, amount, **kw):
        with tenant_context(self.company):
            return Transaction.objects.create(**{"account": self.kassa, "kind": "expense", "category": self.transport,
                                                 "amount": amount, "date": T, **kw})

    def _pnl(self):
        rows = self.api.get("/api/finance/pnl/", {"date_from": str(T), "date_to": str(T), "currency": "UZS"}).json()["rows"]
        return {r["key"]: D(r["amount"]) for r in rows}

    def _check(self, revenue, cost, order=None, sale=None):
        """Barcha hisobotlarda bir xil: cost — xarajatlar bilan jami; savdo foydasida buyurtma xarajatlari ko'rinmaydi."""
        period = {"date_from": str(T), "date_to": str(T)}
        full, expenses = D(cost), D("0")
        with tenant_context(self.company):
            for t in Transaction.objects.filter(kind="expense", order__sales__status="completed"):
                expenses += t.amount
        cost, trade = full - expenses, D("0")
        with tenant_context(self.company):  # savdo tannarxi: ombordagi chiqim + xizmat miqdori × kirim narxi
            for it in SaleItem.objects.filter(sale__status="completed").select_related("product"):
                service = it.product.type == "service"
                unit = it.cost_price if it.cost_price is not None else it.product.purchase_price
                trade += it.qty * unit if service else it.cost_amount
        for by in ("product", "client", "seller"):
            t = self.api.get("/api/sales/profitability/", {**period, "by": by, "currency": "UZS"}).json()
            self.assertEqual((D(t["totals"]["revenue"]), D(t["totals"]["cost"])), (D(revenue), trade), by)
            self.assertEqual(sum(D(r["cost"]) for r in t["rows"]), trade)
        pnl = self._pnl()
        self.assertEqual((pnl["revenue"], pnl["cogs"]), (D(revenue), D(cost)))
        plain = self.api.get("/api/finance/pnl/", period).json()
        self.assertEqual((D(plain["revenue"]["UZS"]), D(plain["cost"]["UZS"])), (D(revenue), D(cost)))
        self.assertEqual(D(plain["net_profit"]["UZS"]), pnl["net"])
        dash = self.api.get("/api/dashboard/director/", period).json()
        self.assertEqual((D(dash["revenue"]["UZS"]), D(dash["cost"]["UZS"]), D(dash["order_expenses"]["UZS"])),
                         (D(revenue), full, expenses))
        self.assertEqual(D(dash["monthly"][-1]["profit"]["UZS"]), D(revenue) - full)
        self.assertEqual(pnl.get("opex:Sotilgan buyurtmalar xarajatlari", D("0")), expenses)
        if order:
            c = self.api.get(f"/api/orders/{order['id']}/costing/").json()
            self.assertEqual((D(c["cost"]), D(c["profit"])), (full, D(c["sold_total"]) - full) if sale else (full, D(revenue) - full))
            rep = self.api.get("/api/orders/profit/", {**period, "state": "sold", "currency": "UZS"}).json()
            row = next(r for r in rep["rows"] if r["id"] == order["id"])
            self.assertEqual((D(row["cost"]), D(row["profit"]), D(row["expenses"])), (D(c["cost"]), D(c["profit"]), expenses))
            self.assertEqual(D(row["materials"]) + D(row["service"]) + D(row["expenses"]), D(row["cost"]))
        if sale:
            s = self.api.get(f"/api/sales/{sale['id']}/").json()
            own = sum(D(i["cost_amount"]) for i in s["items"])
            self.assertEqual(D(s["cost"]), own)
            if D(revenue) == D(s["total"]):
                self.assertEqual(own, trade)
        return dash

    def test_same_profit_everywhere(self):
        o = self._order(items=[{"product": self.oyna.id, "qty": "5", "price": "2000"}])
        po = self.api.post(f"/api/orders/{o['id']}/send_to_production/").json()["production_order"]
        self._produce(po)  # ish haqi 50 × 40 000 = 2 000 000; qo'shimcha material 20 × 1 000
        self._expense(100000, order_id=o["id"])
        # sotilmagan — hech qayerda tushum emas, dashboardda "kutilayotgan"
        dash = self._check(0, 0)
        self.assertEqual((dash["pending"]["count"], D(dash["pending"]["amount"]["UZS"])), (1, D("10000000")))
        plan = self.api.get(f"/api/orders/{o['id']}/costing/").json()
        # 20 000 + 2 000 000 + montaj 500 000 (komanda tanlangan, sotilganda yoziladi) + 100 000 + pozitsiya 5 000
        self.assertEqual(D(plan["cost"]), D("2625000"))
        sale = self._sell(o)
        # bitta tovar ham pozitsiyada (5), ham materialda (20): 25 × 1 000, ikki marta emas; montaj 50 × 10 000
        cost = D("25000") + D("2000000") + D("500000") + D("100000")
        dash = self._check("10000000", cost, o, sale)
        self.assertEqual(dash["pending"]["count"], 0)
        self.assertEqual(D(dash["best_orders"][0]["profit"]), D("10000000") - cost)
        # sotuvdan keyin yozilgan xarajat va montaj o'zgarishi ham darhol hisobga olinadi
        self._expense(50000, order_id=o["id"])
        self._check("10000000", cost + 50000, o, sale)
        self.api.patch(f"/api/orders/{o['id']}/", {"extra": {"montaj": []}}, format="json")
        self._check("10000000", cost + 50000 - 500000, o, sale)
        # xizmat yo'q qatorga ham, chegirmaga ham bog'liq emas: belgi olinsa — hammasi nolga qaytadi
        self.api.post(f"/api/sales/{sale['id']}/unpost/")
        self._check(0, 0)

    def test_wage_payment_is_not_second_expense(self):
        """Xodimga kassadan to'lov — hisoblangan haq to'lovi: foydadan ikkinchi marta ayirilmaydi."""
        from apps.hr.models import Employee

        o = self._order(crew=False)
        po = self.api.post(f"/api/orders/{o['id']}/send_to_production/").json()["production_order"]
        self._produce(po)
        sale = self._sell(o)
        base = self._pnl()["net"]
        self.assertEqual(base, D("10000000") - D("2020000"))
        self._expense(2000000, kind="salary", category=None, employee=self.usta)
        self._expense(300000, kind="salary", category=None, employee=self.usta, order_id=o["id"])
        self.assertEqual(self._pnl()["net"], base)
        self._check("10000000", "2020000", o, sale)
        # oyligi tizimda hisoblanmaydigan xodim yoki xodimsiz to'lov — xarajat
        with tenant_context(self.company):
            boss = Employee.objects.create(full_name="Rahbar", pay_system="salary", base_salary=0)
        self._expense(700000, kind="salary", category=None, employee=boss)
        self._expense(40000, kind="salary", category=None)
        self.assertEqual(self._pnl()["net"], base - 740000)
        # hisobdan chiqarish va boshqa daromad ham ikkala hisobotda bir xil (_check ichida solishtiriladi)
        self._expense(90000, kind="other_income", category=None)
        r = self.api.post("/api/warehouse/docs/", {"type": "loss", "warehouse": self.wh.id, "date": str(T), "currency": "UZS",
                                                   "posted": True, "items": [{"material": self.oyna.id, "qty": "5", "price": "1000"}]},
                          format="json")
        self.assertEqual(r.status_code, 201, r.content)
        if not r.json().get("posted"):
            self.assertEqual(self.api.post(f"/api/warehouse/docs/{r.json()['id']}/post/").status_code, 200)
        self.assertEqual(self._pnl()["net"], base - 740000 + 90000 - 5000)
        self._check("10000000", "2020000", o, sale)

    def test_salary_accrual_in_pnl(self):
        """Oklad to'langanda emas, hisoblanganda xarajat; davr ulushi ish kunlari bo'yicha."""
        from datetime import date
        from unittest import mock

        from apps.core.models import SystemSettings
        from apps.hr.models import Employee, PayrollAdjustment
        from apps.hr.services import wage_expense

        with tenant_context(self.company):
            Company.objects.filter(pk=self.company.pk).update(created_at="2026-09-10T05:00:00Z")
            s = SystemSettings.load()
            s.week_days, s.holidays = [1, 2, 3, 4, 5], []
            s.save()
            e = Employee.objects.create(full_name="Okladli", pay_system="salary", base_salary=2200000, hired_at=date(2026, 1, 5))
            PayrollAdjustment.objects.create(employee=e, month=date(2026, 9, 1), kind="deduction", amount=200000)
            PayrollAdjustment.objects.create(employee=e, month=date(2026, 9, 1), kind="advance", amount=900000)
            with mock.patch("django.utils.timezone.localdate", return_value=date(2026, 10, 9)):
                self.assertEqual(wage_expense(date(2026, 9, 1), date(2026, 9, 30)), D("2000000"))  # avans xarajat emas
                self.assertEqual(wage_expense(date(2026, 9, 1), date(2026, 9, 15)), D("1000000"))  # 11 / 22 kun
                self.assertEqual(wage_expense(date(2026, 10, 1), date(2026, 10, 31)), D("700000"))  # 7 / 22 kun
                self.assertEqual(wage_expense(date(2026, 1, 1), date(2026, 8, 31)), D("0"))  # tizimgacha
                self.assertEqual(wage_expense(date(2027, 1, 1), date(2027, 1, 31)), D("0"))

    def test_manual_and_cancelled_costs_are_not_lost(self):
        """Buyurtmasiz T- topshiriq va bekor qilingan buyurtma xarajatlari ham foydadan ayiriladi."""
        po = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "50"}}, format="json").json()["id"]
        self._produce(po)
        self.assertEqual(self._pnl()["net"], D("-2020000"))
        o = self._order(crew=False)
        r = self.api.post(f"/api/production/orders/{po}/link/", {"order": o["id"]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._pnl()["net"], D("0"))  # buyurtma tannarxiga o'tdi, sotilganda hisoblanadi
        self._expense(100000, order_id=o["id"])
        self.assertEqual(self._pnl()["net"], D("0"))
        with tenant_context(self.company):
            Order.objects.filter(pk=o["id"]).update(status="cancelled")
        self.assertEqual(self._pnl()["net"], D("-2120000"))

    def _set_price(self, price, name=None):
        from apps.warehouse.services import production_service

        with tenant_context(self.company):
            svc = Material.objects.get(name=name) if name else production_service()
            svc.purchase_price = price
            svc.save()
        return svc

    def _costing(self, o):
        return self.api.get(f"/api/orders/{o['id']}/costing/").json()

    def test_service_cost_from_works_and_crew(self):
        """Xizmat tannarxi ish jarayonlari + qo'shimcha xizmatlar + montajdan (kirim narxidan emas); hisobotlarda ham shunday."""
        from apps.core.models import CustomField
        from apps.hr.models import PieceworkEntry
        from apps.production.models import TechProcess, TechProcessStage

        self._set_price(100000)  # ish jarayoni bor joyda ta'sir qilmaydi
        with tenant_context(self.company):
            proc = TechProcess.objects.create(name="PVX jarayoni")
            TechProcessStage.objects.create(process=proc, operation=self.op_cut)
            CustomField.objects.filter(key="pvx").update(process=proc)
        o = self._order()
        # boshlanmagan: texjarayon bo'yicha reja 50 × 40 000 + montaj 50 × 10 000
        c = self._costing(o)
        self.assertEqual((D(c["cost"]), D(c["summary"]["service_total"]), D(c["total"]["UZS"])), (D("2500000"),) * 3)
        self.assertEqual([(w["work"], w["operation"], D(w["planned"]), w["started"]) for w in c["works"]],
                         [("ПВХ", "Oyna kesish", D("2000000"), False)])
        self.assertEqual([(x["name"], x["people"], D(x["amount"]), x["pending"]) for x in c["crews"]],
                         [("Montaj komandasi", ["Montajchi"], D("500000"), True)])
        with tenant_context(self.company):
            self.assertFalse(PieceworkEntry.objects.exists())  # haq hali yozilmagan
        # zayavka berildi, 30 tasi boshlandi, 10 tasi bajarildi — jami o'zgarmaydi: 10 haqiqiy + 20 reja + 20 boshlanmagan
        po = self.api.post(f"/api/orders/{o['id']}/send_to_production/").json()["production_order"]
        self.assertEqual(D(self._costing(o)["cost"]), D("2500000"))
        item = self.api.get(f"/api/production/orders/{po}/").json()["items"][0]["id"]
        start = lambda qty: self.api.post(f"/api/production/orders/{po}/start/", {"items": [  # noqa: E731
            {"item": item, "qty": qty, "stages": [{"operation": self.op_cut.id, "qty": qty}]}]}, format="json").json()["jobs"][0]
        with tenant_context(self.company):
            t1 = ProductionTask.objects.get(job_id=start("30"))
        done = lambda t, qty: self.assertEqual(self.api.post(  # noqa: E731
            f"/api/production/tasks/{t.id}/complete/", {"qty": qty}, format="json").status_code, 200)
        done(t1, "10")
        c = self._costing(o)
        self.assertEqual((D(c["cost"]), D(c["summary"]["labor"])), (D("2500000"), D("400000")))
        self.assertEqual([(D(w["fact"]), D(w["planned"]), w["started"]) for w in c["works"]],
                         [(D("400000"), D("800000"), True), (D("0"), D("800000"), False)])
        # qo'shimcha ish: smetaga xizmat va bosqichga qo'shimcha miqdor — summaga o'zi qo'shiladi
        r = self.api.post("/api/orders/estimate-services/", {"estimate": c["estimate"]["id"], "operation": self.op_mount.id,
                                                             "qty": "1", "rate": "300000", "currency": "UZS"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        r = self.api.post(f"/api/production/jobs/{t1.job_id}/edit/", {"stages": [{"id": t1.id, "plan_qty": "35"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(D(self._costing(o)["cost"]), D("3000000"))
        # montaj olib tashlansa — ko'rinmaydi va qo'shilmaydi; qayta tanlansa — qo'shiladi
        url = f"/api/orders/{o['id']}/"
        self.api.patch(url, {"extra": {"montaj": []}}, format="json")
        c = self._costing(o)
        self.assertEqual((D(c["cost"]), c["crews"]), (D("2500000"), []))
        self.api.patch(url, {"extra": {"montaj": [self.montajchi.id, self.usta.id]}}, format="json")
        self.assertEqual(D(self._costing(o)["cost"]), D("3000000"))
        done(t1, "25")
        with tenant_context(self.company):
            t2 = ProductionTask.objects.get(job_id=start("20"))
        done(t2, "20")
        sale = self._sell(o)  # haqiqiy: 35 + 20 = 55 × 40 000 + xizmat 300 000 + montaj 500 000 (endi yozildi)
        self._check("10000000", "3000000", o, sale)
        c = self._costing(o)
        self.assertEqual([(x["name"], sorted(x["people"]), D(x["amount"]), x["pending"]) for x in c["crews"]],
                         [("Montaj komandasi", ["Montajchi", "Usta"], D("500000"), False)])
        with tenant_context(self.company):
            self.assertEqual(sum(p.amount for p in PieceworkEntry.objects.filter(order_id=o["id"])), D("500000"))
        self._set_price(500000)
        self._check("10000000", "3000000", o, sale)

    def test_trade_cost_is_products_own_cost(self):
        """Savdo tannarxi tovarniki: xizmat = kv × kirim narxi, material = ombor tannarxi; ish haqi va montaj buyurtma foydasida."""
        self._set_price(90000)
        o = self._order()
        po = self.api.post(f"/api/orders/{o['id']}/send_to_production/").json()["production_order"]
        self._produce(po)
        self._expense(200000, order_id=o["id"])
        sale = self._sell(o)
        period = {"date_from": str(T), "date_to": str(T)}

        def trade():
            t = self.api.get("/api/sales/profitability/", period).json()
            return {r["name"]: (D(r["cost"]), D(r["cost_unit"])) for r in t["rows"]}, D(t["totals"]["profit"]), t["no_cost"]

        rows = {"Ishlab chiqarish xizmati": (D("4500000"), D("90000")), "Oyna": (D("20000"), D("1000"))}
        self.assertEqual(trade(), (rows, D("5480000"), []))
        s = self.api.get(f"/api/sales/{sale['id']}/").json()
        self.assertEqual({i["name"]: D(i["cost_amount"]) for i in s["items"]},
                         {"Ishlab chiqarish xizmati": D("4500000"), "Oyna": D("20000")})
        # buyurtma foydasi, dashboard, sof foyda — haqiqiy: material 20 000 + ish haqi 2 000 000 + montaj 500 000 + xarajat 200 000
        self._check("10000000", "2720000", o, sale)
        self.assertEqual(self._pnl()["net"], D("7280000"))
        dash = self.api.get("/api/dashboard/director/", period).json()
        top = {x["name"]: D(x["profit"]["UZS"]) for x in dash["top_products"]}
        self.assertEqual(top["Ishlab chiqarish xizmati"], D("9980000") - D("4500000"))
        # narx keyin o'zgarsa — eski sotuv o'zgarmaydi; qayta o'tkazilsa yangi narx; narxsiz bo'lsa ogohlantiradi
        self._set_price(120000)
        self.assertEqual(trade()[0], rows)
        for price, cost, missing in ((120000, "6000000", []), (0, "0", ["Ishlab chiqarish xizmati"])):
            self._set_price(price)
            self.api.post(f"/api/sales/{sale['id']}/unpost/")
            self.assertEqual(self.api.post(f"/api/sales/{sale['id']}/complete/").status_code, 200)
            got = trade()
            self.assertEqual((got[0]["Ishlab chiqarish xizmati"][0], got[2]), (D(cost), missing))
            self._check("10000000", "2720000", o, sale)

    def test_unknown_process_and_missing_tariff_are_reported(self):
        """Texjarayoni noma'lum ish aytiladi; tarif kiritilmagan montaj 0 bilan ko'rinadi; USD buyurtmada kurs bilan."""
        from apps.core.models import FieldTariff

        o = self._order()
        c = self._costing(o)
        self.assertEqual((c["works"], c["not_planned"], D(c["cost"])), ([], ["ПВХ: 50 m²"], D("500000")))
        with tenant_context(self.company):
            Order.objects.filter(pk=o["id"]).update(currency="USD", amount=10000)
        self.assertEqual(D(self._costing(o)["cost"]), D("40"))  # 500 000 / 12 500
        with tenant_context(self.company):
            FieldTariff.objects.update(is_active=False)
        c = self._costing(o)
        self.assertEqual((D(c["cost"]), D(c["crews"][0]["rate"]), c["crews"][0]["people"]), (D("0"), D("0"), ["Montajchi"]))

    def test_service_price_used_only_without_works(self):
        """Ish jarayoni ham, montaj ham yo'q: jami kv × kirim narxi; sotuvdan keyin narx o'zgarsa — foyda o'zgarmaydi."""
        o = self._order(crew=False)
        sale = self._sell(o)
        self._check("10000000", "0", o, sale)
        self._set_price(100000)
        self._check("10000000", "5000000", o, sale)
        for price in (150000, 0):
            self._set_price(price)
            self._check("10000000", "5000000", o, sale)
        # keyin montaj qo'shilsa — haqiqiy ish haqi olinadi
        self.api.patch(f"/api/orders/{o['id']}/", {"extra": {"montaj": [self.montajchi.id]}}, format="json")
        self._check("10000000", "500000", o, sale)

    def _source(self, value, user=None):
        api = self.api
        if user is not None:
            api = APIClient()
            api.force_authenticate(user)
        return api.patch("/api/core/settings/", {"production_price_source": value}, format="json")

    def test_production_price_source_setting(self):
        """Sozlama: material summasi tannarxda yoki sotuv narxida; sof foyda o'zgarmaydi, faqat taqsimoti o'zgaradi."""
        from apps.warehouse.models import PriceType, ProductPrice

        self._set_price(100000)
        with tenant_context(self.company):
            role = Role.objects.create(code="admin9", name="Admin 9", permissions={"settings": {"view": True, "edit": True}})
            admin = User.objects.create_user(username="admin9", password="Parol12345!", company=self.company, role=role)
            pt = PriceType.objects.get(is_default=True)
            ProductPrice.objects.create(product=self.oyna, price_type=pt, price=3000)
            plain = Material.objects.create(name="Narxsiz", type="goods", unit="pcs", currency="UZS", purchase_price=70000)
        # faqat egasi o'zgartiradi; boshqa sozlamani administrator ham saqlay oladi
        self.assertEqual(self._source("sale", admin).status_code, 400)
        self.assertEqual(self._source("cost", admin).status_code, 200)
        self.assertEqual(self._source("noto'g'ri").status_code, 400)
        o = self._order(crew=False)
        est = self.api.get(f"/api/orders/{o['id']}/costing/").json()["estimate"]["id"]

        def add(mat, qty):
            r = self.api.post("/api/orders/estimate-materials/", {"estimate": est, "material": mat.id, "qty": qty, "waste_pct": 0}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
            return r.json()

        def costing():
            return self.api.get(f"/api/orders/{o['id']}/costing/").json()

        row = add(self.oyna, "10")
        self.assertEqual((D(row["price"]), row["price_basis"]), (D("1000"), "cost"))
        row2 = add(plain, "1")  # omborga kirim bo'lmagan — xarid narxi (0 emas)
        self.assertEqual((D(row2["price"]), row2["price_basis"]), (D("70000"), "cost"))
        c = costing()
        self.assertEqual((D(c["summary"]["materials"]), D(c["summary"]["markup"]), D(c["cost"])), (D("80000"), D("0"), D("5080000")))
        # sotuv narxiga o'tildi: eski qatorlar o'zi o'zgarmaydi, "Narxlarni yangilash" bilan o'tadi
        r = self._source("sale")
        self.assertEqual((r.status_code, r.json()["production_price_source"], r.json()["can_set_price_source"]), (200, "sale", True))
        self.assertEqual(D(costing()["summary"]["materials"]), D("80000"))
        r = self.api.post(f"/api/orders/{o['id']}/refresh_prices/").json()
        self.assertEqual((r["updated"], r["missing"]), (1, ["Narxsiz"]))
        c = costing()
        self.assertEqual((D(c["summary"]["materials"]), D(c["summary"]["markup"]), D(c["cost"]), D(c["profit"])),
                         (D("100000"), D("20000"), D("5080000"), D("4920000")))
        self.assertEqual(D(c["total"]["UZS"]), D("5080000"))
        # qo'lda kiritilgan narx — sotuv narxi, foyda baribir tannarxdan
        self.api.patch(f"/api/orders/estimate-materials/{row['id']}/", {"price": "4000"}, format="json")
        c = costing()
        self.assertEqual((D(c["summary"]["materials"]), D(c["summary"]["markup"]), D(c["cost"])), (D("110000"), D("30000"), D("5080000")))
        with tenant_context(self.company):
            post_move(StockMove(type="in", material=plain, warehouse=self.wh, qty=5, price=70000))
        # sotuvda: material sotuv narxida, xizmat = qolgani, jami = shartnoma
        pre = self.api.get(f"/api/orders/{o['id']}/sale_preset/").json()
        prices = {m["name"]: D(m["price"]) for m in pre["materials"]}
        self.assertEqual((prices, pre["price_source"], pre["no_sale_price"]), ({"Oyna": D("4000"), "Narxsiz": D("70000")}, "sale", ["Narxsiz"]))
        sale = self._sell(o)
        self.assertEqual(D(sale["total"]), D("10000000"))
        self._check("10000000", "5080000", o, sale)
        rows = self.api.get("/api/sales/profitability/", {"date_from": str(T), "date_to": str(T), "by": "product"}).json()["rows"]
        profit = {x["name"]: D(x["profit"]) for x in rows}
        self.assertEqual(profit, {"Oyna": D("30000"), "Narxsiz": D("0"), "Ishlab chiqarish xizmati": D("4890000")})
        self.assertEqual(self.api.post(f"/api/orders/{o['id']}/refresh_prices/").status_code, 400)
        # sozlama qaytarilsa — sotilganining foydasi o'zgarmaydi
        self._source("cost")
        self._check("10000000", "5080000", o, sale)
        o2 = self._order(crew=False)
        est = self.api.get(f"/api/orders/{o2['id']}/costing/").json()["estimate"]["id"]
        self.assertEqual(add(self.oyna, "1")["price_basis"], "cost")

    def test_price_source_client_price_and_task(self):
        """Sotuv narxi: mijozning narx turi ustun; qo'shimcha material va T- topshiriq ham shu narxda, foyda tannarxda."""
        from apps.warehouse.models import PriceType, ProductPrice

        self._source("sale")
        with tenant_context(self.company):
            usd = PriceType.objects.create(name="Diler USD", currency="USD")
            ProductPrice.objects.create(product=self.oyna, price_type=PriceType.objects.get(is_default=True), price=3000)
            ProductPrice.objects.create(product=self.oyna, price_type=usd, price=1)
        po = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "50"}}, format="json").json()["id"]
        self._produce(po)  # 20 dona oyna
        c = self.api.get(f"/api/production/orders/{po}/cost/").json()
        self.assertEqual((D(c["materials_total"]), D(c["materials_cost"]), c["price_source"]), (D("60000"), D("20000"), "sale"))
        self.assertEqual(self._pnl()["net"], D("-2020000"))  # foyda-zarar haqiqiy tannarxda
        with tenant_context(self.company):
            self.client_obj.price_type = usd
            self.client_obj.save()
        o = self._order(crew=False)
        self.assertEqual(self.api.post(f"/api/production/orders/{po}/link/", {"order": o["id"]}, format="json").status_code, 200)
        c = self.api.get(f"/api/orders/{o['id']}/costing/").json()
        self.assertEqual((D(c["summary"]["materials"]), D(c["summary"]["markup"]), D(c["cost"])),
                         (D("250000"), D("230000"), D("2020000")))  # 20 × 1 USD × 12 500
        sale = self._sell(o)
        self._check("10000000", "2020000", o, sale)

    def test_other_services_and_direct_sale(self):
        """Boshqa xizmat o'z kirim narxida; buyurtmasiz sotuvda ham miqdor × kirim narxi; kv'siz buyurtmada haqiqiy xarajat."""
        svc = self._set_price(100000)
        with tenant_context(self.company):
            dost = Material.objects.create(name="Dostavka", type="service", unit="pcs", currency="UZS", purchase_price=70000)
        o = self._order(crew=False, items=[{"product": dost.id, "qty": "2", "price": "90000"}])
        self.assertEqual(D(self.api.get(f"/api/orders/{o['id']}/costing/").json()["cost"]), D("5140000"))
        sale = self._sell(o)
        self._check("10000000", "5140000", o, sale)
        costs = {i["name"]: D(i["cost_amount"]) for i in self.api.get(f"/api/sales/{sale['id']}/").json()["items"]}
        self.assertEqual(costs, {"Dostavka": D("140000"), "Ishlab chiqarish xizmati": D("5000000")})
        r = self.api.post("/api/sales/", {"client": self.client_obj.id, "currency": "UZS", "date": str(T), "warehouse": self.wh.id,
                                          "items": [{"product": svc.id, "qty": "2", "price": "300000"}]}, format="json")
        self.assertEqual(self.api.post(f"/api/sales/{r.json()['id']}/complete/").status_code, 200)
        self._check("10600000", "5340000")
        self._set_price(1)
        self._check("10600000", "5340000")
        o2 = self._order(kv="0", crew=False)
        self._expense(30000, order_id=o2["id"])
        sale2 = self._sell(o2)
        # xarajat savdo tannarxida ko'rinmaydi (1 xizmat × kirim narxi 1), buyurtma foydasida — bor
        self.assertEqual(D(self.api.get(f"/api/sales/{sale2['id']}/").json()["cost"]), D("1"))
        self.assertEqual(D(self._costing(o2)["cost"]), D("30000"))


class NegativeStockCostTests(Base):
    """Minusga chiqqan tovar keyingi kirim narxida baholanadi: o'rtacha narx buzilmaydi, sotuv foydasi yangilanadi."""

    def setUp(self):
        super().setUp()
        from apps.core.models import SystemSettings

        s = SystemSettings.load()
        s.allow_negative_stock = True
        s.save()
        self.p = Material.objects.create(name="Termo 100", type="goods", unit="pcs", currency="UZS", purchase_price=70000)
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _negative(self, on):
        from apps.core.models import SystemSettings

        with tenant_context(self.company):
            SystemSettings.objects.update(allow_negative_stock=on)

    def _sale(self, qty, price=100000):
        r = self.api.post("/api/sales/", {"client": self.client_obj.id, "currency": "UZS", "date": str(T), "warehouse": self.wh.id,
                                          "items": [{"product": self.p.id, "qty": str(qty), "price": str(price)}]}, format="json")
        sid = r.json()["id"]
        r = self.api.post(f"/api/sales/{sid}/complete/")
        self.assertEqual(r.status_code, 200, r.content)
        return sid

    def _supply(self, qty, price):
        r = self.api.post("/api/warehouse/docs/?type=supply", {
            "type": "supply", "warehouse": self.wh.id, "currency": "UZS", "date": str(T), "counterparty": self.client_obj.id,
            "posted": True, "items": [{"material": self.p.id, "qty": str(qty), "price": str(price)}]}, format="json")
        self.assertIn(r.status_code, (200, 201), r.content)
        return r.json()["id"]

    def _unpost(self, doc_id):
        from apps.warehouse.documents import unpost_doc
        from apps.warehouse.models import StockDoc

        with tenant_context(self.company):
            unpost_doc(StockDoc.objects.get(pk=doc_id))

    def _repost(self, doc_id):
        from apps.warehouse.documents import post_doc
        from apps.warehouse.models import StockDoc

        with tenant_context(self.company):
            post_doc(StockDoc.objects.get(pk=doc_id))

    def _stock(self):
        from apps.warehouse.models import Stock

        with tenant_context(self.company):
            s = Stock.objects.get(material=self.p, warehouse=self.wh)
            return s.qty, s.avg_cost

    def _cost(self, sid):
        return D(self.api.get(f"/api/sales/{sid}/").json()["cost"])

    def test_receipt_covers_shortage(self):
        sid = self._sale(50)
        self.assertEqual((self._cost(sid), self._stock()[0]), (D("3500000"), D("-50")))
        self._negative(False)
        doc = self._supply(60, 80000)
        self.assertEqual(self._stock(), (D("10"), D("80000")))  # oldin 480 000 chiqardi
        self.assertEqual(self._cost(sid), D("4000000"))
        t = self.api.get("/api/sales/profitability/", {"date_from": str(T), "date_to": str(T)}).json()["totals"]
        self.assertEqual(D(t["profit"]), D("1000000"))
        # kirimni bekor qilish (minusga ruxsat o'chiq bo'lsa ham — avvalgi holatga) va qayta o'tkazish
        for _ in range(2):
            self._unpost(doc)
            self.assertEqual((self._cost(sid), self._stock()[0]), (D("3500000"), D("-50")))
            self._repost(doc)
            self.assertEqual((self._cost(sid), self._stock()), (D("4000000"), (D("10"), D("80000"))))
        self._supply(10, 100000)
        self.assertEqual(self._stock(), (D("20"), D("90000")))  # oddiy o'rtacha
        self.assertEqual(self._cost(sid), D("4000000"))

    def test_partial_receipts_and_mixed_stock(self):
        self._supply(30, 60000)
        a = self._sale(50)  # 30 — 60 000 dan, 20 — minusga
        b = self._sale(10)  # yana 10 minus
        self.assertEqual((self._cost(a), self._cost(b), self._stock()[0]), (D("3000000"), D("600000"), D("-30")))
        first = self._supply(25, 90000)  # avval a ning 20 tasi, keyin b ning 5 tasi
        self.assertEqual((self._cost(a), self._cost(b)), (D("3600000"), D("750000")))
        self._supply(5, 100000)  # b ning qolgan 5 tasi
        self.assertEqual((self._cost(a), self._cost(b), self._stock()[0]), (D("3600000"), D("950000"), D("0")))
        self._supply(4, 50000)
        self.assertEqual(self._stock(), (D("4"), D("50000")))
        self.assertGreater(first, 0)

    def test_order_material_in_minus_updates_order_profit(self):
        """Ishlab chiqarishga minusga berilgan material: kirimdan keyin buyurtma va sotuv tannarxi yangilanadi."""
        from apps.core.models import CustomField

        with tenant_context(self.company):
            CustomField.objects.create(entity="order", key="field", name="Шартнома суммаси", type="number", main=True)
        r = self.api.post("/api/orders/", {"client": self.client_obj.id, "currency": "UZS", "plan_date": str(T),
                                           "extra": {"field": "10000000"}}, format="json")
        oid = r.json()["id"]
        with tenant_context(self.company):
            post_move(StockMove(type="out", material=self.p, warehouse=self.wh, qty=50, order_id=oid), allow_negative=True)
        pre = self.api.get(f"/api/orders/{oid}/sale_preset/").json()
        items = [{"product": m["product"], "qty": m["qty"], "price": m["price"]} for m in pre["materials"]]
        items.append({"product": pre["service"]["product"], "qty": "1", "price": pre["service"]["price"]})
        r = self.api.post("/api/sales/from_order/", {"order": oid, "warehouse": self.wh.id, "items": items}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        sid = r.json()["id"]
        self.assertEqual(self._cost(sid), D("3500000"))
        self._supply(50, 90000)
        self.assertEqual(self._cost(sid), D("4500000"))
        costs = [D(i["cost_amount"]) for i in self.api.get(f"/api/sales/{sid}/").json()["items"]]
        self.assertEqual(costs, [D("4500000"), D("0")])
        self.assertEqual(D(self.api.get(f"/api/orders/{oid}/costing/").json()["profit"]), D("5500000"))
        # sotuv bekor (belgi olindi) va qayta o'tkazildi — tannarx saqlanadi
        self.api.post(f"/api/sales/{sid}/unpost/")
        self.assertEqual(self.api.post(f"/api/sales/{sid}/complete/").status_code, 200)
        self.assertEqual((self._cost(sid), self._stock()[0]), (D("4500000"), D("0")))


class OrdersProfitTests(Base):
    """Buyurtmalar foydasi: Smetadagi hisob, sotilgan / kutilayotgan, filtrlar, huquq, valyuta."""

    def test_report(self):
        Order.objects.all().delete()
        acc = Account.objects.create(name="Kassa 3", currency="UZS", opening_balance=0)
        cat, _ = ExpenseCategory.objects.get_or_create(name="Transport", defaults={"affects_profit": True})
        other = Counterparty.objects.create(name="Boshqa mijoz")
        mk = lambda **kw: Order.objects.create(**{"client": self.client_obj, "currency": "UZS", "plan_date": T, "date": T, **kw})  # noqa: E731
        open_, loss = mk(amount=1000000), mk(amount=50000, client=other)
        usd = mk(amount=100, currency="USD")
        old = mk(amount=700000, date=T - timedelta(days=400))
        mk(amount=999, status="cancelled")
        for o in (open_, loss):
            Transaction.objects.create(account=acc, kind="expense", category=cat, amount=200000, order=o, date=T)
        sale = sales.sale_from_order(old, self.owner)[0]
        role = Role.objects.create(code="s10", name="S10", permissions={"orders": {"view": True, "scope": "own"},
                                                                         "profit": {"view": True}})
        seller = User.objects.create_user(username="s10", password="Parol12345!", company=self.company, role=role)
        blind = User.objects.create_user(username="s11", password="Parol12345!", company=self.company,
                                         role=Role.objects.create(code="s11", name="S11", permissions={"sales": {"view": True}}))
        loss.manager = seller
        loss.save()
        scope = seller.scope("orders")
        set_context(None, None)

        def rep(user=None, **kw):
            api = APIClient()
            api.force_authenticate(user or self.owner)
            r = api.get("/api/orders/profit/", {"date_from": str(T), "date_to": str(T), "currency": "UZS", **kw})
            self.assertEqual(r.status_code, 200, r.content)
            return r.json()

        ids = lambda d: {x["id"] for x in d["rows"]}  # noqa: E731
        d = rep()
        self.assertEqual(ids(d), {open_.id, loss.id, usd.id})  # eski buyurtma hali sotilmagan — davrda emas
        row = next(x for x in d["rows"] if x["id"] == open_.id)
        self.assertEqual((D(row["amount"]), D(row["base_cost"]), D(row["expenses"]), D(row["profit"]), row["sold"], row["margin_pct"]),
                         (D("1000000"), D("0"), D("200000"), D("800000"), False, "80.0"))
        t = d["totals"]["all"]
        self.assertEqual((t["count"], D(t["amount"]), D(t["expenses"]), D(t["profit"])),
                         (3, D("2300000"), D("400000"), D("1900000")))  # 100 USD = 1 250 000
        with tenant_context(self.company):
            sales.complete_sale(sale)
        d = rep()
        self.assertEqual(ids(d), {open_.id, loss.id, usd.id, old.id})  # sotilgan kuni bo'yicha
        self.assertEqual((ids(rep(state="sold")), ids(rep(state="open"))), ({old.id}, {open_.id, loss.id, usd.id}))
        self.assertEqual((d["totals"]["sold"]["count"], D(d["totals"]["sold"]["profit"])), (1, D("700000")))
        self.assertEqual(ids(rep(losses="1")), {loss.id})
        self.assertEqual((ids(rep(search="boshqa")), ids(rep(search=f"№{open_.number}")), ids(rep(search="x;--"))),
                         ({loss.id}, {open_.id}, set()))
        self.assertEqual(ids(rep(client=other.id)), {loss.id})
        if scope == "own":
            self.assertEqual(ids(rep(seller)), {loss.id})
        api = APIClient()
        api.force_authenticate(blind)
        self.assertEqual(api.get("/api/orders/profit/").status_code, 403)
        api.force_authenticate(self.owner)
        self.assertEqual(api.get("/api/orders/profit/", {"date_from": "xato"}).status_code, 400)


class CrewTariffTests(Base):
    """Montaj komandasi: saqlanadi, sotilganda umumiy summa (kv × tarif) komandaga teng taqsimlanadi."""

    def setUp(self):
        super().setUp()
        from apps.core.models import CustomField
        from apps.hr.models import Employee

        CustomField.objects.create(entity="order", key="field", name="Шартнома суммаси", type="number", main=True)
        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", production=True)
        self.crew = CustomField.objects.create(entity="order", key="montaj", name="Montaj komandasi", type="employees", main=True)
        self.emps = [Employee.objects.create(full_name=f"Montajchi {i}", pay_system=p).id
                     for i, p in enumerate(("piece", "salary", "piece"))]
        other, _ = register_company(company_name="Boshqa3", full_name="B", phone="9", username="boshqa3", password="Parol12345!")
        with tenant_context(other):
            self.foreign = Employee.objects.create(full_name="Begona").id
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _order(self, montaj, kv="50"):
        r = self.api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T),
                                           "extra": {"field": "10000000", "pvx": kv, "montaj": montaj}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _sell(self, o):
        pre = self.api.get(f"/api/orders/{o['id']}/sale_preset/").json()["service"]
        r = self.api.post("/api/sales/from_order/", {"order": o["id"], "warehouse": self.wh.id, "items": [
            {"product": pre["product"], "qty": pre["qty"], "price": pre["price"]}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _pay(self, o):
        from apps.hr.models import PieceworkEntry

        with tenant_context(self.company):
            return {p.employee_id: p.amount for p in PieceworkEntry.objects.filter(order_id=o["id"])}

    def _tariff(self, rate="10000"):
        r = self.api.post("/api/core/field-tariffs/", {"field": self.crew.id, "rate": rate, "is_active": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_crew_saved_as_list_and_total_is_split(self):
        from apps.hr.services import payroll

        self._tariff()
        a, b, c = self.emps
        o = self._order([a, b, b, c, None, self.foreign])
        self.assertEqual(self.api.get(f"/api/orders/{o['id']}/").json()["extra"]["montaj"], [a, b, c])
        self.assertEqual(self._pay(o), {})  # sotilmaguncha haq yozilmaydi
        sale = self._sell(o)
        # 50 kv × 10 000 = 500 000 → 3 kishiga, yig'indisi aniq 500 000
        self.assertEqual(self._pay(o), {a: D("166666.67"), b: D("166666.67"), c: D("166666.66")})
        with tenant_context(self.company):
            rows = {r["employee"]: D(r["accrued"]) for r in payroll(T.replace(day=1))["rows"]}
        self.assertEqual((rows[a], rows[b]), (D("166666.67"), D("166666.67")))  # ishbayga ham, okladliga ham
        url = f"/api/orders/{o['id']}/"
        # sotuvdan keyin komanda o'zgardi — qayta taqsimlanadi (takror yozilmaydi)
        self.api.patch(url, {"extra": {"montaj": [a, b]}}, format="json")
        self.assertEqual(self._pay(o), {a: D("250000"), b: D("250000")})
        self.api.patch(url, {"note": "x", "extra": {"montaj": [b, a]}}, format="json")
        self.assertEqual(self._pay(o), {a: D("250000"), b: D("250000")})
        self.api.patch(url, {"extra": {"pvx": "100"}}, format="json")
        self.assertEqual(self._pay(o), {a: D("500000"), b: D("500000")})
        self.api.patch(url, {"extra": {"montaj": []}}, format="json")
        self.assertEqual(self._pay(o), {})
        self.api.patch(url, {"extra": {"montaj": [c]}}, format="json")
        self.assertEqual(self._pay(o), {c: D("1000000")})
        self.assertEqual(self.api.post(f"/api/sales/{sale['id']}/cancel/").status_code, 200)
        self.assertEqual(self._pay(o), {})

    def test_payroll_breakdown(self):
        """Vedomost: bajarilgan ish nimalardan yig'ilgani — jami vedomostdagi summaga teng; montaj qanday bo'lingani ko'rinadi."""
        from apps.hr.models import Employee, PieceworkEntry

        self._tariff()
        a, b, c = self.emps
        o = self._order([a, b, c])
        self._sell(o)
        with tenant_context(self.company):
            emp = Employee.objects.get(pk=a)
            self.op_cut.piece_rate = 40000
            self.op_cut.save()
            self.op_cut.employees.set([emp])
        po = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "30"}, "client": self.client_obj.id}, format="json").json()
        r = self.api.post(f"/api/production/orders/{po['id']}/start/", {"items": [{"item": po["items"][0]["id"], "qty": "30",
                          "stages": [{"operation": self.op_cut.id, "qty": "30"}]}]}, format="json")
        with tenant_context(self.company):
            task = ProductionTask.objects.get(job_id=r.json()["jobs"][0])
        for q in ("10", "20"):
            self.assertEqual(self.api.post(f"/api/production/tasks/{task.id}/complete/", {"qty": q}, format="json").status_code, 200)
        with tenant_context(self.company):
            PieceworkEntry.objects.create(employee=emp, date=T, qty=1, rate=5000)
            PieceworkEntry.objects.create(employee=emp, date=T - timedelta(days=40), qty=1, rate=999)  # boshqa oy
        url, month = "/api/hr/payroll/works/", str(T.replace(day=1))
        d = self.api.get(url, {"employee": a, "month": month}).json()
        row = next(x for x in self.api.get("/api/hr/payroll/", {"month": month}).json()["rows"] if x["employee"] == a)
        self.assertEqual((D(d["total"]), D(row["piece"])), (D("1371666.67"), D("1371666.67")))
        self.assertEqual(sum(D(x["amount"]) for x in d["rows"]), D(d["total"]))
        self.assertEqual([(g["kind"], g["name"], g["count"], D(g["qty"]), D(g["amount"])) for g in d["groups"]],
                         [("task", "Oyna kesish", 2, D("30"), D("1200000")), ("tariff", "Montaj komandasi", 1, D("16.667"), D("166666.67")),
                          ("other", "Boshqa ish", 1, D("1"), D("5000"))])
        work = next(x for x in d["rows"] if x["kind"] == "task")
        self.assertEqual((work["code"], work["client"], work["work"], work["order"], work["job"]),
                         ("T-1", self.client_obj.name, "ПВХ", None, task.job_id))
        crew = next(x for x in d["rows"] if x["kind"] == "tariff")
        self.assertEqual((crew["order"], crew["code"], crew["team"]),
                         (o["id"], f"№{o['number']}", {"people": 3, "qty": "50", "amount": "500000.00"}))
        # topshiriq buyurtmaga bog'lansa — buyurtma raqami bilan
        self.assertEqual(self.api.get(url, {"employee": "x"}).status_code, 400)
        self.assertEqual(self.api.get(url, {"employee": a, "month": "xato"}).status_code, 400)
        self.assertEqual(self.api.get(url, {"employee": self.foreign}).status_code, 400)
        with tenant_context(self.company):
            role = Role.objects.create(code="nohr", name="NoHR", permissions={"orders": {"view": True}})
            u = User.objects.create_user(username="nohr", password="Parol12345!", company=self.company, role=role)
        api = APIClient()
        api.force_authenticate(u)
        self.assertEqual(api.get(url, {"employee": a}).status_code, 403)

    def test_text_values_and_late_tariff(self):
        """Matn bo'lib saqlangan eski qiymat o'qiladi; tarif sotuvdan keyin kiritilsa ham haq yoziladi."""
        from apps.core.custom_fields import employee_ids
        from apps.orders.models import Order

        self.assertEqual(employee_ids("[None, 15]"), [15])
        self.assertEqual(employee_ids(["15", 15, None, True, 7]), [15, 7])
        self.assertEqual((employee_ids(None), employee_ids(""), employee_ids(4)), ([], [], [4]))
        a, b, _ = self.emps
        o, o2 = self._order([a]), self._order([a])
        with tenant_context(self.company):
            for x, text in ((o, f"[None, {a}]"), (o2, f"[{a}]")):
                row = Order.objects.get(pk=x["id"])
                row.extra = {**row.extra, "montaj": text}
                row.save()
        self._sell(o)
        self.assertEqual(self._pay(o), {})  # tarif yo'q
        t = self._tariff("0")
        self.assertEqual(self._pay(o), {})
        self.api.patch(f"/api/core/field-tariffs/{t['id']}/", {"rate": "8000"}, format="json")
        self.assertEqual(self._pay(o), {a: D("400000")})
        # tarif narxi keyin o'zgarsa — yozilgan haq o'zgarmaydi, yangi sotuvlar yangi narxda
        self.api.patch(f"/api/core/field-tariffs/{t['id']}/", {"rate": "9000"}, format="json")
        self.api.patch(f"/api/orders/{o['id']}/", {"extra": {"montaj": [a, b]}}, format="json")
        self.assertEqual(self._pay(o), {a: D("200000"), b: D("200000")})
        self._sell(o2)
        self.assertEqual(self._pay(o2), {a: D("450000")})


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


class ContractAmountTests(Base):
    """Buyurtma summasi, qarz va balans — shartnoma summasidan (pozitsiya bo'lsa ham)."""

    def setUp(self):
        super().setUp()
        from apps.core.models import CustomField

        CustomField.objects.create(entity="order", key="field", name="Шартнома суммаси", type="number", main=True)
        CustomField.objects.create(entity="order", key="num", name="Шартнома рақами", type="number")
        CustomField.objects.create(entity="order", key="pvx", name="ПВХ", type="number", main=True, production=True)
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=1000))
        set_context(None, None)
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def _create(self, extra, items=((1, 100000),), **kw):
        r = self.api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T), "extra": extra,
                          "items": [{"product": self.oyna.id, "qty": str(q), "price": str(p)} for q, p in items], **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _patch(self, o, **data):
        r = self.api.patch(f"/api/orders/{o['id']}/", data, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def test_amount_debt_balance_from_contract(self):
        def balance():
            b = self.api.get("/api/finance/settlements/balance/", {"counterparty": self.order.client_id}).json()["balance"]
            return D(b.get("UZS", "0"))

        before = balance()
        o = self._create({"field": "50000000", "num": "77", "pvx": "20"})
        self.assertEqual((D(o["amount"]), D(o["debt"])), (D("50000000"), D("50000000")))
        self.assertEqual(balance() - before, D("-50000000"))
        o = self._patch(o, extra={"field": "60000000"})
        self.assertEqual(D(o["amount"]), D("60000000"))
        o = self._patch(o, items=[{"product": self.oyna.id, "qty": "2", "price": "100000"}])
        self.assertEqual(D(o["debt"]), D("60000000"))
        # shartnoma summasi bo'shatilsa — 0: pozitsiyalardan hech qachon olinmaydi ("Шартнома рақами" ham summa emas)
        o = self._patch(o, extra={"field": ""})
        self.assertEqual((D(o["amount"]), D(o["debt"])), (D("0"), D("0")))
        self.assertEqual(balance(), before)
        r = self.api.post("/api/sales/from_order/", {"order": o["id"]}, format="json")
        self.assertEqual(r.status_code, 400)  # shartnoma summasisiz pozitsiya narxida sotilmaydi
        self.assertIn("shartnoma summasi", r.content.decode())
        # forma yuborgan eski / boshqa summa ham hisobga olinmaydi
        o2 = self._create({"field": "5000000"}, items=(), amount="123")
        self.assertEqual(D(o2["amount"]), D("5000000"))
        self.assertEqual(D(self._patch(o2, extra={"field": ""}, items=[], amount="5000000")["amount"]), D("0"))
        for bad in ("-5", "NaN", "1e30"):
            r = self.api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T),
                                               "extra": {"field": bad}}, format="json")
            self.assertTrue(r.status_code == 400 or D(r.json()["amount"]) == 0, (bad, r.content))

    def _sell(self, o):
        pre = self.api.get(f"/api/orders/{o['id']}/sale_preset/").json()
        items = [{"product": i["product"], "qty": i["qty"], "price": i["price"]} for i in o["items"]]
        items += [{"product": m["product"], "qty": m["qty"], "price": m["price"]} for m in pre["materials"]]
        if D(pre["service"]["price"]) > 0:
            items.append({"product": pre["service"]["product"], "qty": pre["service"]["qty"], "price": pre["service"]["price"]})
        r = self.api.post("/api/sales/from_order/", {"order": o["id"], "warehouse": self.wh.id, "items": items,
                                                     "discount": pre["discount"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_sale_total_equals_contract(self):
        from apps.warehouse.models import Stock

        # pozitsiya + material + xizmat (45 kv ga bo'linmaydigan summa) = shartnoma
        o = self._create({"field": "50000000", "pvx": "45"})
        with tenant_context(self.company):
            post_move(StockMove(type="out", material=self.oyna, warehouse=self.wh, qty=3, order_id=o["id"]))
        sale = self._sell(o)
        self.assertEqual((D(sale["total"]), D(sale["debt"])), (D("50000000"), D("50000000")))
        card = self.api.get(f"/api/orders/{o['id']}/").json()
        self.assertEqual((D(card["debt"]), D(card["sale_debt"])), (D("50000000"), D("50000000")))
        with tenant_context(self.company):  # 3 — ishlab chiqarishda, 1 — pozitsiya; bir tovar ikki qatorda
            self.assertEqual(Stock.objects.get(material=self.oyna, warehouse=self.wh).qty, D("96"))
        # pozitsiyalar shartnomadan ko'p — ortig'i chegirma
        self.assertEqual(D(self._sell(self._create({"field": "90000", "pvx": "7"}))["total"]), D("90000"))
        # tezkor sotuv (formasiz) ham shartnomaga teng
        for contract in ("250000", "90000"):
            o = self._create({"field": contract})
            r = self.api.post("/api/sales/from_order/", {"order": o["id"]}, format="json")
            self.assertEqual(D(r.json()["total"]), D(contract))

    def test_sold_order_amount_is_locked(self):
        """Sotilguncha summa o'zgaradi; sotilgach — yo'q. O'tkazish belgisi olinsa yana mumkin, qoralama ham yangilanadi."""
        o = self._create({"field": "10000000", "pvx": "45"})
        url = f"/api/orders/{o['id']}/"
        self.assertEqual(D(self._patch(o, extra={"field": "12000000"})["amount"]), D("12000000"))
        sale = self._sell(o)
        for body in ({"extra": {"field": "15000000"}}, {"extra": {"field": ""}}, {"currency": "USD"},
                     {"note": "saqlanmasin", "extra": {"field": "1"}}):
            r = self.api.patch(url, body, format="json")
            self.assertEqual(r.status_code, 400, (body, r.content))
        self.assertIn(f"№{sale['number']}", r.content.decode())
        card = self.api.get(url).json()
        self.assertEqual((D(card["amount"]), card["currency"], card["note"], card["extra"]["field"]),
                         (D("12000000"), "UZS", "", "12000000"))
        # summaga tegmaydigan o'zgarishlar (forma hamma maydonni yuboradi) saqlanadi
        r = self._patch(o, note="yangi izoh", amount="5", currency="UZS", extra={"field": "12000000.00", "pvx": "40"}, items=[])
        self.assertEqual((r["note"], D(r["amount"]), D(r["sale_debt"])), ("yangi izoh", D("12000000"), D("12000000")))
        # belgi olindi — summa yana o'zgaradi va qoralama sotuv ham shartnomaga teng bo'ladi
        for contract in ("15000000", "10000001", "90000", "13000000"):
            self.assertEqual(self.api.post(f"/api/sales/{sale['id']}/unpost/").status_code, 200)
            self.assertEqual(D(self._patch(o, extra={"field": contract})["amount"]), D(contract))
            r = self.api.post(f"/api/sales/{sale['id']}/complete/")
            self.assertEqual(r.status_code, 200, r.content)
            s = self.api.get(f"/api/sales/{sale['id']}/").json()
            self.assertEqual((D(s["total"]), D(s["debt"])), (D(contract), D(contract)))
            self.assertEqual(self.api.patch(url, {"extra": {"field": "777"}}, format="json").status_code, 400)
        # shartnoma summasi o'chirilgan qoralama o'tkazilmaydi
        self.api.post(f"/api/sales/{sale['id']}/unpost/")
        self._patch(o, extra={"field": ""})
        self.assertEqual(self.api.post(f"/api/sales/{sale['id']}/complete/").status_code, 400)

    def test_sold_lock_without_contract_field(self):
        """Shartnoma maydoni yo'q kompaniyada ham sotilgan buyurtma pozitsiyalari summasi o'zgarmaydi."""
        from apps.core.models import CustomField

        with tenant_context(self.company):
            CustomField.objects.filter(key="field").delete()
        o = self._create({}, items=((1, 100000),))
        self._sell(o)
        item = {"product": self.oyna.id, "qty": "1", "price": "100000"}
        r = self.api.patch(f"/api/orders/{o['id']}/", {"items": [{**item, "price": "90000"}]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self._patch(o, items=[item], note="ok")
        self.assertEqual((D(r["amount"]), len(r["items"]), r["note"]), (D("100000"), 1, "ok"))

    def test_field_process_is_suggested(self):
        from apps.core.models import CustomField
        from apps.production.models import TechProcess

        other, _ = register_company(company_name="Boshqa", full_name="B", phone="9", username="boshqa1", password="Parol12345!")
        with tenant_context(other):
            foreign = TechProcess.objects.create(name="Begona")
        with tenant_context(self.company):
            proc = TechProcess.objects.create(name="PVX jarayoni")
            fid = CustomField.objects.get(key="pvx").id
        set_context(None, None)
        url = f"/api/core/custom-fields/{fid}/"
        self.assertEqual(self.api.patch(url, {"process": foreign.id}, format="json").status_code, 400)
        r = self.api.patch(url, {"process": proc.id}, format="json")
        self.assertEqual((r.status_code, r.json()["process_name"]), (200, "PVX jarayoni"), r.content)
        po = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "10"}}, format="json").json()
        get = lambda: self.api.get(f"/api/production/orders/{po['id']}/").json()["items"][0]["default_process"]  # noqa: E731
        self.assertEqual(get(), proc.id)
        with tenant_context(self.company):  # o'chirilgan (faol emas) texjarayon taklif qilinmaydi
            TechProcess.objects.filter(pk=proc.id).update(is_active=False)
        self.assertIsNone(get())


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


class ManualTaskAndHolidayTests(Base):
    def test_manual_task_full_cycle(self):
        """Qo'lda topshiriq T-1: faqat maydonlar → bosqich → ishbay haq → bajarildi; raqam, tahrir va qidiruv."""
        from apps.core.models import CustomField
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.models import ProductionOrder

        for key, name, pos in (("pvx", "ПВХ", 1), ("termo", "ТЕРМО", 2)):
            CustomField.objects.create(entity="order", key=key, name=name, type="number", production=True, position=pos)
        CustomField.objects.create(entity="order", key="izoh", name="Boshqa", type="text")
        emp = Employee.objects.create(full_name="Usta", pay_system="piece")
        self.op_cut.piece_rate = 1000
        self.op_cut.save()
        self.op_cut.employees.set([emp])
        self.order.extra = {"pvx": "4"}
        self.order.save()
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=10, price=100))
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        url = "/api/production/orders/manual/"
        new = lambda fields, **kw: api.post(url, {"fields": fields, **kw}, format="json")  # noqa: E731
        for bad in ({}, {"pvx": "0"}, {"pvx": "-5"}, {"pvx": "abc"}, {"pvx": "NaN"}, {"izoh": "5"}, {"yoq": "5"}, [1]):
            self.assertEqual(new(bad).status_code, 400, bad)
        self.assertEqual(new({"pvx": "1"}, plan_date="xato").status_code, 400)
        r = new({"pvx": "10", "termo": "2,5"}, plan_date=str(T), note="Namuna", time="09:15")
        self.assertEqual(r.status_code, 201, r.content)
        po = r.json()
        self.assertEqual(po["time"], "09:15:00")
        self.assertEqual(new({"pvx": "1"}, time="25:99").status_code, 400)
        self.assertEqual((po["code"], po["client_order"], po["note"]), ("T-1", None, "Namuna"))
        self.assertEqual([(i["name"], D(i["qty"]), i["unit"]) for i in po["items"]], [("ПВХ", D("10"), "m²"), ("ТЕРМО", D("2.5"), "m²")])
        second = new({"termo": "1"}).json()
        self.assertEqual(second["code"], "T-2")
        # buyurtmadan ochilgan zayavka T- raqamini olmaydi va "manual" orqali tahrirlanmaydi
        from_order = api.post(f"/api/orders/{self.order.id}/send_to_production/").json()["production_order"]
        self.assertIsNone(api.get(f"/api/production/orders/{from_order}/").json()["manual_number"])
        self.assertEqual(api.patch(f"/api/production/orders/{from_order}/manual/", {"fields": {"pvx": "9"}}, format="json").status_code, 400)
        # boshlanmagan topshiriq tahrirlanadi, raqam saqlanadi
        r = api.patch(f"/api/production/orders/{po['id']}/manual/", {"fields": {"pvx": "12"}}, format="json")
        self.assertEqual((r.status_code, r.json()["code"], len(r.json()["items"])), (200, "T-1", 1))
        self.assertEqual(r.json()["note"], "Namuna")  # yuborilmagan maydon o'zgarmaydi
        item = r.json()["items"][0]
        r = api.post(f"/api/production/orders/{po['id']}/start/", {"items": [
            {"item": item["id"], "qty": "12", "stages": [{"operation": self.op_cut.id, "qty": "12"}]}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(api.patch(f"/api/production/orders/{po['id']}/manual/", {"fields": {"pvx": "1"}}, format="json").status_code, 400)
        jobs = lambda **q: api.get("/api/production/jobs/", q).json()  # noqa: E731
        job = jobs(search="T-1")[0]
        self.assertEqual((job["title"], job["manual_code"], job["order"]), ("T-1 · ПВХ · 12 m²", "T-1", None))
        self.assertEqual((len(jobs(search="t1")), len(jobs(search="T-2")), len(jobs(kind="manual")), len(jobs(kind="order"))), (1, 0, 1, 0))
        self.assertEqual(jobs(search="T-1", status="done"), [])
        task = api.get("/api/production/tasks/", {"active": 1}).json()[0]
        self.assertEqual(task["job_title"], "T-1 · ПВХ · 12 m²")
        extra = [{"material": self.oyna.id, "qty": "3"}]
        r = api.post(f"/api/production/tasks/{task['id']}/complete/", {"qty": "12", "extra_materials": extra}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(api.get("/api/dashboard/production/").status_code, 200)
        with tenant_context(self.company):
            pw = PieceworkEntry.objects.get(task_id=task["id"])
            self.assertEqual((pw.employee_id, pw.amount), (emp.id, D("12000.00")))
            self.assertEqual(ProductionOrder.objects.get(pk=po["id"]).status, "done")
            self.assertEqual(self.oyna.stocks.get().qty, D("7"))

    def test_holidays_reduce_month_norm(self):
        from datetime import date

        from apps.hr.models import Employee, Timesheet
        from apps.hr.services import month_norm

        wk = [1, 2, 3, 4, 5]
        yearly = [{"date": "2026-12-08", "name": "Konstitutsiya kuni", "yearly": True}]
        self.assertEqual(month_norm(date(2026, 12, 1), wk, []), 23)
        self.assertEqual(month_norm(date(2026, 12, 1), wk, yearly), 22)
        self.assertEqual(month_norm(date(2027, 12, 1), wk, yearly), month_norm(date(2027, 12, 1), wk, []) - 1)
        once = [{"date": "2026-12-09", "name": "x", "yearly": False}, {"date": "2026-12-06", "name": "yakshanba", "yearly": False}]
        self.assertEqual(month_norm(date(2026, 12, 1), wk, once), 22)  # dam olish kuniga tushgani kamaytirmaydi
        self.assertEqual(month_norm(date(2027, 12, 1), wk, once), 23)
        cur = T.replace(day=1)
        workday = next(cur + timedelta(days=i) for i in range(7) if (cur + timedelta(days=i)).isoweekday() == 3)
        emp = Employee.objects.create(full_name="Okladli")
        Timesheet.objects.create(employee=emp, month=cur, days_worked=1, working_days=month_norm(cur, wk, []))
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        patch = lambda h: api.patch("/api/core/work-schedule/", {"holidays": h}, format="json")  # noqa: E731
        ok = {"date": str(workday), "name": " Hayit ", "yearly": False}
        for bad in ("x", [1], [{"date": "2026-02-30", "name": "a"}], [{"date": str(T), "name": " "}], [ok, ok]):
            self.assertEqual(patch(bad).status_code, 400, bad)
        r = patch([ok])
        self.assertEqual(r.json(), {"week_days": wk, "holidays": [{**ok, "name": "Hayit"}]})
        with tenant_context(self.company):
            self.assertEqual(Timesheet.objects.get(employee=emp).working_days, month_norm(cur, wk, []) - 1)


class ManualTaskLinkTests(Base):
    """T-… topshiriq: fayl, mijoz, xarajat, bosqich xodimlari va buyurtmaga bog'lash."""

    def setUp(self):
        super().setUp()
        from apps.core.models import CustomField
        from apps.hr.models import Employee

        for key, name in (("pvx", "ПВХ"), ("termo", "ТЕРМО")):
            CustomField.objects.create(entity="order", key=key, name=name, type="number", production=True)
        self.emp = Employee.objects.create(full_name="Usta", pay_system="piece")
        self.emp2 = Employee.objects.create(full_name="Yordamchi", pay_system="piece")
        self.stranger = Employee.objects.create(full_name="Begona")
        self.gone = Employee.objects.create(full_name="Ketgan", is_active=False)
        self.op_cut.piece_rate = 1000
        self.op_cut.save()
        self.op_cut.employees.set([self.emp, self.emp2, self.gone])
        post_move(StockMove(type="in", material=self.oyna, warehouse=self.wh, qty=100, price=500))
        self.order.currency, self.order.amount = "UZS", D("1000000")
        self.order.save()
        set_context(None, None)
        self.api = self._api(self.owner)

    def _api(self, user):
        api = APIClient()
        api.force_authenticate(user)
        return api

    def _manual(self, fields=None, **kw):
        r = self.api.post("/api/production/orders/manual/", {"fields": fields or {"pvx": "10"}, **kw}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _start(self, po, qty="10", **stage):
        return self.api.post(f"/api/production/orders/{po['id']}/start/", {"items": [
            {"item": po["items"][0]["id"], "qty": qty, "stages": [
                {"operation": self.op_cut.id, "qty": qty, "employee": self.emp.id, **stage}]}]}, format="json")

    def _task(self, po):
        with tenant_context(self.company):
            return ProductionTask.objects.filter(job__production_order=po["id"]).latest("id")

    def _complete(self, po, qty="10", extra=None, emp=None):
        r = self.api.post(f"/api/production/tasks/{self._task(po).id}/complete/", {
            "qty": qty, "employee": (emp or self.emp).id,
            "extra_materials": [{"material": self.oyna.id, "qty": extra}] if extra else []}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def _link(self, po, order=None):
        return self.api.post(f"/api/production/orders/{po['id']}/link/", {"order": (order or self.order).id}, format="json")

    def test_start_allows_only_stage_employees(self):
        op = next(o for o in self.api.get("/api/production/operations/").json() if o["id"] == self.op_cut.id)
        self.assertEqual({x["id"] for x in op["people"]}, {self.emp.id, self.emp2.id})  # ishdan ketgani chiqmaydi
        po = self._manual()
        # ijrochi tanlansa — faqat biriktirilganlardan bittasi
        for bad in (self.stranger.id, self.gone.id, "x", 10**9, [self.emp.id, self.emp2.id]):
            self.assertEqual(self._start(po, employee=bad).status_code, 400, bad)
        self.assertEqual(self._start(po, "4", employee=self.emp2.id).status_code, 200)
        with tenant_context(self.company):
            t = self._task(po)
            self.assertEqual((t.executor_id, list(t.employees.all())), (self.emp2.id, [self.emp2]))
            self.op_cut.employees.set([self.emp])
        self.assertEqual(self._start(po, "3", employee=None).status_code, 200)  # bitta xodim — o'zi tanlanadi
        with tenant_context(self.company):
            self.assertEqual(self._task(po).executor_id, self.emp.id)
            self.op_cut.employees.clear()
        self.assertEqual(self._start(po, "3", employee=None).status_code, 200)  # xodimsiz bosqich ham boshlanadi
        with tenant_context(self.company):
            self.assertIsNone(self._task(po).executor_id)

    def test_multi_person_stage_goes_to_whoever_starts(self):
        """Ijrochi tanlanmasa: ish bosqichning hamma xodimiga ko'rinadi; kim boshlasa — o'shaniki, boshqalarga yo'qoladi."""
        po = self._manual()
        self.assertEqual(self._start(po, employee=None).status_code, 200)
        task = self._task(po)
        self.assertIsNone(task.executor_id)
        url = f"/api/production/tasks/{task.id}/"
        with tenant_context(self.company):
            role = Role.objects.create(code="w8", name="W8", own_department_only=True, permissions={"production": {"view": True, "edit": True}})
            users = [User.objects.create_user(username=f"ishchi8{n}", password="Parol12345!", company=self.company, role=role,
                                              department=self.dep) for n in range(2)]
            for emp, user in zip((self.emp, self.emp2), users):
                emp.user = user
                emp.save()
        a, b = self._api(users[0]), self._api(users[1])
        self.assertEqual((a.get(url).status_code, b.get(url).status_code), (200, 200))  # ikkalasi ko'radi
        r = b.post(url + "start/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["executor"], self.emp2.id)
        self.assertEqual((a.get(url).status_code, b.get(url).status_code), (404, 200))  # endi faqat boshlagan ko'radi
        self.assertEqual(b.post(url + "complete/", {"qty": "4"}, format="json").status_code, 200)
        with tenant_context(self.company):
            from apps.hr.models import PieceworkEntry

            self.assertEqual(list(PieceworkEntry.objects.filter(task=task).values_list("employee_id", flat=True)), [self.emp2.id])
        # rahbar boshqa xodim nomidan yozsa — ish rahbarga o'tmaydi
        po2 = self._manual()
        self._start(po2, employee=None)
        t2 = self._task(po2)
        self.assertEqual(self.api.post(f"/api/production/tasks/{t2.id}/complete/", {"qty": "1", "employee": self.emp.id}, format="json").status_code, 200)
        with tenant_context(self.company):
            t2.refresh_from_db()
            self.assertEqual(t2.executor_id, self.emp.id)  # rahbar kim nomidan yozsa — ish o'shaniki
        self.assertEqual((a.get(f"/api/production/tasks/{t2.id}/").status_code, b.get(f"/api/production/tasks/{t2.id}/").status_code), (200, 404))

    def test_executor_is_automatic_and_stays_single(self):
        """Tanlangan bitta ijrochi: haq avtomatik shunga; bosqichga yangi xodim qo'shilsa ham o'zgarmaydi; tahrirda almashadi."""
        from apps.hr.models import PieceworkEntry

        po = self._manual()
        self.assertEqual(self._start(po, employee=self.emp2.id).status_code, 200)
        task = self._task(po)
        url = f"/api/production/tasks/{task.id}/"
        row = self.api.get(url).json()
        self.assertEqual((row["executor"], [x["id"] for x in row["assigned"]]), (self.emp2.id, [self.emp2.id]))
        self.assertEqual({x["id"] for x in row["people"]}, {self.emp.id, self.emp2.id})
        r = self.api.patch(f"/api/production/operations/{self.op_cut.id}/",
                           {"employees": [self.emp.id, self.emp2.id, self.stranger.id]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([x["id"] for x in self.api.get(url).json()["assigned"]], [self.emp2.id])
        self.api.patch(url, {"executor": self.emp.id}, format="json")  # to'g'ridan-to'g'ri o'zgartirib bo'lmaydi
        # ishchilar: faqat tanlangan ijrochi ko'radi
        with tenant_context(self.company):
            role = Role.objects.create(code="w7", name="W7", own_department_only=True, permissions={"production": {"view": True, "edit": True}})
            users = [User.objects.create_user(username=f"ishchi7{n}", password="Parol12345!", company=self.company, role=role,
                                              department=self.dep) for n in range(2)]
            for emp, user in zip((self.emp, self.emp2), users):
                emp.user = user
                emp.save()
        self.assertEqual(self._api(users[0]).get(url).status_code, 404)
        self.assertEqual(self._api(users[1]).post(url + "complete/", {"qty": "2"}, format="json").status_code, 200)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "3"}, format="json").status_code, 200)  # rahbar — avtomatik
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1", "employee": self.emp.id}, format="json").status_code, 400)
        # ijrochini almashtirish: faqat biriktirilganlardan; eski haq joyida qoladi
        edit = f"/api/production/jobs/{task.job_id}/edit/"
        self.assertEqual(self.api.post(edit, {"stages": [{"id": task.id, "employee": self.gone.id}]}, format="json").status_code, 400)
        self.assertEqual(self.api.post(edit, {"stages": [{"id": task.id, "employee": self.emp.id}]}, format="json").status_code, 200)
        self.assertEqual(self._api(users[1]).get(url).status_code, 404)
        self.assertEqual(self._api(users[0]).post(url + "complete/", {"qty": "4"}, format="json").status_code, 200)
        with tenant_context(self.company):
            pay = sorted(PieceworkEntry.objects.filter(task=task).values_list("employee_id", "qty"))
            self.assertEqual(pay, sorted([(self.emp2.id, D("2")), (self.emp2.id, D("3")), (self.emp.id, D("4"))]))
            self.emp.is_active = False
            self.emp.save()
        r = self.api.post(url + "complete/", {"qty": "1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("ishdan ketgan", r.content.decode())
        self.assertEqual(self.api.post(edit, {"stages": [{"id": task.id, "employee": self.stranger.id}]}, format="json").status_code, 200)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1"}, format="json").status_code, 200)

    def test_start_only_chosen_fields(self):
        """Bir nechta maydondan faqat bittasini boshlash mumkin; qolgani keyin alohida beriladi."""
        po = self._manual({"pvx": "20", "termo": "10"})
        self.assertEqual(self._start(po, "20").status_code, 200)
        data = self.api.get(f"/api/production/orders/{po['id']}/").json()
        self.assertEqual({i["name"]: D(i["remaining"]) for i in data["items"]}, {"ПВХ": D("0"), "ТЕРМО": D("10")})
        self.assertEqual((data["status"], data["jobs_count"]), ("in_progress", 1))
        self.assertEqual(self._start({**po, "items": po["items"][1:]}, "10").status_code, 200)
        self.assertEqual(self.api.get(f"/api/production/orders/{po['id']}/").json()["jobs_count"], 2)

    def test_client_files_and_cost(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile

        po = self._manual(client=self.client_obj.id)
        self.assertEqual(po["client_name"], "Mijoz B")
        for bad in ("999999", "x", "1; drop"):
            r = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "1"}, "client": bad}, format="json")
            self.assertEqual(r.status_code, 400, bad)
        other, _ = register_company(company_name="Boshqa", full_name="B", phone="2", username="boshqa1", password="Parol12345!")
        with tenant_context(other):
            foreign = Counterparty.objects.create(name="Begona mijoz")
        r = self.api.post("/api/production/orders/manual/", {"fields": {"pvx": "1"}, "client": foreign.id}, format="json")
        self.assertEqual(r.status_code, 400)  # boshqa kompaniya mijozi
        base = f"/api/production/orders/{po['id']}"
        with tempfile.TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            self.assertEqual(self.api.post(f"{base}/files/", {}, format="multipart").status_code, 400)
            r = self.api.post(f"{base}/files/", {"file": SimpleUploadedFile("chizma.pdf", b"%PDF")}, format="multipart")
            self.assertEqual((r.status_code, r.json()[0]["name"]), (201, "chizma.pdf"))
            self._start(po)
            task = next(t for t in self.api.get("/api/production/tasks/", {"active": 1}).json() if t["id"] == self._task(po).id)
            self.assertEqual(([f["name"] for f in task["order_files"]], task["client_name"]), (["chizma.pdf"], "Mijoz B"))
            job = self.api.get("/api/production/jobs/", {"search": "Mijoz B", "kind": "manual"}).json()[0]
            self.assertEqual(([f["name"] for f in job["order_files"]], job["client_name"]), (["chizma.pdf"], "Mijoz B"))
            self.assertEqual(D(self.api.get(f"{base}/cost/").json()["total"]), D("0"))
            self._complete(po, "6", extra="8")
            t = self._task(po)  # ijrochi almashtirildi — keyingi ish haqi unga
            self.assertEqual(self.api.post(f"/api/production/jobs/{t.job_id}/edit/", {
                "stages": [{"id": t.id, "employee": self.emp2.id}]}, format="json").status_code, 200)
            self._complete(po, "4", extra="-3", emp=self.emp2)  # 3 tasi qaytarildi
            c = self.api.get(f"{base}/cost/").json()
            self.assertEqual((D(c["materials_total"]), D(c["labor_total"]), D(c["total"])), (D("2500"), D("10000"), D("12500")))
            self.assertEqual([(m["name"], D(m["qty"])) for m in c["materials"]], [("Oyna", D("5"))])
            self.assertEqual({(x["employee"], D(x["amount"])) for x in c["labor"]}, {("Usta", D("6000")), ("Yordamchi", D("4000"))})
            # faqat o'z ishini ko'radigan ishchiga xarajat ko'rinmaydi
            with tenant_context(self.company):
                role = Role.objects.create(code="w", name="W", own_department_only=True, permissions={"production": {"view": True, "edit": True}})
                worker = User.objects.create_user(username="ishchi9", password="Parol12345!", company=self.company, role=role)
            w = self._api(User.objects.get(pk=worker.pk))
            self.assertEqual(w.get(f"{base}/cost/").status_code, 403)
            self.assertEqual(w.get(f"{base}/linkable/").status_code, 403)
            self.assertEqual(w.post(f"{base}/link/", {"order": self.order.id}, format="json").status_code, 403)
            # bog'langach fayl buyurtmada ham ko'rinadi, takrorlanmaydi; yozilgan summalar o'zgarmaydi
            self.assertEqual(self._link(po).status_code, 200)
            self.assertEqual([f["name"] for f in self.api.get(f"/api/orders/{self.order.id}/files/").json()], ["chizma.pdf"])
            job = self.api.get("/api/production/jobs/", {"search": "T-1"}).json()[0]
            self.assertEqual((len(job["order_files"]), job["order"], job["title"]),
                             (1, self.order.id, f"Buyurtma №{self.order.number} · ПВХ · 10 m²"))
            self.assertEqual(D(self.api.get(f"{base}/cost/").json()["total"]), D("12500"))
            self.assertEqual(self.api.delete(f"{base}/files/{r.json()[0]['id']}/").status_code, 204)
            self.assertEqual(self.api.get(f"/api/orders/{self.order.id}/files/").json(), [])

    def test_link_does_not_double_issue_or_double_cost(self):
        """T-1 da 30 oyna berilgan → smetasida 40 oyna bo'lgan buyurtmaga bog'landi: ombordan yana faqat 10 chiqadi."""
        with tenant_context(self.company):
            est = Estimate.objects.create(order=self.order, version=1)
            row = EstimateMaterial.objects.create(estimate=est, material=self.oyna, qty=40, waste_pct=0, price=500, currency="UZS")
        po = self._manual()
        self._start(po)
        self._complete(po, extra="30")
        stock = lambda: self.oyna.stocks.get().qty  # noqa: E731
        costing = lambda: self.api.get(f"/api/orders/{self.order.id}/costing/").json()  # noqa: E731
        sync = lambda: self.api.post(f"/api/orders/{self.order.id}/sync_materials/")  # noqa: E731
        r = self._link(po)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()["code"], r.json()["client_order"]), ("T-1", self.order.id))
        self.assertEqual(self._link(po).status_code, 400)  # qayta bog'lanmaydi
        o = self.api.get(f"/api/orders/{self.order.id}/").json()
        self.assertEqual((o["extra"]["pvx"], o["status"], D(o["kv"]["total"]), o["can_produce"]), ("10", "ready", D("10"), True))
        self.assertEqual(self.api.post(f"/api/orders/{self.order.id}/send_to_production/").json()["production_order"], po["id"])
        with tenant_context(self.company):
            self.assertEqual(stock(), D("70"))
        plan = self.api.get(f"/api/orders/{self.order.id}/material_plan/").json()["rows"][0]
        self.assertEqual((D(plan["issued"]), D(plan["extra"]), D(plan["est_diff"])), (D("30"), D("0"), D("10")))
        c = costing()
        self.assertEqual((D(c["summary"]["materials"]), c["blocks"]["X"]["rows"], D(c["summary"]["labor"])), (D("20000"), [], D("10000")))
        for _ in range(2):  # takror bosilsa ham yana chiqmaydi
            self.assertEqual(sync().status_code, 200)
            with tenant_context(self.company):
                self.assertEqual(stock(), D("60"))
        self.assertEqual(D(costing()["summary"]["materials"]), D("20000"))
        # smeta 20 ga kamaysa: smeta bo'yicha chiqqan 10 qaytadi, T-1 da ishlatilgan 30 tadan 10 tasi — qo'shimcha
        with tenant_context(self.company):
            row.qty = 20
            row.save()
        sync()
        with tenant_context(self.company):
            self.assertEqual(stock(), D("70"))
        c = costing()
        self.assertEqual((D(c["summary"]["materials"]), D(c["blocks"]["X"]["rows"][0]["qty"])), (D("15000"), D("10")))
        # bog'langandan keyingi qo'lda berilgan material — odatdagidek qo'shimcha
        self.api.post(f"/api/orders/{self.order.id}/material_adjust/", {"material": self.oyna.id, "qty": "5"}, format="json")
        self.assertEqual(D(costing()["blocks"]["X"]["rows"][0]["qty"]), D("15"))

    def test_link_rules_and_remaining_qty(self):
        with tenant_context(self.company):
            cli2 = Counterparty.objects.create(name="Boshqa mijoz")
            o2 = Order.objects.create(client=cli2, currency="UZS", amount=1, plan_date=T)
            small = Order.objects.create(client=self.client_obj, currency="UZS", amount=1, plan_date=T, extra={"pvx": "4"})
            done = Order.objects.create(client=self.client_obj, currency="UZS", amount=1, plan_date=T, status="delivered")
            big = Order.objects.create(client=self.client_obj, currency="UZS", amount=1, plan_date=T, extra={"pvx": "15", "termo": "7"})
            busy = Order.objects.create(client=self.client_obj, currency="UZS", amount=1, plan_date=T, extra={"pvx": "50"})
        self.api.post(f"/api/orders/{busy.id}/send_to_production/")
        po = self._manual(client=self.client_obj.id)
        ids = {x["id"] for x in self.api.get(f"/api/production/orders/{po['id']}/linkable/").json()}
        self.assertEqual(ids, {self.order.id, small.id, big.id})  # boshqa mijoz, topshirilgan va band buyurtma yo'q
        for bad in (o2, done, busy, small):
            self.assertEqual(self._link(po, bad).status_code, 400, bad.number)
        for bad in ("", "abc", "99999999", None):
            r = self.api.post(f"/api/production/orders/{po['id']}/link/", {"order": bad}, format="json")
            self.assertEqual(r.status_code, 400)
        with tenant_context(self.company):
            small.refresh_from_db()
            self.assertEqual((small.extra, small.production_orders.count()), ({"pvx": "4"}, 0))  # rad etilganda hech narsa o'zgarmaydi
        self._start(po)
        self._complete(po)
        r = self._link(po, big)
        self.assertEqual(r.status_code, 200, r.content)
        left = {i["name"]: (D(i["qty"]), D(i["remaining"])) for i in r.json()["items"]}
        self.assertEqual(left, {"ПВХ": (D("15"), D("5")), "ТЕРМО": (D("7"), D("7"))})
        self.assertEqual(r.json()["status"], "in_progress")  # qolgani bor — topshiriq qayta ochiladi
        self.assertEqual(self.api.get(f"/api/orders/{big.id}/").json()["status"], "in_production")  # hali "Tayyor" emas
        self.assertEqual(self.api.patch(f"/api/production/orders/{po['id']}/manual/", {"fields": {"pvx": "1"}}, format="json").status_code, 400)
        # zayavkadan ochilgan (T emas) bog'lanmaydi
        from_order = self.api.get(f"/api/orders/{busy.id}/").json()["production_orders"][0]["id"]
        self.assertEqual(self._link({"id": from_order}).status_code, 400)

    def test_deleting_order_keeps_manual_task_and_files(self):
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile

        with tempfile.TemporaryDirectory() as tmp, self.settings(MEDIA_ROOT=tmp):
            po = self._manual()
            self.api.post(f"/api/production/orders/{po['id']}/files/", {"file": SimpleUploadedFile("a.pdf", b"%PDF-1.4")}, format="multipart")
            self.assertEqual(self._link(po).status_code, 200)
            self.assertEqual(self.api.get(f"/api/orders/{self.order.id}/").json()["status"], "confirmed")
            self.assertEqual(self.api.delete(f"/api/orders/{self.order.id}/").status_code, 204)
            back = self.api.get(f"/api/production/orders/{po['id']}/").json()
            self.assertEqual((back["code"], back["client_order"], len(back["items"])), ("T-1", None, 1))
            self.assertEqual([f["name"] for f in self.api.get(f"/api/production/orders/{po['id']}/files/").json()], ["a.pdf"])
            self.assertEqual(self._start(po).status_code, 200)  # ish davom etadi


class StageBoardAndScheduleTests(Base):
    def _api(self, user):
        api = APIClient()
        api.force_authenticate(user)
        return api

    def test_stage_creates_its_department_automatically(self):
        set_context(None, None)
        api = self._api(self.owner)
        new = lambda name: api.post("/api/production/operations/", {"name": name, "unit": "m2"}, format="json")  # noqa: E731
        r = new("Bo'yash")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["department_name"], "Bo'yash")
        self.assertEqual(new("Bo'yash").status_code, 400)  # takroriy nom — xato xabari (500 emas)
        with tenant_context(self.company):
            Department.objects.create(name="Sotuv", sequence=5, is_production=False)
        self.assertEqual(new("Sotuv").json()["department_name"], "Sotuv (bosqich)")  # umumiy bo'lim bilan aralashmaydi
        pk = r.json()["id"]
        r = api.patch(f"/api/production/operations/{pk}/", {"name": "Bo'yash 2"}, format="json")
        self.assertEqual(r.json()["department_name"], "Bo'yash 2")
        self.assertEqual(api.delete(f"/api/production/operations/{pk}/").status_code, 204)
        # bir nechta bosqichli eski bo'limga tegilmaydi
        api.patch(f"/api/production/operations/{self.op_cut.id}/", {"name": "Kesish 2"}, format="json")
        with tenant_context(self.company):
            self.assertFalse(Department.objects.filter(name="Bo'yash 2").exists())
            self.assertTrue(Department.objects.filter(name="Kesish").exists())

    def test_worker_sees_and_is_paid_only_for_own_tasks(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.production.services import _job_from_stages

        role = Role.objects.create(code="worker9", name="Ishchi 9", own_department_only=True,
                                   permissions={"production": {"view": True, "create": True, "edit": True}})
        user = User.objects.create_user(username="ishchi1", password="Parol12345!", company=self.company, role=role, department=self.dep)
        me = Employee.objects.create(full_name="Men", user=user, department=self.dep)
        other = Employee.objects.create(full_name="Boshqa", department=self.dep)
        self.op_cut.piece_rate = 1000
        self.op_cut.save()
        self.op_cut.employees.set([me, other])
        both = _job_from_stages(self.order, None, [(self.op_cut, D("5"))]).tasks.get()
        theirs = _job_from_stages(self.order, None, [(self.op_cut, D("5"), other)]).tasks.get()  # startda faqat boshqasi
        free = _job_from_stages(self.order, None, [(self.op_mount, D("2"))]).tasks.get()  # hech kimga biriktirilmagan
        set_context(None, None)
        api, boss = self._api(User.objects.get(pk=user.pk)), self._api(self.owner)
        ids = lambda a: {x["id"] for x in a.get("/api/production/tasks/", {"active": 1}).json()}  # noqa: E731
        self.assertEqual(ids(api), {both.id, free.id})
        self.assertEqual(ids(boss), {both.id, theirs.id, free.id})
        self.assertEqual(api.post(f"/api/production/tasks/{theirs.id}/complete/", {"qty": "1"}, format="json").status_code, 404)
        r = api.post(f"/api/production/tasks/{both.id}/complete/", {"qty": "1", "employee": other.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with tenant_context(self.company):
            self.assertEqual(PieceworkEntry.objects.get(task=both).employee_id, me.id)  # birovga yozib bo'lmaydi
        # bosqichga keyin qo'shilgan xodim ochiq ishni darhol ko'radi, olib tashlangani ko'rmaydi
        boss.patch(f"/api/production/operations/{self.op_mount.id}/", {"employees": [other.id]}, format="json")
        self.assertEqual(ids(api), {both.id})
        boss.patch(f"/api/production/operations/{self.op_mount.id}/", {"employees": [me.id]}, format="json")
        self.assertEqual(ids(api), {both.id, free.id})

    def test_work_schedule_counts_month_days(self):
        from datetime import date

        from apps.hr.models import Employee, Timesheet
        from apps.hr.services import month_norm

        self.assertEqual(month_norm(date(2026, 11, 1)), 21)  # du–ju
        self.assertEqual(month_norm(date(2026, 11, 1), [1, 2, 3, 4, 5, 6]), 25)
        self.assertEqual(month_norm(date(2026, 2, 1), [1, 2, 3, 4, 5, 6, 7]), 28)
        emp = Employee.objects.create(full_name="Okladli", base_salary=1_000_000)
        cur = T.replace(day=1)
        past = (cur - timedelta(days=1)).replace(day=1)
        Timesheet.objects.create(employee=emp, month=past, days_worked=10, working_days=22)
        set_context(None, None)
        api = self._api(self.owner)
        r = api.post("/api/hr/timesheets/", {"employee": emp.id, "month": str(cur), "days_worked": 5}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["working_days"], month_norm(cur, [1, 2, 3, 4, 5]))
        for bad in ([], [0], [8], ["1"], "12345", None):
            self.assertEqual(api.patch("/api/core/work-schedule/", {"week_days": bad}, format="json").status_code, 400)
        r = api.patch("/api/core/work-schedule/", {"week_days": [6, 1, 2, 3, 4, 5, 5]}, format="json")
        self.assertEqual(r.json()["week_days"], [1, 2, 3, 4, 5, 6])
        with tenant_context(self.company):
            norms = dict(Timesheet.objects.filter(employee=emp).values_list("month", "working_days"))
        self.assertEqual(norms, {past: 22, cur: month_norm(cur, [1, 2, 3, 4, 5, 6])})  # o'tgan oy o'zgarmadi


class EstimateServicePieceworkTests(Base):
    def test_service_employee_gets_piecework(self):
        from apps.hr.models import Employee, PieceworkEntry
        from apps.hr.services import payroll

        emp = Employee.objects.create(full_name="Usta", pay_system="piece")
        self.op_cut.piece_rate = 15000
        self.op_cut.employee = emp
        self.op_cut.save()
        est = Estimate.objects.create(order=self.order, version=1)
        set_context(None, None)
        api = APIClient()
        api.force_authenticate(self.owner)
        r = api.post("/api/orders/estimate-services/", {"estimate": est.id, "operation": self.op_cut.id, "qty": "4"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["employee"], emp.id)  # bosqichning mas'ul xodimi
        with tenant_context(self.company):
            pw = PieceworkEntry.objects.get(estimate_service_id=r.json()["id"])
            self.assertEqual(pw.amount, D("60000"))
            row = [x for x in payroll(T.replace(day=1))["rows"] if x["employee"] == emp.id][0]
            self.assertEqual(D(row["accrued"]), D("60000"))
        api.patch(f"/api/orders/estimate-services/{r.json()['id']}/", {"qty": "2"}, format="json")
        with tenant_context(self.company):
            self.assertEqual(PieceworkEntry.objects.get(estimate_service_id=r.json()["id"]).amount, D("30000"))
        api.delete(f"/api/orders/estimate-services/{r.json()['id']}/")
        with tenant_context(self.company):
            self.assertFalse(PieceworkEntry.objects.exists())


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


class MyWorkTests(Base):
    """Mobil ilova: xodim faqat o'z ishbay yozuvlarini ko'radi (oylik huquqisiz)."""

    def test_my_work_only_own(self):
        from apps.hr.models import Employee, PieceworkEntry

        me = Employee.objects.create(full_name="Bekzod")
        other = Employee.objects.create(full_name="Boshqa")
        u = User.objects.create_user("bekzod", password="x", company=self.company)
        me.user = u
        me.save()
        month = T.replace(day=1)
        PieceworkEntry.objects.create(employee=me, qty=2, rate=50000, date=month)
        PieceworkEntry.objects.create(employee=me, qty=1, rate=10000, date=month - timedelta(days=1))  # o'tgan oy
        PieceworkEntry.objects.create(employee=other, qty=9, rate=99000, date=month)
        api = APIClient()
        api.force_authenticate(User.objects.get(pk=u.pk))
        r = api.get("/api/hr/my-work/", {"month": month.isoformat()})
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((d["employee"]["full_name"], d["count"], D(d["total"]), d["days"]), ("Bekzod", 1, D(100000), 1))
        self.assertEqual(api.get("/api/hr/piecework/").status_code, 403)  # umumiy ro'yxat — oylik huquqi bilan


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


def r_time(text):
    from datetime import time

    return time.fromisoformat(text)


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

        root = Path(__file__).resolve().parents[1]
        for f in root.rglob("*.py"):
            if "migrations" in f.parts or f.name in ("tests.py", "access.py"):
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

        src = Path(__file__).resolve().parents[3] / "frontend" / "src"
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
        d = self._supply("4.1565")  # 50 000 so'm ning o'zi
        self.assertEqual(D(d["items"][0]["amount"]), D("415.65"))
        self.assertEqual(self._card(), D("50000"))
        r = self.api.patch(f"/api/warehouse/docs/{d['id']}/?type=supply", {
            "type": "supply", "items": [{"material": self.p.id, "qty": "100", "price": "4.1565"}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self._card(), D("50000"))  # qayta saqlansa ham
        with tenant_context(self.company):
            self.assertEqual(StockMove.objects.get(material=self.p).price, D("49999.4529"))  # qarz bilan teng tannarx
        self._supply("4.20")  # narx chindan o'zgardi
        self.assertEqual(self._card(), D("50522.7240"))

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

    def test_price_helpers(self):
        from apps.core.money import price_q, price_str

        self.assertEqual([price_str(x) for x in (D("18"), D("4.1565"), D("0.004"), None)], ["18.00", "4.1565", "0.0040", "0.00"])
        self.assertEqual((price_q("49999.455", "UZS"), price_q("4.15645", "USD")), (D("49999.46"), D("4.1565")))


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
