"""Asosiy biznes-qoidalar: pul, tannarx, ishlab chiqarish, buyurtma, ombor, sotuv, KPI."""
from .base import *  # noqa: F401,F403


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
        job2 = _job_from_stages(self.order, None, [(self.op_cut, D("3"), a)])  # start oynasida tanlangan yagona ijrochi
        t2 = job2.tasks.get()
        self.assertEqual((list(t2.employees.all()), t2.executor), ([a], a))
        complete_stage(t2, 1)  # sukut — tanlangan ijrochiga
        self.assertEqual(PieceworkEntry.objects.get(task=t2).employee_id, a.id)
        complete_stage(t2, 1, employee=b)  # qismini boshqa xodim ham bajarishi mumkin — haq o'shanga
        self.assertEqual(sorted(PieceworkEntry.objects.filter(task=t2).values_list("employee_id", flat=True)), sorted([a.id, b.id]))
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
