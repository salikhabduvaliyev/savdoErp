"""Google Gemini ulanishi (kompaniyaning o'z kaliti, aistudio.google.com). Tashqi kutubxonasiz — REST.

Dvigatel Claude shaklida ishlaydi (system, tools, messages bloklari). Bu modul o'sha so'rovni Gemini generateContent
shakliga o'giradi va javobni yana Claude shaklidagi bloklarga qaytaradi. Gemini 3 ning "thoughtSignature" maydoni
blokda saqlanadi (gemini_part) va keyingi so'rovda o'zgarmasdan qaytariladi — aks holda vosita chaqiruvi rad etiladi."""
import json
import re
import urllib.error
import urllib.request
import uuid

BASE = "https://generativelanguage.googleapis.com/v1beta"
SKIP = ("image", "tts", "audio", "embedding", "live", "vision", "aqa", "robotics", "computer", "native", "learnlm", "gemma")


class GeminiError(Exception):
    def __init__(self, status, message, reason=""):
        super().__init__(message)
        self.status, self.message, self.reason = status, message, reason


def _http(key, path, body=None, timeout=60):
    req = urllib.request.Request(BASE + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode()).get("error", {})
        except Exception:  # noqa: BLE001
            err = {}
        reason = next((d.get("reason", "") for d in err.get("details", []) if isinstance(d, dict) and d.get("reason")), "")
        raise GeminiError(e.code, err.get("message") or str(e), reason or err.get("status", ""))
    except (urllib.error.URLError, TimeoutError) as e:
        raise GeminiError(0, f"ulanib bo'lmadi: {e}")


def list_models(key):
    """Kalit bilan ochiq matn modellari: [{"id", "label"}], eng mosi (flash, yangi) birinchi."""
    data = _http(key, "/models?pageSize=200", timeout=30)
    out = []
    for m in data.get("models", []):
        mid = (m.get("name") or "").split("/")[-1]
        if not mid.startswith("gemini") or "generateContent" not in (m.get("supportedGenerationMethods") or []):
            continue
        if any(w in mid for w in SKIP) or re.search(r"-\d{3,}$|exp|preview-\d", mid):
            continue
        out.append({"id": mid, "label": m.get("displayName") or mid})

    def rank(x):
        v = [int(n) for n in re.findall(r"\d+", x["id"].split("-")[1] if "-" in x["id"] else "")] or [0]
        mid = x["id"]
        kind = 0 if "flash" in mid and "lite" not in mid else 1 if "pro" in mid else 2
        return (-v[0], -(v[1] if len(v) > 1 else 0), kind, "preview" in mid, mid)

    return sorted(out, key=rank)


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Block(_Obj):
    def to_dict(self):
        return dict(self.__dict__)


def _content(c):
    return [{"type": "text", "text": c}] if isinstance(c, str) else list(c or [])


def _to_gemini(messages):
    names, out = {}, []
    for m in messages:
        parts = []
        for b in _content(m["content"]):
            t = b.get("type")
            if t == "text" and b.get("text"):
                parts.append(b.get("gemini_part") or {"text": b["text"]})
            elif t == "tool_use":
                names[b["id"]] = b["name"]
                parts.append(b.get("gemini_part") or {"functionCall": {"name": b["name"], "args": b.get("input") or {}}})
            elif t == "tool_result":
                raw = b.get("content")
                try:
                    val = json.loads(raw) if isinstance(raw, str) else raw
                except ValueError:
                    val = raw
                fr = {"name": names.get(b.get("tool_use_id"), "tool"), "response": val if isinstance(val, dict) else {"result": val}}
                if b.get("tool_use_id") and not str(b["tool_use_id"]).startswith("g_"):
                    fr["id"] = b["tool_use_id"]  # Gemini o'zi bergan chaqiruv raqami
                parts.append({"functionResponse": fr})
        if parts:
            role = "model" if m["role"] == "assistant" else "user"
            if out and out[-1]["role"] == role:
                out[-1]["parts"] += parts
            else:
                out.append({"role": role, "parts": parts})
    return out


