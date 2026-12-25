import { useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Field, Loading, Modal, Stat, toast, useFetch } from '../../components/ui'
import { date, dateTime } from '../../format'
import { t } from '../../i18n'
import { DateInput } from '../../components/Inputs'
import { confirmDialog } from '../../components/Confirm'
import Icon, { IconBtn } from '../../components/Icon'

const addDays = (iso, n) => { const d = new Date(iso + 'T00:00:00'); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10) }
const todayIso = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10) }

const STATUS = [['pending', t("Tasdiq kutilmoqda")], ['trial', t("Sinov muddati")], ['active', t("Faol")], ['blocked', t("Bloklangan")]]

/* Kompaniya foydalanuvchilari: login, rol, holat; parolni tiklash (yangi parol bir marta ko'rsatiladi) */
function CompanyUsers({ company }) {
  const { data, error, reload } = useFetch(`/auth/platform/companies/${company.id}/users/`)
  const [shown, setShown] = useState(null)
  const [reveal, setReveal] = useState({})
  const copy = (txt) => { navigator.clipboard?.writeText(txt).then(() => toast(t('Nusxalandi')), () => {}) }
  const reset = async (u) => {
    if (!(await confirmDialog(t('«{u}» uchun yangi parol yaratilsinmi?\nEski parol ishlamay qoladi.', { u: u.username }), { okText: t('Yangi parol') }))) return
    try {
      const { data: r } = await api.post(`/auth/platform/companies/${company.id}/reset_password/`, { user: u.id })
      setShown(r)
      reload()
    } catch (e) { toast(errorText(e), true) }
  }
  if (!data) return <Loading error={error} />
  return (
    <>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Login')}</th><th>{t('Parol')}</th><th>{t('Ism')}</th><th>{t('Rol')}</th><th>{t('Telefon')}</th><th>{t('Oxirgi kirish')}</th><th>{t('Holat')}</th><th /></tr></thead>
          <tbody>
            {data.map((u) => (
              <tr key={u.id}>
                <td><b className="mono">{u.username}</b> <IconBtn icon="copy" title="Loginni nusxalash" onClick={() => copy(u.username)} size={15} /></td>
                <td>
                  {u.password ? (
                    <span className="pw-cell">
                      <b className="mono">{reveal[u.id] ? u.password : '••••••••'}</b>
                      <IconBtn icon="view" title={reveal[u.id] ? 'Yashirish' : "Ko'rsatish"} onClick={() => setReveal((r) => ({ ...r, [u.id]: !r[u.id] }))} size={15} />
                      <IconBtn icon="copy" title="Parolni nusxalash" onClick={() => copy(u.password)} size={15} />
                    </span>
                  ) : <span className="muted small" title={t("Parol foydalanuvchi keyingi kirishida yoki tiklanganda saqlanadi")}>{t("hali ma'lum emas")}</span>}
                </td>
                <td>{u.full_name}</td>
                <td className="small">{t(u.role || '—')}</td>
                <td className="small">{u.phone || '—'}</td>
                <td className="small">{u.last_login ? dateTime(u.last_login) : <span className="muted">{t('hech qachon')}</span>}</td>
                <td><Badge kind={u.is_active ? 'ok' : 'low'}>{u.is_active ? t('Faol') : t('Bloklangan')}</Badge></td>
                <td className="num"><button type="button" className="btn small" onClick={() => reset(u)}><Icon name="key" size={15} />{t('Parolni tiklash')}</button></td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={8} className="empty">{t("Foydalanuvchilar yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="hint">{t("Parollar bazada shifrlangan holda saqlanadi va faqat platforma adminiga ko'rinadi. Eski foydalanuvchining paroli u keyingi marta tizimga kirganda yoki parol tiklanganda paydo bo'ladi. Har bir ko'rish tarixga yoziladi.")}</p>
      {shown && (
        <Modal noGuard dialog title={t('Yangi parol')} onClose={() => setShown(null)}>
          <dl className="kv">
            <dt>{t('Login')}</dt><dd><b className="mono">{shown.username}</b></dd>
            <dt>{t('Parol')}</dt><dd><b className="mono pw-big">{shown.password}</b></dd>
          </dl>
          <p className="muted small">{t("Parol foydalanuvchilar ro'yxatida ham saqlanadi — nusxalab, mijozga yuboring.")}</p>
          <div className="form-actions">
            <button type="button" className="btn" onClick={() => copy(`${shown.username} / ${shown.password}`)}><Icon name="copy" size={16} />{t('Nusxalash')}</button>
            <button type="button" className="btn primary" onClick={() => setShown(null)}>{t('Yopish')}</button>
          </div>
        </Modal>
      )}
    </>
  )
}

/* Kompaniya obunasi: sinov 30 kun, keyin muddatni platforma admini uzaytiradi. Oylik to'lov va foydalanuvchi chegarasi yo'q. */
function Manage({ c, onClose, onSaved }) {
  const [v, setV] = useState({ status: c.status, trial_ends: c.trial_ends || '', paid_until: c.paid_until || '', platform_note: c.platform_note })
  const [days, setDays] = useState(30)
  const [tab, setTab] = useState('sub')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const today = todayIso()
  const from = c.access_until && c.access_until > today ? c.access_until : today
  const newEnd = addDays(from, days)
  const save = async (e) => {
    e.preventDefault()
    try {
      await api.patch(`/auth/platform/companies/${c.id}/`, { ...v, trial_ends: v.trial_ends || null, paid_until: v.paid_until || null })
      onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  const extend = async () => {
    setBusy(true)
    try {
      await api.post(`/auth/platform/companies/${c.id}/extend/`, { days })
      toast(t("Muddat {d} gacha uzaytirildi", { d: date(newEnd) }))
      onSaved()
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  return (
    <Modal title={c.name} onClose={onClose}>
      {error && <div className="error">{error}</div>}
      <dl className="kv" style={{ marginBottom: 16 }}>
        <dt>{t("Egasi")}</dt><dd>{c.owner ? `${c.owner.full_name} (${c.owner.username}) · ${c.owner.phone || '—'}` : '—'}</dd>
        <dt>{t("Ro'yxatdan o'tgan")}</dt><dd>{dateTime(c.created_at)}</dd>
        <dt>{t("Foydalanuvchilar / filiallar")}</dt><dd>{c.users_count} / {c.branches_count}</dd>
        <dt>{t("Muddat")}</dt><dd>{c.access_until ? <>{date(c.access_until)} · {c.days_left >= 0 ? t('{n} kun qoldi', { n: c.days_left }) : <span className="red">{t('tugagan')}</span>}</> : '—'}</dd>
      </dl>
      <div className="tabs">
        <button type="button" className={'btn' + (tab === 'sub' ? ' active' : '')} onClick={() => setTab('sub')}><Icon name="timer" size={16} />{t('Muddat')}</button>
        <button type="button" className={'btn' + (tab === 'users' ? ' active' : '')} onClick={() => setTab('users')}><Icon name="team" size={16} />{t('Foydalanuvchilar')} ({c.users_count})</button>
      </div>
      {tab === 'users' && <CompanyUsers company={c} />}
      {tab === 'sub' && <>
      {c.status !== 'pending' && (
        <div className="card" style={{ background: 'var(--surface-2)', marginBottom: 14 }}>
          <div className="filters">
            <b>{t("Muddatni uzaytirish:")}</b>
            {[7, 30, 90, 180, 365].map((d) => (
              <button key={d} type="button" className={'chip' + (days === d ? ' on' : '')} aria-pressed={days === d} onClick={() => setDays(d)}>{t('{n} kun', { n: d })}</button>
            ))}
            <button type="button" className="btn primary small" disabled={busy} onClick={extend}><Icon name="gift" size={15} />{t("Uzaytirish")}</button>
          </div>
          <small className="muted">{c.status === 'trial' ? t("Sinov muddati") : t("Foydalanish muddati")}: {date(from)} → <b>{date(newEnd)}</b>
            {c.status === 'blocked' && <> · {t("Kompaniya bloklangan — ochish uchun holatni o'zgartiring")}</>}</small>
        </div>
      )}
      <form className="form" onSubmit={save}>
        <Field label={t("Holat")}>
          <select value={v.status} onChange={(e) => setV({ ...v, status: e.target.value })}>
            {STATUS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label={t("Sinov tugash sanasi")}><DateInput value={v.trial_ends} onChange={(e) => setV({ ...v, trial_ends: e.target.value })} /></Field>
        <Field label={t("Faol muddat (gacha)")}><DateInput value={v.paid_until} onChange={(e) => setV({ ...v, paid_until: e.target.value })} /></Field>
        <Field label={t("Izoh")} full><textarea rows={2} value={v.platform_note} onChange={(e) => setV({ ...v, platform_note: e.target.value })} /></Field>
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t("Yopish")}</button>
          <button className="btn primary"><Icon name="save" size={16} />{t("Saqlash")}</button>
        </div>
      </form>
      </>}
    </Modal>
  )
}


/** Platforma: kompaniyalar, arizalar va muddatlar */
export default function PlatformPage() {
  const [stamp, setStamp] = useState(0)
  const [f, setF] = useState({ search: '', status: '' })
  const params = Object.fromEntries(Object.entries({ ...f, stamp }).filter(([, v]) => v !== ''))
  const { data, error } = useFetch('/auth/platform/companies/', params)
  const [sel, setSel] = useState(null)
  const rows = data || []
  const count = (st) => rows.filter((c) => c.status === st).length
  const expiring = rows.filter((c) => !['blocked', 'pending'].includes(c.status) && c.days_left >= 0 && c.days_left <= 7).length
  const pending = rows.filter((c) => c.status === 'pending')
  const done = () => setStamp((s) => s + 1)
  const approve = async (c) => {
    if (!(await confirmDialog(t("«{n}» kompaniyasi ochilsinmi?\n30 kunlik sinov muddati bugundan boshlanadi.", { n: c.name }), { okText: t('Tasdiqlash') }))) return
    try { await api.post(`/auth/platform/companies/${c.id}/approve/`); toast(t('Kompaniya ochildi')); done() } catch (e) { toast(errorText(e), true) }
  }
  const reject = async (c) => {
    if (!(await confirmDialog(t("«{n}» arizasi rad etilsinmi?\nKompaniya bloklanadi, ma'lumotlari o'chirilmaydi.", { n: c.name }), { okText: t('Rad etish'), danger: true }))) return
    try { await api.post(`/auth/platform/companies/${c.id}/reject/`); toast(t('Ariza rad etildi')); done() } catch (e) { toast(errorText(e), true) }
  }

  return (
    <>
      <div className="page-head"><h1>{t('Kompaniyalar')}</h1></div>
      <div className="stats">
        <Stat label={t("Jami kompaniyalar")} value={rows.length} />
        <Stat label={t("Yangi arizalar")} value={pending.length} valueClass={pending.length ? 'red' : ''} />
        <Stat label={t("Sinov muddatida")} value={count('trial')} />
        <Stat label={t("Faol")} value={count('active')} valueClass="green" />
        <Stat label={t("7 kun ichida tugaydi")} value={expiring} valueClass={expiring ? 'red' : ''} />
      </div>
      {pending.length > 0 && !f.status && (
        <div className="card" style={{ marginBottom: 16 }}>
          <h3 style={{ marginTop: 0 }}>{t("Yangi arizalar")} ({pending.length})</h3>
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th>{t("Kompaniya")}</th><th>{t("Egasi")}</th><th>{t("Email")}</th><th>{t("Ariza vaqti")}</th><th /></tr></thead>
              <tbody>
                {pending.map((c) => (
                  <tr key={c.id}>
                    <td><div className="bold">{c.name}</div><div className="small muted">{c.phone}</div></td>
                    <td>{c.owner ? <>{c.owner.full_name}<div className="small muted">{c.owner.username}</div></> : '—'}</td>
                    <td className="small">{c.email || '—'}</td>
                    <td className="dt-cell">{dateTime(c.created_at)}</td>
                    <td className="num nowrap">
                      <button type="button" className="btn small" onClick={() => reject(c)}><Icon name="reject" size={15} />{t("Rad etish")}</button>{' '}
                      <button type="button" className="btn primary small" onClick={() => approve(c)}><Icon name="approve" size={15} />{t("Tasdiqlash")}</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <div className="table-wrap">
        <div className="table-toolbar filters">
          <input placeholder={t("Nomi, telefon, STIR…")} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
          <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="">{t("Holat: hammasi")}</option>
            {STATUS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <thead><tr><th>{t("Kompaniya")}</th><th>{t("Egasi")}</th><th>{t("Ro'yxatdan o'tgan")}</th><th>{t("Holat")}</th><th>{t("Muddat")}</th><th className="num">{t("Qoldi")}</th><th className="num">{t("Foydalanuvchilar")}</th><th /></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => setSel(c)}>
                  <td><div className="bold">{c.name}</div><div className="small muted">{c.phone}</div></td>
                  <td>{c.owner ? <>{c.owner.full_name}<div className="small muted">{c.owner.username}</div></> : '—'}</td>
                  <td className="dt-cell">{dateTime(c.created_at)}</td>
                  <td><Badge kind={c.is_accessible || c.status === 'pending' ? c.status : 'low'}>{c.is_accessible || c.status === 'pending' ? c.status_display : (c.status === 'blocked' ? 'Bloklangan' : 'Muddati tugagan')}</Badge></td>
                  <td>{date(c.access_until)}</td>
                  <td className={'num ' + (c.days_left <= 3 ? 'red bold' : '')}>{c.access_until ? t('{n} kun', { n: c.days_left }) : '—'}</td>
                  <td className="num">{c.active_users}</td>
                  <td className="num"><span className="link-btn link-ic"><Icon name="settings" size={15} />{t("Boshqarish")}</span></td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={8} className="empty">{t("Kompaniyalar yo'q")}</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      {sel && <Manage c={rows.find((x) => x.id === sel.id) || sel} onClose={() => setSel(null)}
        onSaved={() => { setSel(null); done(); toast(t('Saqlandi')) }} />}
    </>
  )
}
