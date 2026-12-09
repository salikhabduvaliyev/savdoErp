import { useState } from 'react'
import { can, useAuth, canDo } from '../../auth'
import { Link } from 'react-router-dom'
import { Loading, ReportMoney, Stat, toast, useFetch } from '../../components/ui'
import { date, money, monthLabel, periodRange } from '../../format'
import TransactionForm from './TransactionForm'
import Payments from './Payments'
import { Adjustments, Settlements } from './Settlements'
import { t as tr } from '../../i18n'
import { CurrencyOptions, curLabel, baseCurrency, ReportCurrencySwitch } from '../../currency'
import { ExportButton } from '../../components/Export'
import Icon from '../../components/Icon'
import { PeriodField } from '../../components/Controls'

/* MoySklad "Прибыли и убытки": bitta hisobot valyutasida, moddalar bo'yicha */


function Pnl() {
  const { user } = useAuth()
  const [period, setPeriod] = useState(() => periodRange('month'))
  const [currency, setCurrency] = useState(baseCurrency)
  const [open, setOpen] = useState({ opex: true, other: true })
  const { data, error } = useFetch('/finance/pnl/', { ...period, currency })
  const groupOf = (rows, i) => { for (let j = i; j >= 0; j--) if (rows[j].level === 0) return rows[j].key; return null }
  const report = () => ({
    title: tr('Foyda va zarar'), name: `foyda-va-zarar-${data.date_from}-${data.date_to}`,
    info: [`${tr('Davr')}: ${date(data.date_from)} — ${date(data.date_to)}`,
      `${tr('Yalpi rentabellik')}: ${data.gross_margin_pct ?? '—'}% · ${tr('Sof rentabellik')}: ${data.net_margin_pct ?? '—'}%`, ...(data.warnings || [])],
    columns: [[tr('Modda')], [`${tr('Foyda (zarar)')}, ${curLabel(data.currency)}`, 'money']],
    rows: data.rows.map((r) => ({ cells: [tr(r.label), r.amount], bold: !!r.total, indent: r.level })),
  })
  return (
    <>
      <div className="filter-panel card">
        <div className="pnl-filter">
          <label>{tr('Davr')}
            <PeriodField from={period.date_from} to={period.date_to} onChange={setPeriod} />
          </label>
          <label>{tr('Hisobot valyutasi')}
            <select value={currency} onChange={(e) => setCurrency(e.target.value)}><CurrencyOptions withName value={currency} /></select>
          </label>
          <span className="grow" />{canDo(user, 'finance.pnl', 'export') && <ExportButton build={report} disabled={!data} />}
        </div>
      </div>
      {!data ? <Loading error={error} /> : (
        <>
          {data.warnings?.length > 0 && <div className="error">{data.warnings.join('; ')}</div>}
          <div className="pnl-wrap">
            <table className="t pnl-t">
              <thead><tr><th>{tr('Modda')}</th><th className="num">{tr('Foyda (zarar)')}, {curLabel(data.currency)}</th></tr></thead>
              <tbody>
                {data.rows.map((r, i) => {
                  const grp = r.level ? groupOf(data.rows, i) : null
                  if (r.level && !open[grp]) return null
                  const hasKids = !r.level && data.rows[i + 1]?.level === 1
                  const neg = Number(r.amount) < 0
                  return (
                    <tr key={r.key} className={(r.total ? 'pnl-total ' : '') + (r.level ? 'pnl-sub' : '')}>
                      <td style={{ paddingLeft: r.level ? 36 : 14 }}>
                        {hasKids
                          ? <button className="link-btn pnl-toggle" onClick={() => setOpen((o) => ({ ...o, [r.key]: !o[r.key] }))}><Icon name={open[r.key] ? 'chevron-down' : 'chevron-right'} size={14} /> {tr(r.label)}</button>
                          : tr(r.label)}
                      </td>
                      <td className={'num ' + (neg ? 'red' : '')}>{money(r.amount, data.currency)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="pnl-margins small muted">{tr('Yalpi rentabellik')}: <b>{data.gross_margin_pct ?? '—'}%</b> · {tr('Sof rentabellik')}:{' '}
            <b className={Number(data.net_margin_pct) < 0 ? 'red' : ''}>{data.net_margin_pct ?? '—'}%</b></p>
          <p className="hint">{tr("Har bir summa o'z sanasidagi kurs bo'yicha hisobot valyutasiga aylantiriladi. Operatsion xarajatlar — hamma xarajat moddasi (Sozlamalar → Ma'lumotnomalar), «Soliqlar va yig'imlar» belgilangan moddalar — alohida qatorda. Buyurtmaga biriktirilgan xarajatlar buyurtma sotilganda «Sotilgan buyurtmalar xarajatlari» qatorida.")}</p>
          <p className="hint">{tr("Tushum va tannarx buyurtma sotilganda, haqiqiy tannarxda hisoblanadi (Buyurtmalar foydasi bilan bir xil); buyurtma xarajatlari — «Sotilgan buyurtmalar xarajatlari» qatorida. Oklad va KPI — hisoblangan kuni bo'yicha; xodimga kassadan to'lov ikkinchi marta xarajat qilinmaydi. Bajarilgan ish va montaj haqi — buyurtma tannarxida; ish haqi yozilmagan buyurtmada xizmat kv × kirim narxida.")}</p>
        </>
      )}
    </>
  )
}

/* MoySklad "Движение денежных средств": tanlangan davr ichida kunlik (yoki oylik) */
function CashFlow() {
  const [period, setPeriod] = useState(() => periodRange('month'))
  const [group, setGroup] = useState('day')
  const [account, setAccount] = useState('')
  const accounts = useFetch('/finance/accounts/')
  const { data, error } = useFetch('/finance/cash-flow/', { ...period, group, account: account || undefined })
  const label = (r) => (group === 'month' ? monthLabel(r.month) : date(r.key))
  // harakatsiz kun — qoldiq ko'rinadi, qator xiraroq
  const idle = (r) => ![r.in, r.out].some((bag) => Object.values(bag || {}).some((v) => Number(v)))
  return (
    <>
      <div className="filter-panel card">
        <div className="pnl-filter">
          <label>{tr('Davr')}
            <PeriodField from={period.date_from} to={period.date_to} onChange={setPeriod} />
          </label>
          <label>{tr('Hisob (kassa/bank)')}
            <select value={account} onChange={(e) => setAccount(e.target.value)}>
              <option value="">{tr('Hammasi')}</option>
              {(accounts.data?.results || accounts.data || []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </label>
          <label>{tr('Guruhlash')}
            <div className="segmented">
              <button type="button" className={group === 'day' ? 'active' : ''} onClick={() => setGroup('day')}>{tr('Kunlik')}</button>
              <button type="button" className={group === 'month' ? 'active' : ''} onClick={() => setGroup('month')}>{tr('Oylik')}</button>
            </div>
          </label>
          <label>{tr('Valyuta')}<ReportCurrencySwitch /></label>
        </div>
      </div>
      {!data ? <Loading error={error} /> : (
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>{group === 'month' ? tr('Oy') : tr('Sana')}</th><th className="num">{tr('Kirim')}</th><th className="num">{tr('Chiqim')}</th><th className="num">{tr('Sof oqim')}</th><th className="num">{tr('Qoldiq')}</th></tr></thead>
            <tbody>
              <tr className="muted"><td>{tr('Davr boshidagi qoldiq')} ({date(data.date_from)})</td><td /><td /><td /><td className="num bold"><ReportMoney bag={data.opening} /></td></tr>
              {data.rows.map((r) => (
                <tr key={r.key} className={idle(r) ? 'cf-idle' : undefined}>
                  <td>{label(r)}</td>
                  <td className="num green"><ReportMoney bag={r.in} /></td>
                  <td className="num red"><ReportMoney bag={r.out} /></td>
                  <td className="num bold"><ReportMoney bag={r.net} /></td>
                  <td className="num"><ReportMoney bag={r.balance} /></td>
                </tr>
              ))}
              {!data.rows.length && <tr><td colSpan={5} className="empty">{tr("Davrda pul harakati yo'q")}</td></tr>}
            </tbody>
            <tfoot>
              <tr><td>{tr('Jami davr uchun')}</td><td className="num green"><ReportMoney bag={data.totals.in} /></td><td className="num red"><ReportMoney bag={data.totals.out} /></td>
                <td className="num"><ReportMoney bag={data.totals.net} /></td><td className="num"><ReportMoney bag={data.closing} /></td></tr>
            </tfoot>
          </table>
        </div>
      )}
    </>
  )
}

export default function FinancePage() {
  const { user } = useAuth()
  const tabs = [['tx', tr("To'lovlar"), 'finance.payments'], ['settle', tr("O'zaro hisob-kitoblar"), 'finance.settlements'],
    ['adj', tr('Korrektirovkalar'), 'finance.adjustments'], ['pnl', tr('Foyda va zarar'), 'finance.pnl'], ['cf', tr('Pul oqimi'), 'finance.cashflow']]
    .filter(([, , key]) => can(user, key))
  const [tab, setTab] = useState(tabs[0]?.[0])
  const [form, setForm] = useState(null)
  return (
    <>
      {/* boshqa bo'limlar kabi: yorliqlar tepada, keyin sarlavha va amallar (Buyurtmalar, Sotuvlar) */}
      <div className="tabs section-tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {tab !== 'tx' && <div className="page-head"><h1>{tabs.find(([k]) => k === tab)?.[1]}</h1></div>}
      {tab === 'tx' && <Payments title={tabs[0]?.[1]} />}
      {tab === 'settle' && <Settlements />}
      {tab === 'adj' && <Adjustments />}
      {tab === 'pnl' && <Pnl />}
      {tab === 'cf' && <CashFlow />}
      {form && <TransactionForm kind={form} onClose={() => setForm(null)} onSaved={() => { setForm(null); toast('Saqlandi') }} />}
    </>
  )
}
