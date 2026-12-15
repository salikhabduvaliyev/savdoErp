"""AI yordamchi: o'z kaliti, huquqlar (AI ham xodim huquqi bilan ko'radi), maxfiylik, qadamli javob. Soxta mijoz — pul sarflamaydi."""
from django.test import override_settings

from apps.ai import engine, tools
from apps.ai.models import AiConversation, AiMessage, AiRun, AiSettings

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
