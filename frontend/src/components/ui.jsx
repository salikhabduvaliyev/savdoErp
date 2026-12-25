import { Children, cloneElement, createContext, isValidElement, useCallback, useContext, useEffect, useId, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ArrowLeft, X } from 'lucide-react'
import api, { errorText } from '../api'
import { money } from '../format'
import { bagTo, useReportCurrency } from '../currency'
import { useLeaveGuard } from './LeaveGuard'
import { t } from '../i18n'

/** GET so'rov + qayta yuklash */
export function useFetch(url, params) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const key = url + JSON.stringify(params || {})
  const current = useRef(null) // oxirgi so'rov: filtr o'zgarsa oldingisi bekor qilinadi, kech kelgan eski javob yozilmaydi

  const reload = useCallback(async () => {
    current.current?.abort()
    current.current = null
    if (!url) return
    const ctl = new AbortController()
    current.current = ctl
    setLoading(true)
    try {
      const { data } = await api.get(url, { params, signal: ctl.signal })
      if (current.current !== ctl) return
      setData(data)
      setError(null)
    } catch (e) {
      if (current.current === ctl) setError(errorText(e))
    } finally {
      if (current.current === ctl) setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])

  useEffect(() => {
    reload()
    return () => { current.current?.abort(); current.current = null }
  }, [reload])
  return { data, error, loading, reload, setData }
}

/** UZS, USD — birinchi; qolgan valyutalar alifbo tartibida */
function bagKeys(bag) {
  return ['UZS', 'USD', ...Object.keys(bag || {}).filter((c) => c !== 'UZS' && c !== 'USD').sort()]
}

/** Valyuta bo'yicha alohida summa: {UZS, USD} — har biri o'z qatorida. Nol bo'lsa ko'rsatilmaydi.
 *  to="UZS" — bitta summa shu valyutada (bugungi kurs; MoySklad kabi), sichqoncha ustida — valyuta bo'yicha tarkibi. */
export function MoneyBag({ bag, showZero = false, inline = false, to }) {
  if (!bag) return <span className="muted">—</span>
  const one = to ? bagTo(bag, to) : null
  if (one !== null) {
    const parts = Object.entries(bag).filter(([c, v]) => Number(v) && c !== to)
    const hint = parts.length ? Object.entries(bag).filter(([, v]) => Number(v)).map(([c, v]) => money(v, c)).join(' + ') : undefined
    return <span title={hint} className={parts.length ? 'conv' : undefined}>{one ? money(one, to) : <span className="muted">0</span>}</span>
  }
  const parts = bagKeys(bag)
    .filter((c) => showZero ? ['UZS', 'USD'].includes(c) || Number(bag[c] || 0) !== 0 : Number(bag[c] || 0) !== 0)
    .map((c) => (
      <div key={c} className={c === 'USD' ? 'usd-line' : ''} style={inline ? { display: 'inline' } : undefined}>
        {money(bag[c], c)}
      </div>
    ))
  if (!parts.length) return <span className="muted">0</span>
  if (inline) return <span>{parts.reduce((acc, p, i) => (i ? [...acc, ' · ', p] : [p]), [])}</span>
  return <>{parts}</>
}

/** Jami (bir nechta valyutadagi summa) — hisobot valyutasida bitta raqam (bugungi kurs); tanlov hamma sahifada bir xil. */
export function ReportMoney({ bag, inline = false }) {
  const to = useReportCurrency()
  return <MoneyBag bag={bag} inline={inline} to={to} />
}

export function Stat({ label, bag: rawBag, value, sub, valueClass, to }) {
  const one = to && rawBag ? bagTo(rawBag, to) : null
  const bag = one !== null ? { [to]: one } : rawBag
  return (
    <div className="card stat">
      <div className="label">{t(label)}</div>
      {bag ? (
        <>
          {/* nol valyuta qatori ko'rsatilmaydi ("Qarz $ 0,00" shovqin); hammasi nol bo'lsa — bitta "0 so'm" */}
          {(() => {
            const cs = ['UZS', 'USD', ...bagKeys(bag).filter((c) => c !== 'UZS' && c !== 'USD')].filter((c) => Number(bag[c] || 0) !== 0)
            return (cs.length ? cs : [to || 'UZS']).map((c, i) => <div key={c} className={'value' + (i ? ' usd' : '')}>{money(bag[c], c)}</div>)
          })()}
        </>
      ) : (
        <div className={'value ' + (valueClass || '')}>{value}</div>
      )}
      {sub && <div className="sub">{sub}</div>}
    </div>
  )
}

export function Badge({ kind, children }) {
  return <span className={`badge b-${kind}`}>{typeof children === 'string' ? t(children) : children}</span>
}

/**
 * Brauzer "Orqaga" tugmasi to'liq sahifani yopishi uchun tarix yozuvi.
 * Har bir ochiq sahifa o'z chuqurligini (fpDepth) eslab qoladi.
 */
