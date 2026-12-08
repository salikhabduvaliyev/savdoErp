import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, canEdit, useAuth } from '../../auth'
import { Loading, toast, useFetch } from '../../components/ui'
import { isoDate, money, monthLabel, pct, shortDate, todayISO, WEEKDAYS } from '../../format'
import { t } from '../../i18n'

function addDays(iso, n) {
  const d = new Date(iso + 'T00:00:00')
  d.setDate(d.getDate() + n)
  return isoDate(d)
}

// Muddatga shuncha kun va kam qolsa — sariq
const NEAR_DAYS = 3

function daysBetween(a, b) {
  return Math.round((new Date(b + 'T00:00:00') - new Date(a + 'T00:00:00')) / 86400000)
}

/** Karta rangi — kalendar rejimiga qarab:
 *  topshirish muddati (plan): sotilgan — bajarilgan (yashil); bajarilish o'lchovi — sotuv;
 *  ishlab chiqarish kuni (production): ishlab chiqarish tugagan (100%, tayyor yoki topshirilgan) — yashil.
 *  Bajarilmagan bo'lsa: muddat o'tgan — qizil, NEAR_DAYS kun va kam qolgan — sariq. */
function tone(o, by, today) {
  const done = by === 'plan'
    ? !!o.is_sold || o.status === 'delivered'
    : !!o.is_sold || ['ready', 'delivered'].includes(o.status) || Number(o.progress) >= 1
  if (done) return 'done'
  const due = by === 'plan' ? o.plan_date : o.production_date
  if (!due) return ''
  const left = daysBetween(today, due)
  if (left < 0) return 'late'
  return left <= NEAR_DAYS ? 'near' : ''
}

