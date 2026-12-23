"""AI yordamchi API (/api/ai/). Suhbatni faqat egasi ko'radi — rahbar ham boshqaning suhbatini ocholmaydi."""
from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status as http
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.permissions import ModulePermission, TenantUser

from . import actions as ai_actions
from . import engine, gemini
from .models import AiAction, AiConversation, AiMessage, AiRun, AiSettings
from .secret import hint, seal
from .tools import ToolError

RATE_PER_MINUTE = 10
MAX_QUESTION = 2000
MAX_TURNS = 40  # bitta suhbatda savollar; ko'p bo'lsa — yangi suhbat (javob arzon va tez qoladi)


def ai_perm(module, read_only_ok=True):
    class _Perm(ModulePermission):
        def has_permission(self, request, view):
            view.module = module
            view.read_only_ok = read_only_ok
            return super().has_permission(request, view)

    _Perm.__name__ = f"ModulePermission_{module}"
    return _Perm


def _cfg():
    return AiSettings.objects.filter().first()


def _month_start():
    return timezone.localdate().replace(day=1)


def _used(user):
    return AiRun.objects.filter(user=user, started_at__date__gte=_month_start()).count()


def _cleanup(cfg):
    if cfg and cfg.retention_days:
        AiConversation.objects.filter(updated_at__lt=timezone.now() - timedelta(days=cfg.retention_days)).delete()


SUGGESTIONS = [
    # (guruh, matn, kerakli huquqlardan biri; bo'sh — hammaga)
    ("Hisobot", "Bu oy tushum va foyda qancha?", ["finance.pnl"]),
    ("Hisobot", "Kassa va bankda qancha pul bor?", ["finance.summary"]),
    ("Hisobot", "Mijozlar qarzi, kattasidan", ["finance.summary", "finance.settlements"]),
    ("Hisobot", "Shu oy oylik vedomost jami qancha?", ["hr.payroll"]),
    ("Ma'lumot", "Muddati o'tgan buyurtmalar", ["orders"]),
    ("Ma'lumot", "Qarzi bor buyurtmalar, kattasidan", ["orders"]),
    ("Ma'lumot", "Minimaldan kam qolgan materiallar", ["warehouse.stock"]),
    ("Ma'lumot", "Ishlab chiqarishda qaysi ishlar kechikyapti?", ["production.dash", "production.board", "production.jobs"]),
    ("Dastur bo'yicha", "Sotuvni qanday qaytaraman?", ["sales", "sales_returns"]),
    ("Dastur bo'yicha", "Buyurtmani ishlab chiqarishga qanday beraman?", ["orders", "production.jobs"]),
    ("Dastur bo'yicha", "Bosqichni bajarildi deb qanday belgilayman?", ["production.board"]),
    ("Dastur bo'yicha", "Xodimga qanday login beraman?", ["company.employees"]),
    # amal namunalari — yuborilmaydi, yozish maydoniga qo'yiladi (xodim o'z ma'lumotini yozadi)
    ("Amal", "Yangi buyurtma: Ali Valiyev, 5000$, 50 kv termo, muddat 29 dekabr", ["ai.actions"]),
    ("Amal", "3220 buyurtmaga 2 mln so'm to'lov keldi, naqd", ["ai.actions"]),
    ("Amal", "3220 buyurtmani tayyor holatiga o'tkaz", ["ai.actions"]),
]


def _suggestions(user):
    out = {}
    for group, text, need in SUGGESTIONS:
        if group == "Amal" and not ai_actions.available(user, _cfg()):
            continue
        if not need or any(user.can(k, "edit" if k == "ai.actions" else "view") for k in need):
            out.setdefault(group, [])
            if len(out[group]) < 3:
                out[group].append(text)
    return [{"group": g, "items": items} for g, items in out.items()]


@api_view(["GET"])
@permission_classes([TenantUser])
def guide_view(request):
    """Qo'llanma (mobil ilova uchun): saytdagi bilan bitta matn, xodimga ko'rinadigan boblar. AI yoqilmagan bo'lsa ham ishlaydi."""
    from .guide import for_user

    return Response(for_user(request.user))


