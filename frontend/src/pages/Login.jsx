import { useRef, useState } from 'react'
import { BrandMark } from '../components/Brand'
import { Link, useNavigate } from 'react-router-dom'
import { errorText } from '../api'
import { useAuth } from '../auth'
import { t } from '../i18n'
import Icon from '../components/Icon'
import { MobileAppBanner } from '../components/MobileApp'

export function AuthHero() {
  return (
    <div className="hero">
      <Link to="/" title={t("Saytga qaytish")} style={{ fontWeight: 800, fontSize: 18, display: 'flex', alignItems: 'center', gap: 10, color: 'inherit', textDecoration: 'none' }}>
        <BrandMark size={34} /> FinoraSystems Akfa ERP
      </Link>
      <div>
        <h1>{t("Buyurtmadan tannarxgacha — bitta tizimda")}</h1>
        <p>{t("Buyurtma, savdo, ishlab chiqarish, ombor, moliya va KPI. Qarzdorlik so'm va USD'da alohida.")}</p>
        <ul>
          <li>{t("Bir nechta filial va rollar bo'yicha huquqlar")}</li>
          <li>{t("Har bir buyurtma tannarxi va foydasi")}</li>
        </ul>
      </div>
      <div style={{ fontSize: 12, opacity: 0.6 }}>{t("© FinoraSystems Akfa ERP")}</div>
    </div>
  )
}

/* Kirish va ariza sahifalari tepasida: saytga qaytish va tanishuv — telefonda ham ko'rinadi (chapdagi panel yashiringanda) */
export function AuthTop() {
  return (
    <nav className="auth-top" aria-label={t('Sayt')}>
      <Link to="/" className="auth-back"><Icon name="back" size={16} />{t('Saytga qaytish')}</Link>
      <span className="auth-brand"><BrandMark size={26} /> FinoraSystems Akfa ERP</span>
      <span className="auth-links">
        <Link to="/tanishuv"><Icon name="tour" size={16} />{t('Tanishuv')}</Link>
        <Link to="/#narxlar"><Icon name="tags" size={16} />{t('Narxlar')}</Link>
      </span>
    </nav>
  )
}

export default function Login() {
  const { login } = useAuth()
  const nav = useNavigate()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [missing, setMissing] = useState({})
  const userRef = useRef(null)
  const passRef = useRef(null)

  const submit = async (e) => {
    e.preventDefault()
    const miss = { username: !username.trim(), password: !password }
    if (miss.username || miss.password) {
      setMissing(miss)
      setError(t('Login va parolni kiriting'))
      ;(miss.username ? userRef : passRef).current?.focus()
      return
    }
    setMissing({})
    setBusy(true)
    setError(null)
    try {
      await login(username, password)
      nav('/', { replace: true })
    } catch (err) {
      setError(err?.response?.status === 401 ? t("Login yoki parol noto'g'ri") : errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login">
      <AuthHero />
      <div className="side">
        <AuthTop />
        <MobileAppBanner />
        <form className="box" onSubmit={submit} noValidate>
          <h1 style={{ fontSize: 24 }}>{t("Tizimga kirish")}</h1>
          <p className="muted" style={{ marginTop: 4 }}>{t("Login va parolingizni kiriting")}</p>
          {error && <div className="error" role="alert" id="login-err">{error}</div>}
          <div className="field" style={{ marginTop: 16 }}>
            <label htmlFor="login-u">{t("Login")}</label>
            <input id="login-u" ref={userRef} autoFocus value={username} onChange={(e) => { setUsername(e.target.value); setMissing({ ...missing, username: false }) }}
              autoComplete="username" autoCapitalize="none" spellCheck={false} aria-invalid={missing.username || undefined} aria-describedby={error ? 'login-err' : undefined} />
          </div>
          <div className="field" style={{ marginTop: 12 }}>
            <label htmlFor="login-p">{t("Parol")}</label>
            <input id="login-p" ref={passRef} type="password" value={password} onChange={(e) => { setPassword(e.target.value); setMissing({ ...missing, password: false }) }}
              autoComplete="current-password" aria-invalid={missing.password || undefined} aria-describedby={error ? 'login-err' : undefined} />
          </div>
          <button className="btn primary big" style={{ width: '100%', marginTop: 20 }} disabled={busy}>
            {busy ? t('Kirilmoqda…') : <><Icon name="login" size={17} />{t('Kirish')}</>}
          </button>
          <p className="muted small" style={{ textAlign: 'center', marginTop: 18 }}>
            {t("Kompaniyangiz hali ro'yxatdan o'tmaganmi?")} <Link to="/register" className="link-ic"><Icon name="user-plus" size={15} />{t("Kompaniya ochish")}</Link>
          </p>
        </form>
      </div>
    </div>
  )
}