function shiftMonth(ym, delta) {
  const [y, m] = ym.split('-').map(Number)
  const d = new Date(y, m - 1 + delta, 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function monthGridRange(ym) {
  const [y, m] = ym.split('-').map(Number)
  const first = new Date(y, m - 1, 1)
  const last = new Date(y, m, 0)
  const start = addDays(isoDate(first), -((first.getDay() + 6) % 7))
  const end = addDays(isoDate(last), 6 - ((last.getDay() + 6) % 7))
  const days = Math.round((new Date(end + 'T00:00:00') - new Date(start + 'T00:00:00')) / 86400000) + 1
  return { start, days }
}

export default function OrderCalendar({ stamp }) {
  const { user } = useAuth()
  const seeMoney = can(user, 'orders.amount')
  const nav = useNavigate()
  const today = todayISO()
  const todayMonth = today.slice(0, 7)
  const [month, setMonth] = useState(todayMonth)
  const [over, setOver] = useState(null)
  const [by, setByState] = useState(() => { try { return localStorage.getItem('erp.calendar.by') || 'production' } catch { return 'production' } })
  const setBy = (v) => { setByState(v); try { localStorage.setItem('erp.calendar.by', v) } catch { /* ignore */ } }
  const { start, days } = monthGridRange(month)
  const { data, error, reload } = useFetch('/orders/calendar/', { start, days, by, stamp })
  const totalCards = data ? data.days.reduce((s, d) => s + d.cards.length, 0) : 0

  const drop = async (e, day) => {
    e.preventDefault()
    setOver(null)
    const id = Number(e.dataTransfer.getData('text/plain'))
    try {
      await api.post(`/orders/${id}/move/`, by === 'plan' ? { plan_date: day } : { production_date: day })
      toast(`${by === 'plan' ? t('Topshirish muddati') : t('Ishlab chiqarish kuni')}: ${shortDate(day)}`)
      reload()
    } catch (err) {
      toast(errorText(err), true)
    }
  }

  const card = (o) => {
    const tn = tone(o, by, today)
    const due = by === 'plan' ? o.plan_date : o.production_date
    const late = tn === 'late' ? daysBetween(due, today) : 0
    return (
    <div
      key={o.id}
      className={'ccard' + (tn ? ` t-${tn}` : '')}
      draggable={canEdit(user, 'orders')}
      onDragStart={(e) => e.dataTransfer.setData('text/plain', String(o.id))}
      onClick={() => nav(`/orders/${o.id}`)}
      title={by === 'plan' ? `${t('Ishlab chiqarish kuni')}: ${o.production_date ? shortDate(o.production_date) : '—'}` : `${t('Mijozga topshirish')}: ${shortDate(o.plan_date)}`}
    >
      <div className="ccard-title"><b>{o.number}</b> {o.client_name}</div>
      <div>{[seeMoney && money(o.amount, o.currency), o.progress > 0 && `${Math.round(o.progress * 100)}%`].filter(Boolean).join(' · ')}</div>
      <div>{tn === 'done'
        ? (by === 'plan' ? t('Topshirilgan') : t('Ishlab chiqarilgan'))
        : tn === 'late' ? <span className="red">{t('Kechikkan {n} kun', { n: late })}</span> : o.stage || t(o.status_display)}</div>
    </div>
    )
  }

  return (
    <>
      <div className="filters cal-toolbar" style={{ marginBottom: 10 }}>
        {data && <span className="cal-total">{t('Hammasi')} <b>{totalCards}</b></span>}
        <div className="cal-month-nav">
          <span className="cal-month-tag">{t('Oy')}</span>
          <span className="cal-month-name">{monthLabel(month)}</span>
          <button type="button" className="cal-nav-btn" onClick={() => setMonth(shiftMonth(month, -1))} title={t('Oldingi oy')} aria-label={t('Oldingi oy')}>‹</button>
          <button type="button" className="cal-nav-btn" onClick={() => setMonth(shiftMonth(month, 1))} title={t('Keyingi oy')} aria-label={t('Keyingi oy')}>›</button>
        </div>
        <button type="button" className="btn small ghost" disabled={month === todayMonth} onClick={() => setMonth(todayMonth)}>{t('Bugun')}</button>
        <div className="segmented cal-by" title={t("Kalendar qaysi sana bo'yicha")}>
          <button type="button" className={by === 'production' ? 'active' : ''} onClick={() => setBy('production')}>{t('Ishlab chiqarish kuni')}</button>
          <button type="button" className={by === 'plan' ? 'active' : ''} onClick={() => setBy('plan')}>{t('Topshirish muddati')}</button>
        </div>
        {data && <span className="muted small cal-cap">{t("Kunlik sig'im")}: {data.capacity} m²</span>}
        <span className="cal-legend">
          <span><i style={{ background: 'var(--green)' }} />{by === 'plan' ? t('Topshirilgan (sotilgan)') : t('Ishlab chiqarilgan')}</span>
          <span><i style={{ background: 'var(--amber)' }} />{t('{n} kun va kam qoldi', { n: NEAR_DAYS })}</span>
          <span><i style={{ background: 'var(--red)' }} />{t("Muddati o'tgan")}</span>
        </span>
      </div>
      {!data ? <Loading error={error} /> : (
        <>
          <div className="cal-wrap">
            <div className="cal-weekdays">
              {WEEKDAYS.map((w) => <div key={w} className="cal-weekday">{t(w)}</div>)}
            </div>
            <div className="cal-grid">
              {data.days.map((d) => {
                const isOther = !d.date.startsWith(month)
                const isToday = d.date === today
                const hasLoad = d.load_pct > 0 || d.cards.length > 0
                return (
                  <div
                    key={d.date}
                    className={'cal-day' + (isToday ? ' today' : '') + (isOther ? ' other' : '') + (over === d.date ? ' drop' : '')}
                    onDragOver={(e) => { e.preventDefault(); if (over !== d.date) setOver(d.date) }}
                    onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOver(null) }}
                    onDrop={(e) => drop(e, d.date)}
                  >
                    <div className="cal-head">
                      <span className="cal-num">
                        {Number(d.date.slice(8))}
                        {isToday && <span className="cal-today-dot" title={t('Bugun')} />}
                      </span>
                      {hasLoad && (
                        <span className={'l' + (d.overload ? ' red bold' : '')} title={`${t('Yuklama')}: ${pct(d.load_pct)}`}>
                          {pct(d.load_pct)}{d.overload && ' ⚠'}
                        </span>
                      )}
                    </div>
                    {hasLoad && (
                      <div className="progress cal-prog">
                        <div className={d.overload ? 'over' : ''} style={{ width: Math.min(100, d.load_pct) + '%' }} />
                      </div>
                    )}
                    <div className="cal-body">{d.cards.map(card)}</div>
                  </div>
                )
              })}
            </div>
          </div>
          {data.unscheduled.length > 0 && (
            <div className="card" style={{ marginTop: 12 }}>
              <h3 style={{ marginBottom: 8 }}>{t('Rejalashtirilmagan ({n}) — kalendarga sudrang', { n: data.unscheduled.length })}</h3>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {data.unscheduled.map((o) => <div key={o.id} style={{ width: 200 }}>{card(o)}</div>)}
              </div>
            </div>
          )}
        </>
      )}
      <div className="legend">
        <span>{t("Yuklama 100% dan oshsa ogohlantirish")}</span>
        <span>{by === 'plan' ? t("Kartochkani sudrab mijozga topshirish muddati o'zgartiriladi") : t("Kartochkani sudrab ishlab chiqarish kuni o'zgartiriladi (mijozga topshirish muddati o'zgarmaydi)")}</span>
      </div>
    </>
  )
}