@api_view(["GET"])
@permission_classes([ai_perm(("ai", "ai.settings"))])
def status_view(request):
    cfg = _cfg()
    _cleanup(cfg)
    u = request.user
    used = _used(u)
    limit = cfg.user_limit if cfg else 0
    return Response({
        "enabled": bool(cfg and cfg.enabled), "connected": bool(cfg and cfg.api_key),
        "model": cfg.model if cfg else None, "model_label": engine.model_label(cfg) if cfg else None, "provider": cfg.provider if cfg else None,
        "can_chat": u.can("ai"), "can_settings": u.can("ai.settings"), "can_edit_settings": u.can("ai.settings", "edit"),
        "can_actions": bool(ai_actions.available(u, cfg)), "can_log": u.can("ai.log"),
        "read_only": bool(u.company and u.company.read_only),
        "limit": limit, "used": used, "left": max(0, limit - used) if limit else None,
        "suggestions": _suggestions(u),
    })


# ------------------------------------------------------------------ sozlamalar va sarf
def _settings_data(cfg):
    return {
        "enabled": cfg.enabled, "provider": cfg.provider, "connected": bool(cfg.api_key), "key_hint": cfg.key_hint,
        "model": cfg.model, "user_limit": cfg.user_limit, "retention_days": cfg.retention_days,
        "actions_enabled": cfg.actions_enabled, "money_actions": cfg.money_actions,
        "checked_at": cfg.checked_at, "check_error": cfg.check_error, "updated_at": cfg.updated_at,
        "models": ([{"id": m["id"], "label": m["label"], "price_in": None, "price_out": None} for m in cfg.model_list or []]
                   if cfg.provider == AiSettings.Provider.GOOGLE else
                   [{"id": k, "label": v[0], "price_in": str(v[1]), "price_out": str(v[2])} for k, v in engine.MODELS.items()]),
    }


@api_view(["GET", "PATCH"])
@permission_classes([ai_perm("ai.settings", read_only_ok=False)])
def settings_view(request):
    cfg, _ = AiSettings.objects.get_or_create(company_id=request.user.company_id)
    if request.method == "GET":
        return Response(_settings_data(cfg))
    d = request.data
    changed = []
    if "api_key" in d:
        raw = (d.get("api_key") or "").strip()
        if raw and len(raw) < 20:
            raise ValidationError({"api_key": "Kalit juda qisqa"})
        if raw.startswith("AIza"):  # Google AI Studio (Gemini)
            try:
                found = gemini.list_models(raw)
            except gemini.GeminiError as e:
                raise ValidationError({"api_key": gemini.explain(e)})
            if not found:
                raise ValidationError({"api_key": "Bu Gemini kalitida matn modeli topilmadi"})
            cfg.provider, cfg.model_list = AiSettings.Provider.GOOGLE, found
            if not any(m["id"] == cfg.model for m in found):
                cfg.model = found[0]["id"]
        elif raw.startswith("sk-"):
            cfg.provider, cfg.model_list = AiSettings.Provider.ANTHROPIC, []
            if cfg.model not in engine.MODELS:
                cfg.model = "claude-opus-5-5"
        elif raw:
            raise ValidationError({"api_key": "Kalit «sk-ant-» (Claude, console.anthropic.com) yoki «AIza» (Gemini, aistudio.google.com) bilan boshlanadi"})
        cfg.api_key, cfg.key_hint = (seal(raw), hint(raw)) if raw else ("", "")
        cfg.checked_at, cfg.check_error = None, ""
        changed.append("kalit " + (f"almashtirildi ({cfg.get_provider_display()})" if raw else "o'chirildi"))
        if not raw:
            cfg.enabled = False  # kalitsiz ishlamaydi
    if "model" in d:
        if not engine.model_ok(cfg, d["model"]):
            raise ValidationError({"model": "Noma'lum model"})
        cfg.model = d["model"]
        changed.append(f"model: {cfg.model}")
    for f, lo, hi in (("user_limit", 0, 100000), ("retention_days", 7, 3650)):
        if f in d:
            try:
                v = int(d[f] or 0)
            except (TypeError, ValueError):
                raise ValidationError({f: "Butun son kiriting"})
            if not lo <= v <= hi:
                raise ValidationError({f: f"{lo}–{hi} oralig'ida bo'lsin"})
            setattr(cfg, f, v)
    for f, label in (("actions_enabled", "amallar"), ("money_actions", "pul amallari")):
        if f in d:
            setattr(cfg, f, bool(d[f]))
            changed.append(f"{label}: " + ("yoqildi" if d[f] else "o'chirildi"))
    if "enabled" in d:
        on = bool(d["enabled"])
        if on and not cfg.api_key:
            raise ValidationError({"enabled": "Avval AI kalitini kiriting (Claude yoki Gemini)"})
        cfg.enabled = on
        changed.append("yoqildi" if on else "o'chirildi")
    cfg.save()
    if changed:  # kompaniya tarixiga (Kompaniya → Tarix)
        from apps.core.models import AuditLog

        AuditLog.objects.create(user=request.user, action=AuditLog.Action.UPDATE, entity="ai_settings", entity_id=cfg.id,
                                title="AI yordamchi sozlamalari", changes={"O'zgarish": [None, ", ".join(changed)]})
    return Response(_settings_data(cfg))


