// AI yordamchi: Suhbat (savol-javob, xodim huquqi doirasida) va Sarf va sozlamalar (o'z Claude yoki Gemini kaliti, model, limit).
// Javob qadamlar bilan tayyorlanadi: brauzer `runs/{id}/step/` ni qayta-qayta chaqiradi (serverda fon jarayoni shart emas).
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, canEdit, useAuth } from '../../auth'
import { confirmDialog, promptDialog } from '../../components/Confirm'
import Icon from '../../components/Icon'
import { Field, Loading, toast, useFetch } from '../../components/ui'
import { dateTime, num } from '../../format'
import { t } from '../../i18n'
import ActionCard from './ActionCard'
import AiActions from './AiActions'
import Markdown from './Markdown'
import './ai.css'

const TABS = [['chat', t("Suhbat"), 'ai'], ['actions', t("Amallar"), 'ai'], ['settings', t("Sarf va sozlamalar"), 'ai.settings']]

export default function AiPage() {
  const { tab: tabParam } = useParams()
  const nav = useNavigate()
  const { user } = useAuth()
  const tabs = TABS.filter(([, , key]) => can(user, key))
  const tab = tabs.some(([k]) => k === tabParam) ? tabParam : tabs[0]?.[0]
  return (
    <>
      {tabs.length > 1 && (
        <div className="tabs section-tabs">
          {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => nav(k === 'chat' ? '/ai' : `/ai/${k}`)}>{l}</button>)}
        </div>
      )}
      {tab === 'chat' && <Chat />}
      {tab === 'actions' && <AiActions />}
      {tab === 'settings' && <AiSettings />}
    </>
  )
}

