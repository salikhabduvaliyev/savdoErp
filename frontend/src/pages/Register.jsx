import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import api, { errorText } from '../api'
import { Field } from '../components/ui'
import { AuthHero, AuthTop } from './Login'
import { t } from '../i18n'
import Icon from '../components/Icon'

export default function Register() {
  const [sent, setSent] = useState(null)
  const [params] = useSearchParams()
  const planId = params.get('plan')
  const [plans, setPlans] = useState([])
  useEffect(() => { api.get('/core/public/plans/').then((r) => setPlans(r.data), () => {}) }, [])
  const [v, setV] = useState({ company_name: '', full_name: '', phone: '', email: '', username: '', password: '', confirm: '', plan: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value })

  const submit = async (e) => {
    e.preventDefault()
    if (v.password !== v.confirm) return setError(t('Parollar mos emas'))
    setBusy(true)
    setError(null)
    try {
      const payload = { ...v, plan: (v.plan || planId) ? Number(v.plan || planId) : null }
      delete payload.confirm
      await api.post('/auth/register/', payload)
      setSent({ company: v.company_name, username: v.username })
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  if (sent) {
    return (
      <div className="login">
        <AuthHero />
        <div className="side">
          <AuthTop />
          <div className="box" role="status" style={{ maxWidth: 480 }}>
            <h1 style={{ fontSize: 24 }}>{t("Arizangiz qabul qilindi")}</h1>
            <p className="muted" style={{ marginTop: 8 }}>
              {t("«{c}» kompaniyasi arizasi platforma administratoriga yuborildi. Tasdiqlangach, {u} login va parolingiz bilan kirasiz.", { c: sent.company, u: sent.username })}
            </p>
            <Link className="btn primary big" style={{ width: '100%', marginTop: 20 }} to="/login"><Icon name="login" size={17} />{t("Kirish sahifasiga o'tish")}</Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="login">
      <AuthHero />
      <div className="side">
        <AuthTop />
        <form className="box" onSubmit={submit} style={{ maxWidth: 480 }}>
          <h1 style={{ fontSize: 24 }}>{t("Kompaniyani ro'yxatdan o'tkazish")}</h1>
          <p className="muted" style={{ marginTop: 4 }}>{t("Ariza platforma administratori tasdiqlagach ochiladi.")}</p>
          {error && <div className="error" role="alert">{error}</div>}
          <div className="form" style={{ marginTop: 14 }}>
            <Field label={t("Kompaniya nomi")} full><input value={v.company_name} onChange={set('company_name')} required autoFocus /></Field>
            <Field label={t("Ismingiz (F.I.Sh.)")}><input value={v.full_name} onChange={set('full_name')} required /></Field>
            <Field label={t("Telefon")}><input value={v.phone} onChange={set('phone')} placeholder="+998 __ ___ __ __" required /></Field>
            <Field label={t("Email")} full><input type="email" value={v.email} onChange={set('email')} required autoComplete="email" /></Field>
            {plans.length > 0 && (
              <Field label={t("Qiziqqan tarif (ixtiyoriy)")} full>
                <select value={v.plan || planId || ''} onChange={set('plan')} aria-describedby="plan-hint">
                  <option value="">{t("Avtomatik — foydalanuvchilar soniga qarab")}</option>
                  {plans.map((p) => <option key={p.id} value={p.id}>{t("{n} — {s} so'm / oy, {u} foydalanuvchigacha", { n: p.name, s: Number(p.base_price).toLocaleString('ru-RU'), u: p.included_users })}</option>)}
                </select>
                <small id="plan-hint" className="muted">{t("Birinchi oy bepul. Keyin to'lov faol foydalanuvchilar soniga mos eng arzon tarif bo'yicha hisoblanadi.")}</small>
              </Field>
            )}
            <Field label={t("Login")} full><input value={v.username} onChange={set('username')} required autoComplete="username" /></Field>
            <Field label={t("Parol (kamida 8 belgi)")}><input type="password" value={v.password} onChange={set('password')} required autoComplete="new-password" /></Field>
            <Field label={t("Parolni takrorlang")}><input type="password" value={v.confirm} onChange={set('confirm')} required autoComplete="new-password" /></Field>
          </div>
          <button className="btn primary big" style={{ width: '100%', marginTop: 20 }} disabled={busy}>
            {busy ? t('Yuborilmoqda…') : <><Icon name="user-plus" size={17} />{t("Ariza yuborish")}</>}
          </button>
          <p className="muted small" style={{ textAlign: 'center', marginTop: 16 }}>
            {t("Akkauntingiz bormi?")} <Link to="/login" className="link-ic"><Icon name="login" size={15} />{t("Kirish")}</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
