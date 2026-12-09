// Kontragent balansi (o'zaro hisob-kitob) — MoySklad kabi bitta raqam:
//  * barcha valyutalardagi hujjatlar bugungi kurs bo'yicha hisobot valyutasida (standart — kompaniyaning asosiy valyutasi);
//  * hujjat/kassa valyutasi boshqa bo'lsa — o'sha valyutada ham ("≈ $ 2,00"); valyuta bo'yicha tarkibi — sichqoncha ustida.
//  Rang: kontragent bizga qarzdor — qizil, biz qarzdormiz — yashil.
import { can, useAuth } from '../auth'
import { baseCurrency, useReportCurrency } from '../currency'
import { money } from '../format'
import { t } from '../i18n'
import { useFetch } from './ui'

const tone = (n) => (n < 0 ? 'red' : n > 0 ? 'green' : 'muted')
const note = (n) => (n < 0 ? ` (${t('qarzi')})` : n > 0 ? ` (${t('bizning qarz')})` : '')

export default function PartyBalance({ counterparty, currency, stamp }) {
  const { user } = useAuth()
  const display = useReportCurrency()
  const open = can(user, ['counterparties.balance', 'finance.settlements', 'finance.adjustments'])
  const want = currency || baseCurrency()
  const { data, error } = useFetch(counterparty && open ? '/finance/settlements/balance/' : null, { counterparty, currency: want, display, _: stamp || 0 })
  if (!counterparty || !open || error) return null
  if (!data) return <div className="party-bal muted small">{t('Balans')}: …</div>
  const parts = Object.entries(data.balance || {}).filter(([, v]) => Number(v) !== 0)
  const totals = data.totals
  const main = data.display || display
  // kurs yo'q bo'lsa — valyuta bo'yicha (o'girib bo'lmaydi)
  if (!totals || totals[main] === undefined) {
    return (
      <div className="party-bal small">
        <span className="muted">{t('Balans')}:</span>
        {!parts.length ? <span className="muted">{money(0, want)}</span> : parts.map(([c, v]) => <span key={c} className={tone(Number(v))}>{money(v, c)}</span>)}
      </div>
    )
  }
  const n = Number(totals[main])
  const breakdown = parts.length > 1 || (parts.length === 1 && parts[0][0] !== main) ? parts.map(([c, v]) => money(v, c)).join(' + ') : ''
  return (
    <div className="party-bal small" title={(breakdown ? `${breakdown}\n` : '') + t('Manfiy — kontragent bizga qarzdor, musbat — biz unga qarzdormiz')}>
      <span className="muted">{t('Balans')}:</span>
      <span className={'party-total ' + tone(n)}>
        {money(n, main)}{want !== main && totals[want] !== undefined ? ` ≈ ${money(totals[want], want)}` : ''}{note(n)}
      </span>
    </div>
  )
}