@api_view(["POST"])
@permission_classes([ai_perm("ai.settings:edit", read_only_ok=False)])
def check_view(request):
    cfg, _ = AiSettings.objects.get_or_create(company_id=request.user.company_id)
    if not cfg.api_key:
        raise ValidationError({"api_key": "Kalit kiritilmagan"})
    ok, msg = engine.check_key(cfg)
    cfg.checked_at = timezone.now()
    cfg.check_error = "" if ok else msg
    cfg.save(update_fields=["checked_at", "check_error"])
    return Response({"ok": ok, "message": msg, **_settings_data(cfg)})


@api_view(["GET"])
@permission_classes([ai_perm("ai.settings")])
def usage_view(request):
    m = request.query_params.get("month")
    try:
        start = timezone.datetime.fromisoformat((m or "")[:7] + "-01").date() if m else _month_start()
    except ValueError:
        raise ValidationError({"month": "YYYY-MM"})
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    rng = Q(created_at__date__gte=start, created_at__date__lt=end)
    per = (AiMessage.objects.filter(rng).values("conversation__user", "conversation__user__first_name", "conversation__user__last_name",
                                               "conversation__user__username")
           .annotate(questions=Count("id", filter=Q(role=AiMessage.Role.USER)), cost=Sum("cost"),
                     tokens_in=Sum("tokens_in"), tokens_out=Sum("tokens_out"), cache_read=Sum("cache_read"))
           .order_by("-cost"))
    rows = []
    for r in per:
        name = f"{r['conversation__user__first_name'] or ''} {r['conversation__user__last_name'] or ''}".strip() or r["conversation__user__username"]
        rows.append({"user": r["conversation__user"], "name": name, "questions": r["questions"], "cost": str(round(r["cost"] or 0, 4)),
                     "tokens_in": r["tokens_in"] or 0, "tokens_out": r["tokens_out"] or 0, "cache_read": r["cache_read"] or 0})
    total = sum((float(r["cost"]) for r in rows), 0.0)
    return Response({"month": start.isoformat(), "rows": rows, "questions": sum(r["questions"] for r in rows),
                     "cost": f"{total:.4f}", "note": "Taxminiy, USD. Aniq hisob — Anthropic Console → Usage"})


# ------------------------------------------------------------------ suhbatlar
def _conv_brief(c):
    return {"id": c.id, "title": c.title or "Yangi suhbat", "pinned": c.pinned, "updated_at": c.updated_at, "created_at": c.created_at,
            "running": getattr(c, "running", None)}


def _own(request, pk):
    return get_object_or_404(AiConversation, pk=pk, user=request.user)


def _run_data(r):
    acts = [ai_actions.card(a) for a in r.actions.select_related("user").order_by("id")]
    return {"id": r.id, "status": r.status, "steps": r.steps, "error": r.error, "started_at": r.started_at, "finished_at": r.finished_at,
            "actions": acts}


