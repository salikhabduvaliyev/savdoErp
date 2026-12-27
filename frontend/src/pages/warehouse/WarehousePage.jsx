import { useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { can, canDo, rightsOf, useAuth } from '../../auth'
import { Warehouses } from '../company/CompanyPage'
import { DocList } from './StockDocs'
import { groupOptions, Turnover } from './Turnover'
import { Link } from 'react-router-dom'
import { Badge, Loading, useFetch, ReportMoney } from '../../components/ui'
import Icon from '../../components/Icon'
import { downloadFile } from '../../components/Download'
import { FormatDialog } from '../../components/Export'
import { esc, openPrint } from '../../components/Print'
import { curLabel } from '../../currency'
import { date, money, price as unitPrice, qty, todayISO, dateTime } from '../../format'
import { t } from '../../i18n'
import { ColHead, useLocalTable, usePager, useServerPager } from '../../components/Controls'
import { DateInput } from '../../components/Inputs'

const STOCK_MODES = [['all', 'Hammasi'], ['positive', 'Musbat'], ['nonzero', 'Noldan farqli'], ['zero', 'Nol'], ['negative', 'Manfiy']]
const EMPTY_F = { date: '', warehouse: '', group: '', type: '', stock: 'all', below_min: '', search: '' }

/* Qoldiqlarni yuklab olish (MoySklad "Печать / Экспорт": brauzerda, Excel, PDF, CSV) */
function StockExport({ params, rows, totals, title, onClose }) {
  const go = async (fmt) => {
    if (fmt === 'xlsx' || fmt === 'csv') {
      await downloadFile('/warehouse/stock/export/', { ...params, fmt }, `qoldiqlar.${fmt}`)
    } else {
      const body = rows.map((r, n) => `<tr><td>${n + 1}</td><td>${esc(r.code)}</td><td>${esc(r.material_name)}</td><td>${esc(r.warehouse_name)}</td><td>${esc(r.unit)}</td>
        <td class="num">${qty(r.qty)}</td><td class="num">${unitPrice(r.avg_cost, r.currency)}</td><td class="num">${money(r.value, r.currency)}</td></tr>`).join('')
      const tot = Object.entries(totals || {}).filter(([, v]) => Number(v))
        .map(([c, v]) => `<tr class="tot"><td colspan="7">${esc(t('Jami'))} (${esc(curLabel(c))})</td><td class="num">${money(v, c)}</td></tr>`).join('')
      openPrint(title, `<h1>${esc(title)}</h1><div class="muted">${esc(t('Pozitsiyalar'))}: ${rows.length}</div>
        <table><thead><tr><th>№</th><th>${esc(t('Kod'))}</th><th>${esc(t('Nomi'))}</th><th>${esc(t('Ombor'))}</th><th>${esc(t('Birlik'))}</th>
        <th>${esc(t('Qoldiq'))}</th><th>${esc(t("O'rtacha narx"))}</th><th>${esc(t('Qiymati'))}</th></tr></thead>
        <tbody>${body}</tbody><tfoot>${tot}</tfoot></table>`, undefined, fmt === 'pdf')
    }
  }
  return <FormatDialog title={t('Qoldiqlarni yuklab olish')} sub={`${title} · ${t('Pozitsiyalar')}: ${rows.length}`}
    disabled={!rows.length} onGo={go} onClose={onClose} />
}

function Stocks({ stamp }) {
  const { user } = useAuth()
  const [f, setF] = useState(EMPTY_F)
  const [showFilter, setShowFilter] = useState(false)
  const [exp, setExp] = useState(false)
  const warehouses = useFetch('/warehouse/warehouses/')
  const groups = useFetch('/warehouse/groups/')
  const params = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== '' && v !== 'all'))
  const { data, error } = useFetch('/warehouse/stock/', { ...params, stamp })
  // ustun sarlavhasida saralash va filtr (brauzerda — qoldiqlar bir yo'la keladi)
  const stateOpts = useMemo(() => [...new Map((data?.results || []).map((s) => [s.state, t(s.state_display)])).entries()].map(([value, label]) => ({ value, label })), [data])
  const cols = useMemo(() => ({
    code: { get: (s) => s.code }, name: { get: (s) => `${s.material_name} ${s.group_name || ''}` }, unit: { get: (s) => s.unit },
    warehouse: { get: (s) => s.warehouse_name, type: 'select', options: (warehouses.data || []).map((w) => ({ value: w.name, label: w.name })) },
    qty: { get: (s) => s.qty, type: 'number' }, reserved: { get: (s) => s.reserved, type: 'number' }, available: { get: (s) => s.available, type: 'number' },
    min_qty: { get: (s) => s.min_qty, type: 'number' }, avg_cost: { get: (s) => s.avg_cost, type: 'number' }, value: { get: (s) => s.value, type: 'number' },
    state: { get: (s) => s.state, type: 'select', options: stateOpts },
  }), [warehouses.data, stateOpts])
  const tb = useLocalTable(data?.results, cols)
  const { rows: pageRows, pager } = usePager(tb.rows, 50, JSON.stringify(f) + tb.rows.length)
  const historic = !!f.date && f.date < todayISO()
  const active = Object.keys(params).filter((k) => k !== 'search').length
  const whName = (warehouses.data || []).find((w) => String(w.id) === String(f.warehouse))?.name
  const title = `${t('Qoldiqlar')} — ${f.date ? date(f.date) : t('hozirgi holat')}${whName ? ` · ${whName}` : ''}`
  const set = (k, val) => setF((x) => ({ ...x, [k]: val }))
  return (
    <>
      <div className="list-toolbar">
        <button className={'btn' + (showFilter ? ' active' : '')} onClick={() => setShowFilter((x) => !x)}>
          <Icon name="filter" size={15} /> {t('Filtr')}{active > 0 && <span className="filter-count">{active}</span>}
        </button>
        <div className="psearch" style={{ maxWidth: 340, minWidth: 220 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={t('Nomi, kodi, artikul yoki shtrix-kod')} value={f.search} onChange={(e) => set('search', e.target.value)} />
        </div>
        <label className="inline-pick stock-date" title={t("Bo'sh — hozirgi qoldiq")}>
          <span className="muted small">{t('Sanaga qoldiq')}</span>
          <DateInput value={f.date} max={todayISO()} onChange={(e) => set('date', e.target.value)} />
        </label>
        <span className="grow" />
        {canDo(user, 'warehouse.stock', 'export') && <button className="btn" onClick={() => setExp(true)} disabled={!data}><Icon name="download" size={16} /> {t('Yuklab olish')}</button>}
      </div>
      {showFilter && (
        <div className="filter-panel card">
          <div className="filter-grid">
            <label>{t('Ombor')}
              <select value={f.warehouse} onChange={(e) => set('warehouse', e.target.value)}>
                <option value="">{t('hammasi')}</option>
                {(warehouses.data || []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </select>
            </label>
            <label>{t('Guruh')}
              <select value={f.group} onChange={(e) => set('group', e.target.value)}>
                <option value="">{t('hammasi')}</option>
                <option value="none">{t('Guruhsiz')}</option>
                {groupOptions(groups.data || []).map(([id, n]) => <option key={id} value={id}>{n}</option>)}
              </select>
            </label>
            <label>{t('Qoldiq')}
              <select value={f.stock} onChange={(e) => set('stock', e.target.value)}>
                {STOCK_MODES.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
              </select>
            </label>
            <label>{t('Holat')}
              <select value={f.below_min} onChange={(e) => set('below_min', e.target.value)}>
                <option value="">{t('hammasi')}</option>
                <option value="true">{t('Faqat minimaldan past')}</option>
              </select>
            </label>
          </div>
          <div className="filter-actions">
            <span className="grow" />
            <button className="btn small" onClick={() => setF(EMPTY_F)}>{t('Tozalash')}</button>
          </div>
        </div>
      )}
      {historic && <div className="hint" style={{ marginBottom: 8 }}>{t("{d} sanasi oxiridagi qoldiq ko'rsatilmoqda (harakatlar bo'yicha hisoblangan, rezervsiz).", { d: date(f.date) })}</div>}
      <div className="table-wrap">
        <div className="table-toolbar"><b>{t('Hammasi')} {data?.count ?? ''}</b></div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <thead><tr>{tb.head('code', t('Kod'))}{tb.head('name', t('Material'))}{tb.head('unit', t('Birlik'))}{tb.head('warehouse', t('Ombor'))}{tb.head('qty', t('Qoldiq'), 'num')}
              {!historic && <>{tb.head('reserved', t('Rezerv'), 'num')}{tb.head('available', t('Mavjud'), 'num')}</>}
              {tb.head('min_qty', t('Minimal'), 'num')}{tb.head('avg_cost', t("O'rtacha narx"), 'num')}{tb.head('value', t('Qiymati'), 'num')}{tb.head('state', t('Holat'))}</tr></thead>
            <tbody>
              {pageRows.map((s) => (
                <tr key={s.id}>
                  <td className="muted small">{s.code}</td>
                  <td>{s.material_name}{s.group_name && <div className="small muted">{s.group_name}</div>}</td>
                  <td>{s.unit}</td>
                  <td>{s.warehouse_name}</td>
                  <td className={'num' + (Number(s.qty) < 0 ? ' red' : '')}>{qty(s.qty)}</td>
                  {!historic && <><td className="num">{qty(s.reserved)}</td><td className="num bold">{qty(s.available)}</td></>}
                  <td className="num">{qty(s.min_qty)}</td>
                  <td className="num">{unitPrice(s.avg_cost, s.currency)}</td>
                  <td className="num">{money(s.value, s.currency)}</td>
                  <td><Badge kind={s.state}>{t(s.state_display)}</Badge></td>
                </tr>
              ))}
              {!tb.rows.length && <tr><td colSpan={11} className="empty">{t("Filtr bo'yicha qoldiq topilmadi")}</td></tr>}
            </tbody>
            <tfoot>
              <tr><td colSpan={historic ? 7 : 9}>{t('Qoldiq qiymati')}</td><td className="num"><ReportMoney bag={data.total_value} /></td><td /></tr>
            </tfoot>
          </table>
        )}
        {pager}
        <div className="hint" style={{ padding: '0 12px 10px' }}>{t("Holat: mavjud ≤ minimal → \"Kam\"; mavjud ≤ minimal × 1,2 → \"Minimalga yaqin\".")}</div>
      </div>
      {exp && data && <StockExport params={params} rows={data.results} totals={data.total_value} title={title} onClose={() => setExp(false)} />}
    </>
  )
}

function Moves({ type, stamp }) {
  // ustun sarlavhasi: ▲▼ saralash va filtr (serverda)
  const [f, setF] = useState({})
  const q = useMemo(() => Object.fromEntries(Object.entries({ type, ...f }).filter(([, v]) => v !== '' && v !== undefined)), [type, f])
  const pg = useServerPager(JSON.stringify(q))
  const { data, error, loading } = useFetch('/warehouse/moves/', { ...q, stamp, ...pg.params })
  const warehouses = useFetch('/warehouse/warehouses/')
  const setK = (k) => (v) => setF((x) => ({ ...x, [k]: v }))
  const txt = (k) => ({ type: 'text', value: f[k], onChange: setK(k) })
  const range = (k) => ({ type: 'number', value: { min: f[`${k}_min`], max: f[`${k}_max`] }, onChange: (r) => setF((x) => ({ ...x, [`${k}_min`]: r.min || '', [`${k}_max`]: r.max || '' })) })
  const head = (label, sortKey, filter, className) => <ColHead label={label} sortKey={sortKey} ordering={f.ordering || ''} onOrder={setK('ordering')} filter={filter} className={className} />
  if (!data) return <Loading error={error} />
  return (
    <div className={'table-wrap' + (loading ? ' is-loading' : '')} aria-busy={loading}>
      <table className="t">
        <thead><tr>
          {head(t('Sana'), 'date', { type: 'date', value: { from: f.date_from, to: f.date_to }, onChange: (r) => setF((x) => ({ ...x, date_from: r.from || '', date_to: r.to || '' })) })}
          {head(t('Turi'), 'type', null)}
          {head(t('Material'), 'material__name', txt('material_name'))}
          {head(t('Ombor'), 'warehouse__name', { type: 'select', value: String(f.warehouse || ''), onChange: setK('warehouse'), options: (warehouses.data || []).map((w) => ({ value: String(w.id), label: w.name })) })}
          {head(t('Miqdor'), 'qty', range('qty'), 'num')}{head(t('Narx'), 'price', range('price'), 'num')}<th className="num">{t('Summa')}</th>
          {head(t('Kontragent / buyurtma'), 'supplier__name', txt('party'))}{head(t('Izoh'), null, txt('note'))}<th>{t('Kim')}</th>
        </tr></thead>
        <tbody>
          {data.results.map((m) => (
            <tr key={m.id}>
              <td className="dt-cell">{dateTime(m.date, m.time)}</td>
              <td>{m.type_display}</td>
              <td>{m.material_name}</td>
              <td>{m.warehouse_name}{m.to_warehouse_name && ` → ${m.to_warehouse_name}`}</td>
              <td className="num">{qty(m.qty)} {m.unit}</td>
              <td className="num">{unitPrice(m.price, m.currency)}</td>
              <td className="num">{money(m.amount, m.currency)}</td>
              <td>{m.supplier_name}{m.order && <Link to={`/orders/${m.order}`}>#{m.order_number}</Link>}</td>
              <td className="small muted">{m.note}</td>
              <td className="small">{m.created_by_name || '—'}</td>
            </tr>
          ))}
          {!data.results.length && <tr><td colSpan={10} className="empty">{t("Harakatlar yo'q")}</td></tr>}
        </tbody>
      </table>
      {pg.bar(data.count)}
    </div>
  )
}

// MoySklad "Склад": Kirimlar · Hisobdan chiqarish · Ko'chirish · Inventarizatsiya · Qoldiqlar · Aylanma · Harakatlar · Omborlar
const TABS = [
  ['enter', t('Kirimlar'), 'stock_enter'], ['loss', t('Hisobdan chiqarish'), 'stock_loss'], ['move', t("Ko'chirishlar"), 'stock_move'],
  ['inventory', t('Inventarizatsiya'), 'stock_inventory'], ['stock', t('Qoldiqlar'), 'warehouse.stock'], ['turnover', t('Aylanma'), 'warehouse.turnover'],
  ['moves', t('Harakatlar jurnali'), 'warehouse.moves'], ['warehouses', t('Omborlar'), 'warehouse.places'],
]

export default function WarehousePage() {
  const { user } = useAuth()
  const { tab: tabParam } = useParams()
  const nav = useNavigate()
  const tabs = TABS.filter(([, , key]) => can(user, key))
  const tab = [tabParam, 'stock', tabs[0]?.[0]].find((x) => tabs.some(([k]) => k === x))
  return (
    <>
      <div className="tabs section-tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => nav(`/warehouse/${k}`)}>{l}</button>)}
      </div>
      {['enter', 'loss', 'move', 'inventory'].includes(tab) && <DocList key={tab} type={tab} />}
      {tab === 'stock' && <><div className="page-head"><h1>{t('Qoldiqlar')}</h1></div><Stocks stamp={0} /></>}
      {tab === 'turnover' && <><div className="page-head"><h1>{t('Aylanma')}</h1><span className="page-sub">{t("Davr boshidagi qoldiq, kirim, chiqim va davr oxiridagi qoldiq")}</span></div><Turnover /></>}
      {tab === 'moves' && <><div className="page-head"><h1>{t('Harakatlar jurnali')}</h1></div><Moves stamp={0} /></>}
      {tab === 'warehouses' && <Warehouses rights={rightsOf(user, 'warehouse.places')} />}
    </>
  )
}
