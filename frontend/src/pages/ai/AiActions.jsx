// Amallar jurnali: AI orqali tayyorlangan va tasdiqlangan amallar. O'ziniki — hammaga, barchaniki — "Amallar jurnali" huquqi bilan.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { can, useAuth } from '../../auth'
import { Loading, useFetch } from '../../components/ui'
import { dateTime } from '../../format'
import { t } from '../../i18n'
import { amountText } from './ActionCard'

const BADGE = { pending: 'b-new', done: 'b-done', cancelled: 'b-cancelled', expired: 'b-draft', error: 'b-cancelled' }
const STATS = [['done', t("Bajarildi")], ['pending', t("Tasdiq kutilmoqda")], ['cancelled', t("Bekor qilindi")], ['expired', t("Eskirdi")], ['error', t("Xato")]]

export default function AiActions() {
  const { user } = useAuth()
  const all = can(user, 'ai.log')
  const [scope, setScope] = useState(all ? 'all' : 'mine')
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7))
  const { data, error } = useFetch('/ai/actions/', { scope, month })
  return (
    <div>
      <div className="page-head">
        <div><h1>{t("Amallar")}</h1><div className="page-sub">{t("AI tayyorlagan va xodim tasdiqlagan amallar. Har biri kompaniya tarixida «AI orqali» belgisi bilan turadi")}</div></div>
      </div>
      <div className="ai-acts-bar">
        {all && (
          <div className="pager-sizes" role="tablist" aria-label={t("Kimniki")}>
            <button className={scope === 'all' ? 'active' : ''} onClick={() => setScope('all')}>{t("Hammasi")}</button>
            <button className={scope === 'mine' ? 'active' : ''} onClick={() => setScope('mine')}>{t("Meniki")}</button>
          </div>
        )}
        <input type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} aria-label={t("Oy")} />
        {data && <div className="ai-acts-stats">{STATS.filter(([k]) => data.counts[k]).map(([k, l]) => <span key={k} className={'badge ' + BADGE[k]}>{l}: {data.counts[k]}</span>)}</div>}
      </div>
      <div className="card">
        {!data ? <Loading error={error} /> : !data.results.length ? <div className="empty">{t("Bu oyda AI orqali amal bo'lmagan")}</div> : (
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th>{t("Vaqt")}</th>{scope === 'all' && <th>{t("Xodim")}</th>}<th>{t("Amal")}</th><th>{t("Tafsilot")}</th><th className="num">{t("Summa")}</th><th>{t("Holat")}</th></tr></thead>
              <tbody>
                {data.results.map((a) => (
                  <tr key={a.id}>
                    <td className="nowrap small">{dateTime(a.confirmed_at || a.created_at)}</td>
                    {scope === 'all' && <td className="nowrap">{a.user_name}</td>}
                    <td>{t(a.title)}</td>
                    <td className="small">{a.lines.slice(0, 2).map(([, v]) => v).join(' · ')}</td>
                    <td className="num nowrap">{amountText(a)}</td>
                    <td className="nowrap">
                      <span className={'badge ' + (BADGE[a.status] || '')}>{t(a.status_display)}</span>
                      {a.status === 'done' && a.result?.url && <> <Link to={a.result.url} className="small">{a.result.label || t("Ochish")}</Link></>}
                      {a.status === 'error' && <div className="small red">{a.error}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}
