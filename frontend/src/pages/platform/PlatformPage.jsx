import { useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Field, Loading, Modal, Stat, toast, useFetch } from '../../components/ui'
import { date, dateTime, money } from '../../format'
import { t } from '../../i18n'
import { DateInput, NumInput } from '../../components/Inputs'
import { confirmDialog } from '../../components/Confirm'
import Plans from './Plans'
import Icon, { IconBtn } from '../../components/Icon'
import Invoices from './Invoices'

/* Tarif bo'yicha oylik to'lov: asosiy narx + (foydalanuvchilar − narxga kiradiganlar) × qo'shimcha narx */
const planFee = (p, n, extra = 0) => Number(p.base_price) + Math.max(Number(extra) || 0, n - p.included_users, 0) * Number(p.extra_user_price)
const fits = (p, n) => !p.max_users || n <= p.max_users
/* Avtomatik: faol va saytdagi tariflardan foydalanuvchilar soniga sig'adigan eng arzoni (serverdagi Plan.best_for bilan bir xil) */
const bestPlan = (plans, n) => plans.filter((p) => p.is_active && p.is_public && fits(p, n))
  .sort((a, b) => planFee(a, n) - planFee(b, n) || a.order - b.order || a.id - b.id)[0]

const KINDS = [['topup', t("To'lov (qo'lda)")], ['bonus', t('Bonus')], ['adjust', t('Tuzatish (+/−)')]]
const KIND_LABEL = { topup: t("To'lov"), charge: t('Yechildi'), bonus: t('Bonus'), adjust: t('Tuzatish') }

