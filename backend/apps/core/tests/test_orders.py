"""Buyurtmalar: hajm, maydonlar, sotuv, foyda izchilligi, manfiy qoldiq, shartnoma, smeta."""
from .base import *  # noqa: F401,F403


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
            # ОЙНА ishlab chiqarishga berilmaydi; Oyna ustalari — ixtiyoriy, tarifi ОЙНА kv bo'yicha
            glass = CustomField.objects.get(key="oyna")
            crew = CustomField.objects.get(key="oyna_ustalari")
            self.assertEqual((glass.name, glass.production, glass.required, crew.type, crew.required, crew.tariff.kv_field_id),
                             ("ОЙНА, m²", False, False, "employees", False, glass.id))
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

    def test_estimate_unit_pack(self):
        """Smetada birlikni almashtirish: 2 quti (=24) — qty asosiy birlikda, narx asosiy birlikda; faqat qty yuborilsa asosiy birlikka o'tadi."""
        from apps.warehouse.models import ProductPack

        with tenant_context(self.company):
            box = ProductPack.objects.create(product=self.oyna, name="quti", factor=12)
            other = Material.objects.create(name="Boshqa", type="goods", unit="pcs", currency="UZS")
        o = self._order(crew=False)
        est = self.api.get(f"/api/orders/{o['id']}/costing/").json()["estimate"]["id"]
        r = self.api.post("/api/orders/estimate-materials/", {"estimate": est, "material": self.oyna.id, "pack": box.id, "pack_qty": "2", "waste_pct": 0}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        row = r.json()
        self.assertEqual((D(row["qty"]), D(row["pack_qty"]), row["pack_name"]), (D("24"), D("2"), "quti"))
        a = self.api.get(f"/api/orders/{o['id']}/costing/").json()["blocks"]["A"]["rows"][0]
        self.assertEqual((a["pack"], D(a["pack_qty"]), D(a["qty"]), [p["name"] for p in a["packs"]]), (box.id, D("2"), D("24"), ["quti"]))
        # qutida miqdorni o'zgartirish
        r = self.api.patch(f"/api/orders/estimate-materials/{row['id']}/", {"pack_qty": "3"}, format="json")
        self.assertEqual(D(r.json()["qty"]), D("36"))
        # eski mijoz: faqat qty — asosiy birlikka o'tadi
        r = self.api.patch(f"/api/orders/estimate-materials/{row['id']}/", {"qty": "5"}, format="json")
        self.assertEqual((D(r.json()["qty"]), r.json()["pack"]), (D("5"), None))
        # boshqa tovarning upakovkasi — rad
        r = self.api.post("/api/orders/estimate-materials/", {"estimate": est, "material": other.id, "pack": box.id, "pack_qty": "1"}, format="json")
        self.assertEqual(r.status_code, 400, r.content)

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
