// MoySklad "Прибыльность": davr bo'yicha tovar / mijoz / sotuvchi kesimida sotuv, qaytarish, tannarx, foyda va rentabellik
import { useMemo, useState } from 'react'
import { canDo, useAuth } from '../../auth'
import { Loading, Stat, useFetch } from '../../components/ui'
import { PeriodField, useLocalTable, usePager } from '../../components/Controls'
import { ExportButton } from '../../components/Export'
import Icon from '../../components/Icon'
import { CurrencyOptions, baseCurrency, curLabel } from '../../currency'
import { date, money, price as unitPrice, qty, todayISO } from '../../format'
import { t as tr } from '../../i18n'

const BY = [['product', tr('Tovarlar')], ['client', tr('Mijozlar')], ['seller', tr('Sotuvchilar')]]
const monthStart = () => todayISO().slice(0, 8) + '01'

const num = (k) => ({ get: (r) => r[k], type: 'number' })
const PROF_COLS = {
  name: { get: (r) => `${r.name} ${r.code || ''}` }, docs: num('docs'), qty: num('qty'), price: num('price'), revenue: num('revenue'), cost: num('cost'),
  ret_docs: num('ret_docs'), ret_amount: num('ret_amount'), ret_cost: num('ret_cost'), profit: num('profit'), margin_pct: num('margin_pct'),
}