def _turns(conv):
    """Ko'rsatish uchun: savol va javoblar (vosita natijalari va fikrlash bloklari ko'rsatilmaydi)."""
    msgs = list(conv.messages.select_related("run").order_by("id"))
    runs = {r.id: r for r in conv.runs.all()}
    out = []
    for m in msgs:
        if m.role == AiMessage.Role.USER:
            r = runs.get(m.run_id)
            out.append({"id": m.id, "role": "user", "text": m.text, "created_at": m.created_at, "run": _run_data(r) if r else None})
        elif m.role == AiMessage.Role.ASSISTANT and m.text:
            if out and out[-1]["role"] == "assistant" and out[-1]["run_id"] == m.run_id:
                out[-1]["text"] += "\n\n" + m.text
            else:
                out.append({"id": m.id, "role": "assistant", "text": m.text, "created_at": m.created_at, "run_id": m.run_id})
    return out


@api_view(["GET", "POST"])
@permission_classes([ai_perm("ai:view")])
def conversations_view(request):
    if request.method == "POST":
        ctx = request.data.get("page_context") if isinstance(request.data.get("page_context"), dict) else {}
        c = AiConversation.objects.create(user=request.user, page_context=ctx)
        return Response(_conv_brief(c), status=http.HTTP_201_CREATED)
    qs = AiConversation.objects.filter(user=request.user)
    q = (request.query_params.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(messages__text__icontains=q)).distinct()
    qs = qs.annotate(running=Count("runs", filter=Q(runs__status=AiRun.Status.RUNNING)))
    return Response([_conv_brief(c) for c in qs[:100]])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([ai_perm("ai:view")])
def conversation_view(request, pk):
    c = _own(request, pk)
    if request.method == "DELETE":
        c.delete()
        return Response(status=http.HTTP_204_NO_CONTENT)
    if request.method == "PATCH":
        if "title" in request.data:
            c.title = str(request.data.get("title") or "")[:120]
        if "pinned" in request.data:
            c.pinned = bool(request.data.get("pinned"))
        c.save()
    return Response({**_conv_brief(c), "page_context": c.page_context, "turns": _turns(c)})


def _context_block(request, conv, page):
    u = request.user
    roles = ", ".join(r.name for r in u.all_roles()) or ("Kompaniya egasi" if u.is_owner else "—")
    branch = None
    if getattr(request, "branch_id", None):
        from apps.core.models import Branch

        branch = Branch.objects.filter(pk=request.branch_id).values_list("name", flat=True).first()
    name = f"{u.first_name} {u.last_name}".strip() or u.username
    parts = [f"bugun {timezone.localdate().isoformat()}", f"xodim: {name} ({roles})", f"filial: {branch or 'barcha filiallar'}"]
    if page:
        parts.append(f"ochiq sahifa: {str(page)[:120]}")
    return f"[Kontekst (tizim yozgan): {'; '.join(parts)}]"


@api_view(["POST"])
@permission_classes([ai_perm("ai:view")])
def send_view(request, pk):
    conv = _own(request, pk)
    text = (request.data.get("text") or "").strip()
    if not text:
        raise ValidationError({"text": "Savolni yozing"})
    if len(text) > MAX_QUESTION:
        raise ValidationError({"text": f"Savol {MAX_QUESTION} belgidan oshmasin"})
    cfg = _cfg()
    if not cfg or not cfg.enabled:
        raise PermissionDenied("Kompaniyada AI yordamchi yoqilmagan — rahbaringizga ayting")
    if not cfg.api_key:
        raise PermissionDenied("AI kaliti ulanmagan — rahbar Sarf va sozlamalarda kalitni kiritsin")
    if cfg.user_limit and _used(request.user) >= cfg.user_limit:
        raise PermissionDenied(f"Bu oy uchun savollar limiti tugadi ({cfg.user_limit} ta). Yangi limit keyingi oyning 1-kunidan.")
    if AiRun.objects.filter(user=request.user, started_at__gte=timezone.now() - timedelta(minutes=1)).count() >= RATE_PER_MINUTE:
        return Response({"detail": "Juda ko'p savol — biroz kuting"}, status=http.HTTP_429_TOO_MANY_REQUESTS)
    if conv.runs.filter(status=AiRun.Status.RUNNING).exists():
        raise ValidationError({"detail": "Oldingi javob hali tayyorlanmoqda"})
    if conv.messages.filter(role=AiMessage.Role.USER).count() >= MAX_TURNS:
        raise ValidationError({"detail": "Suhbat juda uzun bo'ldi — yangi suhbat oching"})
    page = request.data.get("page")
    run = AiRun.objects.create(conversation=conv, user=request.user)
    AiMessage.objects.create(conversation=conv, run=run, role=AiMessage.Role.USER, text=text,
                             content=[{"type": "text", "text": _context_block(request, conv, page)}, {"type": "text", "text": text}])
    if not conv.title:
        conv.title = text[:80]
    conv.save()
    return Response(_run_data(run), status=http.HTTP_201_CREATED)


