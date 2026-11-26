import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, useAuth } from '../../auth'
import { confirmDialog } from '../../components/Confirm'
import { Badge, Loading, Progress, Stat, toast, useFetch } from '../../components/ui'
import { date, dateTime, money, qty } from '../../format'
import PaymentForm from '../finance/TransactionForm'
import Estimate from './Estimate'
import { Positions } from '../../components/DocEditor'
import OrderForm from './OrderForm'
import { StateBadge, useOrderStates } from './OrderStates'
import { useRefs } from './OrdersPage'
import { t as tr } from '../../i18n'
import Icon from '../../components/Icon'
import { TechCardForm } from '../production/TechCardForm'
import { OrderFiles } from './OrderJobs'
import PartyBalance from '../../components/PartyBalance'
import { EmployeeNames, useCustomFields } from '../../components/CustomFields'
import { SearchSelect } from '../../components/Controls'

export default function OrderDetail() {
  const { id } = useParams()
  const nav = useNavigate()
  const { user } = useAuth()
  const { data: o, error, reload } = useFetch(`/orders/${id}/`)
  const [tab, setTab] = useState('items')
  const [stamp, setStamp] = useState(0)
  const [edit, setEdit] = useState(false)
  const [pay, setPay] = useState(null)
  const refs = useRefs()
  const cfields = useCustomFields('order')
  const states = useOrderStates()
  const tasks = useFetch('/production/tasks/', { order: id, stamp })
  const txs = useFetch('/finance/transactions/', { order: id, stamp })
  const jobs = useFetch('/production/jobs/', { order: id, stamp })
  const files = useFetch(`/orders/${id}/files/`, { stamp })

  if (!o) return <Loading error={error} />
  const refresh = () => { reload(); setStamp((s) => s + 1) }

  const removeOrder = async () => {
    if (!await confirmDialog(tr('Buyurtma №{n} o\'chirilsinmi? Boshlanmagan zayavka, rezerv va fayllari ham o\'chadi.', { n: o.number }))) return
    try { await api.delete(`/orders/${id}/`); toast(tr("O'chirildi")); nav('/orders') } catch (e) { toast(errorText(e), true) }
  }
  const toggleReserve = async (on) => {
    try {
      await api.patch(`/orders/${id}/`, { reserve: on })
      toast(on ? tr('Rezerv qo\'yildi — tovarlar shu buyurtma uchun band') : tr('Rezerv olib tashlandi'))
      refresh()
    } catch (e) { toast(errorText(e), true) }
  }
  const setStatus = async (state) => {
    try {
      await api.post(`/orders/${id}/set_status/`, { state })
      toast('Status yangilandi')
      refresh()
    } catch (e) { toast(errorText(e), true) }
  }
  const makeSale = async () => {
    try {
      // mavjud sotuv bo'lsa — ochiladi; aks holda buyurtma qiymatlari bilan yangi sotuv formasi
      const { data } = await api.get('/sales/', { params: { order: o.id } })
      const ex = (data.results || data).find((s) => s.status !== 'cancelled')
      nav(ex ? `/sales?open=${ex.id}` : `/sales?from_order=${o.id}`)
    } catch (e) { toast(errorText(e), true) }
  }
  const sendToProduction = async () => {
    try {
      const { data } = await api.post(`/orders/${id}/send_to_production/`)
      if (data.production_order) {
        toast(tr('Ishlab chiqarish buyurtmasi №{n} — ishni boshlang', { n: data.production_order_number }))
        nav(`/production?tab=orders&po=${data.production_order}`)
        return
      }
      const short = data.materials.filter((m) => Number(m.shortage) > 0)
      toast(`Topshiriqlar: +${data.created_tasks}. ` + (short.length ? `Yetishmaydi: ${short.map((m) => `${m.material} ${qty(m.shortage)} ${m.unit}`).join(', ')} — zayavka yuborildi` : 'Material rezerv qilindi'), short.length > 0)
      refresh()
    } catch (e) { toast(errorText(e), true) }
  }

  return (
    <>
      <div className="page-head">
        <Link to="/orders" className="muted">{tr("← Buyurtmalar")}</Link>
        <h1>Buyurtma {o.number}</h1>
        <StateBadge order={o} />
        {o.stage && <span className="stage-chip current">● {tr('Hozir')}: {o.stage}</span>}
        {o.is_overdue && <span className="badge b-low">{o.overdue_days} kun kechikkan</span>}
        <span className="grow" />
        {!['delivered', 'cancelled'].includes(o.status) && (
          <label className="check posted-check" title={tr("Belgilansa — pozitsiyalardagi tovarlar va smeta materiallari shu buyurtma uchun omborda band qilinadi")}>
            <input type="checkbox" checked={!!o.reserve} disabled={!canEdit(user, 'orders')} onChange={(e) => toggleReserve(e.target.checked)} /> {tr('Rezerv')}
          </label>
        )}
        <select className="chip" value={o.state || ''} onChange={(e) => setStatus(e.target.value)}>
          {states.map((s) => <option key={s.id} value={s.id}>{tr(s.name)}</option>)}
        </select>
        <button className="btn icon-only" onClick={() => setEdit(true)} title={tr("Tahrirlash")}><Icon name="edit" size={16} /></button>
        {canDelete(user, 'orders') && <button className="icon-act danger" title={tr("Buyurtmani o'chirish")} onClick={removeOrder}><Icon name="delete" size={18} /></button>}
        {(() => {
          // buyurtmaning barcha pozitsiyalari zayavka bo'lib ishlab chiqarishga tushadi; texjarayon — ish boshlanganda
          const active = (jobs.data?.results || jobs.data || []).filter((j) => !['cancelled'].includes(j.status))
          return <>
            {active.filter((j) => !j.production_order).map((j) => <Link key={'j' + j.id} className="btn" to={`/production?tab=jobs&job=${j.id}`}><Icon name="production" size={16} /> {tr('Topshiriq')} №{j.number}</Link>)}
            {!['delivered', 'cancelled'].includes(o.status) && !o.production_orders?.length && !active.length && canEdit(user, 'orders') && o.can_produce && (
              <button className="btn primary" onClick={sendToProduction} title={tr("Buyurtmaning barcha pozitsiyalari ishlab chiqarishga zayavka bo'lib tushadi")}>
                <Icon name="production" size={16} /> {tr('Ishlab chiqarishga yuborish')}
              </button>
            )}
          </>
        })()}
        {o.production_orders?.map((po) => <Link key={po.id} className="btn" to={`/production?tab=orders&po=${po.id}`}><Icon name="production" size={16} /> {tr('Ishlab chiqarish')} №{po.number}</Link>)}
        {o.status !== 'cancelled' && canCreate(user, 'sales') && (
          o.production_pending?.length
            ? <span className="badge b-in_production" title={o.production_pending.join(', ')}>{tr('Ishlab chiqarishda — tugagach sotiladi')}</span>
            : <button className="btn success" onClick={makeSale}><Icon name="sales" size={16} /> {o.is_sold ? tr('Sotuvni ochish') : tr('Sotuvga berish')}</button>
        )}
      </div>

      <div className="stats">
        <Stat label={tr("Mijoz")} value={o.client_name} sub={`Sana: ${dateTime(o.date, o.time || o.created_at)} · Sotuvchi: ${o.manager_name || '—'}`} />
        <Stat label={tr("Summa")} value={money(o.amount, o.currency)} sub={`To'langan: ${money(o.paid, o.currency)}`} />
        <Stat label={tr("Qarz (shu buyurtma)")} value={money(o.debt, o.currency)} valueClass={Number(o.debt) > 0 ? 'red' : 'green'}
          sub={<><span className="muted">{tr("Kontragent bo'yicha umumiy")}:</span><PartyBalance counterparty={o.client} currency={o.currency} stamp={stamp} /></>} />
        <Stat
          label={tr("Muddatlar")}
          value={date(o.plan_date)}
          valueClass={o.is_overdue ? 'red' : ''}
          sub={`Ishlab chiqarish kuni: ${date(o.production_date)} · Bajarilish ${Math.round(o.progress * 100)}%`}
        />
      </div>

      <div className="tabs">
        {[['items', tr("Pozitsiyalar") + (o.items?.length ? ` (${o.items.length})` : '')], ['estimate', tr("Smeta (tannarx)")], ['tasks', tr("Ishlab chiqarish")], ['payments', tr("To'lovlar va xarajatlar")], ['materials', tr("Material")], ['files', tr("Fayllar") + (files.data?.length ? ` (${files.data.length})` : '')]].map(([k, l]) => (
          <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>

      {tab === 'items' && (() => {
        // ishlab chiqarish kv maydonlari (ПВХ, ТЕРМО, Чемпион, АЛДОХ) va boshqa asosiy maydonlar
        const kv = cfields.filter((f) => f.production).map((f) => [f, Number(String(o.extra?.[f.key] ?? '').replace(/\s/g, '') || 0)])
        const other = cfields.filter((f) => f.main && !f.production && o.extra?.[f.key] !== undefined && o.extra?.[f.key] !== '')
        if (!kv.length && !other.length) return null
        return (
          <div className="card" style={{ marginBottom: 12 }}>
            {other.length > 0 && <div className="stage-flow" style={{ marginBottom: kv.length ? 8 : 0 }}>
              {other.map((f) => <span key={f.id} className="stage-chip">{f.name}: <b>{f.type === 'number' ? qty(o.extra[f.key]) : f.type === 'employees' ? <EmployeeNames ids={o.extra[f.key]} /> : String(o.extra[f.key])}</b></span>)}
            </div>}
            {kv.length > 0 && <div className="stage-flow">
              {kv.map(([f, q]) => <span key={f.id} className={'stage-chip' + (q > 0 ? ' current' : '')}><b>{f.name}</b> = {qty(q)} m²</span>)}
              <span className="small muted">{tr('Jami')}: {qty(o.kv?.total ?? kv.reduce((a, [, q]) => a + q, 0))} m²
                {Number(o.kv?.positions) > 0 && <> ({tr('pozitsiyalar')}: {qty(o.kv.positions)})</>}</span>
            </div>}
          </div>
        )
      })()}
      {tab === 'items' && (o.items?.length ? (
        <Positions readOnly showStock={false} currency={o.currency} setLines={() => {}}
          lines={o.items.map((i) => ({ key: i.id, product: i.product, name: i.name, code: i.product_code || '', unit: i.unit, qty: i.qty, price: i.price, discount_pct: i.discount_pct }))} />
      ) : <div className="card empty">{tr("Pozitsiyalar yo'q — buyurtma umumiy summa bilan kiritilgan.")} <button className="link-btn" onClick={() => setEdit(true)}>{tr("Pozitsiya qo'shish")}</button></div>)}
      {tab === 'items' && o.reserve && (
        <div className="card" style={{ marginTop: 12 }}>
          <h3 style={{ marginBottom: 8 }}>{tr('Rezerv — shu buyurtma uchun band')}</h3>
          {(o.reserved || []).length
            ? <div className="small">{o.reserved.map((r) => <span key={r.material} className="stage-chip" style={{ marginRight: 6 }}>{r.name} <b>{qty(r.qty)}</b> {tr(r.unit)}</span>)}</div>
            : <div className="muted small">{tr("Omborda bo'sh qoldiq yo'q — hech narsa band qilinmadi")}</div>}
        </div>
      )}
      {tab === 'estimate' && <Estimate key={stamp} order={o} onChanged={refresh} />}
      {tab === 'files' && <OrderFiles orderId={o.id} editable={canEdit(user, 'orders')} onChanged={() => setStamp((s) => s + 1)} />}

      {tab === 'tasks' && (tasks.data || []).length > 0 && (() => {
        // har bir ish (ПВХ, ТЕРМО, Чемпион, АЛДОХ ...) alohida: qaysi bosqichda ketyapti
        const jobs = {}
        for (const t of tasks.data) {
          const k = t.job || 'x'
          ;(jobs[k] ||= { title: (t.job_title || '').replace(/^Buyurtma №\d+ · /, '') || tr('Ish'), tasks: [] }).tasks.push(t)
        }
        return (
          <div className="card" style={{ marginBottom: 12 }}>
            {Object.entries(jobs).map(([k, j]) => {
              const ts = j.tasks.sort((a, b) => a.position - b.position || a.id - b.id)
              const cur = ts.find((t) => t.status !== 'done')
              return (
                <div key={k} className="job-flow-row">
                  <div className="job-flow-title"><b>{j.title}</b>
                    <div className="small muted">{cur ? tr('Hozir: {d}', { d: cur.department_name }) : tr('Tayyor')}</div></div>
                  <div className="stage-flow">
                    {ts.map((t) => (
                      <div key={t.id} className={'stage-chip ' + (t.status === 'done' ? 'done' : cur?.id === t.id ? 'current' : '')} title={t.operation_name}>
                        {t.status === 'done' ? '✓' : cur?.id === t.id ? '●' : '○'} {t.department_name} <small>{qty(t.done_qty)}/{qty(t.plan_qty)}</small>
                      </div>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        )
      })()}
      {tab === 'tasks' && (
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>{tr("Ish")}</th><th>{tr("Bo'lim")}</th><th>{tr("Operatsiya")}</th><th className="num">{tr("Reja")}</th><th className="num">{tr("Bajarildi")}</th><th>{tr("Bajarilish")}</th><th>{tr("Muddat")}</th><th>{tr("Holat")}</th></tr></thead>
            <tbody>
              {(tasks.data || []).map((t) => (
                <tr key={t.id}>
                  <td className="small">{(t.job_title || '').replace(/^Buyurtma №\d+ · /, '') || '—'}</td>
                  <td>{t.department_name}</td>
                  <td>{t.operation_name}</td>
                  <td className="num">{qty(t.plan_qty)} {t.unit}</td>
                  <td className="num">{qty(t.done_qty)} {t.unit}</td>
                  <td style={{ width: 160 }}><Progress value={t.progress} /></td>
                  <td className={t.is_overdue ? 'red' : ''}>{date(t.deadline)}</td>
                  <td><Badge kind={t.status}>{t.status_display}</Badge>{t.blocked_reason && <div className="small red">{t.blocked_reason}</div>}</td>
                </tr>
              ))}
              {tasks.data && !tasks.data.length && <tr><td colSpan={8} className="empty">{tr("Topshiriqlar yo'q. \"Ishlab chiqarishga yuborish\" — pozitsiyalardan ishlab chiqarish buyurtmasi (yoki smetaning B blokidan topshiriq) yaratadi.")}</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'payments' && (
        <>
          <div className="filters" style={{ marginBottom: 10 }}>
            <button className="btn primary" onClick={() => setPay('client_payment')}>{tr("+ Mijoz to'lovi")}</button>
            <button className="btn" onClick={() => setPay('expense')}>{tr("+ Buyurtma xarajati")}</button>
          </div>
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th>{tr("Sana")}</th><th>{tr("Turi")}</th><th>{tr("Izoh")}</th><th>{tr("Hisob")}</th><th className="num">{tr("Summa")}</th><th className="num">{tr("Buyurtma valyutasida")}</th></tr></thead>
              <tbody>
                {(txs.data?.results || []).map((t) => (
                  <tr key={t.id}>
                    <td>{date(t.date)}</td>
                    <td>{tr(t.kind_display)}</td>
                    <td>{t.description || t.category_name}</td>
                    <td>{t.account_name}</td>
                    <td className={'num ' + (t.direction === 'in' ? 'green' : 'red')}>{money(t.direction === 'in' ? t.amount : -t.amount, t.currency, { sign: true })}</td>
                    <td className="num muted">{t.currency !== o.currency ? money(t.order_amount, o.currency) : ''}</td>
                  </tr>
                ))}
                {txs.data && !txs.data.results.length && <tr><td colSpan={6} className="empty">{tr("Hali to'lov yo'q")}</td></tr>}
              </tbody>
            </table>
          </div>
        </>
      )}

      {tab === 'materials' && <OrderMaterials key={stamp} order={o} />}

      {edit && <OrderForm refs={refs} order={o} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); refresh() }} />}
      {pay && (
        <PaymentForm
          kind={pay}
          order={o}
          onClose={() => setPay(null)}
          onSaved={() => { setPay(null); refresh() }}
        />
      )}
    </>
  )
}

/* Buyurtma → Material (MoySklad: texkarta me'yori × buyurtma miqdori) */
/* Buyurtmaga material berish (+) yoki ortganini omborga qaytarish (−) — darhol hisobga olinadi */
function MaterialAdjust({ order, rows, onDone }) {
  const [mat, setMat] = useState('')
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const mats = useFetch('/warehouse/products/', { type: 'raw,goods,product', is_active: true })
  const list = mats.data?.results || mats.data || []
  const given = Number(rows.find((r) => String(r.material) === String(mat))?.issued || 0)
  const go = async (sign) => {
    setBusy(true)
    try {
      await api.post(`/orders/${order.id}/material_adjust/`, { material: mat, qty: sign * Number(q) })
      toast(sign > 0 ? tr('Material berildi') : tr('Omborga qaytarildi'))
      setQ(''); onDone()
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const ok = mat && Number(q) > 0
  return (
    <div className="filters" style={{ marginBottom: 10 }}>
      <div style={{ minWidth: 280 }}>
        <SearchSelect value={mat} onChange={setMat} placeholder={tr('Material tanlang…')}
          options={list.map((m) => ({ value: m.id, label: m.name, sub: `${m.code || ''} · ${tr('omborda')} ${m.stock_qty ?? 0} ${tr(m.unit_display || '')}` }))} />
      </div>
      <input inputMode="decimal" style={{ width: 110 }} placeholder={tr('Miqdor')} value={q} onChange={(e) => setQ(e.target.value.replace(',', '.'))} />
      <button className="btn small primary" disabled={!ok || busy} onClick={() => go(1)}>+ {tr('Berish')}</button>
      <button className="btn small" disabled={!ok || busy || Number(q) > given} title={tr("Berilganidan ko'p qaytarib bo'lmaydi")} onClick={() => go(-1)}>− {tr('Omborga qaytarish')}</button>
      {mat && <span className="small muted">{tr('Berilgan')}: {qty(given)}</span>}
    </div>
  )
}

function OrderMaterials({ order }) {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const [syncing, setSyncing] = useState(false)
  const [tc, setTc] = useState(null)
  const [open, setOpen] = useState({})
  const { data, error } = useFetch(`/orders/${order.id}/material_plan/`, { stamp })
  const techcards = useFetch(tc?.id ? `/production/techcards/${tc.id}/` : null)
  if (!data) return <Loading error={error} />
  const minus = data.rows.filter((r) => Number(r.available) < 0).length
  const canAdj = canEdit(user, 'orders') && !['cancelled'].includes(order.status)
  const sync = async () => {
    setSyncing(true)
    try { await api.post(`/orders/${order.id}/sync_materials/`); toast(tr("Materiallar smetaga tenglandi")); setStamp((x) => x + 1) } catch (e) { toast(errorText(e), true) } finally { setSyncing(false) }
  }
  return (
    <>
      {data.products.length > 0 && (
        <div className="om-products">
          {data.products.map((p) => (
            <div key={p.item} className={'om-prod' + (p.needs_techcard ? ' warn' : '')}>
              <div><b>{p.name}</b> <span className="muted">× {qty(p.qty)} {tr(p.unit)}</span></div>
              {p.techcard
                ? <button type="button" className="link-btn small" onClick={() => setTc({ id: p.techcard })}><Icon name="production" size={13} /> {p.techcard_name}</button>
                : p.needs_techcard
                  ? <button type="button" className="link-btn small red" onClick={() => setTc({ product: p.product })}>{tr("Texkarta yo'q — yaratish")}</button>
                  : <span className="small muted">{tr("tayyor tovar (texkartasiz)")}</span>}
            </div>
          ))}
        </div>
      )}
      {canAdj && <MaterialAdjust order={order} rows={data.rows} onDone={() => setStamp((s) => s + 1)} />}
      {data.est_out_of_sync && (
        <div className="est-sync">
          <span>{tr("Smeta materiallari bajarilgan ishga ({p}%) mos berilmagan.", { p: qty(data.est_progress) })}</span>
          {canAdj && <button className="btn small primary" disabled={syncing} onClick={sync}>{tr("Smeta bo'yicha to'g'rilash")}</button>}
        </div>
      )}
      <div className="table-wrap">
        <table className="t">
          <thead><tr>
            <th>{tr('Material')}</th><th className="num" title={tr("Shu buyurtma uchun ishlab chiqarishga berilgan (ombordan chiqarilgan)")}>{tr('Berilgan')}</th>
            <th className="num">{tr('Omborda')}</th><th className="num" title={tr('Barcha buyurtmalar uchun band qilingan')}>{tr('Rezervda')}</th>
            <th className="num">{tr("Omborda bo'sh")}</th><th>{tr('Holat')}</th>
          </tr></thead>
          <tbody>
            {data.rows.map((m) => [
              <tr key={m.material} className="clickable" onClick={() => setOpen((o) => ({ ...o, [m.material]: !o[m.material] }))}>
                <td><Icon name={open[m.material] ? 'chevron-down' : 'chevron-right'} size={13} /> {m.code && <b className="pos-code">{m.code}</b>} {m.name}
                  {Number(m.extra) > 0 && <span className="extra-tag">{tr("qo'shimcha")}</span>}</td>
                <td className="num bold">{Number(m.issued) ? `${qty(m.issued)} ${tr(m.unit)}` : '—'}
                  {Number(m.need) > 0 && <div className="small muted">{tr('reja')}: {qty(m.need)}</div>}
                  {Number(m.extra) > 0 && Number(m.extra) < Number(m.issued) && <div className="small amber">{tr("shundan qo'shimcha")}: {qty(m.extra)}</div>}</td>
                <td className={'num ' + (Number(m.stock) < 0 ? 'red' : '')}>{qty(m.stock)}</td>
                <td className="num">{Number(m.stock_reserved) ? qty(m.stock_reserved) : '—'}{Number(m.reserved) > 0 && <div className="small muted">{tr('shu buyurtma')}: {qty(m.reserved)}</div>}</td>
                <td className={'num bold ' + (Number(m.available) < 0 ? 'red' : Number(m.available) > 0 ? 'green' : 'muted')}>{qty(m.available)}</td>
                <td className="small">{Number(m.available) < 0
                  ? <span className="red">{tr('Minusda — kirim qilish kerak')}</span>
                  : Number(m.available) === 0 ? <span className="muted">{tr("Bo'sh qoldiq yo'q")}</span> : <span className="green">{tr('Omborda bor')}</span>}
                  {m.est_target !== null && Number(m.est_diff) !== 0 && (
                    <div className="amber small">{Number(m.est_diff) > 0
                      ? tr("Smeta: {t} — yana {d} berilishi kerak", { t: qty(m.est_target), d: qty(m.est_diff) })
                      : tr("Smeta: {t} — {d} ortiqcha berilgan", { t: qty(m.est_target), d: qty(-Number(m.est_diff)) })}</div>)}</td>
              </tr>,
              open[m.material] && m.sources.map((s, i) => (
                <tr key={`${m.material}-${i}`} className="om-src">
                  <td colSpan={6}>
                    {s.kind === 'techcard'
                      ? <>{s.label}: {qty(s.qty)} × {qty(s.norm)} {tr(m.unit)} ({tr("texkarta me'yori")}) = <b>{qty(s.need)} {tr(m.unit)}</b></>
                      : s.kind === 'extra' ? <>{tr(s.label)}: <b>{qty(m.extra)} {tr(m.unit)}</b></>
                        : <>{s.label}: <b>{qty(s.need)} {tr(m.unit)}</b> ({tr('chiqindi bilan')})</>}
                  </td>
                </tr>
              )),
            ])}
            {!data.rows.length && <tr><td colSpan={6} className="empty">{tr("Materiallar hali yo'q — ishlab chiqarishda sarflanganda yoki smetaga qo'shilganda shu yerda ko'rinadi.")}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="hint">{minus > 0 ? tr("{n} ta material omborda minusda.", { n: minus }) + ' ' : ''}{tr("Berilgan — shu buyurtma uchun ombordan chiqarilgan; Omborda — jami qoldiq; Rezervda — buyurtmalar uchun band; Omborda bo'sh = Omborda − Rezervda. Qatorni bosing — manbasi.")}</p>
      {tc && (tc.product || techcards.data) && (
        <TechCardForm item={tc.product ? null : techcards.data} presetProduct={tc.product}
          onClose={() => setTc(null)} onSaved={() => { setTc(null); setStamp((x) => x + 1) }} />
      )}
    </>
  )
}
