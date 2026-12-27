// Valyutalar ma'lumotnomasi (Sozlamalar → Valyutalar). Kurslar so'mga nisbatan; asosiy (hisob) valyutani kompaniya tanlaydi.
import { useEffect, useRef, useState } from 'react'
import api from './api'
import { t } from './i18n'

const FALLBACK = [
  { code: 'UZS', name: "O'zbek so'mi", symbol: "so'm", is_base: true, is_active: true },
  { code: 'USD', name: 'AQSh dollari', symbol: '$', is_base: false, is_active: true },
]
let list = FALLBACK
let loading = null
const subs = new Set()

export function loadCurrencies(force = false) {
  if (loading && !force) return loading
  loading = api.get('/core/currencies/')
    .then(({ data }) => { list = (data.results || data).length ? (data.results || data) : FALLBACK; subs.forEach((f) => f(list)) })
    .catch(() => { loading = null })
  return loading
}

export const getCurrencies = () => list
export const findCurrency = (code) => list.find((c) => c.code === code)
/** Kompaniyaning asosiy (hisob) valyutasi — hisobotlar va yangi hujjatlar uchun standart */
export const baseCurrency = () => (list.find((c) => c.is_base) || {}).code || 'UZS'

/** Ko'rsatish uchun qisqa nom: UZS → so'm, USD → USD, EUR → EUR */
export function curLabel(code) {
  if (!code || code === 'UZS') return t("so'm")
  return code
}

/** Faol valyutalar ro'yxati (ma'lumotnoma o'zgarsa yangilanadi). */
export function useCurrencies({ all = false } = {}) {
  const [v, setV] = useState(list)
  useEffect(() => {
    subs.add(setV)
    loadCurrencies()
    return () => subs.delete(setV)
  }, [])
  return all ? v : v.filter((c) => c.is_active)
}

/** <select> uchun valyuta variantlari. `value` ma'lumotnomada bo'lmasa ham ko'rsatiladi. */
export function CurrencyOptions({ withName = false, value }) {
  const cs = useCurrencies()
  const rows = value && !cs.some((c) => c.code === value) ? [...cs, { code: value, name: value }] : cs
  return rows.map((c) => (
    <option key={c.code} value={c.code}>{curLabel(c.code)}{withName && c.code !== 'UZS' && c.name ? ` — ${t(c.name)}` : ''}{withName && c.code === 'UZS' ? ' (UZS)' : ''}</option>
  ))
}

/** EntityForm uchun: [[code, label], ...] */
export const currencyOptions = () => list.filter((c) => c.is_active).map((c) => [c.code, curLabel(c.code)])

/** 1 birlik valyuta necha so'm: rates — hujjat sanasidagi kurslar (useDocRates), bo'lmasa oxirgi kurs. Topilmasa — null. */
export function rateOf(code, rates) {
  if (!code || code === 'UZS') return 1
  if (rates?.[code]) return Number(rates[code])
  const c = findCurrency(code)
  return c?.rate ? Number(c.rate) : null
}

/** Yaxlitlash: 4.15645 → 4.1565 (ikkilik kasr xatosisiz) */
export function roundTo(n, digits) {
  const k = 10 ** digits
  return (Math.sign(n) * Math.round(Number((Math.abs(n) * k).toPrecision(15)))) / k
}

/** Narxni boshqa valyutaga o'girish (so'm orqali): 2 xona (asl narx alohida saqlanadi — siljish yo'q). Kurs kiritilmagan bo'lsa — null. */
export function convertPrice(amount, from, to, rates) {
  if (amount === '' || amount === null || amount === undefined) return amount
  const n = Number(amount)
  if (!from || !to || from === to || !n) return n
  const a = rateOf(from, rates)
  const b = rateOf(to, rates)
  if (!a || !b) return null
  return roundTo((n * a) / b, 2)
}

/* ---- Hujjat qatoridagi narx.
 * src — asl narx: { price, cur, pt } (tovar kartasidan olingan yoki qo'lda kiritilgan; pt — narx turi).
 * Valyuta yoki sana almashsa narx har doim shu asl narxdan hisoblanadi — necha marta almashtirilsa ham siljimaydi. */

/** Asl narxdan qator narxi: { price, src } */
export function priced(amount, from, to, rates, pt) {
  if (amount === '' || amount === null || amount === undefined) return { price: '', src: null }
  const p = convertPrice(amount, from, to, rates)
  return { price: p === null ? '' : String(roundTo(Number(p), 2)), src: { price: String(Number(amount)), cur: from, pt } }
}

/** Qatorni hujjat valyutasiga o'tkazish (from — hozirgi valyuta) */
export function toCurrency(line, from, to, rates) {
  if (!line.src && (line.price === '' || line.price === null || line.price === undefined)) return line
  const src = line.src || { price: line.price, cur: from }
  const out = priced(src.price, src.cur, to, rates, src.pt)
  if (out.src && src._pb) out.src._pb = src._pb // upakovka uchun yaxlitlanmagan asos saqlanadi
  return { ...line, ...out }
}

