import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { can, useAuth } from '../../auth'
import Icon from '../../components/Icon'
import { NAV, seesItem } from '../../components/Layout'
import { t } from '../../i18n'
import { CHAPTERS, GROUPS } from './chapters'
import './guide.css'

// rasm o'lchami va qizil raqamlar joyi (foizda) — rasm olish skripti yozadi
let META = null
const loadMeta = () => (META ||= fetch('/guide-shots/shots.json').then((r) => (r.ok ? r.json() : {})).catch(() => ({})))

const allowed = (user, x) => (x.admin ? !!user.is_company_admin : !x.need || can(user, x.need))
const pageOpen = (user, to) => {
  const item = NAV.flatMap((g) => g.items).find((i) => i.to === to)
  return !item || seesItem(user, item)
}

/** Qo'llanma: har kim faqat o'z huquqidagi boblarni ko'radi */
export default function GuidePage() {
  const { user } = useAuth()
  const { id } = useParams()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [meta, setMeta] = useState({})
  const [hot, setHot] = useState(null) // [bo'lim, raqam] — izoh ustida turganda rasmda belgilanadi

  useEffect(() => { loadMeta().then(setMeta) }, [])

  const chapters = useMemo(
    () => CHAPTERS.map((c) => ({ ...c, sections: c.sections.filter((s) => allowed(user, s)) })).filter((c) => allowed(user, c) && c.sections.length),
    [user],
  )
  const found = useMemo(() => {
    const s = q.trim().toLowerCase()
    if (!s) return chapters
    return chapters.filter((c) => [c.title, c.intro, ...c.sections.flatMap((x) => [x.h, x.tip, ...x.points])].some((v) => v && (v.toLowerCase().includes(s) || t(v).toLowerCase().includes(s))))
  }, [chapters, q])
  const ch = chapters.find((c) => c.id === id) || chapters[0]

  useEffect(() => { document.querySelector('.page')?.scrollTo?.(0, 0); window.scrollTo(0, 0) }, [ch?.id])

  if (!ch) return <div className="empty">{t("Qo'llanma bo'limlari topilmadi")}</div>
  const idx = chapters.indexOf(ch)
  const prev = chapters[idx - 1]
  const next = chapters[idx + 1]
  const go = (c) => navigate('/guide/' + c.id)

  return (
    <div className="guide">
      <aside className="guide-nav" aria-label={t("Qo'llanma boblari")}>
        <label className="guide-search">
          <Icon name="search" size={15} />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Qo'llanmadan qidirish")} aria-label={t("Qo'llanmadan qidirish")} />
        </label>
        {GROUPS.map((g) => {
          const items = found.filter((c) => c.group === g)
          if (!items.length) return null
          return (
            <div key={g} className="guide-group">
              <div className="guide-group-title">{t(g)}</div>
              {items.map((c) => (
                <Link key={c.id} to={'/guide/' + c.id} className={'guide-link' + (c.id === ch.id ? ' on' : '')} aria-current={c.id === ch.id ? 'page' : undefined}>
                  {t(c.title)}
                </Link>
              ))}
            </div>
          )
        })}
        {!found.length && <div className="guide-none">{t("Hech narsa topilmadi")}</div>}
      </aside>

      <select className="guide-select" value={ch.id} onChange={(e) => navigate('/guide/' + e.target.value)} aria-label={t("Qo'llanma boblari")}>
        {GROUPS.map((g) => (
          <optgroup key={g} label={t(g)}>
            {chapters.filter((c) => c.group === g).map((c) => <option key={c.id} value={c.id}>{t(c.title)}</option>)}
          </optgroup>
        ))}
      </select>

      <article className="guide-body card">
        <div className="guide-who"><Icon name="team" size={14} />{t(ch.who)}</div>
        <h1>{t(ch.title)}</h1>
        <p className="guide-intro">{t(ch.intro)}</p>
        {ch.sections.length > 1 && (
          <nav className="guide-toc" aria-label={t('Bu bobda')}>
            <span>{t('Bu bobda')}</span>
            {ch.sections.map((s, i) => <a key={i} href={'#s' + i} className="chip" onClick={(e) => { e.preventDefault(); document.getElementById('s' + i)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}>{t(s.h)}</a>)}
          </nav>
        )}

        {ch.sections.map((s, si) => {
          const m = s.shot && meta[s.shot.id]
          return (
            <section key={si} id={'s' + si} className="guide-sec">
              <h2>{t(s.h)}</h2>
              {s.shot && (
                <figure className="guide-shot">
                  <div className="guide-img" style={m ? { aspectRatio: `${m.w} / ${m.h}`, maxWidth: m.zoom ? Math.round(m.w * 1.1) : undefined } : undefined}>
                    <a href={`/guide-shots/${s.shot.id}.jpg`} target="_blank" rel="noreferrer" title={t("Kattalashtirish")}><img src={`/guide-shots/${s.shot.id}.jpg`} alt={t(s.caption || s.h)} loading="lazy" /></a>
                    {m?.marks.map((r, i) => r && (
                      <div key={i} className={'guide-mark' + (hot && hot[0] === si && hot[1] === i ? ' hot' : '')} style={{ left: r.x + '%', top: r.y + '%', width: r.w + '%', height: r.h + '%' }}>
                        <span>{i + 1}</span>
                      </div>
                    ))}
                  </div>
                  {s.caption && <figcaption>{t(s.caption)}</figcaption>}
                </figure>
              )}
              <ol className="guide-points">
                {s.points.map((p, i) => {
                  const k = p.indexOf(' — ')
                  return (
                    <li key={i} onMouseEnter={() => setHot([si, i])} onMouseLeave={() => setHot(null)}>
                      <span className="n" aria-hidden="true">{i + 1}</span>
                      <span>{k > 0 && k < 40 ? <><b>{t(p.slice(0, k))}</b> — {t(p.slice(k + 3))}</> : t(p)}</span>
                    </li>
                  )
                })}
              </ol>
              {s.tip && <div className="guide-tip"><Icon name="info" size={16} /><span>{t(s.tip)}</span></div>}
            </section>
          )
        })}

        <div className="guide-foot">
          {ch.page && pageOpen(user, ch.page) && ch.page !== '/' && (
            <Link to={ch.page} className="btn primary">{t('Sahifani ochish')} <Icon name="next" size={16} /></Link>
          )}
          <span className="grow" />
          {prev && <button className="btn" onClick={() => go(prev)}><Icon name="chevron" size={16} />{t(prev.title)}</button>}
          {next && <button className="btn" onClick={() => go(next)}>{t(next.title)}<Icon name="chevron-right" size={16} /></button>}
        </div>
      </article>
    </div>
  )
}
