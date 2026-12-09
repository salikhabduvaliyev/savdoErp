import { useCallback, useEffect, useRef, useState } from 'react'
import { BrandLogo } from '../../components/Brand'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import PANELS from './tourPanels'
import { useTitle } from './motion'
import Icon from '../../components/Icon'
import './tour.css'

/* Tizim bilan tanishuv: bitta buyurtma (№1048) 10 qadamda — bo'limdan bo'limga qanday o'tishi.
   Qadam URL'da (#3) — havolani yuborsa, o'sha qadam ochiladi. ←/→ bilan o'tiladi. */
export default function Tour() {
  useTitle('Tizim bilan tanishuv — FinoraSystems Akfa ERP')
  const loc = useLocation()
  const nav = useNavigate()
  const listRef = useRef(null)
  const panelRef = useRef(null)
  const moved = useRef(false)  // foydalanuvchi qadam almashtirdi — fokus yangi panelga (birinchi ochilishda emas)
  const [cur, setCur] = useState(() => Math.min(PANELS.length, Math.max(1, parseInt(loc.hash.slice(1), 10) || 1)) - 1)
  const last = PANELS.length - 1

  const go = useCallback((i, scroll = true) => {
    const n = Math.max(0, Math.min(last, i))
    setCur(n)
    moved.current = true
    window.history.replaceState(null, '', `#${n + 1}`)
    if (scroll) window.scrollTo({ top: 0, behavior: 'smooth' })
  }, [last])

  // manzildagi #qadam qo'lda o'zgartirilsa yoki havola bosilsa — o'sha qadamga
  useEffect(() => {
    const onHash = () => {
      const n = parseInt(window.location.hash.slice(1), 10)
      if (n >= 1 && n <= PANELS.length) setCur(n - 1)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  useEffect(() => {
    const onKey = (e) => {
      if (e.target.closest?.('input,textarea,select')) return
      if (e.key === 'ArrowRight') go(cur + 1)
      if (e.key === 'ArrowLeft') go(cur - 1)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [cur, go])

  useEffect(() => {
    if (moved.current) panelRef.current?.focus({ preventScroll: true })
  }, [cur])

  // tor ekranda qadamlar gorizontal ro'yxat — joriy qadam ko'rinib tursin (sahifa emas, faqat ro'yxat suriladi)
  useEffect(() => {
    const list = listRef.current
    const li = list?.children[cur]
    if (list && li && list.scrollWidth > list.clientWidth) list.scrollTo({ left: li.offsetLeft - 16, behavior: 'smooth' })
  }, [cur])

  // panel ichidagi havolalar (Saytga qaytish, Narxlar, Kirish) — sahifani qayta yuklamasdan
  const onPanelClick = (e) => {
    const a = e.target.closest('a[href^="/"]')
    if (!a) return
    e.preventDefault()
    nav(a.getAttribute('href'))
  }

  const p = PANELS[cur]
  return (
    <div className="tp">
      <header>
        <div className="in">
          <Link className="logo" to="/" aria-label="Akfa ERP by Finora Systems"><BrandLogo height={34} /></Link>
          <span className="sep" />
          <span className="title">Tizim bilan tanishuv</span>
          <div className="right">
            <Link className="btn" to="/" aria-label="Saytga qaytish"><Icon name="back" size={17} /><span className="long">Saytga qaytish</span></Link>
            <Link className="btn opt" to="/#narxlar"><Icon name="tags" size={17} />Narxlar</Link>
            <Link className="btn primary" to="/login"><Icon name="login" size={17} /><span className="long">Tizimga kirish</span><span className="short">Kirish</span></Link>
          </div>
        </div>
      </header>

      <div className="tour">
        <aside className="side">
          <div className="story">
            <small>Bitta buyurtma misolida</small>
            <b>№1048 · Jasur Karimov</b>
            <p>PVX deraza va alyumin eshik, jami 15 kv. Buyurtma qabul qilingandan oylik hisoblanguncha qaysi bo&apos;limdan qanday o&apos;tishini kuzating.</p>
          </div>
          <ol className="steps" ref={listRef}>
            {PANELS.map((x, i) => (
              <li key={x.title}>
                <button type="button" className={(i === cur ? 'on' : '') + (i < cur ? ' done' : '')} aria-current={i === cur ? 'step' : undefined} onClick={() => go(i)}>
                  <span className="n">{i < cur ? '✓' : i + 1}</span>
                  <span className="t"><b>{x.title}</b><span>{x.sub}</span></span>
                </button>
              </li>
            ))}
          </ol>
        </aside>

        <main className="stage">
          <div className="progress" aria-hidden="true"><i style={{ width: `${((cur + 1) / PANELS.length) * 100}%` }} /></div>
          {/* key — qadam almashganda panel qayta chiziladi va animatsiya boshidan o'ynaydi */}
          {/* statik maket mazmuni (tourPanels.js) — foydalanuvchi kiritmaydi */}
          <p className="sr-only" aria-live="polite">{`Qadam ${cur + 1} / ${PANELS.length}: ${p.title}`}</p>
          <section key={cur} ref={panelRef} tabIndex={-1} className="panel on" aria-label={`Qadam ${cur + 1}: ${p.title}`} onClick={onPanelClick} dangerouslySetInnerHTML={{ __html: p.html }} />
          <div className="nav">
            <button type="button" className="btn" disabled={cur === 0} onClick={() => go(cur - 1)}><Icon name="back" size={17} />Oldingi</button>
            <span className="hint muted"><kbd>←</kbd> <kbd>→</kbd> bilan ham o&apos;tish mumkin</span>
            {cur === last
              ? <Link className="btn primary" to="/register"><Icon name="user-plus" size={17} />Ariza qoldirish</Link>
              : <button type="button" className="btn primary" onClick={() => go(cur + 1)}>{cur === last - 1 ? "Natijani ko'rish" : 'Keyingi'}<Icon name="next" size={17} /></button>}
          </div>
        </main>
      </div>
    </div>
  )
}
