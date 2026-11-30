import { useState } from 'react'
import api, { errorText } from '../../api'
import Icon from '../../components/Icon'
import { Loading, toast, useFetch } from '../../components/ui'
import { MONTHS, workDaysInMonth } from '../../format'
import { t } from '../../i18n'

const DAYS = [[1, t('Du')], [2, t('Se')], [3, t('Chor')], [4, t('Pay')], [5, t('Jum')], [6, t('Sha')], [7, t('Yak')]]

/* Kompaniya → Ish kunlari: hafta kunlari tanlanadi, har oyning normasi kalendardan o'zi hisoblanadi */
export default function WorkSchedule({ editable }) {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/core/work-schedule/', { stamp })
  const now = new Date()
  const [year, setYear] = useState(now.getFullYear())
  const [draft, setDraft] = useState(null)
  const [busy, setBusy] = useState(false)
  if (!data) return <Loading error={error} />
  const days = draft || data.week_days
  const toggle = (d) => setDraft(days.includes(d) ? days.filter((x) => x !== d) : [...days, d].sort())
  const save = async () => {
    setBusy(true)
    try {
      await api.patch('/core/work-schedule/', { week_days: days })
      setDraft(null)
      setStamp((s) => s + 1)
      toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const counts = MONTHS.map((_, i) => workDaysInMonth(year, i, days))
  return (
    <div className="work-sched">
      <div className="card">
        <div className="ws-head">
          <Icon name="calendar" size={18} />
          <h3>{t('Haftalik ish kunlari')}</h3>
          <span className="grow" />
          <span className="ws-badge">{t('{n} / 7 kun', { n: days.length })}</span>
        </div>
        <div className="ws-days" role="group" aria-label={t('Haftalik ish kunlari')}>
          {DAYS.map(([d, label]) => {
            const on = days.includes(d)
            return (
              <button key={d} type="button" className={'ws-day' + (on ? ' on' : '')} aria-pressed={on} disabled={!editable || busy} onClick={() => toggle(d)}>
                {label}
                {on ? <Icon name="check" size={14} /> : <span className="ws-dot" />}
              </button>
            )
          })}
        </div>
        {!days.length && <div className="small red" style={{ marginTop: 8 }}>{t('Kamida bitta ish kunini tanlang')}</div>}
        {editable && (
          <div className="form-actions">
            {draft && <button type="button" className="btn ghost" disabled={busy} onClick={() => setDraft(null)}>{t('Bekor')}</button>}
            <button type="button" className="btn primary" disabled={busy || !days.length} onClick={save}>{busy ? t('Saqlanmoqda…') : t('Saqlash')}</button>
          </div>
        )}
      </div>
      <div className="card">
        <div className="ws-head">
          <h3>{t("Oylar bo'yicha ish kunlari")}</h3>
          <span className="grow" />
          <button type="button" className="btn small" aria-label={t('Oldingi yil')} onClick={() => setYear(year - 1)}>‹</button>
          <b>{year}</b>
          <button type="button" className="btn small" aria-label={t('Keyingi yil')} onClick={() => setYear(year + 1)}>›</button>
        </div>
        <div className="ws-months">
          {MONTHS.map((m, i) => (
            <div key={m} className={'ws-month' + (year === now.getFullYear() && i === now.getMonth() ? ' current' : '')}>
              <span className="small">{t(m)}</span><b>{counts[i]}</b>
            </div>
          ))}
        </div>
        <div className="hint">{t("Norma tabel va oklad hisobida ishlatiladi. Saqlanganda joriy va keyingi oylar yangilanadi, o'tgan oylar o'zgarmaydi.")} {t('Yil jami')}: <b>{counts.reduce((a, b) => a + b, 0)}</b></div>
      </div>
    </div>
  )
}
