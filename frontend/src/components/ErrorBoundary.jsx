// Sahifa xatosi butun ilovani oq ekranga aylantirmasin: menyu va sarlavha qoladi, sahifa o'rnida xabar va "Qayta yuklash".
// Yangi versiya yuklangandan keyin eski fayl topilmasa (lazy chunk) — sahifa bir marta o'zi yangilanadi.
import { Component } from 'react'
import { t } from '../i18n'
import Icon from './Icon'

const CHUNK = /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|ChunkLoadError/i
const RELOADED = 'erp.chunk-reload'

export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error) {
    // cheksiz yangilanish bo'lmasin: 30 soniyada ko'pi bilan bir marta
    const last = Number(sessionStorage.getItem(RELOADED) || 0)
    if (CHUNK.test(String(error?.message || error)) && Date.now() - last > 30000) {
      sessionStorage.setItem(RELOADED, String(Date.now()))
      window.location.reload()
      return
    }
    console.error(error) // eslint-disable-line no-console
  }

  componentDidUpdate(prev) {
    // boshqa sahifaga o'tilganda xato holati tozalanadi
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="card error-box" role="alert">
        <h2 className="h-ic" style={{ marginTop: 0 }}><Icon name="alert" />{t('Sahifani ochib bo\'lmadi')}</h2>
        <p>{t("Kutilmagan xato yuz berdi. Kiritilgan ma'lumotlaringiz serverda saqlangan bo'lsa, ular joyida. Sahifani qayta yuklab ko'ring; xato takrorlansa, qaysi amalda chiqqanini integratorga ayting.")}</p>
        <p className="muted small" style={{ wordBreak: 'break-word' }}>{String(this.state.error?.message || this.state.error).slice(0, 300)}</p>
        <div className="form-actions" style={{ justifyContent: 'flex-start' }}>
          <button type="button" className="btn primary" onClick={() => window.location.reload()}><Icon name="refresh" size={16} />{t('Qayta yuklash')}</button>
        </div>
      </div>
    )
  }
}
