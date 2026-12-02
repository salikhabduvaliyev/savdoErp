import { t } from './i18n'

// Formatlash: so'm — butun son, bo'sh joy bilan; USD — "$ 4 200,00".
const nbsp = ' '

function group(intStr) {
  return intStr.replace(/\B(?=(\d{3})+(?!\d))/g, nbsp)
}

export function num(value, digits = 0) {
  const n = Number(value || 0)
  const sign = n < 0 ? '−' : ''
  const [i, f] = Math.abs(n).toFixed(digits).split('.')
  return sign + group(i) + (f ? ',' + f : '')
}

export function money(value, currency, { sign = false } = {}) {
  const n = Number(value || 0)
  const prefix = sign && n > 0 ? '+ ' : ''
  if (currency === 'USD') {
    const s = num(Math.abs(n), 2)
    return `${prefix}${n < 0 ? '− ' : ''}$${nbsp}${s}`
  }
  if (currency && currency !== 'UZS') return `${prefix}${num(n, 2)}${nbsp}${currency}`
  return `${prefix}${num(n)}${nbsp}${t("so'm")}`
}

/** Birlik narxi: kasri bo'lsa ko'rinadi (so'm — 2, boshqa valyuta — 4 xonagacha), aks holda oddiy summa kabi */
export function price(value, currency) {
  const n = Number(value || 0)
  const uzs = !currency || currency === 'UZS'
  const frac = Math.abs(n).toFixed(uzs ? 2 : 4).split('.')[1].replace(/0+$/, '')
  const s = num(Math.abs(n), Math.max(uzs ? 0 : 2, frac.length))
  const sign = n < 0 ? '− ' : ''
  if (uzs) return `${sign}${s}${nbsp}${t("so'm")}`
  return currency === 'USD' ? `${sign}$${nbsp}${s}` : `${sign}${s}${nbsp}${currency}`
}

export function qty(value) {
  const n = Number(value || 0)
  return Number.isInteger(n) ? num(n) : num(n, n * 10 === Math.round(n * 10) ? 1 : 2)
}

export function date(iso) {
  if (!iso) return '—'
  const [y, m, d] = String(iso).slice(0, 10).split('-')
  return `${d}.${m}.${y}`
}

/** Soat:daqiqa (ISO vaqt belgisidan, mahalliy vaqt) */
export function hhmm(iso) {
  if (!iso) return ''
  if (/^\d{2}:\d{2}/.test(String(iso))) return String(iso).slice(0, 5) // hujjat vaqti "14:05:00"
  if (String(iso).length <= 10) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/** Sana va soat (MoySklad): hujjat sanasi + yaratilgan vaqti — "21.11.2026 10:34" */
export function dateTime(iso, at) {
  if (!iso) return '—'
  const tm = hhmm(at || iso)
  return tm ? `${date(iso)} ${tm}` : date(iso)
}

export function shortDate(iso) {
  if (!iso) return '—'
  const [, m, d] = String(iso).slice(0, 10).split('-')
  return `${d}.${m}`
}

export function pct(v) {
  if (v === null || v === undefined) return '—'
  return `${num(v, Number.isInteger(Number(v)) ? 0 : 1)}%`
}

/** Mahalliy sana (toISOString UTC beradi — tunda kechagi kun chiqib qoladi) */
export const isoDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const todayISO = () => isoDate(new Date())

/** Tez tanlanadigan davrlar (hamma filtrlarda bir xil): bugun … shu yil */
export const PERIODS = [['today', 'Bugun'], ['yesterday', 'Kecha'], ['week', 'Shu hafta'], ['month', 'Shu oy'], ['prev_month', "O'tgan oy"],
  ['quarter', 'Shu chorak'], ['year', 'Shu yil']]

/** Davr chegaralari: { date_from, date_to } (mahalliy sana; hafta dushanbadan) */
export function periodRange(kind, now = new Date()) {
  const d = (y, m, day) => isoDate(new Date(y, m, day))
  const y = now.getFullYear()
  const m = now.getMonth()
  const today = isoDate(now)
  if (kind === 'yesterday') { const x = d(y, m, now.getDate() - 1); return { date_from: x, date_to: x } }
  if (kind === 'week') return { date_from: d(y, m, now.getDate() - ((now.getDay() + 6) % 7)), date_to: today }
  if (kind === 'month') return { date_from: d(y, m, 1), date_to: today }
  if (kind === 'prev_month') return { date_from: d(y, m - 1, 1), date_to: d(y, m, 0) }
  if (kind === 'quarter') return { date_from: d(y, Math.floor(m / 3) * 3, 1), date_to: today }
  if (kind === 'year') return { date_from: d(y, 0, 1), date_to: today }
  return { date_from: today, date_to: today }
}

/** Tanlangan oraliq qaysi tez davrga to'g'ri keladi (bo'lmasa null) */
export const periodKind = (from, to) => (PERIODS.find(([k]) => { const r = periodRange(k); return r.date_from === from && r.date_to === to }) || [null])[0]

export function monthStartISO(d = new Date()) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-01`
}

export const MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentyabr', 'Oktyabr', 'Noyabr', 'Dekabr']
export const WEEKDAYS = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']

export function monthLabel(ym) {
  const [y, m] = ym.split('-')
  return `${t(MONTHS[Number(m) - 1])} ${y}`
}

/** Oydagi ish kunlari: month0 — 0..11, weekDays — ISO (1 = dushanba … 7 = yakshanba),
 *  holidays — [{date, yearly}] (dam olish). Backend bilan bir xil: hr.services.month_norm */
export function workDaysInMonth(year, month0, weekDays, holidays = []) {
  const total = new Date(year, month0 + 1, 0).getDate()
  const once = new Set(holidays.filter((h) => !h.yearly).map((h) => h.date))
  const yearly = new Set(holidays.filter((h) => h.yearly).map((h) => h.date.slice(5)))
  const p = (x) => String(x).padStart(2, '0')
  let n = 0
  for (let d = 1; d <= total; d++) {
    const md = `${p(month0 + 1)}-${p(d)}`
    if (weekDays.includes(new Date(year, month0, d).getDay() || 7) && !yearly.has(md) && !once.has(`${year}-${md}`)) n++
  }
  return n
}
