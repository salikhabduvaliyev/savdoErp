import { useState } from 'react'
import api, { errorText } from '../../api'
import Icon, { IconBtn } from '../../components/Icon'
import { DateInput } from '../../components/Inputs'
import { Loading, toast, useFetch } from '../../components/ui'
import { date, MONTHS, workDaysInMonth } from '../../format'
import { t } from '../../i18n'
import { GuardBox } from '../../components/LeaveGuard'

const DAYS = [[1, t('Du')], [2, t('Se')], [3, t('Chor')], [4, t('Pay')], [5, t('Jum')], [6, t('Sha')], [7, t('Yak')]]

// O'zbekistonning sanasi o'zgarmaydigan bayramlari (hayitlar har yili boshqa kunda — qo'lda qo'shiladi)
const UZ_HOLIDAYS = [['01-01', t('Yangi yil')], ['03-08', t('Xotin-qizlar kuni')], ['03-21', t("Navro'z")], ['05-09', t('Xotira va qadrlash kuni')],
  ['09-01', t('Mustaqillik kuni')], ['10-01', t("O'qituvchi va murabbiylar kuni")], ['12-08', t('Konstitutsiya kuni')]]
const keyOf = (h) => (h.yearly ? h.date.slice(5) : h.date)
const sortH = (hs) => [...hs].sort((a, b) => Number(b.yearly) - Number(a.yearly) || keyOf(a).localeCompare(keyOf(b)))

/* Kompaniya → Ish kunlari: hafta kunlari va bayramlar tanlanadi, har oyning normasi kalendardan o'zi hisoblanadi */
export default function WorkSchedule({ editable }) {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/core/work-schedule/', { stamp })
  const now = new Date()
  const [year, setYear] = useState(now.getFullYear())
  const [draft, setDraft] = useState(null)   // { week_days, holidays }
  const [nh, setNh] = useState({ date: '', name: '', yearly: false })
  const [busy, setBusy] = useState(false)
  if (!data) return <Loading error={error} />
  const { week_days: days, holidays } = draft || data
  const set = (patch) => setDraft({ week_days: days, holidays, ...patch })
  const toggle = (d) => set({ week_days: days.includes(d) ? days.filter((x) => x !== d) : [...days, d].sort() })
  const has = (h) => holidays.some((x) => keyOf(x) === keyOf(h))
  const addHoliday = () => {
    const h = { date: nh.date, name: nh.name.trim(), yearly: nh.yearly }
    if (has(h)) { toast(t("Bu kun ro'yxatda bor"), true); return }
    set({ holidays: sortH([...holidays, h]) })
    setNh({ date: '', name: '', yearly: false })
  }
  const missing = UZ_HOLIDAYS.map(([md, name]) => ({ date: `${now.getFullYear()}-${md}`, name, yearly: true })).filter((h) => !has(h))
  const save = async () => {
    setBusy(true)
    try {
      await api.patch('/core/work-schedule/', { week_days: days, holidays })
      setDraft(null)
      setStamp((s) => s + 1)
      toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const counts = MONTHS.map((_, i) => workDaysInMonth(year, i, days, holidays))
  const offs = MONTHS.map((_, i) => workDaysInMonth(year, i, days) - counts[i])
  return (
    <GuardBox className="work-sched">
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
      </div>

      <div className="card">
        <div className="ws-head">
          <h3>{t('Bayram kunlari')}</h3>
          <span className="grow" />
          {editable && missing.length > 0 && (
            <button type="button" className="btn small" disabled={busy} onClick={() => set({ holidays: sortH([...holidays, ...missing]) })}>
              {t("+ O'zbekiston bayramlari ({n})", { n: missing.length })}
            </button>
          )}
        </div>
        <div className="ws-hols">
          {holidays.map((h) => (
            <div key={keyOf(h)} className="ws-hol">
              <b>{h.yearly ? date(h.date).slice(0, 5) : date(h.date)}</b>
              <span className="ws-hol-name">{h.name}</span>
              {h.yearly && <span className="ws-badge">{t('har yili')}</span>}
              {editable && <IconBtn icon="delete" danger title="O'chirish" disabled={busy} onClick={() => set({ holidays: holidays.filter((x) => x !== h) })} />}
            </div>
          ))}
          {!holidays.length && <div className="muted small">{t("Bayram kunlari qo'shilmagan")}</div>}
        </div>
        {editable && (
          <form className="ws-add" onSubmit={(e) => { e.preventDefault(); if (nh.date && nh.name.trim()) addHoliday() }}>
            <DateInput value={nh.date} aria-label={t('Sana')} onChange={(e) => setNh({ ...nh, date: e.target.value })} />
            <input value={nh.name} maxLength={100} aria-label={t('Bayram nomi')} placeholder={t('Bayram nomi (masalan, Ramazon hayiti)')} onChange={(e) => setNh({ ...nh, name: e.target.value })} />
            <label className="check"><input type="checkbox" checked={nh.yearly} onChange={(e) => setNh({ ...nh, yearly: e.target.checked })} /> {t('har yili')}</label>
            <button className="btn" disabled={busy || !nh.date || !nh.name.trim()}><Icon name="plus" size={16} />{t("Qo'shish")}</button>
          </form>
        )}
        <div className="hint">{t("Hayit kunlari har yili o'zgaradi — ularni «har yili» belgisisiz qo'shing. Dam olish kuniga tushgan bayram normani kamaytirmaydi.")}</div>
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
              {offs[i] > 0 && <span className="ws-off">{t('−{n} bayram', { n: offs[i] })}</span>}
            </div>
          ))}
        </div>
        <div className="hint">{t("Norma tabel va oklad hisobida ishlatiladi. Saqlanganda joriy va keyingi oylar yangilanadi, o'tgan oylar o'zgarmaydi.")} {t('Yil jami')}: <b>{counts.reduce((a, b) => a + b, 0)}</b></div>
        {editable && (
          <div className="form-actions">
            {draft && <button type="button" className="btn ghost" disabled={busy} onClick={() => setDraft(null)}>{t('Bekor')}</button>}
            <button type="button" className="btn primary" disabled={busy || !days.length} onClick={save}>{busy ? t('Saqlanmoqda…') : t('Saqlash')}</button>
          </div>
        )}
      </div>
    </GuardBox>
  )
}
