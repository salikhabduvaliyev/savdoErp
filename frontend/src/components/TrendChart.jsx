// Tushum (ustun) va foyda (chiziq) — tanlangan davr bo'yicha (kunlar yoki oylar), bitta valyutada, bitta o'q.
// Rentabellik (%) boshqa o'lchov — ikkinchi o'q qilinmaydi: sichqoncha ustida (tooltip) va jadval ko'rinishida.
import { useEffect, useMemo, useRef, useState } from 'react'
import { bagTo } from '../currency'
import { MONTHS, date, money, pct } from '../format'
import { t } from '../i18n'

const H = 240
const PAD = { top: 12, right: 12, bottom: 28, left: 64 }

/** O'q uchun qisqa son: 12 500 000 → "12,5 mln" */
function compact(n) {
  const a = Math.abs(n)
  const f = (v, u) => `${Number(v.toFixed(v < 10 && v % 1 ? 1 : 0)).toLocaleString('ru-RU')} ${t(u)}`.trim()
  if (a >= 1e9) return (n < 0 ? '−' : '') + f(a / 1e9, 'mlrd')
  if (a >= 1e6) return (n < 0 ? '−' : '') + f(a / 1e6, 'mln')
  if (a >= 1e3) return (n < 0 ? '−' : '') + f(a / 1e3, 'ming')
  return (n < 0 ? '−' : '') + Math.round(a).toLocaleString('ru-RU')
}

/** Chiroyli bo'linmalar: 0 dan max gacha ~4 ta */
function ticks(min, max) {
  const span = max - min || 1
  const raw = span / 4
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw)
  const lo = Math.floor(min / step) * step
  const hi = Math.ceil(max / step) * step
  const out = []
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v * 100) / 100)
  return out
}

// qisqa oy nomlari (iyun/iyul farqlanadi)
const SHORT = ['Yan', 'Fev', 'Mar', 'Apr', 'May', 'Iyun', 'Iyul', 'Avg', 'Sen', 'Okt', 'Noy', 'Dek']

function label(key, granularity, long) {
  if (granularity === 'day') return long ? date(key) : String(Number(key.slice(8)))
  const i = Number(key.slice(5, 7)) - 1
  return long ? `${t(MONTHS[i])} ${key.slice(0, 4)}` : t(SHORT[i])
}

const TIP_W = 210

