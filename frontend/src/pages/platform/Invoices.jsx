import { useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Loading, toast, useFetch } from '../../components/ui'
import { promptDialog } from '../../components/Confirm'
import { dateTime, money } from '../../format'
import { t } from '../../i18n'
import Icon from '../../components/Icon'

const KIND = { pending: 'pending', paid: 'ok', cancelled: 'neutral' }

/** Hisob-fakturalar (platforma): bank o'tkazmasi tushganda "To'landi" — kompaniya obunasi avtomatik uzayadi.
 *  company berilsa — faqat o'sha kompaniyaniki (Boshqarish oynasida). */
export default function Invoices({ company, onPaid }) {
  const [status, setStatus] = useState(company ? '' : 'pending')
  const [stamp, setStamp] = useState(0)
  const params = Object.fromEntries(Object.entries({ company, status, stamp }).filter(([, v]) => v !== '' && v != null))
  const { data, error } = useFetch('/billing/platform/invoices/', params)
  const paid = async (i) => {
    const note = await promptDialog(t("{n} — {s} to'landi deb belgilansinmi? Kompaniya balansiga {c} tushadi.\nIzoh (ixtiyoriy, masalan to'lov topshiriqnomasi raqami):", { n: i.number, s: money(i.amount), c: money(i.credit || i.amount) }), '', { okText: t("To'landi") })
    if (note === null) return
    try {
      await api.post(`/billing/platform/invoices/${i.id}/mark_paid/`, { method: 'bank', note })
      toast(t("To'lov qabul qilindi, obuna uzaytirildi"))
      setStamp((s) => s + 1)
      onPaid?.()
    } catch (e) { toast(errorText(e), true) }
  }
  return (
    <div className="table-wrap">
      <div className="table-toolbar filters">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t('Holat')}>
          <option value="">{t('Holat: hammasi')}</option>
          <option value="pending">{t("To'lov kutilmoqda")}</option>
          <option value="paid">{t("To'langan")}</option>
          <option value="cancelled">{t('Bekor qilingan')}</option>
        </select>
        <span className="muted small">{t("Bank o'tkazmasi tushganini tekshirib, \"To'landi\" bosing — summa balansga tushadi.")}</span>
      </div>
      {!data ? <Loading error={error} /> : (
        <table className="t">
          <thead><tr><th>{t('Raqam')}</th>{!company && <th>{t('Kompaniya')}</th>}<th>{t('Sana')}</th><th>{t('Tarif')}</th><th>{t('Paket')}</th><th className="num">{t('Summa')}</th><th className="num">{t('Balansga')}</th><th>{t('Holat')}</th><th /></tr></thead>
          <tbody>
            {data.map((i) => (
              <tr key={i.id}>
                <td className="bold">{i.number}</td>
                {!company && <td>{i.company_name}</td>}
                <td className="dt-cell">{dateTime(i.created_at)}</td>
                <td>{i.plan_name} <span className="muted small">· {t('{n} foyd.', { n: i.users })}</span></td>
                <td className="small">{i.months ? t('{n} oy', { n: i.months }) : t('Ixtiyoriy summa')}{i.discount_pct > 0 && ` · ${t('bonus {p}%', { p: i.discount_pct })}`}</td>
                <td className="num bold">{money(i.amount)}</td>
                <td className={'num nowrap' + (Number(i.credit) > Number(i.amount) ? ' green' : '')}>{money(i.credit || i.amount)}</td>
                <td><Badge kind={KIND[i.status]}>{i.status_display}</Badge>{i.status === 'paid' && <div className="small muted">{i.method_display} · {dateTime(i.paid_at)}</div>}</td>
                <td className="num">{i.status === 'pending' && <button type="button" className="btn primary small" onClick={() => paid(i)}><Icon name="approve" size={15} />{t("To'landi")}</button>}</td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={company ? 8 : 9} className="empty">{status === 'pending' ? t("To'lov kutayotgan hisob-faktura yo'q") : t("Hisob-fakturalar yo'q")}</td></tr>}
          </tbody>
        </table>
      )}
    </div>
  )
}