// ------------------------------------------------------------------ suhbat
function dayGroup(iso) {
  const d = new Date(iso)
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const diff = Math.floor((today - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000)
  if (diff <= 0) return t("Bugun")
  if (diff === 1) return t("Kecha")
  if (diff < 7) return t("Shu hafta")
  return t("Oldinroq")
}

function Chat() {
  const { reloadMe } = useAuth()
  const status = useFetch('/ai/status/')
  const [params, setParams] = useSearchParams()
  const activeId = params.get('c') ? Number(params.get('c')) : null
  const [q, setQ] = useState('')
  const list = useFetch('/ai/conversations/', q ? { q } : undefined)
  const [conv, setConv] = useState(null)
  const [convError, setConvError] = useState(null)
  const [run, setRun] = useState(null) // ishlayotgan javob
  const [text, setText] = useState('')
  const [sendError, setSendError] = useState(null)
  const [sending, setSending] = useState(false)
  const [fresh, setFresh] = useState(false) // telefonda: yangi suhbat oynasi ochiq
  const loopRef = useRef(0) // qaysi tsikl tirik (sahifa almashsa — eskisi to'xtaydi)
  const endRef = useRef(null)
  const inputRef = useRef(null)
  const reloadList = list.reload

  const open = useCallback((id) => {
    setParams(id ? { c: String(id) } : {}, { replace: false })
  }, [setParams])

  const loadConv = useCallback(async (id) => {
    if (!id) { setConv(null); return null }
    try {
      const { data } = await api.get(`/ai/conversations/${id}/`)
      setConv(data)
      setConvError(null)
      return data
    } catch (e) {
      setConvError(errorText(e))
      return null
    }
  }, [])

  // javob tayyor bo'lguncha qadam-baqadam
  const drive = useCallback(async (r, convId) => {
    const me = ++loopRef.current
    let cur = r
    setRun(cur)
    let fails = 0
    while (cur && cur.status === 'running' && loopRef.current === me) {
      try {
        const { data } = await api.post(`/ai/runs/${cur.id}/step/`)
        cur = data
        fails = 0
        if (loopRef.current === me) setRun(cur)
      } catch (e) {
        if (++fails >= 3) { setSendError(errorText(e)); break }
        await new Promise((res) => setTimeout(res, 1500))
      }
    }
    if (loopRef.current !== me) return
    setRun(null)
    await loadConv(convId)
    reloadList()
    status.reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadConv, reloadList])

  // suhbat ochilganda: tugallanmagan javob bo'lsa — davom ettiramiz
  useEffect(() => {
    loopRef.current++
    setRun(null)
    setSendError(null)
    if (!activeId) { setConv(null); return }
    let alive = true
    loadConv(activeId).then((c) => {
      if (!alive || !c) return
      const last = [...c.turns].reverse().find((x) => x.role === 'user')
      if (last?.run?.status === 'running') drive(last.run, c.id)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- hisoblagich: eski tsiklni to'xtatish uchun ataylab
    return () => { alive = false; loopRef.current++ }
  }, [activeId, loadConv, drive])

  useEffect(() => { endRef.current?.scrollIntoView({ block: 'end' }) }, [conv?.turns?.length, run?.steps?.length])

  const st = status.data
  const blocked = st && (!st.enabled || !st.connected)
  const limitOver = st && st.limit > 0 && st.left === 0

  const send = async (question) => {
    const body = (question ?? text).trim()
    if (!body || run || sending) return
    setSending(true)
    setSendError(null)
    try {
      let id = activeId
      if (!id) {
        const { data } = await api.post('/ai/conversations/', {})
        id = data.id
      }
      const { data: r } = await api.post(`/ai/conversations/${id}/messages/`, { text: body })
      setText('')
      // savolni darhol ko'rsatamiz
      setConv((c) => ({ ...(c && c.id === id ? c : { id, title: body.slice(0, 80), turns: [] }), turns: [...(c && c.id === id ? c.turns : []), { id: `tmp${r.id}`, role: 'user', text: body, run: r }] }))
      if (id !== activeId) {
        loopRef.current++
        setParams({ c: String(id) })
        return // useEffect suhbatni yuklab, javobni davom ettiradi
      }
      reloadList()
      drive(r, id)
    } catch (e) {
      setSendError(errorText(e))
    } finally {
      setSending(false)
      inputRef.current?.focus()
    }
  }

  const enable = async () => {
    try {
      await api.patch('/ai/settings/', { enabled: true })
      toast(t("AI yordamchi yoqildi"))
      status.reload()
      reloadMe()
    } catch (e) { setSendError(errorText(e)) }
  }

  const stop = async () => {
    if (!run) return
    loopRef.current++
    try { await api.post(`/ai/runs/${run.id}/cancel/`) } catch { /* baribir to'xtaydi */ }
    setRun(null)
    loadConv(activeId)
  }

  const rename = async (c) => {
    const title = await promptDialog(t("Suhbat nomi"), c.title)
    if (title == null) return
    await api.patch(`/ai/conversations/${c.id}/`, { title })
    reloadList()
    if (c.id === activeId) loadConv(c.id)
  }
  const pin = async (c) => { await api.patch(`/ai/conversations/${c.id}/`, { pinned: !c.pinned }); reloadList() }
  const remove = async (c) => {
    if (!(await confirmDialog(t("«{name}» suhbati o'chirilsinmi?").replace('{name}', c.title), { danger: true, okText: t("O'chirish") }))) return
    await api.delete(`/ai/conversations/${c.id}/`)
    toast(t("Suhbat o'chirildi"))
    if (c.id === activeId) open(null)
    reloadList()
  }

  const groups = useMemo(() => {
    const out = []
    for (const c of list.data || []) {
      const g = c.pinned ? t("Qadalgan") : dayGroup(c.updated_at)
      let grp = out.find((x) => x.name === g)
      if (!grp) out.push(grp = { name: g, items: [] })
      grp.items.push(c)
    }
    return out
  }, [list.data])

  if (!status.data) return <Loading error={status.error} />

  const turns = conv?.turns || []
  const empty = !activeId || (conv && !turns.length)

  return (
    <div className={'ai-chat' + (activeId || fresh ? ' has-active' : '')}>
      <aside className="ai-side card">
        <div className="ai-side-head">
          <button className="btn primary" onClick={() => { open(null); setFresh(true); setTimeout(() => inputRef.current?.focus()) }}><Icon name="plus" size={16} />{t("Yangi suhbat")}</button>
        </div>
        <div className="ai-search">
          <Icon name="search" size={15} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Suhbatlardan qidirish")} aria-label={t("Suhbatlardan qidirish")} />
        </div>
        <nav className="ai-list" aria-label={t("Suhbatlar")}>
          {list.error && <div className="error">{list.error}</div>}
          {list.data && !list.data.length && <div className="ai-list-empty muted small">{q ? t("Hech narsa topilmadi") : t("Hali suhbat yo'q. Birinchi savolingizni yozing.")}</div>}
          {groups.map((g) => (
            <div key={g.name} className="ai-list-grp">
              <div className="ai-list-label">{g.name}</div>
              {g.items.map((c) => (
                <div key={c.id} className={'ai-item' + (c.id === activeId ? ' active' : '')}>
                  <button className="ai-item-main" onClick={() => open(c.id)} title={c.title}>
                    {c.pinned && <Icon name="pin" size={12} />}
                    <span className="ai-item-title">{c.title}</span>
                    {!!c.running && <span className="ai-dot" aria-label={t("Javob tayyorlanmoqda")} />}
                  </button>
                  <div className="ai-item-acts">
                    <button className="icon-btn" onClick={() => pin(c)} title={c.pinned ? t("Qadashni olish") : t("Qadash")} aria-label={c.pinned ? t("Qadashni olish") : t("Qadash")}><Icon name={c.pinned ? 'unpin' : 'pin'} size={14} /></button>
                    <button className="icon-btn" onClick={() => rename(c)} title={t("Nomini o'zgartirish")} aria-label={t("Nomini o'zgartirish")}><Icon name="edit" size={14} /></button>
                    <button className="icon-btn" onClick={() => remove(c)} title={t("O'chirish")} aria-label={t("O'chirish")}><Icon name="delete" size={14} /></button>
                  </div>
                </div>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      <section className="ai-main card">
        <div className="ai-main-head">
          {(activeId || fresh) && <button className="icon-btn ai-back" onClick={() => { setFresh(false); open(null) }} aria-label={t("Suhbatlar ro'yxati")}><Icon name="back" size={18} /></button>}
          <div className="ai-main-title">{activeId ? (conv?.title || '…') : t("AI yordamchi")}</div>
          <span className="ai-model muted small">{st.model_label || ''}</span>
        </div>

        <div className="ai-scroll" aria-live="polite">
          {convError && <div className="error">{convError}</div>}
          {empty && <Welcome st={st} onPick={(s) => send(s)} onFill={(s) => { setText(s); setTimeout(() => inputRef.current?.focus()) }} disabled={blocked || limitOver} />}
          {turns.map((m) => (m.role === 'user'
            ? <div key={m.id} className="ai-q"><div className="ai-q-bubble">{m.text}</div></div>
            : <Answer key={m.id} m={m} run={turns.find((u) => u.role === 'user' && u.run?.id === m.run_id)?.run} readOnly={st.read_only} />))}
          {conv && turns.length > 0 && <Tail turns={turns} run={run} />}
          <div ref={endRef} />
        </div>

        <Composer
          inputRef={inputRef} text={text} setText={setText} onSend={() => send()} onStop={stop} onEnable={enable}
          running={!!run} sending={sending} error={sendError} st={st} blocked={blocked} limitOver={limitOver}
        />
      </section>
    </div>
  )
}

function Welcome({ st, onPick, onFill, disabled }) {
  return (
    <div className="ai-welcome">
      <div className="ai-welcome-ic"><Icon name="ai" size={26} /></div>
      <h2>{t("Nima bilmoqchisiz?")}</h2>
      <p className="muted">{t("Buyurtmalar, ombor, moliya, xodimlar va dastur bilan ishlash bo'yicha so'rang. Siz ko'ra oladigan ma'lumotlardan javob beradi, hech narsani o'zgartirmaydi.")}</p>
      {st.suggestions.length > 0 && (
        <div className="ai-sugg">
          {st.suggestions.map((g) => (
            <div key={g.group} className="ai-sugg-grp">
              <div className="ai-list-label">{t(g.group)}</div>
              {g.items.map((s) => <button key={s} className="ai-sugg-btn" disabled={disabled} onClick={() => (g.group === 'Amal' ? onFill(t(s)) : onPick(t(s)))}>{t(s)}</button>)}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function Steps({ steps, live }) {
  if (!steps?.length && !live) return null
  return (
    <div className="ai-steps">
      {(steps || []).map((s, i) => (
        <span key={i} className={'ai-step' + (s.ok ? '' : ' bad')} title={s.label}>
          <Icon name={s.ok ? 'check' : 'alert'} size={13} />
          {s.page && s.ok ? <Link to={s.page}>{s.source || s.label}</Link> : <span>{s.source || s.label}</span>}
        </span>
      ))}
      {live && <span className="ai-step live"><span className="ai-spin" />{steps?.length ? t("Javob yozilmoqda…") : t("Ma'lumot qidirilmoqda…")}</span>}
    </div>
  )
}

function Answer({ m, run, readOnly }) {
  const copy = async () => {
    try { await navigator.clipboard.writeText(m.text); toast(t("Nusxa olindi")) } catch { toast(t("Nusxa olinmadi"), true) }
  }
  return (
    <div className="ai-a">
      <div className="ai-a-ic"><Icon name="ai" size={16} /></div>
      <div className="ai-a-body">
        {run?.steps?.length > 0 && <Steps steps={run.steps} />}
        <Markdown text={m.text} />
        {(run?.actions || []).map((a) => <ActionCard key={a.id} action={a} readOnly={readOnly} />)}
        <div className="ai-a-foot">
          <span className="muted small">{dateTime(m.created_at)}</span>
          <button className="link-btn small" onClick={copy}><Icon name="copy" size={13} />{t("Nusxa")}</button>
        </div>
      </div>
    </div>
  )
}

/** Oxirgi savol: javob kutilmoqda, xato yoki to'xtatilgan */
function Tail({ turns, run }) {
  const last = turns[turns.length - 1]
  if (run) return <div className="ai-a"><div className="ai-a-ic"><Icon name="ai" size={16} /></div><div className="ai-a-body"><Steps steps={run.steps} live /></div></div>
  if (last.role !== 'user' || !last.run) return null
  if (last.run.status === 'error') return <div className="ai-a"><div className="ai-a-ic warn"><Icon name="alert" size={16} /></div><div className="ai-a-body"><div className="error">{last.run.error || t("Javob olinmadi")}</div><div className="muted small">{t("Savolni qayta yuboring yoki boshqacha yozing.")}</div></div></div>
  if (last.run.status === 'cancelled') return <div className="ai-a"><div className="ai-a-body muted small">{t("To'xtatildi")}</div></div>
  return null
}

function Composer({ inputRef, text, setText, onSend, onStop, running, sending, error, st, blocked, limitOver, onEnable }) {
  let lock = null
  if (!st.enabled && st.connected && st.can_edit_settings && !st.read_only) lock = <>{t("AI yordamchi o'chirilgan.")} <button className="btn primary sm" onClick={onEnable}><Icon name="ai" size={14} />{t("Yoqish")}</button></>
  else if (!st.enabled) lock = st.can_settings ? <>{t("AI yordamchi o'chirilgan.")} <Link to="/ai/settings">{t("Sozlamalarda yoqing")}</Link></> : t("Kompaniyada AI yordamchi yoqilmagan — rahbaringizga ayting.")
  else if (!st.connected) lock = st.can_settings ? <>{t("AI kaliti ulanmagan.")} <Link to="/ai/settings">{t("Kalitni kiriting")}</Link></> : t("AI kaliti ulanmagan — rahbaringizga ayting.")
  else if (limitOver) lock = t("Bu oy uchun savollar limiti tugadi. Yangi limit keyingi oyning 1-kunidan.")
  const onKey = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); onSend() }
  }
  return (
    <div className="ai-compose">
      {error && <div className="error">{error}</div>}
      {lock ? <div className="ai-lock"><Icon name="lock" size={15} />{lock}</div> : (
        <div className="ai-compose-box">
          <textarea
            ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} rows={1} maxLength={2000}
            placeholder={t("Savolingizni yozing…")} aria-label={t("Savol")} disabled={blocked}
          />
          {running
            ? <button className="btn" onClick={onStop}><Icon name="stop" size={14} />{t("To'xtatish")}</button>
            : <button className="btn primary" onClick={onSend} disabled={!text.trim() || sending}><Icon name="send" size={16} />{t("Yuborish")}</button>}
        </div>
      )}
      <div className="ai-compose-note muted small">
        {st.limit > 0 && <span>{t("Bu oy qoldi")}: {st.left} / {st.limit}. </span>}
        {t("AI xato qilishi mumkin — muhim raqamlarni manbadan tekshiring.")}
      </div>
    </div>
  )
}

// ------------------------------------------------------------------ sozlamalar va sarf
function AiSettings() {
  const { user, reloadMe } = useAuth()
  const s = useFetch('/ai/settings/')
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const usage = useFetch('/ai/usage/', { month })
  const [key, setKey] = useState('')
  const [form, setForm] = useState(null)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const editable = canEdit(user, 'ai.settings')
  const readOnly = !!user.company?.read_only

  useEffect(() => {
    if (s.data) setForm({ model: s.data.model, user_limit: String(s.data.user_limit), retention_days: String(s.data.retention_days) })
  }, [s.data])

  if (!s.data || !form) return <Loading error={s.error} />
  const d = s.data

  const patch = async (body, msg) => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.patch('/ai/settings/', body)
      s.setData(data)
      toast(msg || t("Saqlandi"))
      reloadMe()
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    } finally { setBusy(false) }
  }
  const saveKey = async (e) => {
    e.preventDefault()
    if (!key.trim()) return
    // birinchi kalit — AI darhol yoqiladi (alohida belgini izlab o'tirmaslik uchun)
    if (await patch({ api_key: key.trim(), ...(d.enabled ? {} : { enabled: true }) }, d.enabled ? t("Kalit saqlandi") : t("Kalit saqlandi, AI yordamchi yoqildi"))) {
      setKey('')
      check()
    }
  }
  const removeKey = async () => {
    if (!(await confirmDialog(t("AI kaliti o'chirilsinmi? AI yordamchi ishlamay qoladi."), { danger: true, okText: t("O'chirish") }))) return
    patch({ api_key: '' }, t("Kalit o'chirildi"))
  }
  const check = async () => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.post('/ai/settings/check/')
      s.setData(data)
      toast(data.ok ? t("Kalit ishlayapti") : data.message, !data.ok)
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }
  const saveForm = (e) => {
    e.preventDefault()
    patch({ model: form.model, user_limit: Number(form.user_limit || 0), retention_days: Number(form.retention_days || 90) })
  }
  const model = d.models.find((m) => m.id === form.model)
  const off = !editable || readOnly || busy

  return (
    <div className="ai-settings">
      <div className="page-head">
        <div><h1>{t("Sarf va sozlamalar")}</h1><div className="page-sub">{t("Kompaniyaning o'z AI hisobi (Claude yoki Gemini): sarf to'g'ridan-to'g'ri xizmatning o'zida, kompaniya hisobidan")}</div></div>
      </div>
      {readOnly && <div className="note">{t("Muddat tugagan: sozlamalarni faqat ko'rish mumkin.")}</div>}
      {error && <div className="error">{error}</div>}

      <div className="ai-set-grid">
        <div className="card ai-set-card">
          <div className="ai-set-row">
            <div>
              <div className="bold">{t("AI yordamchi")} <span className={'badge ' + (d.enabled ? 'b-done' : 'b-draft')}>{d.enabled ? t("Yoqilgan") : t("O'chirilgan")}</span></div>
              <div className="muted small">{d.enabled ? t("Yoqilgan — huquqi bor xodimlar savol bera oladi") : t("O'chirilgan — menyuda faqat sozlay oladiganlarga ko'rinadi")}</div>
            </div>
            {d.enabled
              ? <button type="button" className="btn" disabled={off} onClick={() => patch({ enabled: false }, t("AI yordamchi o'chirildi"))}>{t("O'chirish")}</button>
              : <button type="button" className="btn primary" disabled={off || !d.connected} onClick={() => patch({ enabled: true }, t("AI yordamchi yoqildi"))}><Icon name="ai" size={16} />{t("Yoqish")}</button>}
          </div>
          {!d.connected && <div className="muted small">{t("Yoqish uchun avval AI kalitini kiriting.")}</div>}

          <div className="ai-set-sep" />
          <div className="ai-set-row">
            <div>
              <div className="bold">{t("AI orqali amallar")}</div>
              <div className="muted small">{t("Buyurtma yaratish, holat, rezerv, hodisa, bosqichni bajarish. AI faqat tayyorlaydi — xodim tasdiqlaydi")}</div>
            </div>
            <button type="button" className={'btn' + (d.actions_enabled ? '' : ' primary')} disabled={off}
              onClick={() => patch({ actions_enabled: !d.actions_enabled })}>{d.actions_enabled ? t("O'chirish") : t("Yoqish")}</button>
          </div>
          {d.actions_enabled && (
            <div className="ai-set-row">
              <div>
                <div className="bold">{t("Pul amallari")}</div>
                <div className="muted small">{t("Buyurtma va sotuvga to'lov qabul qilish")}</div>
              </div>
              <button type="button" className={'btn' + (d.money_actions ? '' : ' primary')} disabled={off}
                onClick={() => patch({ money_actions: !d.money_actions })}>{d.money_actions ? t("O'chirish") : t("Yoqish")}</button>
            </div>
          )}
          <div className="muted small">{t("Amalni xodim faqat o'z huquqi bo'lsa bajaradi. Rollarda «AI orqali amallar» huquqini bering.")}</div>

          <div className="ai-set-sep" />
          <div className="bold">{t("AI kaliti")}{d.connected && <span className="muted"> · {d.provider === 'google' ? 'Gemini (Google)' : 'Claude (Anthropic)'}</span>}</div>
          {d.connected ? (
            <div className="ai-key">
              <code>{d.key_hint}</code>
              {d.checked_at && (d.check_error
                ? <span className="badge b-cancelled">{t("Xato")}</span>
                : <span className="badge b-done">{t("Ishlayapti")}</span>)}
              {editable && !readOnly && <>
                <button className="btn sm" onClick={check} disabled={busy}><Icon name="refresh" size={14} />{t("Tekshirish")}</button>
                <button className="btn sm ghost" onClick={removeKey} disabled={busy}><Icon name="delete" size={14} />{t("O'chirish")}</button>
              </>}
            </div>
          ) : <div className="muted small">{t("Kalit kiritilmagan")}</div>}
          {d.check_error && <div className="error">{d.check_error}</div>}
          {d.checked_at && !d.check_error && <div className="muted small">{t("Oxirgi tekshiruv")}: {dateTime(d.checked_at)}</div>}
          {editable && !readOnly && (
            <form className="ai-key-form" onSubmit={saveKey}>
              <Field label={d.connected ? "Yangi kalit bilan almashtirish" : "Kalit"} full>
                <input type="password" autoComplete="off" spellCheck={false} value={key} onChange={(e) => setKey(e.target.value)} placeholder="sk-ant-…  /  AIza…" />
              </Field>
              <button className="btn primary" disabled={!key.trim() || busy}><Icon name="key" size={16} />{t("Kalitni saqlash")}</button>
            </form>
          )}
          <div className="ai-help muted small">
            <div>{t("Kalit qayerdan olinadi — ikkitadan biri:")}</div>
            <ol>
              <li><b>Claude</b> — {t("console.anthropic.com: ro'yxatdan o'ting, Billing'da balansni to'ldiring, API keys → Create key. Amallarda eng aniq.")}</li>
              <li><b>Gemini</b> — {t("aistudio.google.com: Google akkaunt bilan kiring, Get API key → Create API key. Bepul limiti bor, karta shart emas.")}</li>
            </ol>
            <div>{t("Claude Pro, ChatGPT Plus kabi oylik obunalar ulanmaydi — ular dasturlar uchun kalit bermaydi.")}</div>
            <div>{t("Kalit serverda shifrlangan holda saqlanadi va hech kimga qayta ko'rsatilmaydi.")}</div>
          </div>
        </div>

        <form className="card ai-set-card" onSubmit={saveForm}>
          <div className="bold">{t("Ishlash tartibi")}</div>
          <Field label="Model" full>
            <select value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} disabled={off}>
              {d.models.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </select>
          </Field>
          {model && model.price_in == null && <div className="muted small">{t("Gemini: bepul tarifda pul olinmaydi (daqiqa va kunlik limit bor). Pullik tarif sarfi Google AI Studio'da ko'rinadi.")}</div>}
          {model && model.price_in != null && <div className="muted small">{t("Narx (1 mln token)")}: {t("kirish")} ${model.price_in}, {t("chiqish")} ${model.price_out}. {t("Bitta savol odatda bir necha sent turadi.")}</div>}
          <Field label="Xodimga oyiga savol limiti" full>
            <input type="number" min="0" max="100000" value={form.user_limit} onChange={(e) => setForm({ ...form, user_limit: e.target.value })} disabled={off} />
          </Field>
          <div className="muted small">{t("0 — cheklanmagan.")}</div>
          <Field label="Suhbatlar saqlanadi (kun)" full>
            <input type="number" min="7" max="3650" value={form.retention_days} onChange={(e) => setForm({ ...form, retention_days: e.target.value })} disabled={off} />
          </Field>
          {editable && !readOnly && <div className="form-actions"><button className="btn primary" disabled={busy}><Icon name="save" size={16} />{t("Saqlash")}</button></div>}
        </form>
      </div>

      <div className="card">
        <div className="card-head ai-usage-head">
          <div><div className="bold">{t("Sarf")}</div><div className="muted small">{usage.data?.note ? t(usage.data.note) : ''}</div></div>
          <input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} aria-label={t("Oy")} />
        </div>
        {!usage.data ? <Loading error={usage.error} /> : !usage.data.rows.length ? <div className="empty">{t("Bu oyda savol berilmagan")}</div> : (
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th>{t("Xodim")}</th><th className="num">{t("Savollar")}</th><th className="num">{t("Token (kirish / chiqish)")}</th><th className="num">{t("Sarf, USD")}</th></tr></thead>
              <tbody>
                {usage.data.rows.map((r) => (
                  <tr key={r.user}><td>{r.name}</td><td className="num">{num(r.questions)}</td><td className="num">{num(r.tokens_in + r.cache_read)} / {num(r.tokens_out)}</td><td className="num">${Number(r.cost).toFixed(2)}</td></tr>
                ))}
              </tbody>
              <tfoot><tr><td className="bold">{t("Jami")} · {usage.data.month.slice(0, 7)}</td><td className="num bold">{num(usage.data.questions)}</td><td /><td className="num bold">${Number(usage.data.cost).toFixed(2)}</td></tr></tfoot>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
