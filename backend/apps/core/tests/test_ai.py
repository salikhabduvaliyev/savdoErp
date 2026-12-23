"""AI yordamchi: o'z kaliti, huquqlar (AI ham xodim huquqi bilan ko'radi), maxfiylik, qadamli javob. Soxta mijoz — pul sarflamaydi."""
from django.test import override_settings

from apps.ai import engine, tools
from apps.ai.models import AiAction, AiConversation, AiMessage, AiRun, AiSettings

from .base import *  # noqa: F401,F403

FAKE = "apps.ai.testing.fake_client"
KEY = "sk-ant-api03-" + "x" * 40 + "ABCD"


@override_settings(AI_CLIENT_FACTORY=FAKE)
class AiTests(Base):
    def setUp(self):
        super().setUp()
        self.order.amount = 4200
        self.order.save()
        set_context(None, None)

    def api(self, user=None):
        a = APIClient()
        a.force_authenticate(user or self.owner)
        return a

    def enable(self):
        r = self.api().patch("/api/ai/settings/", {"api_key": KEY, "enabled": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def user(self, code, perms, **kw):
        with tenant_context(self.company):
            role = Role.objects.create(code=code, name=code, permissions=perms)
            return User.objects.create_user(username=code, password="Parol12345!", company=self.company, role=role, **kw)

    def ask(self, text, user=None):
        a = self.api(user)
        conv = a.post("/api/ai/conversations/", {}, format="json").json()
        r = a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": text}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        run = r.json()
        for _ in range(10):
            run = a.post(f"/api/ai/runs/{run['id']}/step/").json()
            if run["status"] != "running":
                break
        return conv["id"], run, a.get(f"/api/ai/conversations/{conv['id']}/").json()

    def test_key_is_encrypted_and_never_returned(self):
        r = self.api().patch("/api/ai/settings/", {"enabled": True}, format="json")
        self.assertEqual(r.status_code, 400)  # kalitsiz yoqib bo'lmaydi
        self.assertEqual(self.api().patch("/api/ai/settings/", {"api_key": "abc"}, format="json").status_code, 400)
        d = self.enable()
        self.assertTrue(d["connected"] and d["enabled"])
        self.assertNotIn(KEY, str(d))
        self.assertTrue(d["key_hint"].startswith("sk-ant-") and d["key_hint"].endswith("ABCD"))
        with tenant_context(self.company):
            cfg = AiSettings.objects.get()
            self.assertNotIn(KEY, cfg.api_key)
            from apps.ai.secret import unseal

            self.assertEqual(unseal(cfg.api_key), KEY)
            from apps.core.models import AuditLog

            self.assertTrue(AuditLog.objects.filter(entity="ai_settings").exists())
        self.assertNotIn(KEY, str(self.api().get("/api/ai/settings/").json()))
        self.assertTrue(self.api().get("/api/auth/me/").json()["company"]["ai_enabled"])
        check = self.api().post("/api/ai/settings/check/").json()
        self.assertTrue(check["ok"], check)
        # sozlamani faqat ai.settings huquqi bilan
        chat_only = self.user("c1", {"ai": {"view": True}})
        self.assertEqual(self.api(chat_only).get("/api/ai/settings/").status_code, 403)
        self.assertEqual(self.api(chat_only).patch("/api/ai/settings/", {"enabled": False}, format="json").status_code, 403)

    def test_disabled_company_cannot_ask(self):
        a = self.api()
        conv = a.post("/api/ai/conversations/", {}, format="json").json()
        r = a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": "Kassa"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertFalse(a.get("/api/auth/me/").json()["company"]["ai_enabled"])
        nobody = self.user("n1", {"orders": {"view": True}})
        self.assertEqual(self.api(nobody).get("/api/ai/status/").status_code, 403)

    def test_tool_then_answer_with_steps_and_cost(self):
        self.enable()
        _cid, run, conv = self.ask("Qarzi bor buyurtmalar, kattasidan")
        self.assertEqual(run["status"], "done", run)
        self.assertEqual([s["tool"] for s in run["steps"]], ["list_orders"])
        self.assertTrue(run["steps"][0]["ok"])
        answer = [t for t in conv["turns"] if t["role"] == "assistant"][-1]["text"]
        self.assertIn(str(self.order.number), answer)
        self.assertIn("4 200 USD", answer)
        with tenant_context(self.company):
            self.assertGreater(sum(m.cost for m in AiMessage.objects.all()), 0)
            # AI'ga yuborilgan kontekst — sana va xodim; savol matni alohida
            q = AiMessage.objects.filter(role="user").first()
            self.assertTrue(q.content[0]["text"].startswith("[Kontekst"))
        usage = self.api().get("/api/ai/usage/").json()
        self.assertEqual(usage["questions"], 1)

    def test_ai_sees_only_what_employee_sees(self):
        self.enable()
        # buyurtmalar huquqi yo'q — AI ham ko'rmaydi
        clerk = self.user("c2", {"ai": {"view": True}, "warehouse.stock": {"view": True}})
        _c, run, conv = self.ask("Qarzi bor buyurtmalar", clerk)
        self.assertFalse(run["steps"][0]["ok"])
        self.assertIn("huquq", [t for t in conv["turns"] if t["role"] == "assistant"][-1]["text"])
        with tenant_context(self.company):
            tool_msg = AiMessage.objects.filter(role="tool").last()
            self.assertIn("permission_denied", str(tool_msg.content))
            self.assertNotIn("4200", str(tool_msg.content))
        # foyda-zarar: huquqsiz — vosita ma'lumot bermaydi
        data, info = tools.run({"user": clerk}, "pnl", {})
        self.assertEqual(data["error"], "permission_denied")
        # "faqat o'ziniki": boshqa menejerning buyurtmasi AI orqali ham chiqmaydi
        own = self.user("c3", {"ai": {"view": True}, "orders": {"view": True, "scope": "own"}})
        data, _i = tools.run({"user": own}, "list_orders", {})
        self.assertEqual(data["count"], 0)
        with tenant_context(self.company):
            Order.objects.filter(pk=self.order.pk).update(manager=own)
        data, _i = tools.run({"user": own}, "list_orders", {})
        self.assertEqual([r["number"] for r in data["rows"]], [self.order.number])

    def test_other_company_and_other_user_cannot_read(self):
        self.enable()
        cid, run, _conv = self.ask("Kassa va bankda qancha pul bor?")
        colleague = self.user("c4", {"ai": {"view": True}})
        self.assertEqual(self.api(colleague).get(f"/api/ai/conversations/{cid}/").status_code, 404)
        self.assertEqual(self.api(colleague).post(f"/api/ai/runs/{run['id']}/step/").status_code, 404)
        self.assertEqual(self.api(colleague).get("/api/ai/conversations/").json(), [])
        company2, owner2 = register_company(company_name="Boshqa MChJ", full_name="Ega2", phone="2", username="owner2", password="Parol12345!")
        set_context(None, None)
        self.assertEqual(self.api(owner2).get(f"/api/ai/conversations/{cid}/").status_code, 404)
        # boshqa kompaniya vositasi bizning buyurtmani ko'rmaydi
        data, _i = tools.run({"user": owner2}, "list_orders", {})
        self.assertEqual(data["count"], 0)

    def test_secrets_are_not_sent(self):
        with tenant_context(self.company):
            Counterparty.objects.filter(pk=self.client_obj.pk).update(bank_account="20208000900123456789", bank_mfo="00873", phone="+998901112233")
        data, _i = tools.run({"user": self.owner}, "find_counterparty", {"query": "Mijoz"})
        text = str(data)
        self.assertIn("+998901112233", text)
        self.assertNotIn("20208000900123456789", text)
        self.assertNotIn("00873", text)

    def test_read_only_company_can_ask_but_not_change_settings(self):
        self.enable()
        with tenant_context(self.company):
            Company.objects.filter(pk=self.company.pk).update(status="trial", trial_ends=T - timedelta(days=1))
        self.owner.refresh_from_db()
        _c, run, _conv = self.ask("Kassa va bankda qancha pul bor?")
        self.assertEqual(run["status"], "done")
        self.assertEqual(self.api().patch("/api/ai/settings/", {"enabled": False}, format="json").status_code, 402)

    def test_limits_and_off_topic(self):
        self.enable()
        self.api().patch("/api/ai/settings/", {"user_limit": 1}, format="json")
        _c, run, conv = self.ask("Ertaga ob-havo qanday?")
        self.assertEqual(run["steps"], [])
        self.assertIn("faqat Akfa ERP", conv["turns"][-1]["text"])
        a = self.api()
        c2 = a.post("/api/ai/conversations/", {}, format="json").json()
        r = a.post(f"/api/ai/conversations/{c2['id']}/messages/", {"text": "Kassa"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertIn("limiti", r.json()["detail"])
        self.assertEqual(a.get("/api/ai/status/").json()["left"], 0)

    def test_cancelled_steps_are_dropped_from_history(self):
        self.enable()
        a = self.api()
        conv = a.post("/api/ai/conversations/", {}, format="json").json()
        run = a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": "Qarzi bor buyurtmalar"}, format="json").json()
        a.post(f"/api/ai/runs/{run['id']}/step/")  # vosita chaqirildi, javob hali yo'q
        self.assertEqual(a.post(f"/api/ai/runs/{run['id']}/cancel/").json()["status"], "cancelled")
        with tenant_context(self.company):
            h = engine.history(AiConversation.objects.get(pk=conv["id"]))
        self.assertEqual([m["role"] for m in h], ["user"])
        self.assertFalse(any(b.get("type") in ("tool_use", "tool_result") for m in h for b in m["content"]))
        # keyingi savol ishlaydi
        r = a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": "Kassa va bankda qancha pul bor?"}, format="json")
        self.assertEqual(r.status_code, 201)
        run2 = r.json()
        for _ in range(5):
            run2 = a.post(f"/api/ai/runs/{run2['id']}/step/").json()
        self.assertEqual(run2["status"], "done")

    def test_help_search_uses_guide_and_permissions(self):
        found = tools.run({"user": self.owner}, "help_search", {"query": "sotuv qaytarish"})[0]["results"]
        self.assertTrue(found)
        self.assertTrue(any("Sotuv" in f["chapter"] for f in found))
        worker = self.user("c5", {"ai": {"view": True}, "production.board": {"view": True, "edit": True}})
        titles = {f["chapter"] for f in tools.run({"user": worker}, "help_search", {"query": "sotuv qaytarish buyurtma"})[0]["results"]}
        self.assertFalse(any("Sotuv" in t for t in titles))

    def test_guide_for_mobile_follows_permissions(self):
        """Mobil qo'llanma: AI yoqilmagan bo'lsa ham ochiladi, xodim faqat o'z bo'limlari boblarini ko'radi, rasm joylari bilan."""
        d = self.api().get("/api/ai/guide/").json()
        ids = {c["id"] for c in d["chapters"]}
        self.assertTrue({"kirish", "buyurtma-yangi", "ich-dashboard", "rollar"} <= ids)
        shot = next(s["shot"] for c in d["chapters"] if c["id"] == "ich-dashboard" for s in c["sections"])
        self.assertTrue(shot["url"].endswith("pdash.jpg") and shot["marks"])
        worker = self.user("guide_w", {"production.board": {"view": True, "scope": "own"}})
        ids = {c["id"] for c in self.api(worker).get("/api/ai/guide/").json()["chapters"]}
        self.assertIn("bolim-ekrani", ids)
        self.assertFalse(ids & {"buyurtma-yangi", "rollar", "hisobot", "ai"})
        self.assertEqual(APIClient().get("/api/ai/guide/").status_code, 401)

    def test_one_step_at_a_time(self):
        self.enable()
        a = self.api()
        conv = a.post("/api/ai/conversations/", {}, format="json").json()
        run = a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": "Kassa"}, format="json").json()
        with tenant_context(self.company):
            AiRun.objects.filter(pk=run["id"]).update(locked_until=timezone.now() + timedelta(seconds=60))
        r = a.post(f"/api/ai/runs/{run['id']}/step/").json()
        self.assertEqual((r["status"], r["steps"]), ("running", []))
        with tenant_context(self.company):
            self.assertEqual(AiMessage.objects.filter(role="assistant").count(), 0)
        # ikkinchi savol oldingisi tugamaguncha qabul qilinmaydi
        self.assertEqual(a.post(f"/api/ai/conversations/{conv['id']}/messages/", {"text": "Yana"}, format="json").status_code, 400)


@override_settings(AI_CLIENT_FACTORY=FAKE)
class AiActionTests(Base):
    """Amallar: AI faqat qoralama tuzadi; tasdiqdan keyin saytning o'z API'si o'sha xodim nomidan ishlaydi."""

    def setUp(self):
        super().setUp()
        self.usd = Account.objects.get(currency="USD")  # kompaniyadagi yagona dollar kassasi
        set_context(None, None)
        self.api().patch("/api/ai/settings/", {"api_key": KEY, "enabled": True}, format="json")

    api = AiTests.api
    user = AiTests.user
    ask = AiTests.ask

    def _card(self, run):
        acts = run.get("actions") or []
        self.assertEqual(len(acts), 1, run)
        return acts[0]

    def _tx_count(self):
        with tenant_context(self.company):
            return Transaction.objects.filter(order=self.order).count()

    def test_payment_draft_writes_nothing_then_confirm_like_form(self):
        _c, run, conv = self.ask(f"{self.order.number} buyurtmaga 1200$ to'lov keldi")
        card = self._card(run)
        self.assertEqual(card["status"], "pending")
        self.assertEqual(card["title"], "Buyurtmaga to'lov qabul qilish")
        self.assertIn("4 200 USD → 3 000 USD", card["note"])
        self.assertEqual(self._tx_count(), 0)  # qoralama — bazaga hech narsa yozilmagan
        self.assertIn("Tasdiqlash", conv["turns"][-1]["text"])
        r = self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()
        self.assertEqual(r["status"], "done", r)
        self.assertEqual(r["result"]["url"], f"/orders/{self.order.id}")
        with tenant_context(self.company):
            tx = Transaction.objects.get(order=self.order)
            self.assertEqual((tx.amount, tx.account_id, tx.client_id), (D("1200"), self.usd.id, self.client_obj.id))
            from apps.core.models import AuditLog

            log = AuditLog.objects.filter(entity="transaction", entity_id=tx.id).first()
            self.assertEqual((log.changes.get("via"), log.changes.get("ai_action_id"), log.user_id), ("ai", card["id"], self.owner.id))
        # buyurtma qarzi saytdagidek kamaydi
        self.assertEqual(D(str(self.api().get(f"/api/orders/{self.order.id}/").json()["debt"])), D("3000"))
        # ikkinchi marta tasdiqlash — yangi yozuv yo'q
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()["status"], "done")
        self.assertEqual(self._tx_count(), 1)

    def test_changed_state_expired_and_cancelled(self):
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 1000$ to'lov")
        card = self._card(run)
        with tenant_context(self.company):  # shu orada to'lov boshqa yo'l bilan kiritildi
            Transaction.objects.create(date=T, kind="client_payment", account=self.usd, amount=500, order=self.order, client=self.client_obj)
        r = self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()
        self.assertEqual(r["status"], "error")
        self.assertIn("Holat o'zgardi", r["error"])
        self.assertEqual(self._tx_count(), 1)
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov")
        card = self._card(run)
        with tenant_context(self.company):
            AiAction.objects.filter(pk=card["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()["status"], "expired")
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov")
        card = self._card(run)
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/cancel/").json()["status"], "cancelled")
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()["status"], "cancelled")
        self.assertEqual(self._tx_count(), 1)

    def test_create_order_with_new_client(self):
        _c, run, _v = self.ask("Yangi buyurtma Sardor Valiyev 5000$ shartnoma 50 kv termo, topshirish muddati 29 dekabr")
        card = self._card(run)
        self.assertIn(["Summa", "5 000 USD"], card["lines"])
        self.assertTrue(any("yangi" in v for k, v in card["lines"] if k == "Mijoz"))
        with tenant_context(self.company):
            self.assertFalse(Counterparty.objects.filter(name__iexact="Sardor Valiyev").exists())
        r = self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()
        self.assertEqual(r["status"], "done", r)
        with tenant_context(self.company):
            o = Order.objects.get(pk=r["result"]["id"])
            self.assertEqual((o.client.name, o.currency, o.amount, o.note), ("Sardor Valiyev", "USD", D("5000"), "termo: 50.0"))
            self.assertEqual((o.plan_date.month, o.plan_date.day), (12, 29))
        self.assertEqual(r["result"]["url"], f"/orders/{o.id}")

    def test_create_order_contract_and_kv_fields_then_edit(self):
        """Kompaniyada majburiy «Шартнома суммаси» va kv maydonlari: summa va kv o'z maydoniga tushadi, kartada tuzatiladi."""
        from apps.core.models import CustomField

        with tenant_context(self.company):
            CustomField.objects.create(entity="order", key="contract", name="Шартнома суммаси", type="number", required=True)
            CustomField.objects.create(entity="order", key="termo", name="ТЕРМО", type="number", production=True)
            Counterparty.objects.create(name="Alijon Ganiyev")
        # majburiy muddat aytilmagan — karta tuzilmaydi, AI so'raydi
        _c, run, _v = self.ask("yangi buyurtma Ganiyev Alijon 5000$ 50 kv termo")
        self.assertEqual(run.get("actions") or [], [])
        _c, run, _v = self.ask("yangi buyurtma Ganiyev Alijon shartnoma summasi 5000$ 50 kv termo topshirish muddati 29 dekabr")
        card = self._card(run)
        self.assertIn(["Mijoz", "Alijon Ganiyev"], card["lines"])  # so'zlar tartibi boshqa — mavjud mijoz topildi
        self.assertIn(["Шартнома суммаси", "5 000 USD"], card["lines"])
        self.assertIn(["ТЕРМО", "50 kv"], card["lines"])
        names = [f["name"] for f in card["form"]]
        self.assertIn("fields.termo", names)
        bad = self.api().post(f"/api/ai/actions/{card['id']}/update/", {"values": {"plan_date": "2020-01-01"}}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("o'tib ketgan", bad.json()["detail"])
        r = self.api().post(f"/api/ai/actions/{card['id']}/update/", {"values": {"amount": "6000", "fields.termo": "60"}}, format="json").json()
        self.assertIn(["ТЕРМО", "60 kv"], r["lines"])
        self.assertEqual(D(r["amount"]), D("6000"))
        r = self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()
        self.assertEqual(r["status"], "done", r)
        with tenant_context(self.company):
            o = Order.objects.get(pk=r["result"]["id"])
            self.assertEqual((o.client.name, o.amount, o.extra.get("contract"), o.extra.get("termo")), ("Alijon Ganiyev", D("6000"), "6000", "60"))
            self.assertEqual(Counterparty.objects.filter(name="Alijon Ganiyev").count(), 1)

    def test_new_client_similar_name_warning(self):
        with tenant_context(self.company):
            Counterparty.objects.create(name="Alijon Ganiyevich Karimov")
        _c, run, _v = self.ask("yangi buyurtma Alijon Ganiyev 100$ muddat 29 dekabr")
        card = self._card(run)
        self.assertIn("Alijon Ganiyevich Karimov", card["note"])

    def test_status_and_note(self):
        _c, run, _v = self.ask(f"{self.order.number} buyurtmani tayyor holatiga o'tkaz")
        card = self._card(run)
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()["status"], "done")
        with tenant_context(self.company):
            self.assertEqual(Order.objects.get(pk=self.order.pk).status, "ready")
        _c, run, _v = self.ask("Mijoz B ga eslatma: ertaga qo'ng'iroq qilish")
        card = self._card(run)
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").json()["status"], "done")
        from apps.crm.models import CounterpartyNote

        with tenant_context(self.company):
            self.assertEqual(CounterpartyNote.objects.get(counterparty=self.client_obj).text, "ertaga qo'ng'iroq qilish")

    def test_permissions(self):
        # ai.actions yo'q — AI amal vositasini umuman olmaydi
        reader = self.user("r1", {"ai": {"view": True}, "orders": {"view": True}})
        self.assertFalse(self.api(reader).get("/api/ai/status/").json()["can_actions"])
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov", reader)
        self.assertEqual(run["actions"], [])
        self.assertFalse(run["steps"][0]["ok"])
        # ai.actions bor, lekin to'lov huquqi yo'q — qoralama ham tuzilmaydi
        clerk = self.user("r2", {"ai": {"view": True}, "ai.actions": {"edit": True}, "orders": {"view": True}})
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov", clerk)
        self.assertEqual(run["actions"], [])
        self.assertIn("huquq", run["steps"][0]["label"])
        # huquq tasdiqlashdan oldin olib tashlansa — bajarilmaydi
        cashier = self.user("r3", {"ai": {"view": True}, "ai.actions": {"edit": True}, "orders": {"view": True},
                                   "orders.payments": {"view": True, "create": True}, "company.accounts": {"view": True}})
        cashier.account_ids = lambda: None
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov", cashier)
        card = self._card(run)
        with tenant_context(self.company):
            Role.objects.filter(code="r3").update(permissions={"ai": {"view": True}, "orders": {"view": True}})
        cashier = User.objects.get(pk=cashier.pk)
        r = self.api(cashier).post(f"/api/ai/actions/{card['id']}/confirm/").json()
        self.assertEqual(r["status"], "error")
        self.assertEqual(self._tx_count(), 0)
        # boshqa xodimning qoralamasini tasdiqlab bo'lmaydi, jurnal: o'ziniki / hammasi (ai.log)
        self.assertEqual(self.api(reader).post(f"/api/ai/actions/{card['id']}/confirm/").status_code, 404)
        self.assertEqual(self.api(reader).get("/api/ai/actions/").json()["results"], [])
        self.assertEqual(self.api(reader).get("/api/ai/actions/?scope=all").status_code, 403)
        self.assertEqual(len(self.api().get("/api/ai/actions/?scope=all").json()["results"]), 1)

    def test_read_only_company_has_no_actions(self):
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov")
        card = self._card(run)
        with tenant_context(self.company):
            Company.objects.filter(pk=self.company.pk).update(status="trial", trial_ends=T - timedelta(days=1))
        self.owner.refresh_from_db()
        self.assertFalse(self.api().get("/api/ai/status/").json()["can_actions"])
        self.assertEqual(self.api().post(f"/api/ai/actions/{card['id']}/confirm/").status_code, 402)
        self.assertEqual(self._tx_count(), 0)
        _c, run, _v = self.ask(f"{self.order.number} buyurtmaga 100$ to'lov")
        self.assertEqual(run["actions"], [])


@override_settings(AI_CLIENT_FACTORY="")
class GeminiTests(Base):
    """Gemini (aistudio.google.com kaliti): kalit turidan provayder aniqlanadi, vositalar Gemini shaklida ishlaydi.
    Tarmoq soxtalashtirilgan — haqiqiy so'rov yuborilmaydi."""

    GKEY = "AIza" + "y" * 35
    api = AiTests.api

    def setUp(self):
        super().setUp()
        set_context(None, None)
        self.sent = []

    def fake_http(self, key, path, body=None, timeout=60):
        from apps.ai import gemini

        self.assertEqual(key, self.GKEY)
        self.sent.append((path, body))
        if path.startswith("/models?"):
            return {"models": [
                {"name": "models/gemini-3.5-flash-lite", "displayName": "Gemini 3.5 Flash-Lite", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash", "displayName": "Gemini 3.8 Flash", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/gemini-3.8-flash-image", "displayName": "img", "supportedGenerationMethods": ["generateContent"]},
                {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]}]}
        if getattr(self, "fail_with", None):
            raise gemini.GeminiError(*self.fail_with)
        if body and body.get("generationConfig", {}).get("maxOutputTokens") == 16:
            return {"candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}]}
        last = body["contents"][-1]["parts"]
        if any("functionResponse" in p for p in last):
            return {"candidates": [{"content": {"role": "model", "parts": [{"text": "Kassada **pul bor**."}]}, "finishReason": "STOP"}],
                    "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 40}, "modelVersion": "gemini-3.8-flash"}
        return {"candidates": [{"content": {"role": "model", "parts": [
                    {"functionCall": {"name": "cash_summary", "args": {}}, "thoughtSignature": "SIG123"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 800, "candidatesTokenCount": 10}}

    def test_gemini_key_models_and_tool_loop(self):
        from unittest import mock

        with mock.patch("apps.ai.gemini._http", self.fake_http):
            r = self.api().patch("/api/ai/settings/", {"api_key": self.GKEY, "enabled": True}, format="json")
            self.assertEqual(r.status_code, 200, r.content)
            d = r.json()
            self.assertEqual((d["provider"], d["model"]), ("google", "gemini-3.8-flash"))  # eng yangi flash tanlandi
            self.assertEqual([m["id"] for m in d["models"]], ["gemini-3.8-flash", "gemini-3.5-flash-lite"])  # rasm/embedding yo'q
            self.assertNotIn(self.GKEY, str(d))
            self.assertTrue(self.api().post("/api/ai/settings/check/").json()["ok"])
            self.assertEqual(self.api().patch("/api/ai/settings/", {"model": "claude-opus-5-5"}, format="json").status_code, 400)
            _c, run, conv = AiTests.ask(self, "Kassa va bankda qancha pul bor?")
            self.assertEqual(run["status"], "done", run)
            self.assertIn("pul bor", conv["turns"][-1]["text"])
            # ikkinchi so'rov: vosita chaqiruvi imzosi bilan o'zgarmasdan qaytdi, natija functionResponse bo'ldi
            body = [b for p, b in self.sent if p.endswith(":generateContent") and b["generationConfig"]["maxOutputTokens"] != 16][-1]
            self.assertTrue(any(p.get("thoughtSignature") == "SIG123" for c in body["contents"] for p in c["parts"]))
            self.assertTrue(any(p.get("functionResponse", {}).get("name") == "cash_summary" for c in body["contents"] for p in c["parts"]))
            self.assertIn("systemInstruction", body)
            self.assertTrue(body["tools"][0]["functionDeclarations"])
            # limit tugasa — tushunarli xabar
            self.fail_with = (429, "Resource exhausted", "RESOURCE_EXHAUSTED")
            _c, run, _v = AiTests.ask(self, "Kassa?")
            self.assertEqual(run["status"], "error")
            self.assertIn("Gemini limiti", run["error"])
        # noto'g'ri kalit turi
        self.assertEqual(self.api().patch("/api/ai/settings/", {"api_key": "xyz" * 10}, format="json").status_code, 400)
