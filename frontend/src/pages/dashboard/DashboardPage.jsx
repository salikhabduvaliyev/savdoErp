import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Loading, MoneyBag, ReportMoney, Stat, useFetch } from '../../components/ui'
import { PeriodField } from '../../components/Controls'
import TrendChart from '../../components/TrendChart'
import { money, pct, periodRange } from '../../format'
import { ProductionDashboard } from '../production/Board'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { ReportCurrencySwitch, bagTo, curLabel, useReportCurrency } from '../../currency'

function Director() {
  // davr: tez tanlash (shu oy / chorak / yil …) yoki ixtiyoriy sanalar; tanlov eslab qolinadi
  const [period, setPeriodState] = useState(() => {
    try { const v = JSON.parse(localStorage.getItem('erp.dash.period')); if (v?.date_from && v?.date_to) return v } catch { /* ignore */ }
    return periodRange('year')
  })
  const setPeriod = (p) => { setPeriodState(p); try { localStorage.setItem('erp.dash.period', JSON.stringify(p)) } catch { /* ignore */ } }
  // barcha summalar — hisobot valyutasida bitta raqam (bugungi kurs); qarzlar — MoySklad kabi bitta saldo
  const cur = useReportCurrency()
  const { data, error } = useFetch(period.date_from && period.date_to ? '/dashboard/director/' : null, { ...period, display: cur })
  const head = (
    <div className="page-head dash-head">
      <h1>{t("Direktor dashboardi")}</h1>
      <span className="grow" />
      <ReportCurrencySwitch compact />
      <PeriodField from={period.date_from} to={period.date_to} onChange={setPeriod} />
    </div>
  )
  if (!data) return <>{head}<Loading error={error} /></>
  const money_ = !data.money_hidden // Rollar → Dashboard → Kassa qoldig'i va qarzlar
  const full = !data.restricted // foyda va tannarx faqat rahbarga (Rollar → Foyda)
  const rev = bagTo(data.revenue, cur)
  const prof = bagTo(data.profit, cur)
  const margin = rev && prof !== null ? (prof / rev) * 100 : null
  return (
    <>
      {head}
      <div className="stats">
        <Stat label={t("Tushum")} bag={data.revenue} to={cur} />
        {full && <><Stat label={t("Tannarx")} bag={data.cost} to={cur}
          sub={Object.values(data.order_expenses).some((x) => Number(x)) ? <>{t('shundan buyurtma xarajatlari')}: <ReportMoney bag={data.order_expenses} inline /></> : null} />
        <Stat label={t("Foyda")} bag={data.profit} to={cur} />
        <Stat label={t("Rentabellik (foyda / tushum)")} value={margin === null ? '—' : pct(margin)} sub={t('barcha sotuvlar, {c}da', { c: curLabel(cur) })} /></>}
      </div>
      <div className="stats dash-kpi">
        {money_ && <Stat label={t("Kassa va bank qoldig'i")} bag={data.cash} to={cur} />}
        <Stat label={t('Buyurtmalar (davrda)')} value={data.kpi.orders} sub={t('Sotuvlar: {n}', { n: data.kpi.sales })} />
        <Stat label={t('Yangi kontragentlar')} value={data.kpi.new_clients} sub={t('davr ichida')} />
        <Stat label={t('Kam qolgan tovarlar')} value={data.kpi.low_stock} valueClass={data.kpi.low_stock ? 'red' : 'green'} sub={<Link to="/warehouse/stock">{t("minimal qoldiqdan kam — ko'rish")}</Link>} />
      </div>
      {data.pending.count > 0 && (
        <div className="card dash-pending">
          <b>{t('Hali sotilmagan buyurtmalar: {n}', { n: data.pending.count })}</b>
          <span>{t('Summa')}: <ReportMoney bag={data.pending.amount} inline /></span>
          {full && <span>{t('Kutilayotgan foyda')}: <ReportMoney bag={data.pending.profit} inline /></span>}
          <span className="small muted">{full ? t("sotilganda tushum va foydaga qo'shiladi") : t("sotilganda tushumga qo'shiladi")}</span>
        </div>
      )}
      {money_ && <div className="dash-3 two">
        <div className="card">
          <h2>{t('Eng katta qarzdorlar (bizga)')}</h2>
          <table className="t dash-t">
            <tbody>
              {data.top_debtors.map((r, i) => (
                <tr key={r.id}>
                  <td className="dash-rank">{i + 1}</td>
                  <td><Link to={`/counterparties/${r.id}`}>{r.name}</Link></td>
                  <td className="num bold red"><MoneyBag bag={r.debt} /></td>
                </tr>
              ))}
              {!data.top_debtors.length && <tr><td className="empty">{t("Qarzdor yo'q")}</td></tr>}
            </tbody>
          </table>
          <div className="small muted dash-foot">{t('Jami')}: <MoneyBag bag={data.debts.clients} inline /></div>
        </div>
        <div className="card">
          <h2>{t('Bizning qarzlarimiz (yetkazuvchilarga)')}</h2>
          <table className="t dash-t">
            <tbody>
              {data.top_creditors.map((r, i) => (
                <tr key={r.id}>
                  <td className="dash-rank">{i + 1}</td>
                  <td><Link to={`/counterparties/${r.id}`}>{r.name}</Link></td>
                  <td className="num bold"><MoneyBag bag={r.debt} /></td>
                </tr>
              ))}
              {!data.top_creditors.length && <tr><td className="empty">{t("Qarzimiz yo'q")}</td></tr>}
            </tbody>
          </table>
          <div className="small muted dash-foot">{t('Jami')}: <MoneyBag bag={data.debts.suppliers} inline /></div>
        </div>
      </div>}
      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h2 style={{ margin: 0 }}>{full ? t('Tushum va foyda') : t('Tushum')} <span className="muted small">· {curLabel(cur)}</span></h2>
          </div>
          <TrendChart series={data.series} currency={cur} showProfit={full} />
          <div className="hint">{t("Sotilgan kun bo'yicha; boshqa valyutadagi sotuvlar bugungi kurs bo'yicha o'girilgan.")}</div>
        </div>
        <div>
          {full && <><div className="card">
            <h2>{t("Eng ko'p foyda keltirgan 5 ta buyurtma")}</h2>
            <table className="t dash-t">
              <tbody>
                {(data.best_orders || []).map((o, i) => (
                  <tr key={o.id}>
                    <td className="dash-rank">{i + 1}</td>
                    <td><Link to={`/orders/${o.id}`}>№{o.number}</Link> · {o.client}<div className="small muted">{t('summa')} {money(o.amount, o.currency)} · {t('rentabellik')} {pct(Number(o.margin_pct))}</div></td>
                    <td className="num bold green" title={o.currency !== cur ? money(o.profit, o.currency) : undefined}>{money(bagTo({ [o.currency]: o.profit }, cur) ?? o.profit, bagTo({ [o.currency]: o.profit }, cur) === null ? o.currency : cur)}</td>
                  </tr>
                ))}
                {!data.best_orders?.length && <tr><td className="empty">{t("Davrda foydali buyurtma yo'q")}</td></tr>}
              </tbody>
            </table>
          </div>
          <div className="card">
            <h2>{t("Eng zararli buyurtmalar")}</h2>
            <ul className="list-plain">
              {data.worst_orders.map((o) => (
                <li key={o.id}><Link to={`/orders/${o.id}`}>{o.number}</Link> · {o.client} · <span className="red" title={o.currency !== cur ? money(o.profit, o.currency) : undefined}>{money(bagTo({ [o.currency]: o.profit }, cur) ?? o.profit, bagTo({ [o.currency]: o.profit }, cur) === null ? o.currency : cur)}</span></li>
              ))}
              {!data.worst_orders.length && <li className="muted">{t("Zararli buyurtma yo'q")}</li>}
            </ul>
          </div></>}
          <div className="card">
            <h2>{t("Statuslar")}</h2>
            <ul className="list-plain">
              {data.statuses.filter((s) => s.count && s.status !== 'cancelled').map((s) => <li key={s.label}><span className="grp-dot" style={{ background: s.color }} /> {t(s.label)}: <b>{s.count}</b></li>)}
              {data.overdue_orders > 0 && <li className="red">{t("Kechikkan:")} <b>{data.overdue_orders}</b></li>}
            </ul>
          </div>
        </div>
      </div>
    </>
  )
}

export default function DashboardPage() {
  const { user } = useAuth()
  const tabs = [['director', t('Direktor'), 'dashboard'], ['production', t('Ishlab chiqarish'), 'dashboard.production']].filter(([, , key]) => can(user, key))
  const [tab, setTab] = useState(() => tabs[0]?.[0])
  return (
    <>
      <div className="tabs section-tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {tab === 'director' ? <Director /> : <ProductionDashboard boss />}
    </>
  )
}
