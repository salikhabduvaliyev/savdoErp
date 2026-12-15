// Tasdiqlash kartasi: AI tayyorlagan amal. Tasdiqlanmaguncha hech narsa yozilmaydi; tasdiqlangach saytning o'sha amali bajariladi.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import Icon from '../../components/Icon'
import { toast } from '../../components/ui'
import { dateTime } from '../../format'
import { t } from '../../i18n'

const BADGE = { pending: 'b-new', done: 'b-done', cancelled: 'b-cancelled', expired: 'b-draft', error: 'b-cancelled' }

function useLeft(until, on) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!on) return undefined
    const id = setInterval(() => setNow(Date.now()), 15000)
    return () => clearInterval(id)
  }, [on])
  return Math.min(10, Math.max(0, Math.ceil((new Date(until).getTime() - now) / 60000)))
}

// eslint-disable-next-line react-refresh/only-export-components
export const amountText = (a) => (a.amount == null ? '' : `${Number(a.amount).toLocaleString('ru-RU').replace(/,/g, ' ')} ${a.currency === 'UZS' ? "so'm" : a.currency}`)

const optOf = (o) => (Array.isArray(o) ? o : [o, o])

// «O'zgartirish»: kartaning o'zida qiymatlarni tuzatish — qoralama qaytadan tekshiriladi, hali bajarilmaydi
function EditForm({ a, onSaved, onClose }) {
  const [vals, setVals] = useState(() => Object.fromEntries(a.form.map((f) => [f.name, f.value ?? ''])))
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k, v) => { setVals((p) => ({ ...p, [k]: v })); setErr('') }
  const save = async (e) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    try {
      const { data } = await api.post(`/ai/actions/${a.id}/update/`, { values: vals })
      onSaved(data)
    } catch (ex) {
      setErr(errorText(ex))
    } finally { setBusy(false) }
  }
  return (
    <form className="ai-action-form" onSubmit={save}>
      {a.form.map((f) => {
        const id = `aif-${a.id}-${f.name}`
        return (
          <label key={f.name} htmlFor={id}>
            <span>{t(f.label)}</span>
            {f.type === 'select' ? (
              <select id={id} value={vals[f.name]} onChange={(e) => set(f.name, e.target.value)}>
                {(f.options || []).map((o) => { const [v, l] = optOf(o); return <option key={v} value={v}>{t(l)}</option> })}
              </select>
            ) : (
              <input id={id} type={f.type === 'number' ? 'number' : f.type === 'date' ? 'date' : 'text'} step="any"
                value={vals[f.name]} onChange={(e) => set(f.name, e.target.value)} />
            )}
          </label>
        )
      })}
      {err && <div className="error" role="alert">{err}</div>}
      <div className="ai-action-btns">
        <button className="btn primary" type="submit" disabled={busy}><Icon name="check" size={16} />{t("Saqlash")}</button>
        <button className="btn ghost" type="button" onClick={onClose} disabled={busy}>{t("Bekor qilish")}</button>
      </div>
    </form>
  )
}

export default function ActionCard({ action, onChanged, readOnly }) {
  const [a, setA] = useState(action)
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState(false)
  useEffect(() => setA(action), [action])
  const pending = a.status === 'pending'
  const left = useLeft(a.expires_at, pending)
  const expired = pending && left <= 0

  const act = async (what) => {
    if (busy) return
    setBusy(true)
    try {
      const { data } = await api.post(`/ai/actions/${a.id}/${what}/`)
      setA(data)
      if (data.status === 'done') toast(t("Bajarildi"))
      else if (data.status === 'error' || data.status === 'expired') toast(data.error || t("Bajarilmadi"), true)
      onChanged?.(data)
    } catch (e) {
      toast(errorText(e), true)
    } finally { setBusy(false) }
  }

  return (
    <div className={'ai-action is-' + a.status} role="group" aria-label={a.title}>
      <div className="ai-action-head">
        <Icon name={a.status === 'done' ? 'check' : 'zap'} size={16} />
        <span className="ai-action-title">{t(a.title)}</span>
        <span className={'badge ' + (BADGE[expired ? 'expired' : a.status] || '')}>{expired ? t("Eskirdi") : t(a.status_display)}</span>
      </div>
      <dl className="ai-action-lines">
        {a.lines.map(([k, v]) => <div key={k}><dt>{t(k)}</dt><dd>{v}</dd></div>)}
      </dl>
      {a.note && <div className="ai-action-note">{a.note}</div>}
      {a.status === 'error' && <div className="error">{a.error}</div>}
      {a.status === 'expired' && <div className="muted small">{a.error || t("Qoralama eskirdi — AI dan qayta so'rang")}</div>}
      {a.status === 'done' && (
        <div className="ai-action-done">
          <Icon name="check" size={14} />{t("Bajarildi")} · {dateTime(a.confirmed_at)}
          {a.result?.url && <Link to={a.result.url}>{a.result.label || t("Ochish")} →</Link>}
        </div>
      )}
      {pending && !expired && editing && (
        <EditForm a={a} onClose={() => setEditing(false)}
          onSaved={(data) => { setA(data); setEditing(false); onChanged?.(data); toast(t("Qoralama yangilandi")) }} />
      )}
      {pending && !expired && !editing && (
        <>
          <div className="ai-action-btns">
            <button className="btn primary" onClick={() => act('confirm')} disabled={busy || readOnly}>
              <Icon name="check" size={16} />{t("Tasdiqlash")}{a.amount != null ? ` · ${amountText(a)}` : ''}
            </button>
            {a.form?.length > 0 && !readOnly
              ? <button className="btn" type="button" onClick={() => setEditing(true)} disabled={busy}><Icon name="edit" size={15} />{t("O'zgartirish")}</button>
              : a.edit_url && <Link className="btn" to={a.edit_url}><Icon name="edit" size={15} />{t("O'zgartirish")}</Link>}
            <button className="btn ghost" onClick={() => act('cancel')} disabled={busy}>{t("Bekor")}</button>
          </div>
          <div className="muted small">{t("Tasdiqlamaguningizcha hech narsa yozilmaydi.")} {t("Qoralama {n} daqiqa amal qiladi.").replace('{n}', left)}</div>
        </>
      )}
    </div>
  )
}
