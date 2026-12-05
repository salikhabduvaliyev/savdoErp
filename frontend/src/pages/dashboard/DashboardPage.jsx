import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Loading, MoneyBag, Stat, useFetch } from '../../components/ui'
import { MONTHS, money, monthStartISO, pct, qty, todayISO } from '../../format'
import { ProductionDashboard } from '../production/Board'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { curLabel, baseCurrency } from '../../currency'

const PERIODS = {
  month: () => ({ date_from: monthStartISO(), date_to: todayISO() }),
  quarter: () => {
    const d = new Date()
    return { date_from: monthStartISO(new Date(d.getFullYear(), d.getMonth() - 2, 1)), date_to: todayISO() }
  },
  year: () => ({ date_from: `${new Date().getFullYear()}-01-01`, date_to: todayISO() }),
}

function Chart({ months, currency, showProfit }) {
  const vals = months.flatMap((m) => [Number(m.revenue[currency]), Math.abs(Number(m.profit[currency]))])
  const max = Math.max(1, ...vals)
  const h = (v) => `${Math.max(1, (Math.abs(v) / max) * 100)}%`
  return (
    <>
      <div className="bars">
        {months.map((m) => {
          const p = Number(m.profit[currency])
          return (
            <div className="grp" key={m.month} title={`${t('Tushum')}: ${money(m.revenue[currency], currency)}` + (showProfit ? `\n${t('Foyda')}: ${money(p, currency)}` : '')}>
              <div className="bar rev" style={{ height: h(m.revenue[currency]) }} />
              {showProfit && <div className={'bar ' + (p < 0 ? 'neg' : 'pro')} style={{ height: h(p) }} />}
            </div>
          )
        })}
      </div>
      <div className="bar-labels">{months.map((m) => <div key={m.month}>{t(MONTHS[Number(m.month.slice(5)) - 1])}</div>)}</div>
    </>
  )
}

function Director() {
  const [period, setPeriod] = useState('year')
  const [cur, setCur] = useState(baseCurrency)
  const { data, error } = useFetch('/dashboard/director/', PERIODS[period]())
  if (!data) return <Loading error={error} />
  const money_ = !data.money_hidden // Rollar → Dashboard → Kassa qoldig'i va qarzlar
  const full = !data.restricted // foyda va tannarx faqat rahbarga (Rollar → Foyda)
  return (
    <>
      <div className="page-head">
        <h1>{t("Direktor dashboardi")}</h1>
        <span className="grow" />
        <div className="segmented">
          {[['month', t("Oy")], ['quarter', t("Chorak")], ['year', t("Yil")]].map(([k, l]) => (
            <button key={k} className={period === k ? 'active' : ''} onClick={() => setPeriod(k)}>{l}</button>
          ))}
        </div>
      </div>
      <div className="stats">
        <Stat label={t("Tushum")} bag={data.revenue} />
        {full && <><Stat label={t("Tannarx")} bag={data.cost}
          sub={Object.values(data.order_expenses).some((x) => Number(x)) ? <>{t('shundan buyurtma xarajatlari')}: <MoneyBag bag={data.order_expenses} inline /></> : null} />
        <Stat label={t("Foyda")} bag={data.profit} />
        <Stat label={t("Rentabellik (foyda / tushum)")} value={pct(data.margin_pct.UZS)} sub={t("so'mdagi sotuvlar · USD sotuvlar: {n}", { n: pct(data.margin_pct.USD) })} /></>}
      </div>
      <div className="stats dash-kpi">
        {money_ && <Stat label={t("Kassa va bank qoldig'i")} bag={data.cash} />}
        <Stat label={t('Buyurtmalar (davrda)')} value={data.kpi.orders} sub={t('Sotuvlar: {n}', { n: data.kpi.sales })} />
        <Stat label={t('Yangi kontragentlar')} value={data.kpi.new_clients} sub={t('davr ichida')} />
        <Stat label={t('Kam qolgan tovarlar')} value={data.kpi.low_stock} valueClass={data.kpi.low_stock ? 'red' : 'green'} sub={<Link to="/warehouse/stock">{t("minimal qoldiqdan kam — ko'rish")}</Link>} />
      </div>
      {data.pending.count > 0 && (
        <div className="card dash-pending">
          <b>{t('Hali sotilmagan buyurtmalar: {n}', { n: data.pending.count })}</b>
          <span>{t('Summa')}: <MoneyBag bag={data.pending.amount} inline /></span>
          {full && <span>{t('Kutilayotgan foyda')}: <MoneyBag bag={data.pending.profit} inline /></span>}
          <span className="small muted">{full ? t("sotilganda tushum va foydaga qo'shiladi") : t("sotilganda tushumga qo'shiladi")}</span>
        </div>
      )}
      <div className="dash-3">
        <div className="card">
          <h2>{t("Eng ko'p sotilgan 5 ta tovar")}</h2>
          <table className="t dash-t">
            <tbody>
              {data.top_products.map((p, i) => (
                <tr key={p.product}>
                  <td className="dash-rank">{i + 1}</td>
                  <td>{p.name}<div className="small muted">{qty(p.qty)} {t(p.unit)}{full && <> · {t('foyda')} <MoneyBag bag={p.profit} inline /></>}</div></td>
                  <td className="num bold"><MoneyBag bag={p.revenue} /></td>
                </tr>
              ))}
              {!data.top_products.length && <tr><td className="empty">{t("Davrda sotuv yo'q")}</td></tr>}
            </tbody>
          </table>
        </div>
        {money_ && <><div className="card">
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
        </div></>}
      </div>
      <div className="grid-2">
        <div className="card">
          <div className="card-head">
            <h2 style={{ margin: 0 }}>{full ? t('Oylik tushum va foyda') : t('Oylik tushum')} ({curLabel(cur)})</h2>
            <div className="segmented">
              <button className={cur === 'UZS' ? 'active' : ''} onClick={() => setCur('UZS')}>{t("so'm")}</button>
              <button className={cur === 'USD' ? 'active' : ''} onClick={() => setCur('USD')}>USD</button>
            </div>
          </div>
          <Chart months={data.monthly} currency={cur} showProfit={full} />
          <div className="hint">{!full ? t("Sotilgan oyda, har bir sotuv o'z valyutasida hisoblanadi.") : t("Ko'k — tushum, yashil — foyda (qizil — zarar). Sotilgan oyda, har bir sotuv o'z valyutasida hisoblanadi.")}</div>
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
                    <td className="num bold green">{money(o.profit, o.currency)}</td>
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
                <li key={o.id}><Link to={`/orders/${o.id}`}>{o.number}</Link> · {o.client} · <span className="red">{money(o.profit, o.currency)}</span></li>
              ))}
              {!data.worst_orders.length && <li className="muted">{t("Zararli buyurtma yo'q")}</li>}
            </ul>
          </div></>}
          {money_ && <div className="card">
            <h2>{t("Qarzlar")}</h2>
            <div className="small">{t("Mijozlar:")} <MoneyBag bag={data.debts.clients} inline /></div>
            <div className="small" style={{ marginTop: 4 }}>{t("Yetkazuvchilarga:")} <MoneyBag bag={data.debts.suppliers} inline /></div>
          </div>}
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