/* Kompaniya balansi: qo'lda to'ldirish, bonus, tuzatish va harakatlar tarixi */
function Balance({ company, onChanged }) {
  const { data, error, reload } = useFetch(`/billing/platform/companies/${company.id}/balance/`)
  const [f, setF] = useState({ amount: '', kind: 'topup', note: '' })
  const [err, setErr] = useState(null)
  const [busy, setBusy] = useState(false)
  const add = async (e) => {
    e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      await api.post(`/billing/platform/companies/${company.id}/balance/`, { ...f, amount: Number(f.amount) })
      toast(t("Balans yangilandi"))
      setF({ amount: '', kind: f.kind, note: '' })
      reload()
      onChanged()
    } catch (x) { setErr(errorText(x)) } finally { setBusy(false) }
  }
  if (!data) return <Loading error={error} />
  return (
    <>
      <div className="stats">
        <Stat label={t('Balans')} value={money(data.balance)} valueClass={Number(data.balance) > 0 ? 'green' : ''} />
        <Stat label={t('Oylik to\'lov')} value={company.monthly_fee !== null ? money(company.monthly_fee) : '—'} />
        <Stat label={t('Yetadi (gacha)')} value={company.covered_until ? date(company.covered_until) : '—'} />
        <Stat label={t("O'rinlar")} value={company.seats ? `${company.active_users} / ${company.seats}` : company.active_users} />
      </div>
      {err && <div className="error">{err}</div>}
      <form className="form" onSubmit={add}>
        <Field label={t('Summa')}><NumInput required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        <Field label={t('Turi')}>
          <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label={t('Izoh')} full><input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder={t("Masalan: bank o'tkazmasi, 12-son to'lov topshiriqnomasi")} /></Field>
        <div className="full form-actions">
          <button className="btn primary" disabled={busy}><Icon name="plus" size={16} />{t("Balansga qo'shish")}</button>
        </div>
      </form>
      <p className="hint">{t("Pul darhol balansga tushadi; muddati tugagan kompaniya shu zahoti ochiladi. Manfiy summa faqat «Tuzatish» uchun.")}</p>
      <div className="table-wrap" style={{ marginTop: 14 }}>
        <table className="t">
          <thead><tr><th>{t('Sana')}</th><th>{t('Turi')}</th><th>{t('Izoh')}</th><th className="num">{t('Summa')}</th><th className="num">{t('Balans')}</th></tr></thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.id}>
                <td className="dt-cell">{dateTime(r.date)}</td>
                <td><Badge kind={Number(r.amount) < 0 ? 'low' : 'ok'}>{KIND_LABEL[r.kind] || r.kind_display}</Badge></td>
                <td className="small">{r.kind === 'charge' ? `${date(r.date_from)} — ${date(r.date_to)} · ${t('{n} kun', { n: r.days })}${r.plans?.length ? ' · ' + r.plans.join(', ') : ''}` : r.note}</td>
                <td className={'num nowrap ' + (Number(r.amount) < 0 ? 'red' : 'green')}>{money(r.amount)}</td>
                <td className="num nowrap">{money(r.balance_after)}</td>
              </tr>
            ))}
            {!data.rows.length && <tr><td colSpan={5} className="empty">{t("Balans harakatlari yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  )
}

const STATUS = [['pending', t("Tasdiq kutilmoqda")], ['trial', t("Sinov muddati")], ['active', t("Faol (to'langan)")], ['blocked', t("Bloklangan")]]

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
        <Modal dialog title={t('Yangi parol')} onClose={() => setShown(null)}>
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

function Manage({ c, plans, onClose, onSaved, onRefresh }) {
  const [v, setV] = useState({ status: c.status, trial_ends: c.trial_ends || '', paid_until: c.paid_until || '',
    max_users: c.max_users, platform_note: c.platform_note, plan: c.plan || '', extra_users: c.extra_users || 0 })
  const n = c.active_users
  const chosen = plans.find((p) => String(p.id) === String(v.plan))
  const plan = chosen || bestPlan(plans, n)
  const extra = plan ? Math.max(chosen ? Number(v.extra_users) || 0 : 0, n - plan.included_users, 0) : 0
  const [days, setDays] = useState(30)
  const [tab, setTab] = useState('sub')
  const [error, setError] = useState(null)
  const save = async (e) => {
    e.preventDefault()
    try {
      const body = { ...v, extra_users: Number(v.extra_users) || 0, plan: v.plan ? Number(v.plan) : null, trial_ends: v.trial_ends || null, paid_until: v.paid_until || null }
      if (String(v.plan) !== String(c.plan || '') && Number(v.max_users) === Number(c.max_users)) delete body.max_users  // chegara tarifdan olinsin
      await api.patch(`/auth/platform/companies/${c.id}/`, body)
      onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  const extend = async () => {
    try {
      await api.post(`/auth/platform/companies/${c.id}/extend/`, { days })
      toast(t("{n} kun bepul berildi", { n: days }))
      onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  return (
    <Modal title={c.name} onClose={onClose}>
      {error && <div className="error">{error}</div>}
      <dl className="kv" style={{ marginBottom: 16 }}>
        <dt>{t("Egasi")}</dt><dd>{c.owner ? `${c.owner.full_name} (${c.owner.username}) · ${c.owner.phone || '—'}` : '—'}</dd>
        <dt>{t("Ro'yxatdan o'tgan")}</dt><dd>{dateTime(c.created_at)}</dd>
        <dt>{t("Foydalanuvchilar / filiallar")}</dt><dd>{c.users_count} / {c.branches_count}</dd>
        <dt>{t("Faol loginlar (to'lovga kiradi)")}</dt><dd>{c.active_users}</dd>
      </dl>
      <div className="tabs">
        <button type="button" className={'btn' + (tab === 'sub' ? ' active' : '')} onClick={() => setTab('sub')}><Icon name="timer" size={16} />{t('Obuna')}</button>
        <button type="button" className={'btn' + (tab === 'users' ? ' active' : '')} onClick={() => setTab('users')}><Icon name="team" size={16} />{t('Foydalanuvchilar')} ({c.users_count})</button>
        <button type="button" className={'btn' + (tab === 'balance' ? ' active' : '')} onClick={() => setTab('balance')}><Icon name="bank" size={16} />{t('Balans')}</button>
        <button type="button" className={'btn' + (tab === 'invoices' ? ' active' : '')} onClick={() => setTab('invoices')}><Icon name="card" size={16} />{t("Hisob-fakturalar")}</button>
      </div>
      {tab === 'balance' && <Balance company={c} onChanged={onRefresh} />}
      {tab === 'users' && <CompanyUsers company={c} />}
      {tab === 'invoices' && <Invoices company={c.id} onPaid={onSaved} />}
      {tab === 'sub' && <>
      <div className="card" style={{ background: 'var(--surface-2)', marginBottom: 14 }}>
        <div className="filters">
          <b>{t("Bepul kun berish:")}</b>
          {[30, 90, 180, 365].map((d) => (
            <button key={d} type="button" className={'chip' + (days === d ? ' on' : '')} onClick={() => setDays(d)}>{d} kun</button>
          ))}
          <button type="button" className="btn primary small" onClick={extend}><Icon name="gift" size={15} />{t("Berish")}</button>
        </div>
        <small className="muted">{t("Balansdan yechish shu kunlarga suriladi, balansga tegmaydi.")}</small>
      </div>
      <form className="form" onSubmit={save}>
        <Field label={t("Holat")}>
          <select value={v.status} onChange={(e) => setV({ ...v, status: e.target.value })}>
            {STATUS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <Field label={t("Tarif")}>
          <select value={v.plan} onChange={(e) => setV({ ...v, plan: e.target.value })}>
            <option value="">{t("Avtomatik (foydalanuvchi soniga qarab)")}</option>
            {plans.map((p) => <option key={p.id} value={p.id} disabled={!p.is_active && p.id !== c.plan}>{p.name} · {money(p.base_price)} ({t('{n} tagacha', { n: p.included_users })}){p.is_active ? '' : ` (${t('faol emas')})`}</option>)}
          </select>
          <small className="muted">{plan
            ? <>{!chosen && <>{t('Hozir: {p}', { p: plan.name })} · </>}{t("Oylik to'lov")}: <b>{money(planFee(plan, n))}</b>
              {extra > 0 && <> = {money(plan.base_price)} + {extra} × {money(plan.extra_user_price)}</>}
              {chosen && Number(v.extra_users) > 0 && <> · {t("{n} qo'shimcha o'rin", { n: v.extra_users })}</>}
              {chosen && !fits(chosen, n) && <span className="red"> · {t('{n} foydalanuvchi tarif chegarasidan ko\'p', { n })}</span>}</>
            : t("Foydalanuvchilar soniga mos ochiq tarif yo'q")}</small>
        </Field>
        {chosen && Number(chosen.extra_user_price) > 0 && (
          <Field label={t("Qo'shimcha o'rinlar (sotib olingan)")}><NumInput min="0" value={v.extra_users} onChange={(e) => setV({ ...v, extra_users: e.target.value })} /></Field>
        )}
        <Field label={t("Foydalanuvchilar chegarasi (0 — cheklanmagan)")}><NumInput min="0" value={v.max_users} onChange={(e) => setV({ ...v, max_users: e.target.value })} /></Field>
        <Field label={t("Sinov tugash sanasi")}><DateInput value={v.trial_ends} onChange={(e) => setV({ ...v, trial_ends: e.target.value })} /></Field>
        <Field label={t("To'langan muddat (gacha)")}><DateInput value={v.paid_until} onChange={(e) => setV({ ...v, paid_until: e.target.value })} />
          <small className="muted">{t("O'zgartirilsa, balansdan yechish shu kundan keyin boshlanadi")}</small></Field>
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

const VIEWS = [['companies', t('Kompaniyalar')], ['invoices', t("To'lovlar")], ['plans', t('Tariflar')]]

/** Platforma: bo'lim chap menyudan tanlanadi (/platform, /platform/payments, /platform/plans) */
export default function PlatformPage({ view = 'companies' }) {
  const plans = useFetch('/auth/platform/plans/', { view })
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
    if (!(await confirmDialog(t("«{n}» kompaniyasi ochilsinmi?\nBirinchi oy bepul — bugundan boshlanadi.", { n: c.name }), { okText: t('Tasdiqlash') }))) return
    try { await api.post(`/auth/platform/companies/${c.id}/approve/`); toast(t('Kompaniya ochildi')); done() } catch (e) { toast(errorText(e), true) }
  }
  const reject = async (c) => {
    if (!(await confirmDialog(t("«{n}» arizasi rad etilsinmi?\nKompaniya bloklanadi, ma'lumotlari o'chirilmaydi.", { n: c.name }), { okText: t('Rad etish'), danger: true }))) return
    try { await api.post(`/auth/platform/companies/${c.id}/reject/`); toast(t('Ariza rad etildi')); done() } catch (e) { toast(errorText(e), true) }
  }

  return (
    <>
      <div className="page-head"><h1>{VIEWS.find(([k]) => k === view)[1]}</h1></div>
      {view === 'plans' && <Plans />}
      {view === 'invoices' && <Invoices onPaid={done} />}
      {view === 'companies' && <>
      <div className="stats">
        <Stat label={t("Jami kompaniyalar")} value={rows.length} />
        <Stat label={t("Yangi arizalar")} value={pending.length} valueClass={pending.length ? 'red' : ''} />
        <Stat label={t("Sinov muddatida")} value={count('trial')} />
        <Stat label={t("To'lagan (faol)")} value={count('active')} valueClass="green" />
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
            <thead><tr><th>{t("Kompaniya")}</th><th>{t("Egasi")}</th><th>{t("Ro'yxatdan o'tgan")}</th><th>{t("Holat")}</th><th>{t("Muddat")}</th><th className="num">{t("Qoldi")}</th><th className="num">{t("Foyd.")}</th><th>{t("Tarif")}</th><th className="num">{t("Oylik to'lov")}</th><th className="num">{t('Balans')}</th><th /></tr></thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className="clickable" onClick={() => setSel(c)}>
                  <td><div className="bold">{c.name}</div><div className="small muted">{c.phone}</div></td>
                  <td>{c.owner ? <>{c.owner.full_name}<div className="small muted">{c.owner.username}</div></> : '—'}</td>
                  <td className="dt-cell">{dateTime(c.created_at)}</td>
                  <td><Badge kind={c.is_accessible || c.status === 'pending' ? c.status : 'low'}>{c.is_accessible || c.status === 'pending' ? c.status_display : (c.status === 'blocked' ? 'Bloklangan' : 'Muddati tugagan')}</Badge></td>
                  <td>{date(c.access_until)}</td>
                  <td className={'num ' + (c.days_left <= 3 ? 'red bold' : '')}>{c.access_until ? t('{n} kun', { n: c.days_left }) : '—'}</td>
                  <td className="num">{c.active_users}{c.seats ? ` / ${c.seats}` : ''}</td>
                  <td className="small">{c.plan_name || <span className="muted">—</span>}</td>
                  <td className="num nowrap">{c.monthly_fee !== null ? money(c.monthly_fee) : <span className="muted">—</span>}</td>
                  <td className={'num nowrap ' + (Number(c.balance) > 0 ? 'green' : 'muted')}>{money(c.balance)}</td>
                  <td className="num"><span className="link-btn link-ic"><Icon name="settings" size={15} />{t("Boshqarish")}</span></td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={11} className="empty">{t("Kompaniyalar yo'q")}</td></tr>}
            </tbody>
          </table>
        )}
      </div>
      </>}
      {sel && <Manage c={rows.find((x) => x.id === sel.id) || sel} plans={plans.data || []} onClose={() => setSel(null)} onRefresh={done}
        onSaved={() => { setSel(null); done(); toast(t('Saqlandi')) }} />}
    </>
  )
}
