import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, useAuth, canCreate, canDelete, canEdit } from '../../auth'
import { CustomFieldFilter, formatExtra } from '../../components/CustomFields'
import { Badge, Loading, ReportMoney, toast, useFetch } from '../../components/ui'
import { date, money, dateTime } from '../../format'
import { t } from '../../i18n'
import { curLabel, CurrencyOptions, currencyOptions } from '../../currency'
import { BulkMenu, ColHead, PeriodField, SearchSelect, SelectPage, useDebounced, useServerPager } from '../../components/Controls'
import { confirmDialog } from '../../components/Confirm'
import { StateBadge, useOrderStates } from './OrderStates'
import { DateInput } from '../../components/Inputs'

// eslint-disable-next-line react-refresh/only-export-components
export const STATUSES = [
  ['new', t("Yangi")],
  ['confirmed', t("Tasdiqlandi")],
  ['in_production', t("Ishlab chiqarishda")],
  ['ready', t("Tayyor")],
  ['delivered', t("Topshirildi")],
  ['cancelled', t("Bekor qilindi")],
]

/** Buyurtmalar ro'yxati ustunlari (⚙ orqali yashiriladi) */
// eslint-disable-next-line react-refresh/only-export-components
export const ORDER_COLUMNS = [
  { key: 'number', label: t("Raqam"), fixed: true },
  { key: 'date', label: t("Sana") },
  { key: 'client', label: t("Mijoz"), fixed: true },
  { key: 'amount', label: t("Summa") },
  { key: 'currency', label: t("Valyuta"), hidden: true }, // summa belgisi valyutani ko'rsatadi
  { key: 'paid', label: t("To'langan") },
  { key: 'debt', label: t("Qarz") }, // buyurtma valyutasida — bitta ustun (jadval sig'adi)
  { key: 'debt_uzs', label: t("Qarz (so'm)"), hidden: true },
  { key: 'debt_usd', label: t("Qarz (USD)"), hidden: true },
  { key: 'plan_date', label: t("Reja sana") },
  { key: 'production_date', label: t("Ishlab chiqarish kuni"), hidden: true },
  { key: 'status', label: t("Status") },
  { key: 'stage', label: t("Bo'lim") },
  { key: 'manager', label: t("Menejer"), hidden: true },
  { key: 'operator', label: t("Operator"), hidden: true },
  { key: 'branch', label: t("Filial"), hidden: true },
  { key: 'note', label: t("Izoh"), hidden: true },
]

// Filtrlar paneli (⚙ → Filtrlar): kam ishlatiladiganlari standart holatda yashirin
export const ORDER_FILTERS = [
  { key: 'search', label: 'Qidirish' }, { key: 'date', label: 'Sana (davr)' }, { key: 'client', label: 'Mijoz' },
  { key: 'state', label: 'Status' }, { key: 'manager', label: 'Menejer' }, { key: 'plan', label: 'Reja sana', hidden: true },
  { key: 'currency', label: 'Valyuta', hidden: true }, { key: 'operator', label: 'Operator', hidden: true },
  { key: 'overdue', label: 'Kechikkan' }, { key: 'has_debt', label: 'Qarzi bor' }, { key: 'negative_profit', label: 'Foyda: manfiy' },
]
/** Rolda "Summa, to'langan va qarz" yopiq bo'lsa bu ustunlar bo'lmaydi (serverdan ham kelmaydi) */
// eslint-disable-next-line react-refresh/only-export-components
export const MONEY_COLUMNS = ['amount', 'currency', 'paid', 'debt', 'debt_uzs', 'debt_usd']

