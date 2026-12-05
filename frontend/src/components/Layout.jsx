import { Suspense, useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import api, { errorText } from '../api'
import { can, useAuth } from '../auth'
import { date } from '../format'
import { getLang, LANGS, setLang, t } from '../i18n'
import { getTheme, setTheme } from '../theme'
import Icon from './Icon'
import ErrorBoundary from './ErrorBoundary'
import { useMobileApp } from './MobileApp'
import { Field, Modal, toast } from './ui'

// Bitta navigatsiya hamma sahifada; ko'rinishi rol huquqlariga bog'liq.
// eslint-disable-next-line react-refresh/only-export-components
export const NAV = [
  { group: t("Asosiy"), items: [{ to: '/dashboard', label: t("Dashboard"), icon: 'dashboard', module: ['dashboard', 'dashboard.production'] }] },
  {
    group: t("Savdo"),
    items: [
      { to: '/orders', label: t("Buyurtmalar"), icon: 'orders', module: ['orders', 'orders.profit'] },
      { to: '/sales', label: t("Sotuvlar"), icon: 'sales', module: ['sales', 'sales_returns', 'sales.profit'] },
      { to: '/counterparties', label: t("Kontragentlar"), module: 'counterparties' },
    ],
  },
  {
    group: t("Xaridlar va ombor"),
    items: [
      { to: '/purchases', label: t("Xaridlar"), module: ['purchase_orders', 'supplies', 'purchase_returns'], icon: 'purchases' },
      { to: '/warehouse', label: t("Ombor"), module: ['stock_enter', 'stock_loss', 'stock_move', 'stock_inventory', 'warehouse.stock', 'warehouse.turnover', 'warehouse.moves', 'warehouse.places'], icon: 'warehouse' },
      { to: '/products', label: t("Tovarlar"), icon: 'products', module: ['products', 'products.prices'] },
    ],
  },
  {
    group: t("Ishlab chiqarish"),
    items: [
      { to: '/production-dashboard', label: t("Ishlab chiqarish dashboard"), module: ['production.dash', 'production.requests'], icon: 'production-dashboard' },
      { to: '/production', label: t("Ishlab chiqarish"), icon: 'production', module: ['production.jobs', 'production.orders', 'production.completions', 'production.labor',
        'production.processes', 'production.stages', 'production.status', 'production.board'] },
    ],
  },
  {
    group: t("Moliya va xodimlar"),
    items: [
      { to: '/finance', label: t("Moliya"), icon: 'finance', module: ['finance.payments', 'finance.settlements', 'finance.adjustments', 'finance.pnl', 'finance.cashflow'] },
      { to: '/hr', label: t("KPI va oylik"), icon: 'hr', module: ['hr.kpi', 'hr.give', 'hr.payroll', 'hr.timesheet', 'hr.close'] },
    ],
  },
  {
    group: t("Tizim"),
    items: [
      { to: '/company', label: t("Kompaniya"), icon: 'company', module: ['company.info', 'company.branches', 'company.employees', 'company.departments', 'company.schedule',
        'company.warehouses', 'company.accounts', 'company.history'] },
      { to: '/settings', label: t("Sozlamalar"), icon: 'settings', admin: true, module: ['settings.general', 'settings.fields', 'settings.tariffs', 'settings.rates', 'settings.refs'] },
    ],
  },
]

/** Menyu bo'limi ko'rinadimi: ichidagi istalgan sahifasi ochiq bo'lsa (Sozlamalar — Direktorga ham) */
// eslint-disable-next-line react-refresh/only-export-components
export const seesItem = (user, i) => can(user, i.module) || (!!i.admin && !!user.is_company_admin)

const COLLAPSE_KEY = 'erp.sidebar.collapsed'

function ChangePassword({ onClose }) {
  const [v, setV] = useState({ old_password: '', new_password: '', confirm: '' })
  const [error, setError] = useState(null)
  const submit = async (e) => {
    e.preventDefault()
    if (v.new_password !== v.confirm) return setError('Yangi parollar mos emas')
    try {
      await api.post('/auth/me/password/', v)
      toast("Parol o'zgartirildi")
      onClose()
    } catch (err) { setError(errorText(err)) }
  }
  return (
    <Modal title={t("Parolni o'zgartirish")} onClose={onClose} dialog>
      {error && <div className="error">{error}</div>}
      <form className="form" onSubmit={submit}>
        <Field label={t("Joriy parol")} full><input type="password" value={v.old_password} onChange={(e) => setV({ ...v, old_password: e.target.value })} required /></Field>
        <Field label={t("Yangi parol")}><input type="password" value={v.new_password} onChange={(e) => setV({ ...v, new_password: e.target.value })} required /></Field>
        <Field label={t("Takrorlang")}><input type="password" value={v.confirm} onChange={(e) => setV({ ...v, confirm: e.target.value })} required /></Field>
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t("Bekor")}</button>
          <button className="btn primary"><Icon name="save" size={16} />{t("Saqlash")}</button>
        </div>
      </form>
    </Modal>
  )
}