function useHistoryClose(onClose, isDirty) {
  const closeRef = useRef(onClose)
  const dirtyRef = useRef(isDirty)
  useEffect(() => { closeRef.current = onClose; dirtyRef.current = isDirty }, [onClose, isDirty])
  useEffect(() => {
    let depth = 0
    // StrictMode effektni ikki marta ishga tushiradi — yozuvni keyingi tikda qo'shamiz
    const timer = setTimeout(() => {
      depth = (window.history.state?.fpDepth || 0) + 1
      window.history.pushState({ ...(window.history.state || {}), fpDepth: depth }, '')
    })
    const isTop = () => depth && window.history.state?.fpDepth === depth
    const onPop = () => {
      if (!depth || (window.history.state?.fpDepth || 0) >= depth) return
      // saqlanmagan o'zgarish bo'lsa — tarix yozuvini qaytarib, so'raymiz
      if (dirtyRef.current?.()) window.history.pushState({ ...(window.history.state || {}), fpDepth: depth }, '')
      closeRef.current()
    }
    const onKey = (e) => { if (e.key === 'Escape' && isTop() && !document.querySelector('.modal-back')) closeRef.current() }
    window.addEventListener('popstate', onPop)
    window.addEventListener('keydown', onKey)
    return () => {
      clearTimeout(timer)
      window.removeEventListener('popstate', onPop)
      window.removeEventListener('keydown', onKey)
      // tugma bilan yopilganda — o'zimiz qo'shgan tarix yozuvini olib tashlaymiz
      if (isTop()) window.history.back()
    }
  }, [])
}

/** To'liq sahifa: yon menyu va yuqori panel ko'rinib turadi, kontent maydonini to'liq egallaydi. */
export function FullPage({ title, onClose, children, wide, actions, bare, noGuard }) {
  // saqlanmagan o'zgarishlar bo'lsa — chiqishdan oldin so'raladi (LeaveGuard); noGuard — ma'lumot kiritilmaydigan oynalar
  const [guardRef, guardedClose, isDirty] = useLeaveGuard(onClose, noGuard)
  useHistoryClose(guardedClose, isDirty)
  const host = document.querySelector('.main') || document.body
  return createPortal(
    <div className="fullpage" ref={guardRef} role="dialog" aria-label={typeof title === 'string' ? t(title) : undefined}>
      <div className={'fullpage-inner' + (wide ? ' wide' : '')}>
        {bare ? children : <>
        <div className="fullpage-head">
          <button type="button" className="btn" onClick={onClose}><ArrowLeft size={16} /> {t('Orqaga')}</button>
          {title && <h1>{typeof title === 'string' ? t(title) : title}</h1>}
          <div className="grow" />
          {actions}
        </div>
        <div className="fullpage-body">{children}</div>
        </>}
      </div>
    </div>,
    host,
  )
}

/**
 * Formalar to'liq sahifada ochiladi. `dialog` — faqat kichik tasdiqlash oynalari
 * (masalan, parol almashtirish) uchun eski modal ko'rinish.
 */
// Sozlamalar bo'limida barcha formalar modal oynada ochiladi
// eslint-disable-next-line react-refresh/only-export-components
export const DialogMode = createContext(false)

export function Modal({ title, onClose, children, wide, dialog, noGuard }) {
  const forced = useContext(DialogMode)
  if (!dialog && !forced) return <FullPage title={title} onClose={onClose} wide={wide} noGuard={noGuard}>{children}</FullPage>
  return <DialogBox title={title} onClose={onClose} wide={wide} noGuard={noGuard}>{children}</DialogBox>
}

function DialogBox({ title, onClose, children, wide, noGuard }) {
  const [guardRef, guardedClose] = useLeaveGuard(onClose, noGuard)
  const closeRef = useRef(guardedClose)
  useEffect(() => { closeRef.current = guardedClose })
  useEffect(() => {
    const h = (e) => e.key === 'Escape' && closeRef.current()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])
  // portal: to'liq sahifa (fullpage) ichida ochilsa ham yon menyu ustida turadi
  return createPortal(
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && guardedClose()}>
      <div className={'modal' + (wide ? ' wide' : '')} ref={guardRef}>
        <div className="modal-head">
          <h2 style={{ margin: 0 }}>{t(title)}</h2>
          <button className="x" onClick={guardedClose} aria-label={t("Yopish")}><X size={18} /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  )
}

/** Yorliq + maydon. Yorliq maydonga bog'lanadi (htmlFor/id): bosilganda maydonga o'tadi, ekran o'quvchi nomini o'qiydi */
export function Field({ label, children, full }) {
  const auto = useId()
  const one = Children.count(children) === 1 && isValidElement(children) ? children : null
  const id = one ? one.props.id || auto : undefined
  return (
    <div className={'field' + (full ? ' full' : '')}>
      <label htmlFor={id}>{t(label)}</label>
      {one ? cloneElement(one, { id }) : children}
    </div>
  )
}

export function Loading({ error }) {
  if (error) return <div className="error">{error}</div>
  return <div className="empty">{t("Yuklanmoqda…")}</div>
}

export function Progress({ value, big, tone }) {
  const pctVal = Math.max(0, Math.min(100, Math.round((value || 0) * 100)))
  return (
    <div className={'progress' + (big ? ' big' : '')}>
      <div className={tone || ''} style={{ width: pctVal + '%' }} />
    </div>
  )
}

/** Oddiy forma holati */
export function useForm(initial) {
  const [values, setValues] = useState(initial)
  const bind = (name) => ({
    value: values[name] ?? '',
    onChange: (e) => setValues((v) => ({ ...v, [name]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })),
  })
  return { values, setValues, bind }
}

let toastTimer
export function toast(text, isError = false) {
  let el = document.getElementById('erp-toast')
  if (!el) {
    el = document.createElement('div')
    el.id = 'erp-toast'
    document.body.appendChild(el)
  }
  el.className = 'toast' + (isError ? ' err' : '')
  el.textContent = t(text)
  el.style.display = 'block'
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { el.style.display = 'none' }, 3500)
}