/** Boshqa narx turi: qo'lda o'zgartirilmagan narxlar shu turdan olinadi, qolganlari faqat valyutaga o'tadi */
export function toPriceType(line, pt, from, to, rates) {
  const own = pt && line.prices?.[pt.id]
  const auto = line.src?.pt || (line.prices && line.price === '')
  // upakovka tanlangan qator: narx turidagi narx asosiy birlik uchun — upakovka koeffitsiyentiga ko'paytiriladi
  const pk = line.pack && (line.packs || []).find((x) => String(x.id) === String(line.pack))
  const f = pk ? Number(pk.factor) || 1 : 1
  return own && auto ? { ...line, ...priced(f === 1 ? own : roundTo(Number(own) * f, 4), pt.currency, to, rates, pt.id) } : toCurrency(line, from, to, rates)
}

/** O'tkazib bo'lmaydigan (kursi yo'q) valyuta kodi yoki null */
export function missingRate(lines, from, to, rates) {
  const used = new Set(lines.filter((l) => l.price !== '').map((l) => l.src?.cur || from).filter((c) => c !== to))
  if (!used.size) return null
  return [...used, to].find((c) => !rateOf(c, rates)) || null
}

/** Hujjat sanasidagi kurslar (server ham shu kursda hisoblaydi). Sana o'zgarsa, o'girilgan narxlar yangilanadi: onRates(rates) */
export function useDocRates(day, onRates) {
  const [rates, setRates] = useState(null)
  const apply = useRef(onRates)
  useEffect(() => { apply.current = onRates })
  useEffect(() => {
    if (!day) return undefined
    let alive = true
    api.get('/core/currencies/rates/', { params: { date: day } })
      .then(({ data }) => { if (alive) { setRates(data); apply.current?.(data) } })
      .catch(() => {})
    return () => { alive = false }
  }, [day])
  return rates
}

/* ---------------------------------------------------------------- Hisobot valyutasi
   MoySklad kabi: balans va jamilar bitta valyutada — standart holatda kompaniyaning asosiy (hisob) valyutasi.
   Boshqa valyutadagi summalar bugungi kurs bo'yicha shu valyutaga o'giriladi (12 000 so'm + $1, 1$ = 12 000 → 24 000 so'm yoki $2).
   Foydalanuvchi tanlovi (so'm | $) eslab qolinadi va hamma sahifada bir xil. */
const REPORT_KEY = 'erp.report.cur'
const reportSubs = new Set()
let reportCur = null
try { reportCur = localStorage.getItem(REPORT_KEY) } catch { /* ignore */ }

export function reportCurrency() {
  const active = list.filter((c) => c.is_active).map((c) => c.code)
  return reportCur && active.includes(reportCur) ? reportCur : baseCurrency()
}

export function setReportCurrency(code) {
  reportCur = code
  try { localStorage.setItem(REPORT_KEY, code) } catch { /* ignore */ }
  reportSubs.forEach((f) => f(code))
}

/** Joriy hisobot valyutasi (o'zgarsa — hamma joy yangilanadi). */
export function useReportCurrency() {
  useCurrencies()
  const [, force] = useState(0)
  useEffect(() => {
    const f = () => force((x) => x + 1)
    reportSubs.add(f)
    return () => reportSubs.delete(f)
  }, [])
  return reportCurrency()
}

/** Bir nechta valyutadagi summa (bag) → bitta valyutada (bugungi kurs). Kurs kiritilmagan bo'lsa — null. */
export function bagTo(bag, to) {
  let sum = 0
  for (const [c, v] of Object.entries(bag || {})) {
    const n = Number(v || 0)
    if (!n) continue
    const x = c === to ? n : convertPrice(n, c, to)
    if (x === null) return null
    sum += x
  }
  return roundTo(sum, 2)
}

/** "1 $ = 12 600 so'm" — faol valyutalarning bugungi kursi (izoh uchun). */
export function rateNote() {
  return list.filter((c) => c.is_active && c.code !== 'UZS' && rateOf(c.code))
    .map((c) => `1 ${curLabel(c.code)} = ${Math.round(rateOf(c.code)).toLocaleString('ru-RU')} ${curLabel('UZS')}`).join(', ')
}

/** Hisobot valyutasini tanlash (so'm | $ …): hamma sahifada bir xil. */
export function ReportCurrencySwitch({ compact = false }) {
  const cur = useReportCurrency()
  const cs = useCurrencies()
  if (cs.length < 2) return null
  return (
    <div className={'segmented report-cur' + (compact ? ' sm' : '')} role="group" aria-label={t('Hisobot valyutasi')}
      title={t("Barcha summalar bugungi kurs bo'yicha shu valyutada")}>
      {cs.map((c) => (
        <button key={c.code} type="button" className={c.code === cur ? 'active' : ''} aria-pressed={c.code === cur}
          onClick={() => setReportCurrency(c.code)}>{curLabel(c.code)}</button>
      ))}
    </div>
  )
}