def _own_run(request, pk):
    return get_object_or_404(AiRun, pk=pk, user=request.user)


@api_view(["GET"])
@permission_classes([ai_perm("ai:view")])
def run_view(request, pk):
    return Response(_run_data(_own_run(request, pk)))


@api_view(["POST"])
@permission_classes([ai_perm("ai:view")])
def step_view(request, pk):
    run = _own_run(request, pk)
    if run.status == AiRun.Status.RUNNING and run.started_at < timezone.now() - timedelta(minutes=10):
        engine._finish(run, AiRun.Status.ERROR, "Javob juda uzoq tayyorlandi — qayta so'rang")
    else:
        engine.step(run, getattr(request, "branch_id", None))
    run.refresh_from_db()
    return Response(_run_data(run))


@api_view(["POST"])
@permission_classes([ai_perm("ai:view")])
def cancel_view(request, pk):
    run = _own_run(request, pk)
    if run.status == AiRun.Status.RUNNING:
        engine._finish(run, AiRun.Status.CANCELLED, "To'xtatildi")
    return Response(_run_data(run))


# ------------------------------------------------------------------ amallar (tasdiqlash kartasi va jurnal)
def _expire_old():
    AiAction.objects.filter(status=AiAction.Status.PENDING, expires_at__lt=timezone.now()).update(
        status=AiAction.Status.EXPIRED, error="Qoralama eskirdi (10 daqiqa)")


@api_view(["GET"])
@permission_classes([ai_perm("ai:view")])
def actions_view(request):
    """Amallar jurnali: o'ziniki (ai) yoki hammasi (ai.log). ?scope=all&month=YYYY-MM&status=done"""
    _expire_old()
    qs = AiAction.objects.select_related("user")
    if request.query_params.get("scope") == "all":
        if not request.user.can("ai.log"):
            raise PermissionDenied("Barcha amallar jurnali — faqat «Amallar jurnali» huquqi bilan")
    else:
        qs = qs.filter(user=request.user)
    m = request.query_params.get("month")
    if m:
        try:
            start = timezone.datetime.fromisoformat(m[:7] + "-01").date()
        except ValueError:
            raise ValidationError({"month": "YYYY-MM"})
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        qs = qs.filter(created_at__date__gte=start, created_at__date__lt=end)
    if request.query_params.get("status"):
        qs = qs.filter(status=request.query_params["status"])
    counts = dict(qs.values_list("status").annotate(n=Count("id")).order_by())
    return Response({"counts": counts, "results": [ai_actions.card(a) for a in qs[:200]]})


@api_view(["POST"])
@permission_classes([ai_perm("ai:view", read_only_ok=False)])
def action_confirm_view(request, pk):
    get_object_or_404(AiAction, pk=pk, user=request.user)
    a = ai_actions.confirm(pk, request.user, getattr(request, "branch_id", None))
    return Response(ai_actions.card(a))


@api_view(["POST"])
@permission_classes([ai_perm("ai:view")])
def action_cancel_view(request, pk):
    get_object_or_404(AiAction, pk=pk, user=request.user)
    return Response(ai_actions.card(ai_actions.cancel(pk, request.user)))


@api_view(["POST"])
@permission_classes([ai_perm("ai:view", read_only_ok=False)])
def action_update_view(request, pk):
    """Kartada «O'zgartirish»: qiymatlar tuzatiladi, qoralama qayta tekshiriladi (hali bajarilmaydi)."""
    get_object_or_404(AiAction, pk=pk, user=request.user)
    try:
        a = ai_actions.update(pk, request.user, request.data.get("values") or {}, getattr(request, "branch_id", None))
    except ToolError as e:
        raise ValidationError({"detail": str(e)})
    return Response(ai_actions.card(a))
