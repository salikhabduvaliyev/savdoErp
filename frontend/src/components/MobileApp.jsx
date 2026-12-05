// Mobil ilova (Android) — saytdan yuklab olish: kirish sahifasi (faqat Android telefonda), profil va menyu (QR bilan), bosh sahifa.
// APK serverda bo'lmasa (/api/core/public/mobile-app/ → available: false) — hech qayerda ko'rinmaydi.
import { useEffect, useState } from 'react'
import api from '../api'
import { t } from '../i18n'
import Icon from './Icon'
import { toast } from './ui'

let cache = null
/** Ilova ma'lumoti: {available, version, size_mb, url} yoki null (yuklanmoqda / xato) */
export function useMobileApp() {
  const [info, setInfo] = useState(null)
  useEffect(() => {
    let live = true
    cache ||= api.get('/core/public/mobile-app/').then((r) => r.data, () => { cache = null; return { available: false } })
    cache.then((x) => live && setInfo(x))
    return () => { live = false }
  }, [])
  return info?.available ? info : null
}

const ua = () => (typeof navigator === 'undefined' ? '' : navigator.userAgent)
export const isAndroid = () => /Android/i.test(ua())
export const isPhone = () => /Android|iPhone|iPad|iPod|Mobile/i.test(ua())

export const appLink = (info) => `${window.location.origin}${info.url}`
const meta = (info) => [t('Android'), info.version && t('versiya {v}', { v: info.version }), `${String(info.size_mb).replace('.', ',')} MB`].filter(Boolean).join(' · ')

/** QR-kod: telefon kamerasi bilan skanerlansa — yuklash boshlanadi. Kutubxona faqat kerak bo'lganda yuklanadi. */
export function AppQr({ text, size = 148 }) {
  const [svg, setSvg] = useState('')
  useEffect(() => {
    let live = true
    import('qrcode-generator').then(({ default: qrcode }) => {
      const q = qrcode(0, 'M')
      q.addData(text)
      q.make()
      if (live) setSvg(q.createSvgTag({ cellSize: 4, margin: 2, scalable: true }))
    })
    return () => { live = false }
  }, [text])
  // svg — kutubxona o'zi yasagan (faqat bizning havola), tashqi matn emas
  return <div className="app-qr" style={{ width: size, height: size }} role="img" aria-label={t('Ilovani yuklab olish uchun QR-kod')} dangerouslySetInnerHTML={{ __html: svg }} />
}

/** Kirish sahifasi: faqat Android telefonda — login formasi ustida bitta qator */
export function MobileAppBanner() {
  const info = useMobileApp()
  if (!info || !isAndroid()) return null
  return (
    <a className="app-banner" href={info.url}>
      <span className="app-banner-ic"><Icon name="smartphone" size={20} /></span>
      <span className="app-banner-t"><b>{t('Telefon uchun ilova bor')}</b><small>{meta(info)}</small></span>
      <span className="app-banner-go"><Icon name="download" size={16} />{t('Yuklab olish')}</span>
    </a>
  )
}

/** Profil sahifasi: kompyuterda QR va qisqa havola (xodimlarga yuborish uchun), telefonda — yuklash tugmasi */
export function MobileAppCard() {
  const info = useMobileApp()
  useEffect(() => {
    if (info && window.location.hash === '#mobil') setTimeout(() => document.getElementById('mobil')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 50)
  }, [info])
  if (!info) return null
  const link = appLink(info)
  const copy = async () => {
    try { await navigator.clipboard.writeText(link); toast(t('Havola nusxalandi')) } catch { toast(link) }
  }
  return (
    <div className="card app-card" id="mobil">
      <h2><Icon name="smartphone" size={18} />{t('Mobil ilova')}</h2>
      <p className="muted small" style={{ margin: '4px 0 12px' }}>{t("Topshiriqlar, buyurtmalar, to'lov qabul qilish, ombor qoldig'i va ishbay — telefonda. Login va parol saytdagi bilan bir xil.")}</p>
      {isPhone() ? (
        isAndroid()
          ? <a className="btn primary" href={info.url}><Icon name="download" size={16} />{t('Yuklab olish')}</a>
          : <div className="muted small">{t('Hozircha faqat Android telefonlar uchun.')}</div>
      ) : (
        <div className="app-card-qr">
          <AppQr text={link} />
          <div>
            <div className="bold">{t('Telefon kamerasi bilan skanerlang')}</div>
            <div className="muted small" style={{ marginTop: 4 }}>{t("Yoki shu havolani xodimlarga Telegramda yuboring:")}</div>
            <div className="app-link"><code>{link.replace(/^https?:\/\//, '')}</code><button type="button" className="btn small" onClick={copy}><Icon name="copy" size={15} />{t('Nusxalash')}</button></div>
          </div>
        </div>
      )}
      <div className="muted small" style={{ marginTop: 10 }}>{meta(info)}</div>
    </div>
  )
}