const THEMES = [['light', t("Yorug'")], ['dark', t("Qorong'i")], ['system', t("Tizim")]]

function UserMenu() {
  const { user, logout, setPref } = useAuth()
  const [theme, setThemeState] = useState(getTheme())
  const changeTheme = (m) => { setTheme(m); setThemeState(m); setPref('theme', m) }
  const changeLang = (code) => {
    if (code === getLang()) return
    setLang(code)
    setPref('lang', code)
    setTimeout(() => window.location.reload(), 700)
  }
  const [open, setOpen] = useState(false)
  const [pw, setPw] = useState(false)
  const nav = useNavigate()
  const mobileApp = useMobileApp()
  const ref = useRef(null)
  useEffect(() => {
    const h = (e) => ref.current && !ref.current.contains(e.target) && setOpen(false)
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  return (
    <div className="user-menu" ref={ref}>
      <button className="user-btn" onClick={() => setOpen((o) => !o)}>
        {user.avatar_url ? <img className="avatar avatar-img" src={user.avatar_url} alt="" /> : <span className="avatar">{(user.full_name || '?')[0].toUpperCase()}</span>}
        <span className="meta">
          <b>{user.full_name}</b>
          <small>{t(user.is_platform_admin ? 'Platforma admini' : user.is_owner ? 'Kompaniya egasi' : [user.role_name, ...(user.extra_role_names || [])].filter(Boolean).join(' + ') || '—')}</small>
        </span>
      </button>
      {open && (
        <div className="dropdown">
          <div style={{ padding: '6px 10px 8px' }}>
            <div className="bold">{user.full_name}</div>
            <div className="small muted">{user.username}{user.company ? ` · ${user.company.name}` : ''}</div>
          </div>
          <hr />
          <div style={{ padding: '4px 10px' }}>
            <div className="small muted" style={{ marginBottom: 6 }}>{t('Mavzu')}</div>
            <div className="segmented" style={{ width: '100%' }}>
              {THEMES.map(([k, l]) => <button key={k} className={theme === k ? 'active' : ''} style={{ flex: 1, padding: '5px 6px' }} onClick={() => changeTheme(k)}>{t(l)}</button>)}
            </div>
            <div className="small muted" style={{ margin: '10px 0 6px' }}>{t('Til')}</div>
            <div className="segmented" style={{ width: '100%' }}>
              {LANGS.map((l) => <button key={l.code} className={getLang() === l.code ? 'active' : ''} style={{ flex: 1, padding: '5px 6px' }} onClick={() => changeLang(l.code)} title={l.label}>{l.label}</button>)}
            </div>
          </div>
          <hr />
          {user.company && <button onClick={() => { setOpen(false); nav('/profile') }}><Icon name="user" size={16} /> {t('Mening profilim')}</button>}
          {user.company && mobileApp && <button onClick={() => { setOpen(false); nav('/profile#mobil') }}><Icon name="smartphone" size={16} /> {t('Mobil ilova')}</button>}
          <button onClick={() => { setOpen(false); setPw(true) }}><Icon name="key" size={16} /> {t("Parolni o'zgartirish")}</button>
          {user.is_platform_admin && <a href="/admin/" target="_blank" rel="noreferrer"><Icon name="platform" size={16} /> {t("Django admin")}</a>}
          <hr />
          <button className="danger" onClick={logout}><Icon name="logout" size={16} /> {t('Chiqish')}</button>
        </div>
      )}
      {pw && <ChangePassword onClose={() => setPw(false)} />}
    </div>
  )
}

/* Muddati tugagan kompaniya: doimiy ogohlantirish va amal bajarilganda (402) xabar oynasi */
function ReadOnlyNotice({ company, admin }) {
  const [open, setOpen] = useState(false)
  useEffect(() => {
    const on = () => setOpen(true)
    window.addEventListener('erp:expired', on)
    return () => window.removeEventListener('erp:expired', on)
  }, [])
  const navigate = useNavigate()
  const goPay = (e) => { e.preventDefault(); sessionStorage.setItem('company.tab', 'plan'); navigate('/company#tarif') }
  if (!company?.read_only) return null
  const what = company.status === 'trial' ? t('Sinov muddati tugagan') : t('Balans tugagan')
  const when = company.access_until ? ` (${date(company.access_until)})` : ''
  return (
    <>
      <div className="readonly-bar" role="status">
        <b>{what}{when}</b> <span>{t("Ma'lumotlarni ko'rishingiz mumkin, amal bajarib bo'lmaydi.")}</span>
        {admin ? <a className="readonly-pay" href="/company#tarif" onClick={goPay}>{t("Balansni to'ldirish")}</a> : <span>{t('Kompaniya rahbariga murojaat qiling.')}</span>}
      </div>
      {open && (
        <Modal dialog title={what} onClose={() => setOpen(false)}>
          <p style={{ marginTop: 0 }}>{t("Bu amal bajarilmadi, hech narsa o'zgarmadi. Hozir faqat ko'rish mumkin.")}</p>
          <p className="muted">{admin ? t("Balansni to'ldiring — pul tushishi bilan tizim darhol ochiladi. Ma'lumotlaringiz saqlanib turadi.") : t("Ishlashni davom ettirish uchun kompaniya rahbari balansni to'ldirishi kerak. Ma'lumotlaringiz saqlanib turadi.")}</p>
          <div className="form-actions">
            <button className={'btn' + (admin ? '' : ' primary')} autoFocus={!admin} onClick={() => setOpen(false)}>{t('Yopish')}</button>
            {admin && <a className="btn primary" autoFocus href="/company#tarif" onClick={(e) => { setOpen(false); goPay(e) }}>{t("Balansni to'ldirish")}</a>}
          </div>
        </Modal>
      )}
    </>
  )
}

/* Muddat ozayganda: rahbar uchun "Kompaniya tarifi"ga havola (to'lov), qolganlarga oddiy belgi */
function SubscriptionBadge({ company, admin }) {
  const navigate = useNavigate()
  if (!company || company.read_only) return null
  let cls, text
  if (company.status === 'trial') {
    cls = company.days_left <= 3 ? 'warn' : 'trial'
    text = t('Sinov: {n} kun qoldi', { n: company.days_left })
  } else if (company.status === 'active' && company.days_left <= 7) {
    cls = 'warn'
    text = t('Balans: {n} kunga yetadi', { n: company.days_left })
  } else return null
  if (!admin) return <span className={'sub-badge ' + cls}>{text}</span>
  const go = (e) => { e.preventDefault(); sessionStorage.setItem('company.tab', 'plan'); navigate('/company#tarif') }
  return <a className={'sub-badge ' + cls} href="/company#tarif" onClick={go} title={t("Kompaniya tarifi va to'lov")}>{text}</a>
}

export default function Layout({ platform = false }) {
  const { user, branch, setBranch, prefs } = useAuth()
  const loc = useLocation()
  // server sozlamalarini qo'llash (boshqa qurilmada o'zgartirilgan bo'lsa)
  useEffect(() => {
    if (prefs.theme && prefs.theme !== getTheme()) setTheme(prefs.theme)
    if (prefs.lang && prefs.lang !== getLang()) { setLang(prefs.lang); window.location.reload() }
  }, [prefs.theme, prefs.lang])
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem(COLLAPSE_KEY) === '1' } catch { return false }
  })
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => { setMobileOpen(false) }, [loc.pathname])

  const toggle = () => {
    if (window.matchMedia('(max-width: 900px)').matches) return setMobileOpen((o) => !o)
    setCollapsed((c) => {
      try { localStorage.setItem(COLLAPSE_KEY, c ? '0' : '1') } catch { /* ignore */ }
      return !c
    })
  }

  const company = user.company
  const branches = user.available_branches || []
  const nav = platform
    ? [{ group: t("Platforma"), items: [
        { to: '/platform', label: t("Kompaniyalar"), icon: 'company', end: true },
        { to: '/platform/payments', label: t("To'lovlar"), icon: 'card' },
        { to: '/platform/plans', label: t("Tariflar"), icon: 'plans' },
      ] }]
    : NAV
  // eng uzun mos yo'l (/platform/plans → Tariflar, /platform emas)
  const current = nav.flatMap((g) => g.items).filter((i) => loc.pathname.startsWith(i.to)).sort((a, b) => b.to.length - a.to.length)[0]

  return (
    <div className={'shell' + (collapsed ? ' collapsed' : '') + (mobileOpen ? ' mobile-open' : '')}>
      <aside className="sidebar">
        <div className="sb-brand">
          {company?.logo ? <img src={company.logo} alt="" /> : <span className="sb-logo">{platform ? 'F' : (company?.name || 'F')[0]}</span>}
          <span className="sb-name">{platform ? 'FinoraSystems Akfa ERP · Platforma' : company?.name || 'FinoraSystems Akfa ERP'}</span>
        </div>
        <nav className="sb-nav">
          {nav.map((g) => {
            const items = g.items.filter((i) => platform || seesItem(user, i))
            if (!items.length) return null
            return (
              <div key={g.group} className="sb-group">
                <div className="sb-group-title">{t(g.group)}</div>
                {items.map((i) => (
                  <NavLink key={i.to} to={i.to} end={i.end} className={({ isActive }) => 'sb-link' + (isActive ? ' active' : '')} title={t(i.label)}>
                    <Icon name={i.icon || i.module} />
                    <span>{t(i.label)}</span>
                  </NavLink>
                ))}
              </div>
            )
          })}
        </nav>
        <div className="sb-foot"><span className="sb-foot-name">FinoraSystems Akfa ERP</span><span className="sb-foot-by">Abduvaliyev Salohiddin</span></div>
      </aside>
      <div className="sb-backdrop" onClick={() => setMobileOpen(false)} />
      <div className="main">
        <header className="topbar">
          <button className="icon-btn" onClick={toggle} title={collapsed ? t('Menyuni ochish') : t("Menyuni yig'ish")} aria-label={collapsed ? t('Menyuni ochish') : t("Menyuni yig'ish")} aria-expanded={!collapsed}>
            <Icon name="sidebar" size={19} />
          </button>
          <span className="title">{t(current?.label)}</span>
          <span className="spacer" />
          {!platform && <SubscriptionBadge company={company} admin={user.is_company_admin} />}
          {!platform && branches.length > 1 && (
            <label className="branch-select" title={t("Filial")}>
              <Icon name="branch" size={16} />
              <select value={branch} onChange={(e) => setBranch(e.target.value)}>
                {!user.branch_limited && <option value="">{t('Barcha filiallar')}</option>}
                {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
            </label>
          )}
          <UserMenu />
        </header>
        {!platform && <ReadOnlyNotice company={company} admin={user.is_company_admin} />}
        <main className="page" key={branch /* filial almashsa sahifa qayta yuklanadi */}>
          <ErrorBoundary resetKey={loc.pathname}><Suspense fallback={<div className="empty">{t('Yuklanmoqda…')}</div>}><Outlet /></Suspense></ErrorBoundary>
        </main>
      </div>
    </div>
  )
}
