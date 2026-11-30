import { money, qty } from '../../format'
import { t as tr } from '../../i18n'

/* Bosqich bajarilganda kimga qancha ish haqi yozilishi — tugma bosilishidan oldin ko'rinadi */
export default function WageHint({ rate, amount, unit, name }) {
  if (!(Number(rate) > 0)) return <div className="small amber">{tr("Bosqichda ishbay stavka yo'q — ish haqi yozilmaydi (Bosqichlar tabida kiriting)")}</div>
  if (!name) return <div className="small amber">{tr("Ijrochini tanlang — ish haqi shu xodimga yoziladi")}</div>
  if (!(Number(amount) > 0)) return null
  return (
    <div className="small muted">
      {tr('Ish haqi')}: {qty(amount)} {unit} × {money(rate, 'UZS')} = <b className="green">{money(Number(amount) * Number(rate), 'UZS')}</b> → {name}
    </div>
  )
}