export default function Profitability() {
  const { user } = useAuth()
  const [f, setF] = useState({ date_from: monthStart(), date_to: todayISO(), by: 'product', currency: baseCurrency() })
  const [search, setSearch] = useState('')
  const { data, error } = useFetch('/sales/profitability/', f)
  const cur = data?.currency || f.currency
  const list = useMemo(() => {
    const q = search.trim().toLowerCase()
    return (data?.rows || []).filter((r) => !q || r.name.toLowerCase().includes(q) || (r.code || '').toLowerCase().includes(q))
  }, [data, search])
  // ustun sarlavhasida saralash va filtr
  const tb = useLocalTable(list, PROF_COLS, '-profit')
  const rows = tb.rows
  const { rows: pageRows, pager } = usePager(rows, 50, JSON.stringify(f) + search)
  const isProduct = f.by === 'product'
  const th = (k, l, cls = 'num') => tb.head(k, l, cls)
  const T = data?.totals
  const report = () => {
    const sum = (k) => rows.reduce((a, r) => a + Number(r[k] || 0), 0)
    const net = sum('revenue') - sum('ret_amount')
    const goods = (a) => (isProduct ? a : [])
    return {
      title: `${tr('Foydalilik')}: ${BY.find(([k]) => k === f.by)[1]}`, name: `foydalilik-${f.date_from}-${f.date_to}`,
      info: [`${tr('Davr')}: ${date(f.date_from)} — ${date(f.date_to)}`,
        `${tr('Valyuta')}: ${curLabel(cur)}${search.trim() ? ` · ${tr('Qidiruv')}: ${search.trim()}` : ''}`,
        ...(data.no_cost?.length ? [`${tr("Tannarxi kiritilmagan (0 deb olindi)")}: ${data.no_cost.join(', ')}`] : [])],
      columns: [...goods([[tr('Kod')]]), [isProduct ? tr('Tovar') : f.by === 'client' ? tr('Mijoz') : tr('Sotuvchi')], [tr('Hujjat'), 'int'],
        ...goods([[tr('Miqdor'), 'qty'], [tr('Birlik')], [tr("O'rt. narx"), 'money'], [tr('1 birlik tannarxi'), 'money']]),
        [tr('Sotuv summasi'), 'money'], [tr('Tannarx'), 'money'], [tr('Qaytarish hujjatlari'), 'int'], [tr('Qaytarishlar'), 'money'],
        [tr('Qaytarish tannarxi'), 'money'], [tr('Foyda'), 'money'], [tr('Rentabellik'), 'pct']],
      rows: rows.map((r) => [...goods([r.code]), r.name, r.docs, ...goods([r.qty, tr(r.unit || ''), r.price, r.cost_unit]),
        r.revenue, r.cost, r.ret_docs, r.ret_amount, r.ret_cost, r.profit, r.margin_pct]),
      total: [...goods(['']), tr('Jami'), null, ...goods([null, null, null, null]), sum('revenue'), sum('cost'), null, sum('ret_amount'), sum('ret_cost'),
        sum('profit'), net ? (sum('profit') / net * 100).toFixed(1) : null],
    }
  }

  return (
    <div className="page">
      <div className="page-head"><h1>{tr('Foydalilik')}</h1><span className="grow" />{canDo(user, 'sales.profit', 'export') && <ExportButton build={report} disabled={!data} />}</div>
      <div className="prof-bar">
        <div className="tabs">
          {BY.map(([k, l]) => <button key={k} className={'btn' + (f.by === k ? ' active' : '')} onClick={() => setF({ ...f, by: k })}>{l}</button>)}
        </div>
        <PeriodField from={f.date_from} to={f.date_to} onChange={(p) => setF({ ...f, ...p })} />
        <select className="prof-cur" value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value })}><CurrencyOptions /></select>
        <div className="psearch" style={{ maxWidth: 300, minWidth: 200 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={isProduct ? tr('Tovar nomi yoki kodi') : tr('Nomi')} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>
      {data?.warnings?.length > 0 && <div className="card red" style={{ marginBottom: 12 }}>{data.warnings.join('; ')}</div>}
      {T && (
        <div className="stats prof-stats">
          <Stat label="Sotuv summasi" value={money(T.revenue, cur)} />
          <Stat label="Qaytarishlar" value={money(T.ret_amount, cur)} />
          <Stat label="Tannarx" value={money(Number(T.cost) - Number(T.ret_cost), cur)} />
          <Stat label="Foyda" valueClass={Number(T.profit) < 0 ? 'red' : 'green'} value={money(T.profit, cur)} />
          <Stat label="Rentabellik" value={T.margin_pct != null ? `${T.margin_pct}%` : '—'} />
        </div>
      )}
      <p className="hint">{tr("Savdo foydasi = sotuv − tovar tannarxi. Tovar — ombordagi tannarxida, xizmat — miqdor × kirim narxi (Tovarlar → Xarid narxi). Haqiqiy ish haqi, montaj va buyurtma xarajatlari bilan to'liq foyda — Buyurtmalar → Buyurtmalar foydasi.")}</p>
      {data?.no_cost?.length > 0 && <p className="small amber">{tr("Tannarxi kiritilmagan (0 deb olindi)")}: <b>{data.no_cost.join(', ')}</b>. {tr("Tovar kartochkasida xarid narxini kiriting")}</p>}
      <div className="table-wrap">
        {!data ? <Loading error={error} /> : (
          <table className="t prof-t">
            <thead>
              <tr>
                <th rowSpan={2}>№</th>
                {th('name', isProduct ? tr('Tovar') : f.by === 'client' ? tr('Mijoz') : tr('Sotuvchi'), '')}
                <th colSpan={isProduct ? 5 : 3} style={{ textAlign: 'center' }}>{tr('Sotuvlar')}</th>
                <th colSpan={3} style={{ textAlign: 'center' }}>{tr('Qaytarishlar')}</th>
                {th('profit', tr('Foyda'))}
                {th('margin_pct', tr('Rentabellik'))}
              </tr>
              <tr>
                <th />
                {th('docs', tr('Hujjat'))}
                {isProduct && th('qty', tr('Miqdor'))}
                {isProduct && th('price', tr('O\'rt. narx'))}
                {th('revenue', tr('Summa'))}
                {th('cost', tr('Tannarx'))}
                {th('ret_docs', tr('Hujjat'))}
                {th('ret_amount', tr('Summa'))}
                {th('ret_cost', tr('Tannarx'))}
                <th /><th />
              </tr>
            </thead>
            <tbody>
              {pageRows.map((r, n) => (
                <tr key={r.key}>
                  <td className="muted">{n + 1}</td>
                  <td className="prof-name">{r.name}{r.code && <span className="small muted"> · {r.code}</span>}</td>
                  <td className="num">{r.docs}</td>
                  {isProduct && <td className="num">{qty(r.qty)} {tr(r.unit || '')}</td>}
                  {isProduct && <td className="num">{unitPrice(r.price, cur)}</td>}
                  <td className="num">{money(r.revenue, cur)}</td>
                  <td className="num muted">{money(r.cost, cur)}
                    {isProduct && Number(r.cost) > 0 && <div className="small">{unitPrice(r.cost_unit, cur)} / {tr(r.unit || '')}</div>}</td>
                  <td className="num">{r.ret_docs || '—'}</td>
                  <td className="num">{Number(r.ret_amount) ? money(r.ret_amount, cur) : '—'}</td>
                  <td className="num muted">{Number(r.ret_cost) ? money(r.ret_cost, cur) : '—'}</td>
                  <td className={'num bold ' + (Number(r.profit) < 0 ? 'red' : 'green')}>{money(r.profit, cur)}</td>
                  <td className={'num ' + (Number(r.margin_pct) < 0 ? 'red' : '')}>{r.margin_pct != null ? `${r.margin_pct}%` : '—'}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={14} className="empty">{tr("Bu davrda sotuvlar yo'q")}</td></tr>}
            </tbody>
            {T && rows.length > 0 && (
              <tfoot>
                <tr className="bold">
                  <td /><td>{tr('Jami')}</td><td className="num">{T.docs}</td>
                  {isProduct && <><td /><td /></>}
                  <td className="num">{money(T.revenue, cur)}</td><td className="num">{money(T.cost, cur)}</td>
                  <td />
                  <td className="num">{money(T.ret_amount, cur)}</td><td className="num">{money(T.ret_cost, cur)}</td>
                  <td className={'num ' + (Number(T.profit) < 0 ? 'red' : 'green')}>{money(T.profit, cur)}</td>
                  <td className="num">{T.margin_pct != null ? `${T.margin_pct}%` : '—'}</td>
                </tr>
              </tfoot>
            )}
          </table>
        )}
        {pager}
      </div>
    </div>
  )
}
