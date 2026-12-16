"""Ishlab chiqarish: texkartasiz, brigada tarifi, qo'lda topshiriq, bosqichlar taxtasi, mening ishlarim."""
from .base import *  # noqa: F401,F403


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

    def test_glass_field_not_in_total_kv_or_montaj(self):
        """ОЙНА (jami kv'ga qo'shilmaydi): ishlab chiqarishga alohida qator, lekin hajm, sotuv xizmati va montaj — faqat ПВХ."""
        from apps.core.models import CustomField

        with tenant_context(self.company):
            CustomField.objects.create(entity="order", key="oyna", name="ОЙНА", type="number", production=True, in_total=False)
        set_context(None, None)
        self._tariff()
        a, b, _ = self.emps
        r = self.api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T),
                                           "extra": {"field": "10000000", "pvx": "50", "oyna": "12", "montaj": [a, b]}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        o = self.api.get(f"/api/orders/{r.json()['id']}/").json()
        self.assertEqual((D(o["volume"]), D(o["kv"]["total"])), (D("50"), D("50")))
        self.assertEqual(D(self.api.get(f"/api/orders/{o['id']}/sale_preset/").json()["service"]["qty"]), D("50"))
        self._sell(o)
        self.assertEqual(self._pay(o), {a: D("250000"), b: D("250000")})  # 50 kv × 10 000, oyna kirmaydi
        # ishlab chiqarishga: ПВХ va ОЙНА alohida qatorlar
        r = self.api.post("/api/orders/", {"client": self.order.client_id, "currency": "UZS", "plan_date": str(T),
                                           "extra": {"field": "5000000", "pvx": "30", "oyna": "8"}}, format="json")
        r = self.api.post(f"/api/orders/{r.json()['id']}/send_to_production/")
        self.assertEqual(r.status_code, 200, r.content)
        po = self.api.get(f"/api/production/orders/{r.json()['production_order']}/").json()
        self.assertEqual(sorted((i["name"], D(i["qty"])) for i in po["items"]), [("ОЙНА", D("8")), ("ПВХ", D("30"))])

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

    def test_stage_parts_by_different_employees(self):
        """Boshlash ishni bitta xodimga bog'lamaydi: bir qismini bir xodim, qolganini boshqasi bajaradi, haq har biriga o'z qismi."""
        from apps.hr.models import PieceworkEntry

        po = self._manual()
        self.assertEqual(self._start(po, employee=None).status_code, 200)
        task = self._task(po)
        url = f"/api/production/tasks/{task.id}/"
        with tenant_context(self.company):
            role = Role.objects.create(code="w8", name="W8", own_department_only=True, permissions={"production": {"view": True, "edit": True}})
            users = [User.objects.create_user(username=f"ishchi8{n}", password="Parol12345!", company=self.company, role=role,
                                              department=self.dep) for n in range(2)]
            for emp, user in zip((self.emp, self.emp2), users):
                emp.user = user
                emp.save()
        a, b = self._api(users[0]), self._api(users[1])
        r = b.post(url + "start/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIsNone(r.json()["executor"])  # boshlagan xodimga bog'lanmaydi
        self.assertEqual((a.get(url).status_code, b.get(url).status_code), (200, 200))  # ikkalasi ham ko'radi
        self.assertEqual(b.post(url + "complete/", {"qty": "4"}, format="json").status_code, 200)
        # ishchi boshqa xodim nomidan yoza olmaydi — o'ziga yoziladi
        self.assertEqual(a.post(url + "complete/", {"qty": "3", "employee": self.emp2.id}, format="json").status_code, 200)
        # rahbar istalgan ishlaydigan xodimni ko'rsatadi (bosqichga biriktirilmagan bo'lsa ham)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1", "employee": self.stranger.id}, format="json").status_code, 200)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1", "employee": self.gone.id}, format="json").status_code, 400)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1"}, format="json").status_code, 400)  # kim bajardi — tanlash shart
        with tenant_context(self.company):
            pay = sorted(PieceworkEntry.objects.filter(task=task).values_list("employee_id", "qty"))
            self.assertEqual(pay, sorted([(self.emp2.id, D("4")), (self.emp.id, D("3")), (self.stranger.id, D("1"))]))
        row = self.api.get(url).json()
        self.assertEqual({(x["id"], x["qty"]) for x in row["done_by"]}, {(self.emp2.id, "4"), (self.emp.id, "3"), (self.stranger.id, "1")})
        self.assertIsNone(row["executor"])

    def test_executor_is_default_others_can_do_parts(self):
        """Oldindan tanlangan ijrochi — sukut: xodim ko'rsatilmasa haq unga; boshqa xodim ham qismini yoza oladi."""
        from apps.hr.models import PieceworkEntry

        po = self._manual()
        self.assertEqual(self._start(po, employee=self.emp2.id).status_code, 200)
        task = self._task(po)
        url = f"/api/production/tasks/{task.id}/"
        row = self.api.get(url).json()
        self.assertEqual((row["executor"], [x["id"] for x in row["assigned"]]), (self.emp2.id, [self.emp2.id, self.emp.id]))
        with tenant_context(self.company):
            role = Role.objects.create(code="w7", name="W7", own_department_only=True, permissions={"production": {"view": True, "edit": True}})
            users = [User.objects.create_user(username=f"ishchi7{n}", password="Parol12345!", company=self.company, role=role,
                                              department=self.dep) for n in range(2)]
            for emp, user in zip((self.emp, self.emp2), users):
                emp.user = user
                emp.save()
        self.assertEqual(self._api(users[0]).get(url).status_code, 200)  # bosqichning boshqa xodimi ham ko'radi
        self.assertEqual(self._api(users[0]).post(url + "complete/", {"qty": "2"}, format="json").status_code, 200)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "3"}, format="json").status_code, 200)  # rahbar — sukut ijrochiga
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1", "employee": self.emp.id}, format="json").status_code, 200)
        with tenant_context(self.company):
            pay = sorted(PieceworkEntry.objects.filter(task=task).values_list("employee_id", "qty"))
            self.assertEqual(pay, sorted([(self.emp.id, D("2")), (self.emp2.id, D("3")), (self.emp.id, D("1"))]))
            self.emp2.is_active = False
            self.emp2.save()
        # sukut ijrochi ketgan: ishdan ketganga yozib bo'lmaydi, qolgan yagona ishlaydigan xodimga o'tadi
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1", "employee": self.emp2.id}, format="json").status_code, 400)
        self.assertEqual(self.api.post(url + "complete/", {"qty": "1"}, format="json").status_code, 200)
        with tenant_context(self.company):
            self.assertEqual(PieceworkEntry.objects.filter(task=task).order_by("-id").first().employee_id, self.emp.id)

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
        # startda boshqasi tanlangan ishni ham bosqich xodimi ko'radi va qismini bajara oladi (haq o'ziga)
        self.assertEqual(ids(api), {both.id, theirs.id, free.id})
        self.assertEqual(ids(boss), {both.id, theirs.id, free.id})
        self.assertEqual(api.post(f"/api/production/tasks/{theirs.id}/complete/", {"qty": "1"}, format="json").status_code, 200)
        with tenant_context(self.company):
            self.assertEqual(PieceworkEntry.objects.get(task=theirs).employee_id, me.id)
        r = api.post(f"/api/production/tasks/{both.id}/complete/", {"qty": "1", "employee": other.id}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        with tenant_context(self.company):
            self.assertEqual(PieceworkEntry.objects.get(task=both).employee_id, me.id)  # birovga yozib bo'lmaydi
        # bosqichga keyin qo'shilgan xodim ochiq ishni darhol ko'radi, olib tashlangani ko'rmaydi
        boss.patch(f"/api/production/operations/{self.op_mount.id}/", {"employees": [other.id]}, format="json")
        self.assertEqual(ids(api), {both.id, theirs.id})
        boss.patch(f"/api/production/operations/{self.op_mount.id}/", {"employees": [me.id]}, format="json")
        self.assertEqual(ids(api), {both.id, theirs.id, free.id})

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


class DeadlineAlertTests(Base):
    """Dashboard: qizil — muddati bugun yoki o'tgan, sariq — 3 kun ichida; topshirilgan/bekor qilingani kirmaydi."""

    def test_buckets(self):
        from datetime import timedelta

        from django.utils import timezone

        today = timezone.localdate()
        with tenant_context(self.company):
            mk = lambda d, st="new": Order.objects.create(client=self.client_obj, plan_date=today + timedelta(days=d), status=st)  # noqa: E731
            late, due, soon, far, done = mk(-2), mk(0), mk(3), mk(4), mk(-5, "delivered")
        api = APIClient()
        api.force_authenticate(self.owner)
        d = api.get("/api/dashboard/production/").json()["deadlines"]
        late_ids = {r["order"]: r["days"] for r in d["late"]}
        soon_ids = {r["order"] for r in d["soon"]}
        self.assertEqual((late_ids.get(late.id), late_ids.get(due.id)), (-2, 0))
        self.assertIn(soon.id, soon_ids)
        self.assertNotIn(far.id, soon_ids | set(late_ids))
        self.assertNotIn(done.id, set(late_ids))
        self.assertEqual(d["soon_days"], 3)