def _text_of(system):
    if isinstance(system, str):
        return system
    return "\n\n".join(b.get("text", "") for b in system or [])


class _Messages:
    def __init__(self, key, timeout):
        self.key, self.timeout = key, timeout

    def create(self, model, messages, max_tokens=8000, system=None, tools=None, tool_choice=None, **_ignored):
        body = {"contents": _to_gemini(messages), "generationConfig": {"maxOutputTokens": max_tokens}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": _text_of(system)}]}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t.get("description", ""), "parametersJsonSchema": t["input_schema"]} for t in tools]}]
            mode = "NONE" if (tool_choice or {}).get("type") == "none" else "AUTO"
            body["toolConfig"] = {"functionCallingConfig": {"mode": mode}}
        data = _http(self.key, f"/models/{model}:generateContent", body, timeout=self.timeout)
        cand = (data.get("candidates") or [{}])[0]
        blocks, calls = [], 0
        for p in (cand.get("content") or {}).get("parts") or []:
            if p.get("thought"):
                continue
            if "functionCall" in p:
                calls += 1
                fc = p["functionCall"]
                blocks.append(_Block(type="tool_use", id=fc.get("id") or "g_" + uuid.uuid4().hex[:16], name=fc.get("name"),
                                     input=fc.get("args") or {}, gemini_part=p))
            elif p.get("text"):
                blocks.append(_Block(type="text", text=p["text"], **({"gemini_part": p} if p.get("thoughtSignature") else {})))
        reason = cand.get("finishReason") or ""
        if data.get("promptFeedback", {}).get("blockReason") or reason in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION"):
            stop = "refusal"
        elif calls:
            stop = "tool_use"
        elif reason == "MAX_TOKENS":
            stop = "max_tokens"
        else:
            stop = "end_turn"
        u = data.get("usageMetadata") or {}
        cached = int(u.get("cachedContentTokenCount") or 0)
        usage = _Obj(input_tokens=int(u.get("promptTokenCount") or 0) - cached,
                     output_tokens=int(u.get("candidatesTokenCount") or 0) + int(u.get("thoughtsTokenCount") or 0),
                     cache_read_input_tokens=cached, cache_creation_input_tokens=0)
        return _Obj(content=blocks, stop_reason=stop, model=data.get("modelVersion") or model, usage=usage)


class GeminiClient:
    """Dvigatel uchun Claude mijoziga o'xshash: client.messages.create / client.beta.messages.create."""

    def __init__(self, key, timeout=60):
        self.messages = _Messages(key, timeout)
        self.beta = _Obj(messages=self.messages)


def explain(e):
    msg = (e.message or "").lower()
    if e.status == 0:
        return "AI xizmatiga ulanib bo'lmadi — internet yoki xizmat ishlamayapti, keyinroq urinib ko'ring"
    if e.reason == "API_KEY_INVALID" or "api key not valid" in msg or e.status == 401:
        return "Gemini kaliti noto'g'ri yoki o'chirilgan — rahbar Sozlamalarda kalitni tekshirsin"
    if e.status == 429:
        return "Gemini limiti tugadi (bepul tarifda daqiqa/kunlik cheklov bor) — biroz keyin qayta urinib ko'ring"
    if e.status == 403:
        return "Gemini kalitida bu modelga ruxsat yo'q — Sozlamalarda boshqa model tanlang"
    if e.status == 404:
        return "Bu Gemini modeli topilmadi — Sozlamalarda boshqa model tanlang"
    if e.status == 400 and ("location" in msg or "region" in msg or "country" in msg):
        return "Gemini bu hududda ishlamaydi (Google cheklovi)"
    if e.status == 400:
        return "AI so'rovni qabul qilmadi — savolni boshqacha yozib ko'ring"
    return "AI xizmati vaqtincha ishlamayapti — keyinroq urinib ko'ring"
