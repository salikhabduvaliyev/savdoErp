// Buyurtmalar foydasi: har bir buyurtma tannarxi, xarajati va foydasi — buyurtma ichidagi Smeta hisobi bilan bir xil
import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { can, canDo, useAuth } from '../../auth'
import { Badge, Loading, Stat, useFetch } from '../../components/ui'
import { usePager } from '../../components/Controls'
import { ExportButton } from '../../components/Export'
import Icon from '../../components/Icon'
import { DateInput } from '../../components/Inputs'
import { CurrencyOptions, baseCurrency, curLabel } from '../../currency'
import { date, dateTime, money, todayISO } from '../../format'
import { t } from '../../i18n'

const STATES = [['all', t('Hammasi')], ['sold', t('Sotilgan')], ['open', t('Sotilmagan')]]
const COLS = [['amount', t('Summa')], ['base_cost', t('Tannarx')], ['expenses', t('Xarajat')], ['profit', t('Foyda')]]
const tone = (v) => (Number(v) < 0 ? 'red' : 'green')

export default function OrdersProfit() {
  const { user } = useAuth()
  const openOrder = can(user, 'orders') && can(user, 'orders.estimate')
  const nav = useNavigate()
  const [f, setF] = useState({ date_from: todayISO().slice(0, 8) + '01', date_to: todayISO(), currency: baseCurrency(), state: 'all', losses: false })
  const [search, setSearch] = useState('')
  const [sort, setSort] = useState(['date', -1])
  const { data, error } = useFetch('/orders/profit/', { ...f, losses: f.losses ? 1 : '' })
  const cur = data?.currency || f.currency
  const rows = useMemo(() => {
    const q = search.trim().toLowerCase().replace(/^№/, '')
    const list = (data?.rows || []).filter((r) => !q || String(r.number).includes(q) || r.client.toLowerCase().includes(q))
    const [k, d] = sort
    const val = (r) => (k === 'date' ? r.date + r.time + String(r.number).padStart(9, '0') : k === 'client' ? r.client.toLowerCase() : Number(r[k] ?? -1e18))
    return [...list].sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * d)
  }, [data, search, sort])
  const { rows: pageRows, pager } = usePager(rows, 50, JSON.stringify(f) + search)
  const sum = (k) => rows.reduce((a, r) => a + Number(r[k]), 0)
  const total = Object.fromEntries(COLS.map(([k]) => [k, sum(k)]))
  const sold = rows.filter((r) => r.sold)
  const part = (list) => list.reduce((a, r) => a + Number(r.profit), 0)
  const incomplete = rows.filter((r) => r.incomplete.length).length
  const sortBy = (k) => setSort(([sk, sd]) => [k, sk === k ? -sd : -1])
  const th = (k, label, cls = 'num') => (
    <th key={k} className={cls} aria-sort={sort[0] === k ? (sort[1] < 0 ? 'descending' : 'ascending') : undefined}>
      <button type="button" className="th-sort" onClick={() => sortBy(k)}>{label}{sort[0] === k ? (sort[1] < 0 ? ' ↓' : ' ↑') : ''}</button>
    </th>
  )

  const report = () => ({
    title: t('Buyurtmalar foydasi'), name: `buyurtmalar-foydasi-${f.date_from}-${f.date_to}`,
    info: [`${t('Davr')}: ${date(f.date_from)} — ${date(f.date_to)}`,
      `${t('Valyuta')}: ${curLabel(cur)} · ${t('Holat')}: ${STATES.find(([k]) => k === f.state)[1]}${f.losses ? ' · ' + t('Faqat zararlilar') : ''}${search.trim() ? ` · ${t('Qidiruv')}: ${search.trim()}` : ''}`,
      ...(incomplete ? [t("⚠ {n} ta buyurtmada boshlanmagan ish hisobga kirmagan — foydasi kamayishi mumkin.", { n: incomplete })] : [])],
    columns: [[t('Buyurtma')], [t('Sana'), 'date'], [t('Mijoz')], [t('Holat')], [t('Summa'), 'money'], [t('Material'), 'money'], [t('Xizmat'), 'money'],
      [t('Tannarx'), 'money'], [t('Xarajat'), 'money'], [t('Foyda'), 'money'], [t('Rentabellik'), 'pct'], [t('Izoh')]],
    rows: rows.map((r) => [`№${r.number}`, `${r.date}T${r.time}`, r.client, r.sold ? t('Sotilgan') : `${t(r.state)} (${t('kutilayotgan')})`,
      r.amount, r.materials, r.service, r.base_cost, r.expenses, r.profit, r.margin_pct, r.incomplete.length ? `${t("to'liq emas")}: ${r.incomplete.join(', ')}` : '']),
    total: [`${t('Jami')} (${rows.length})`, null, null, null, total.amount, sum('materials'), sum('service'), total.base_cost, total.expenses, total.profit,
      total.amount ? (total.profit / total.amount * 100).toFixed(1) : null],
  })

  return (
    <>
      <div className="page-head"><div><h1>{t('Buyurtmalar foydasi')}</h1>
        <div className="page-sub">{t("Har bir buyurtma foydasi — buyurtma ichidagi Smeta hisobi bilan bir xil, xarajatlari ayirilgan")}</div></div>
        <span className="grow" />{canDo(user, 'orders.profit', 'export') && <ExportButton build={report} disabled={!data} />}</div>
      <div className="prof-bar">
        <div className="segmented" role="group" aria-label={t('Holat')}>
          {STATES.map(([k, l]) => <button type="button" key={k} aria-pressed={f.state === k} className={f.state === k ? 'active' : ''} onClick={() => setF({ ...f, state: k })}>{l}</button>)}
        </div>
        <div className="prof-dates">
          <DateInput value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />—
          <DateInput value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        </div>
        <select className="prof-cur" aria-label={t('Valyuta')} value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value })}><CurrencyOptions /></select>
        <div className="psearch" style={{ maxWidth: 280, minWidth: 200 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input aria-label={t('Buyurtma raqami yoki mijoz')} placeholder={t('Buyurtma raqami yoki mijoz')} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <label className="check"><input type="checkbox" checked={f.losses} onChange={(e) => setF({ ...f, losses: e.target.checked })} /> {t('Faqat zararlilar')}</label>
      </div>
      {data?.warnings?.length > 0 && <div className="card red" style={{ marginBottom: 12 }}>{data.warnings.join('; ')}</div>}
      {data && (
        <div className="stats prof-stats">
          <Stat label={t('Buyurtmalar summasi')} value={money(total.amount, cur)} sub={t('{n} ta buyurtma', { n: rows.length })} />
          <Stat label={t('Tannarx')} value={money(total.base_cost, cur)} />
          <Stat label={t('Xarajat')} value={money(total.expenses, cur)} />
          <Stat label={t('Foyda')} valueClass={tone(total.profit)} value={money(total.profit, cur)}
            sub={`${t('sotilgan')} ${money(part(sold), cur)} · ${t('kutilayotgan')} ${money(part(rows.filter((r) => !r.sold)), cur)}`} />
          <Stat label={t('Rentabellik')} value={total.amount ? `${(total.profit / total.amount * 100).toFixed(1)}%` : '—'} />
        </div>
      )}
      <p className="hint">{t("Sotilgan buyurtma — sotilgan kuni, sotilmagani — buyurtma sanasi bo'yicha (foydasi kutilayotgan). Foyda = summa − tannarx − xarajat. Xarajat — Moliyada shu buyurtmaga yozilgan chiqimlar (transport va boshqalar).")}
        {incomplete > 0 && <> <b className="amber">{t("⚠ {n} ta buyurtmada boshlanmagan ish hisobga kirmagan — foydasi kamayishi mumkin.", { n: incomplete })}</b></>}</p>
      <div className="table-wrap">
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <thead><tr>
              {th('date', t('Buyurtma'), '')}
              {th('client', t('Mijoz'), '')}
              <th>{t('Holat')}</th>
              {COLS.map(([k, l]) => th(k, l))}
              {th('margin_pct', t('Rentabellik'))}
            </tr></thead>
            <tbody>
              {pageRows.map((r) => (
                <tr key={r.id} className={openOrder ? 'clickable' : ''} onClick={() => openOrder && nav(`/orders/${r.id}?tab=estimate`)}>
                  <td><a href={`/orders/${r.id}?tab=estimate`} className="bold" onClick={(e) => { if (!e.ctrlKey && !e.metaKey) e.preventDefault(); else e.stopPropagation() }}>№{r.number}</a>
                    <div className="small muted nowrap">{dateTime(r.date, r.time)}</div></td>
                  <td className="prof-name">{r.client}</td>
                  <td>{r.sold ? <Badge kind="ok">{t('Sotilgan')}</Badge> : <><Badge kind={r.state_kind}>{t(r.state)}</Badge><div className="small muted">{t('kutilayotgan')}</div></>}
                    {r.incomplete.length > 0 && <div className="small amber" title={r.incomplete.join(', ')}>⚠ {t("to'liq emas")}</div>}</td>
                  <td className="num bold">{money(r.amount, cur)}</td>
                  <td className="num">{money(r.base_cost, cur)}
                    {Number(r.materials) !== 0 && <div className="small muted">{t('material')}: {money(r.materials, cur)}</div>}
                    {Number(r.service) !== 0 && <div className="small muted">{t('xizmat')}: {money(r.service, cur)}</div>}</td>
                  <td className="num">{Number(r.expenses) ? money(r.expenses, cur) : '—'}</td>
                  <td className={'num bold ' + tone(r.profit)}>{money(r.profit, cur)}
                    {r.currency !== cur && <div className="small muted">{money(r.original_profit, r.currency)}</div>}</td>
                  <td className={'num ' + (Number(r.margin_pct) < 0 ? 'red' : '')}>{r.margin_pct != null ? `${r.margin_pct}%` : '—'}</td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={8} className="empty">{search || f.losses || f.state !== 'all'
                ? t("Tanlangan filtrlar bo'yicha buyurtma topilmadi") : t("Bu davrda buyurtma yo'q — davrni kengaytiring")}</td></tr>}
            </tbody>
            {rows.length > 0 && (
              <tfoot><tr className="bold">
                <td colSpan={3}>{t('Jami')} ({rows.length})</td>
                {COLS.map(([k]) => <td key={k} className={'num' + (k === 'profit' ? ' ' + tone(total[k]) : '')}>{money(total[k], cur)}</td>)}
                <td className="num">{total.amount ? `${(total.profit / total.amount * 100).toFixed(1)}%` : '—'}</td>
              </tr></tfoot>
            )}
          </table>
        )}
        {pager}
      </div>
    </>
  )
}