export default function TrendChart({ series, currency, showProfit = true }) {
  const box = useRef(null)
  const [w, setW] = useState(640)
  const [hover, setHover] = useState(null)
  useEffect(() => {
    const el = box.current
    if (!el) return undefined
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  const gran = series?.granularity || 'month'
  const pts = useMemo(() => (series?.points || []).map((p) => {
    const rev = bagTo(p.revenue, currency) ?? Number(p.revenue?.[currency] || 0)
    const pro = bagTo(p.profit, currency) ?? Number(p.profit?.[currency] || 0)
    return { key: p.key, rev, pro, margin: rev ? (pro / rev) * 100 : null }
  }), [series, currency])

  const empty = !pts.some((p) => p.rev || p.pro)
  const vals = pts.flatMap((p) => (showProfit ? [p.rev, p.pro] : [p.rev]))
  const yt = ticks(Math.min(0, ...vals), Math.max(1, ...vals))
  const y0 = yt[0]
  const y1 = yt[yt.length - 1]
  const iw = w - PAD.left - PAD.right
  const ih = H - PAD.top - PAD.bottom
  const band = iw / Math.max(1, pts.length)
  const bw = Math.max(3, Math.min(28, band * 0.62))
  const x = (i) => PAD.left + band * i + band / 2
  const y = (v) => PAD.top + ih - ((v - y0) / (y1 - y0 || 1)) * ih
  const every = Math.max(1, Math.ceil(pts.length / Math.max(4, Math.floor(iw / 46))))
  const line = pts.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.pro).toFixed(1)}`).join(' ')
  const showDots = pts.length <= 31
  const tip = hover !== null ? pts[hover] : null

  // ustun: tepasi 4px yumaloq, asosi nol chizig'ida
  const bar = (i, v) => {
    const top = y(Math.max(v, 0))
    const bot = y(Math.min(v, 0))
    const hgt = Math.max(v ? 1 : 0, bot - top)
    const r = Math.min(4, hgt, bw / 2)
    const l = x(i) - bw / 2
    if (!hgt) return null
    return v >= 0
      ? `M${l},${bot} V${top + r} Q${l},${top} ${l + r},${top} H${l + bw - r} Q${l + bw},${top} ${l + bw},${top + r} V${bot} Z`
      : `M${l},${top} V${bot - r} Q${l},${bot} ${l + r},${bot} H${l + bw - r} Q${l + bw},${bot} ${l + bw},${bot - r} V${top} Z`
  }

  return (
    <div className="trend">
      <div className="trend-legend" aria-hidden="true">
        <span><i className="sw rev" />{t('Tushum')}</span>
        {showProfit && <span><i className="sw pro" />{t('Foyda')}</span>}
        <span className="muted small">{gran === 'day' ? t('kunlar bo\'yicha') : t('oylar bo\'yicha')}</span>
      </div>
      <div className="trend-plot" ref={box} onMouseLeave={() => setHover(null)}>
        {empty ? <div className="trend-empty muted">{t("Tanlangan davrda sotuv yo'q")}</div> : (
          <svg width={w} height={H} role="img" aria-label={t('Tushum va foyda diagrammasi')}>
            {yt.map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={w - PAD.right} y1={y(v)} y2={y(v)} className={v === 0 ? 'axis0' : 'grid'} />
                <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end" className="tick">{compact(v)}</text>
              </g>
            ))}
            {tip && <rect x={x(hover) - band / 2} y={PAD.top} width={band} height={ih} className="hover-band" />}
            {pts.map((p, i) => <path key={p.key} d={bar(i, p.rev) || ''} className="bar-rev" />)}
            {showProfit && <path d={line} className="line-pro" />}
            {showProfit && pts.map((p, i) => ((showDots && (p.pro || p.rev)) || hover === i) && (
              <circle key={p.key} cx={x(i)} cy={y(p.pro)} r={hover === i ? 5 : 4} className={'dot-pro' + (p.pro < 0 ? ' neg' : '')} />
            ))}
            {pts.map((p, i) => i % every === 0 && (
              <text key={p.key} x={x(i)} y={H - 8} textAnchor="middle" className="tick">{label(p.key, gran)}</text>
            ))}
            {pts.map((p, i) => (
              <rect key={p.key} x={x(i) - band / 2} y={PAD.top} width={band} height={ih} fill="transparent"
                onMouseEnter={() => setHover(i)} onFocus={() => setHover(i)} />
            ))}
          </svg>
        )}
        {tip && (
          <div className="trend-tip" role="status"
            style={{ top: 6, left: x(hover) + band / 2 + 10 + TIP_W <= w ? x(hover) + band / 2 + 10 : Math.max(0, x(hover) - band / 2 - 10 - TIP_W) }}>
            <b>{label(tip.key, gran, true)}</b>
            <div><i className="sw rev" />{t('Tushum')}: <b>{money(tip.rev, currency)}</b></div>
            {showProfit && <div><i className="sw pro" />{tip.pro < 0 ? t('Zarar') : t('Foyda')}: <b className={tip.pro < 0 ? 'red' : ''}>{money(tip.pro, currency)}</b></div>}
            {showProfit && <div className="muted">{t('Rentabellik')}: {tip.margin === null ? '—' : pct(tip.margin)}</div>}
          </div>
        )}
      </div>
      {!empty && (
        <details className="trend-table">
          <summary>{t("Jadval ko'rinishida")}</summary>
          <table className="t">
            <thead><tr><th>{gran === 'day' ? t('Sana') : t('Oy')}</th><th className="num">{t('Tushum')}</th>
              {showProfit && <><th className="num">{t('Foyda')}</th><th className="num">{t('Rentabellik')}</th></>}</tr></thead>
            <tbody>
              {pts.filter((p) => p.rev || p.pro).map((p) => (
                <tr key={p.key}><td>{label(p.key, gran, true)}</td><td className="num">{money(p.rev, currency)}</td>
                  {showProfit && <><td className={'num' + (p.pro < 0 ? ' red' : '')}>{money(p.pro, currency)}</td><td className="num">{p.margin === null ? '—' : pct(p.margin)}</td></>}</tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </div>
  )
}