export default function OrderList({ refs, stamp, view, fields = [], onChanged }) {
  const states = useOrderStates()
  const nav = useNavigate()
  const { user } = useAuth()
  const users = refs.users
  const [f, setF] = useState({})
  const [xf, setXf] = useState({})
  const [selected, setSelected] = useState([])
  const search = useDebounced(f.search)
  const params = useMemo(() => {
    const p = { ...f, search }
    Object.entries(xf).forEach(([k, v]) => { if (v !== '' && v !== undefined) p[`x_${k}`] = v })
    Object.keys(p).forEach((k) => (p[k] === '' || p[k] === false || p[k] === undefined) && delete p[k])
    return p
  }, [f, search, xf])
  const pg = useServerPager(JSON.stringify(params))
  const { data, error, loading, reload } = useFetch('/orders/', { ...params, stamp, ...pg.params })
  const seeMoney = can(user, 'orders.amount')
  const show = (k) => (seeMoney || !MONEY_COLUMNS.includes(k)) && view.show(k)
  const listFields = fields.filter((x) => x.show_in_list && show(`x_${x.key}`))

  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }))
  const toggle = (k) => setF((s) => ({ ...s, [k]: s[k] ? '' : 'true' }))
  const toggleRow = (id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))

  // MoySklad "Изменить": tanlanganlar ustida amal
  const bulk = async (action, extra = {}, confirmText) => {
    if (!selected.length) return
    if (confirmText && !await confirmDialog(confirmText)) return
    try {
      const { data: r } = await api.post('/orders/bulk/', { ids: selected, action, ...extra })
      if (r.errors?.length) toast(r.errors.join('\n'), true)
      if (r.done) toast(t('Bajarildi: {n} ta', { n: r.done }))
      setSelected([])
      reload()
      onChanged?.()
    } catch (e) {
      toast(errorText(e), true)
    }
  }
  const clientOptions = useMemo(() => refs.clients.map((c) => ({ value: c.id, label: c.name, sub: c.phone })), [refs.clients])
  const userOptions = useMemo(() => users.map((u) => ({ value: u.id, label: u.full_name })), [users])
  const active = Object.values(f).some(Boolean) || Object.values(xf).some(Boolean)
  // filtr ⚙ sozlamada yoqilgan bo'lsa yoki qiymati tanlangan bo'lsa ko'rinadi (yashirin filtr jim ishlab qolmasin)
  const fOn = (k, ...vals) => view.showFilter(k) || vals.some(Boolean)
  // ustun sarlavhasi: ▲▼ saralash (serverda) va filtr
  const setK = (k) => (v) => setF((x) => ({ ...x, [k]: v }))
  const range = (k) => ({ type: 'number', value: { min: f[`${k}_min`], max: f[`${k}_max`] }, onChange: (r) => setF((x) => ({ ...x, [`${k}_min`]: r.min || '', [`${k}_max`]: r.max || '' })) })
  const dates = (a, b) => ({ type: 'date', value: { from: f[a], to: f[b] }, onChange: (r) => setF((x) => ({ ...x, [a]: r.from || '', [b]: r.to || '' })) })
  const userSel = (k) => ({ type: 'select', value: String(f[k] || ''), onChange: setK(k), options: userOptions.map((u) => ({ value: String(u.value), label: u.label })) })
  const head = (key, label, sortKey, filter, className) => show(key) && (
    <ColHead key={key} label={label} sortKey={sortKey} ordering={f.ordering || ''} onOrder={setK('ordering')} filter={filter} className={className} />
  )
  const xFilter = (x) => {
    if (!x.filterable) return undefined
    const base = { value: xf[x.key], onChange: (v) => setXf((s0) => ({ ...s0, [x.key]: v })) }
    if (x.type === 'select') return { ...base, type: 'select', options: (x.options || []).map((o) => ({ value: o, label: o })) }
    if (x.type === 'user') return { ...base, type: 'select', options: userOptions.map((u) => ({ value: String(u.value), label: u.label })) }
    if (x.type === 'bool') return { ...base, type: 'select', options: [{ value: 'true', label: t('Ha') }, { value: 'false', label: t("Yo'q") }] }
    return { ...base, type: 'text' }
  }

  // ustunlar soni (tfoot uchun)
  const lead = 1 + ['number', 'date', 'client'].filter(show).length

  return (
    <>
      {show('filters') && (
        <div className="filter-panel card">
          <div className="filter-grid">
            {fOn('search', f.search) && <label>{t('Qidirish')}
              <input placeholder={t('Raqam, mijoz yoki izoh')} value={f.search || ''} onChange={set('search')} />
            </label>}
            {fOn('date', f.date_from, f.date_to) && <label>{t('Sana (davr)')}
              <PeriodField from={f.date_from || ''} to={f.date_to || ''} onChange={(p) => setF((s0) => ({ ...s0, ...p }))} clearable />
            </label>}
            {fOn('client', f.client) && <label>{t('Mijoz')}
              <SearchSelect value={f.client || ''} onChange={(v) => setF((s0) => ({ ...s0, client: v }))} options={clientOptions} empty={t('hammasi')} />
            </label>}
            {fOn('state', f.state) && <label>{t('Status')}
              <select value={f.state || ''} onChange={set('state')}>
                <option value="">{t('hammasi')}</option>
                {states.map((s0) => <option key={s0.id} value={s0.id}>{t(s0.name)}</option>)}
              </select>
            </label>}
            {fOn('plan', f.plan_from, f.plan_to) && <label>{t('Reja sana')}
              <div className="inline-pick"><DateInput value={f.plan_from || ''} onChange={set('plan_from')} />—<DateInput value={f.plan_to || ''} onChange={set('plan_to')} /></div>
            </label>}
            {fOn('currency', f.currency) && <label>{t('Valyuta')}
              <select value={f.currency || ''} onChange={set('currency')}><option value="">{t('hammasi')}</option><CurrencyOptions /></select>
            </label>}
            {fOn('manager', f.manager) && <label>{t('Menejer')}
              <SearchSelect value={f.manager || ''} onChange={(v) => setF((s0) => ({ ...s0, manager: v }))} options={userOptions} empty={t('hammasi')} />
            </label>}
            {fOn('operator', f.operator) && <label>{t('Operator')}
              <SearchSelect value={f.operator || ''} onChange={(v) => setF((s0) => ({ ...s0, operator: v }))} options={userOptions} empty={t('hammasi')} />
            </label>}
            {fields.filter((x) => x.filterable && fOn(`x_${x.key}`, xf[x.key])).map((x) => (
              <label key={x.id}>{x.name}<CustomFieldFilter f={x} value={xf[x.key]} users={users} onChange={(v) => setXf({ ...xf, [x.key]: v })} /></label>
            ))}
          </div>
          <div className="filter-actions">
            {fOn('overdue', f.overdue) && <button className={'chip' + (f.overdue ? ' on' : '')} onClick={() => toggle('overdue')}>{t('Kechikkan')}</button>}
            {seeMoney && fOn('has_debt', f.has_debt) && <button className={'chip' + (f.has_debt ? ' on' : '')} onClick={() => toggle('has_debt')}>{t('Qarzi bor')}</button>}
            {can(user, 'orders.profit') && fOn('negative_profit', f.negative_profit) && <button className={'chip' + (f.negative_profit ? ' on' : '')} onClick={() => toggle('negative_profit')}>{t('Foyda: manfiy')}</button>}
            <span className="grow" />
            {active && <button className="btn small" onClick={() => { setF({}); setXf({}) }}>{t('Tozalash')}</button>}
          </div>
        </div>
      )}

      {!data ? <Loading error={error} /> : (
        <div className={'table-wrap' + (loading ? ' is-loading' : '')} aria-busy={loading}>
          <div className="table-toolbar">
            <b>{t('Hammasi')} {data.count}</b>
            <BulkMenu count={selected.length} items={[
              canEdit(user, 'orders.status') && { label: t('Status'), sub: states.map((s0) => ({ label: t(s0.name), onClick: () => bulk('status', { state: s0.id }) })) },
              canCreate(user, 'orders') && { label: t('Nusxa olish'), onClick: () => bulk('copy') },
              canDelete(user, 'orders') && { divider: true },
              canDelete(user, 'orders') && { label: t("O'chirish"), danger: true, onClick: () => bulk('delete', {}, t("Tanlangan buyurtmalar o'chirilsinmi? To'lov yoki sotuvi borlari o'chirilmaydi.")) },
            ].filter(Boolean)} />
          </div>
          <table className={view.tableClass}>
            <thead>
              <tr>
                <th style={{ width: 30 }}>
                  <SelectPage rows={data.results} selected={selected} setSelected={setSelected} />
                </th>
                {head('number', t('Raqam'), 'number', { type: 'text', value: f.number, onChange: setK('number') })}
                {head('date', t('Sana'), 'date', dates('date_from', 'date_to'))}
                {head('client', t('Mijoz'), 'client__name', { type: 'text', value: f.client_name, onChange: setK('client_name') })}
                {head('amount', t('Summa'), 'amount', range('amount'), 'num')}
                {head('currency', t('Valyuta'), 'currency', { type: 'select', value: f.currency, onChange: setK('currency'), options: currencyOptions().map(([value, label]) => ({ value, label })) })}
                {head('paid', t("To'langan"), '_paid', range('paid'), 'num')}
                {show('debt') && <th className="num">{t('Qarz')}</th>}
                {show('debt_uzs') && <th className="num">{t("Qarz (so'm)")}</th>}
                {show('debt_usd') && <th className="num">{t('Qarz (USD)')}</th>}
                {head('plan_date', t('Reja sana'), 'plan_date', dates('plan_from', 'plan_to'))}
                {show('production_date') && <th>{t('Ishlab chiqarish kuni')}</th>}
                {head('status', t('Status'), 'state__position', { type: 'select', value: String(f.state || ''), onChange: setK('state'), options: states.map((s0) => ({ value: String(s0.id), label: t(s0.name) })) })}
                {show('stage') && <th>{t("Bo'lim")}</th>}
                {head('manager', t('Menejer'), 'manager__employee__full_name', userSel('manager'))}
                {head('operator', t('Operator'), null, userSel('operator'))}
                {show('branch') && <th>{t('Filial')}</th>}
                {show('note') && <th>{t('Izoh')}</th>}
                {listFields.map((x) => <ColHead key={x.id} label={x.name} filter={xFilter(x)} />)}
              </tr>
            </thead>
            <tbody>
              {data.results.map((o) => {
                const debt = Number(o.debt)
                return (
                  <tr key={o.id} className={'clickable' + (o.is_overdue ? ' row-danger' : '')} onClick={() => nav(`/orders/${o.id}`)}>
                    <td onClick={(e) => e.stopPropagation()}>
                      <input type="checkbox" checked={selected.includes(o.id)} onChange={() => toggleRow(o.id)} />
                    </td>
                    {show('number') && <td><a href={`/orders/${o.id}`} onClick={(e) => e.preventDefault()}>{o.number}</a></td>}
                    {show('date') && <td className="dt-cell">{dateTime(o.date, o.time || o.created_at)}</td>}
                    {show('client') && <td className="nowrap">{o.client_name}</td>}
                    {show('amount') && <td className="num">{money(o.amount, o.currency)}</td>}
                    {show('currency') && <td>{curLabel(o.currency)}</td>}
                    {show('paid') && <td className="num">{Number(o.paid) ? money(o.paid, o.currency) : <span className="muted">—</span>}</td>}
                    {show('debt') && <td className="num bold">{debt ? money(debt, o.currency) : <span className="muted">—</span>}</td>}
                    {show('debt_uzs') && <td className="num bold">{o.currency === 'UZS' ? (debt ? money(debt, 'UZS') : <span className="muted">—</span>) : <span className="muted">—</span>}</td>}
                    {show('debt_usd') && <td className="num bold">{o.currency === 'USD' ? (debt ? money(debt, 'USD') : <span className="muted">—</span>) : <span className="muted">—</span>}</td>}
                    {show('plan_date') && (
                      <td className={o.is_overdue ? 'red' : ''} title={o.is_overdue ? t('{n} kun kechikkan', { n: o.overdue_days }) : ''}>
                        {date(o.plan_date)}{o.is_overdue && <span className="small"> · {t('{n} kun', { n: o.overdue_days })}</span>}
                      </td>
                    )}
                    {show('production_date') && <td>{date(o.production_date)}</td>}
                    {show('status') && <td><StateBadge order={o} /></td>}
                    {show('stage') && <td className="muted small">{o.stage || '—'}</td>}
                    {show('manager') && <td className="small">{o.manager_name || '—'}</td>}
                    {show('operator') && <td className="small">{o.operator_name || '—'}</td>}
                    {show('branch') && <td className="small">{o.branch_name || '—'}</td>}
                    {show('note') && <td className="small muted">{o.note || '—'}</td>}
                    {listFields.map((x) => <td key={x.id}>{formatExtra(x, o.extra?.[x.key], users)}</td>)}
                  </tr>
                )
              })}
              {!data.results.length && <tr><td colSpan={30} className="empty">{t('Buyurtma topilmadi')}</td></tr>}
            </tbody>
            {seeMoney && data.totals && <tfoot>
              <tr>
                <td colSpan={lead}>{t("Jami (valyuta bo'yicha alohida)")}</td>
                {show('amount') && <td className="num"><ReportMoney bag={data.totals.amount} /></td>}
                {show('currency') && <td />}
                {show('paid') && <td className="num"><ReportMoney bag={data.totals.paid} /></td>}
                {show('debt') && <td className="num bold"><ReportMoney bag={data.totals.debt} /></td>}
                {show('debt_uzs') && <td className="num">{money(data.totals.debt.UZS, 'UZS')}</td>}
                {show('debt_usd') && <td className="num">{money(data.totals.debt.USD, 'USD')}</td>}
                <td colSpan={20} />
              </tr>
            </tfoot>}
          </table>
          {pg.bar(data.count)}
        </div>
      )}
      <div className="legend">
        <span>{t("Qizil qator — reja sanasi o'tgan va topshirilmagan buyurtma")}</span>
        <span>{t('"Bo\'lim" — buyurtma hozir qaysi bo\'limda (statusdan alohida)')}</span>
      </div>
    </>
  )
}
