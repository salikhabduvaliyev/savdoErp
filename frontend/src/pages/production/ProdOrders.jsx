// Ishlab chiqarish buyurtmalari (MoySklad "Заказы на производство"): forma, karta, ishni boshlash, tarix
import { useEffect, useId, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, useAuth, can, rightsOf } from '../../auth'
import { SearchSelect, usePager } from '../../components/Controls'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle, newKey } from '../../components/DocEditor'
import Icon, { IconBtn } from '../../components/Icon'
import { Badge, Loading, Modal, Progress, toast, useFetch } from '../../components/ui'
import { date, money, qty, todayISO, dateTime } from '../../format'
import { t as tr } from '../../i18n'
import { JobCard } from './Jobs'
import ManualTaskForm from './ManualTask'
import { OrderFiles } from '../orders/OrderJobs'
import { confirmDialog } from '../../components/Confirm'
import { DateInput, NumInput } from '../../components/Inputs'

const STATUSES = [['new', tr('Yangi')], ['in_progress', tr('Jarayonda')], ['done', tr('Bajarildi')], ['cancelled', tr('Bekor qilindi')]]
const BADGE = { new: 'new', in_progress: 'in_production', done: 'done', cancelled: 'cancelled' }

/* ---------------- forma: faqat eski (texkartali) zayavkani tahrirlash; yangi zayavka buyurtmadan yaratiladi */
function ProdOrderForm({ item, onClose, onSaved }) {
  const [v, setV] = useState({ date: item?.date || todayISO(), time: item?.time || undefined, plan_date: item?.plan_date || '', note: item?.note || '' })
  const [lines, setLines] = useState(() => (item?.items || []).map((i) => ({ key: newKey(), techcard: i.techcard, name: i.product_name, tc: i.techcard_name, unit: i.unit, qty: cleanNum(i.qty) })))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true)
    setError(null)
    const payload = { ...v, plan_date: v.plan_date || null, items: lines.map((l) => ({ techcard: l.techcard, qty: l.qty || 0 })) }
    try {
      const { data } = item ? await api.patch(`/production/orders/${item.id}/`, payload) : await api.post('/production/orders/', payload)
      onSaved(data)
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  return (
    <DocPage onClose={onClose} toolbar={<>
      <button className="btn primary" disabled={busy || !lines.length} onClick={save}><Icon name="save" size={16} /> {tr('Saqlash')}</button>
      <button className="btn" onClick={onClose}>{tr('Yopish')}</button>
    </>}>
      <DocTitle label="Ishlab chiqarish buyurtmasi" number={item?.number} date={v.date} time={v.time} onDate={(d, tm) => setV({ ...v, date: d, time: tm })} />
      {error && <div className="error">{error}</div>}
      <div className="doc-grid">
        <div><DocField label="Tayyor bo'lish sanasi"><DateInput value={v.plan_date} onChange={(e) => setV({ ...v, plan_date: e.target.value })} /></DocField></div>
        <div>{item?.client_order_number && <DocField label="Mijoz buyurtmasi"><input readOnly className="muted-input" value={`№${item.client_order_number}`} /></DocField>}</div>
        <div />
      </div>
      <div className="doc-tabs"><span className="active">{tr('Mahsulotlar')}</span></div>
      <div className="positions">
        <div className="table-wrap">
          <table className="t positions-t">
            <thead><tr><th style={{ width: 36 }}>№</th><th>{tr('Mahsulot')}</th><th>{tr('Texkarta')}</th><th className="num" style={{ width: 130 }}>{tr('Miqdor')}</th><th style={{ width: 70 }}>{tr('Birlik')}</th><th style={{ width: 40 }} /></tr></thead>
            <tbody>
              {lines.map((l, i) => (
                <tr key={l.key}>
                  <td className="muted">{i + 1}</td><td className="bold">{l.name}</td><td className="muted">{l.tc}</td>
                  <td className="num"><NumInput className="cell num" value={l.qty} onChange={(e) => setLines((ls) => ls.map((x) => (x.key === l.key ? { ...x, qty: e.target.value } : x)))} /></td>
                  <td className="muted small">{tr(l.unit || '')}</td>
                  <td className="num"><IconBtn icon="delete" danger title="O'chirish" onClick={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} /></td>
                </tr>
              ))}
              {!lines.length && <tr><td colSpan={6} className="empty">{tr("Mahsulot yo'q")}</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
      <DocFooter comment={v.note} onComment={(note) => setV({ ...v, note })} rows={[['Mahsulotlar', lines.length], ['Jami miqdor', qty(lines.reduce((a, l) => a + Number(l.qty || 0), 0)), true]]} />
    </DocPage>
  )
}

/* Bosqichni kim bajaradi: biriktirilganlardan bittasi (haq avtomatik shunga yoziladi); bitta bo'lsa o'zi tanlanadi */
function StagePerson({ people, value, onChange, stage }) {
  const name = useId()
  if (!people.length) return <div className="sp-empty">{tr("Xodim biriktirilmagan — «Bosqichlar» tabida biriktiring")}</div>
  return (
    <div className="stage-people" role="radiogroup" aria-label={tr('{s}: ijrochi', { s: stage })}>
      {people.map((p) => {
        const on = String(value) === String(p.id)
        return (
          <label key={p.id} className={'sp-item' + (on ? ' on' : '')}>
            <input type="radio" name={name} checked={on} onChange={() => onChange(p.id)} />
            <span className="sp-name">{p.name}</span>
          </label>
        )
      })}
      {!value && <div className="small amber">{tr('Bitta xodimni tanlang')}</div>}
    </div>
  )
}

/* T-… topshiriq xarajati: material + ish haqi */
function TaskCost({ id, stamp }) {
  const { data, error } = useFetch(`/production/orders/${id}/cost/`, { stamp })
  if (!data) return <div className="card" style={{ marginTop: 14 }}><Loading error={error} /></div>
  const rows = [...data.materials.map((m) => ({ ...m, title: m.name, kind: tr('Material') })),
    ...data.labor.map((l) => ({ ...l, title: l.employee, kind: l.operation }))]
  return (
    <div className="card" style={{ marginTop: 14 }}>
      <h3 style={{ marginBottom: 10 }}>{tr('Topshiriq xarajati')}</h3>
      {data.warnings.map((w) => <div key={w} className="error">{w}</div>)}
      <div className="task-cost">
        <div><span>{data.price_source === 'sale' ? tr('Material (sotuv narxida)') : tr('Material')}</span><b>{money(data.materials_total, data.currency)}</b>
          {data.materials_cost !== data.materials_total && <span>{tr('tannarx')}: {money(data.materials_cost, data.currency)}</span>}</div>
        <i>+</i>
        <div><span>{tr('Ish haqi')}</span><b>{money(data.labor_total, data.currency)}</b></div>
        <i>=</i>
        <div className="sum"><span>{tr('Jami')}</span><b>{money(data.total, data.currency)}</b></div>
      </div>
      {rows.length > 0 ? (
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>{tr('Nomi')}</th><th>{tr('Turi')}</th><th className="num">{tr('Miqdor')}</th><th className="num">{tr('Summa')}</th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={i}><td className="bold">{r.title}</td><td className="muted">{r.kind}</td><td className="num">{qty(r.qty)} {tr(r.unit)}</td><td className="num">{money(r.amount, data.currency)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      ) : <div className="muted small">{tr("Xarajat hali yo'q — bosqich bajarilganda material va ish haqi shu yerda jamlanadi")}</div>}
    </div>
  )
}

/* T-… topshiriqni buyurtmaga bog'lash */
function LinkOrderModal({ po, onClose, onLinked }) {
  const { data, error } = useFetch(`/production/orders/${po.id}/linkable/`)
  const [order, setOrder] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const cur = (data || []).find((o) => String(o.id) === String(order))
  const line = (rows) => rows.map((f) => `${f.name} ${qty(f.qty)} m²`).join(' · ')
  const save = async () => {
    setBusy(true)
    setErr(null)
    try {
      await api.post(`/production/orders/${po.id}/link/`, { order })
      toast(tr("{t} buyurtma №{n} ga bog'landi", { t: po.code, n: cur?.number }))
      onLinked()
    } catch (e) { setErr(errorText(e)); setBusy(false) }
  }
  return (
    <Modal title={tr("{t} — buyurtmaga bog'lash", { t: po.code })} onClose={onClose} dialog>
      {err && <div className="error">{err}</div>}
      {!data ? <Loading error={error} /> : data.length === 0 ? (
        <p className="muted">{tr("Mos buyurtma yo'q. Ishlab chiqarishga berilmagan va sotilmagan buyurtma kerak")}{po.client_name ? ` (${tr('mijoz')}: ${po.client_name})` : ''}.</p>
      ) : (
        <>
          <SearchSelect value={order} onChange={setOrder} placeholder={tr('Buyurtmani tanlang…')}
            options={data.map((o) => ({ value: o.id, label: `№${o.number} · ${o.client}`, sub: line(o.fields) || tr("kv kiritilmagan") }))} />
          <div className="link-cmp">
            <div><span className="muted small">{po.code}</span><b>{line(po.items.map((i) => ({ name: i.product_name, qty: i.qty })))}</b></div>
            {cur && <div><span className="muted small">{tr('Buyurtma №{n}', { n: cur.number })}</span><b>{line(cur.fields) || tr("kv kiritilmagan — topshiriqdan to'ldiriladi")}</b></div>}
          </div>
          <p className="hint">{tr("Topshiriq, fayllar, material va ish haqi buyurtmaga o'tadi. Oldin berilgan material smetaga hisoblanadi. Buyurtmadagi kv ko'p bo'lsa, qolgani keyin beriladi. Bog'langach uzib bo'lmaydi.")}</p>
        </>
      )}
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className="btn primary" disabled={busy || !cur} onClick={save}>{busy ? tr('Saqlanmoqda…') : tr("Bog'lash")}</button>
      </div>
    </Modal>
  )
}

/* ------------------------------------------------------------ ishni boshlash modali */
/* Pozitsiyalarni tanlab berish (MoySklad: qaysidan qancha; texkartasizga — texjarayon va bosqich kv) */
function ItemsStartModal({ po, onClose, onStarted }) {
  const whs = useFetch('/warehouse/warehouses/')
  const procs = useFetch('/production/processes/', { is_active: true })
  const ops = useFetch('/production/operations/')
  const opList = ops.data?.results || ops.data || []
  const procList = procs.data?.results || procs.data || []
  const def = whs.data?.[0]?.id || ''
  const [w, setW] = useState({ materials_warehouse: '', products_warehouse: '' })
  const mw = w.materials_warehouse || def
  const pw = w.products_warehouse || def
  const left = (i) => Number(i.remaining ?? i.qty)
  const [rows, setRows] = useState(() => Object.fromEntries(po.items.map((i) => [i.id, {
    // maydonga biriktirilgan texjarayon (Sozlamalar → Maydonlar) o'zi tanlanadi
    on: left(i) > 0 && !!(i.techcard || i.process || i.default_process), qty: left(i) > 0 ? String(left(i)) : '',
    process: String(i.process || i.default_process || ''), stages: [],
  }])))
  // hajm qatoridan (Termo, PVX ...) kelgan pozitsiya — texjarayon bosqichlari va kv o'zi to'ldiriladi
  useEffect(() => {
    if (!procList.length) return
    setRows((rs) => {
      const out = { ...rs }
      for (const i of po.items) {
        const r = out[i.id]
        if (r?.process && !r.stages.length && !i.techcard) {
          const p = procList.find((x) => String(x.id) === String(r.process))
          out[i.id] = { ...r, stages: (p?.stages || []).map((st) => ({ operation: st.operation, qty: r.qty || '' })) }
        }
      }
      return out
    })
  }, [procs.data]) // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const setRow = (id, patch) => setRows((r) => ({ ...r, [id]: { ...r[id], ...patch } }))
  const pickProcess = (i, pid) => {
    const p = procList.find((x) => String(x.id) === String(pid))
    // texjarayon tanlansa qator o'zi belgilanadi, olib tashlansa — belgi ham ketadi (keyin beriladi)
    setRow(i.id, { on: !!pid, process: pid, stages: (p?.stages || []).map((st) => ({ operation: st.operation, qty: rows[i.id].qty || '' })) })
  }
  const open = po.items.filter((i) => left(i) > 0)
  const filled = (i) => Number(rows[i.id].qty) > 0 && (i.techcard || rows[i.id].stages.some((st) => Number(st.qty) > 0))
  const chosen = open.filter((i) => rows[i.id].on && filled(i))
  const later = open.filter((i) => !chosen.includes(i))
  const needWh = chosen.some((i) => i.techcard)
  // bosqichning yagona ijrochisi: biriktirilgan bitta bo'lsa — o'zi, bir nechta bo'lsa — tanlangani
  const peopleOf = (st) => opList.find((o) => String(o.id) === String(st.operation))?.people || []
  const personOf = (st) => { const p = peopleOf(st); return p.length === 1 ? p[0].id : p.some((x) => x.id === st.employee) ? st.employee : '' }
  const unassigned = chosen.filter((i) => !i.techcard).flatMap((i) => rows[i.id].stages
    .filter((st) => Number(st.qty) > 0 && peopleOf(st).length > 1 && !personOf(st))
    .map((st) => `${i.product_name} — ${opList.find((o) => String(o.id) === String(st.operation))?.name}`))
  const start = async () => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.post(`/production/orders/${po.id}/start/`, {
        materials_warehouse: needWh ? mw : null, products_warehouse: needWh ? pw : null,
        items: chosen.map((i) => ({ item: i.id, qty: rows[i.id].qty, process: rows[i.id].process || null,
          stages: i.techcard ? [] : rows[i.id].stages.map((st) => ({ operation: st.operation, qty: st.qty || 0, employee: personOf(st) || null })) })),
      })
      toast(tr('Ish boshlandi: {n} ta topshiriq', { n: data.created }))
      onStarted()
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }
  const whOpts = (whs.data || []).map((x) => ({ value: x.id, label: x.name }))
  return (
    <Modal title={tr('Ishni boshlash — №{n}', { n: po.code })} onClose={onClose} wide dialog>
      {error && <div className="error">{error}</div>}
      <div className="hint" style={{ marginBottom: 10 }}>{tr("Qaysi ishdan (ПВХ, ТЕРМО …) qancha berilishini belgilang — qolgani keyin beriladi. Faqat belgilangan ishlar boshlanadi: texjarayon tanlansa, ish o'zi belgilanadi.")}</div>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th style={{ width: 34 }} /><th>{tr('Pozitsiya')}</th><th className="num">{tr('Buyurtma')}</th><th className="num">{tr('Berilgan')}</th>
            <th className="num">{tr('Qolgan')}</th><th className="num">{tr('Hozir berish')}</th><th>{tr('Texjarayon')}</th></tr></thead>
          <tbody>
            {po.items.map((i) => {
              const r = rows[i.id]
              const done = left(i) <= 0
              return [
                <tr key={i.id} className={done ? 'muted' : ''}>
                  <td><input type="checkbox" checked={!!r.on} disabled={done || !(i.techcard || r.process)} aria-label={i.product_name}
                    title={!done && !i.techcard && !r.process ? tr('Avval texjarayonni tanlang') : ''} onChange={(e) => setRow(i.id, { on: e.target.checked })} /></td>
                  <td className="bold">{i.product_name}</td>
                  <td className="num">{qty(i.qty)} {tr(i.unit)}</td>
                  <td className="num">{qty(i.started || 0)}</td>
                  <td className={'num ' + (done ? 'green' : 'bold')}>{done ? '✓' : qty(left(i))}</td>
                  <td className="num">{!done && <NumInput className="cell num" style={{ width: 90 }} value={r.qty}
                    onChange={(e) => setRow(i.id, { qty: e.target.value, stages: r.stages.map((x) => (x.qty === r.qty ? { ...x, qty: e.target.value } : x)) })} />}</td>
                  <td>{i.techcard
                    ? <span className="small">{i.techcard_name}</span>
                    : !done && (
                      <select className="cell" value={r.process} onChange={(e) => pickProcess(i, e.target.value)}>
                        <option value="">{tr('— texjarayon tanlang —')}</option>
                        {procList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                      </select>
                    )}
                    {!done && r.on && procs.data && !filled(i) && <div className="small amber">{r.stages.length || i.techcard
                      ? tr("Miqdor kiriting — hozircha berilmaydi") : tr("Bu texjarayonda bosqich yo'q — hozircha berilmaydi")}</div>}</td>
                </tr>,
                !i.techcard && r.on && !done && r.stages.length > 0 && (
                  <tr key={i.id + 's'} className="po-stage-row">
                    <td />
                    <td colSpan={6}>
                      <div className="po-stage-grid">
                        {r.stages.map((st, k) => {
                          const op = opList.find((o) => String(o.id) === String(st.operation))
                          return (
                            <div key={k} className="po-stage-cell">
                              <span className="po-stage-name">{k + 1}. {op?.name || '—'}</span>
                              <span className="po-stage-in"><NumInput className="cell num" value={st.qty}
                                onChange={(e) => setRow(i.id, { stages: r.stages.map((x, j) => (j === k ? { ...x, qty: e.target.value } : x)) })} />
                                <span className="small muted">{tr(op?.unit_display || '')}</span></span>
                              {ops.data && <StagePerson people={peopleOf(st)} value={personOf(st)} stage={op?.name || ''}
                                onChange={(v) => setRow(i.id, { stages: r.stages.map((x, j) => (j === k ? { ...x, employee: v } : x)) })} />}
                            </div>
                          )
                        })}
                      </div>
                    </td>
                  </tr>
                ),
              ]
            })}
          </tbody>
        </table>
      </div>
      {needWh && (
        <div className="start-grid" style={{ marginTop: 12 }}>
          <label>{tr('Materiallar qaysi ombordan')}<SearchSelect value={mw} onChange={(v) => setW({ ...w, materials_warehouse: v })} options={whOpts} /></label>
          <label>{tr('Tayyor mahsulot qaysi omborga')}<SearchSelect value={pw} onChange={(v) => setW({ ...w, products_warehouse: v })} options={whOpts} /></label>
        </div>
      )}
      {chosen.length > 0 && later.length > 0 && (
        <p className="hint">{tr('Keyin beriladi')}: <b>{later.map((i) => i.product_name).join(', ')}</b></p>
      )}
      {unassigned.length > 0 && <p className="small amber">{tr('Ijrochi tanlanmagan')}: <b>{unassigned.join(', ')}</b></p>}
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className="btn success" title={!chosen.length ? tr('Kamida bitta ishga texjarayon tanlang') : unassigned.length ? tr('Har bir bosqichga bitta xodimni tanlang') : ''}
          disabled={busy || !ops.data || !chosen.length || unassigned.length > 0} onClick={start}>
          <Icon name="check" size={16} /> {tr('Ishni boshlash')} {chosen.length > 0 && `(${chosen.length})`}
        </button>
      </div>
    </Modal>
  )
}

function StartModal(props) {
  const { po } = props
  // eski (bosqichli) zayavka — o'z oynasi; qolganlari — pozitsiyalarni tanlab berish
  return !po.items.length && (po.stages || []).length > 0 ? <StagesStartModal {...props} /> : <ItemsStartModal {...props} />
}

function StagesStartModal({ po, onClose, onStarted }) {
  const whs = useFetch('/warehouse/warehouses/')
  const def = whs.data?.[0]?.id || ''
  const [w, setW] = useState({ materials_warehouse: '', products_warehouse: '' })
  const mw = w.materials_warehouse || def
  const pw = w.products_warehouse || def
  const byStages = !po.items.length && (po.stages || []).length > 0
  const req = useFetch(mw && !byStages ? `/production/orders/${po.id}/requirements/` : null, { warehouse: mw })
  const short = (req.data || []).filter((r) => Number(r.shortage) > 0)
  const [busy, setBusy] = useState(false)
  const start = async () => {
    if (short.length && !await confirmDialog(tr("Material yetarli emas. Shunda ham boshlansinmi? Ombordagi qoldiq minusga ketadi."))) return
    setBusy(true)
    try {
      const { data } = await api.post(`/production/orders/${po.id}/create_jobs/`, byStages ? {} : { materials_warehouse: mw, products_warehouse: pw, allow_negative: short.length > 0 })
      toast(tr('Ish boshlandi: {n} ta topshiriq', { n: data.created }))
      onStarted()
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const whOpts = (whs.data || []).map((x) => ({ value: x.id, label: x.name }))
  if (byStages) {
    return (
      <Modal title={tr('Ishni boshlash — №{n}', { n: po.code })} onClose={onClose} wide dialog>
        <div className="muted small" style={{ marginBottom: 8 }}>
          {po.process_name && <>{tr('Texjarayon')}: <b>{po.process_name}</b> · </>}
          {po.client_order_number && <>{tr('Mijoz buyurtmasi')}: №{po.client_order_number}</>}
        </div>
        <StagesTable stages={po.stages} />
        <div className="hint" style={{ marginTop: 8 }}>{tr("Boshlansa, bosqichlar buyurtma raqami bilan bo'limlarga (Bo'lim ekrani) tushadi.")}</div>
        <div className="form-actions">
          <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
          <button className="btn success" disabled={busy} onClick={start}><Icon name="check" size={16} /> {tr('Ishni boshlash')}</button>
        </div>
      </Modal>
    )
  }
  return (
    <Modal title={tr('Ishni boshlash — №{n}', { n: po.code })} onClose={onClose} wide dialog>
      <div className="start-grid">
        <div>
          <div className="muted small">{tr('Mahsulotlar')}</div>
          {po.items.map((i) => <div key={i.id} className="bold">{i.product_name} × {qty(i.qty)} {tr(i.unit)}</div>)}
          {po.client_order_number && <div className="small muted" style={{ marginTop: 6 }}>{tr('Mijoz buyurtmasi')}: №{po.client_order_number}</div>}
        </div>
        <label>{tr('Materiallar qaysi ombordan')}<SearchSelect value={mw} onChange={(v) => setW({ ...w, materials_warehouse: v })} options={whOpts} /></label>
        <label>{tr('Tayyor mahsulot qaysi omborga')}<SearchSelect value={pw} onChange={(v) => setW({ ...w, products_warehouse: v })} options={whOpts} /></label>
      </div>
      <h3 style={{ margin: '14px 0 8px' }}>{tr('Material ehtiyoji')}</h3>
      {!req.data ? <Loading error={req.error} /> : (
        <div className="table-wrap" style={{ maxHeight: 320, overflow: 'auto' }}>
          <table className="t compact">
            <thead><tr><th>{tr('Material')}</th><th className="num">{tr('Kerak')}</th><th className="num">{tr('Omborda')}</th><th className="num">{tr('Yetishmaydi')}</th></tr></thead>
            <tbody>
              {req.data.map((r) => (
                <tr key={r.material} className={Number(r.shortage) > 0 ? 'row-danger' : ''}>
                  <td>{r.name}</td><td className="num">{qty(r.need)} {tr(r.unit)}</td><td className="num">{qty(r.available)}</td>
                  <td className={'num ' + (Number(r.shortage) > 0 ? 'red bold' : 'green')}>{Number(r.shortage) > 0 ? qty(r.shortage) : '✓'}</td>
                </tr>
              ))}
              {!req.data.length && <tr><td colSpan={4} className="empty">{tr("Texkartalarda material yo'q")}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      {short.length > 0
        ? <div className="warn-box"><Icon name="filter" size={16} /> {tr('{n} ta material yetishmaydi. Boshlasangiz, ombordagi qoldiq minusga ketadi.', { n: short.length })}</div>
        : req.data && <div className="ok-box">✓ {tr("Barcha materiallar yetarli")}</div>}
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className={'btn ' + (short.length ? 'danger' : 'success')} disabled={busy || !pw || !req.data} onClick={start}>
          <Icon name="check" size={16} /> {short.length ? tr('Shunda ham boshlash') : tr('Ishni boshlash')}
        </button>
      </div>
    </Modal>
  )
}

function StagesTable({ stages, job }) {
  return (
    <div className="table-wrap">
      <table className="t compact">
        <thead><tr><th>№</th><th>{tr('Bosqich')}</th><th>{tr("Bo'lim")}</th><th>{tr('Xodim')}</th><th className="num">{tr('Reja')}</th>{job && <th className="num">{tr('Bajarildi')}</th>}</tr></thead>
        <tbody>
          {stages.map((s, i) => {
            const t = job?.stages?.[i]
            return (
              <tr key={s.id}>
                <td className="muted">{i + 1}</td><td className="bold">{s.operation_name}</td><td className="small">{s.department || '—'}</td>
                <td className="small">{s.employee || <span className="red">{tr('biriktirilmagan')}</span>}</td>
                <td className="num">{qty(s.qty)} {tr(s.unit)}</td>
                {job && <td className={'num' + (t?.status === 'done' ? ' green' : '')}>{t ? `${qty(t.done_qty)} ${tr(s.unit)}` : '—'}</td>}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/* ------------------------------------------------------------ tarix */
export function HistoryList({ entity, id }) {
  const { data } = useFetch(id ? '/core/audit/' : null, { entity, entity_id: id })
  if (!data?.length) return <div className="muted small">{tr("Tarix yo'q")}</div>
  return (
    <ul className="history">
      {data.map((h) => (
        <li key={h.id}>
          <span className="h-time">{new Date(h.created_at).toLocaleString()}</span>
          <b>{h.user_name || '—'}</b> · <Badge kind={h.action === 'delete' ? 'cancelled' : h.action === 'create' ? 'ok' : 'confirmed'}>{tr(h.action_display)}</Badge>
          {Object.keys(h.changes || {}).length > 0 && (
            <div className="h-changes">{Object.entries(h.changes).map(([k, [a, b]]) => <div key={k}>{tr(k)}: <s>{String(a ?? '—')}</s> → <b>{String(b ?? '—')}</b></div>)}</div>
          )}
        </li>
      ))}
    </ul>
  )
}

/* ------------------------------------------------------------ karta */
function ProdOrderCard({ id, autoStart, onClose, onChanged }) {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const { data: po, error } = useFetch(`/production/orders/${id}/`, { stamp })
  const jobs = useFetch('/production/jobs/', { production_order: id, stamp })
  const [edit, setEdit] = useState(false)
  const [start, setStart] = useState(!!autoStart)
  const [openJob, setOpenJob] = useState(null)
  const [link, setLink] = useState(false)
  if (!po) return <DocPage onClose={onClose} toolbar={<button className="btn" onClick={onClose}>{tr('Yopish')}</button>}><Loading error={error} /></DocPage>
  const refresh = () => { setStamp((s) => s + 1); onChanged() }
  const editable = canEdit(user, 'production.orders')
  const canStart = canEdit(user, 'production.start')
  const started = (jobs.data || []).some((j) => j.status !== 'cancelled')
  const hasLeft = po.items.some((i) => Number(i.remaining ?? i.qty) > 0)
  const cancel = async () => {
    if (!await confirmDialog(tr('Buyurtma bekor qilinsinmi?'))) return
    try { await api.post(`/production/orders/${id}/cancel/`); refresh() } catch (e) { toast(errorText(e), true) }
  }
  const remove = async () => {
    if (!await confirmDialog(tr("Buyurtma o'chirilsinmi? Boshlanmagan topshiriqlar ham o'chiriladi."))) return
    try { await api.delete(`/production/orders/${id}/`); toast(tr("O'chirildi")); onChanged(); onClose() } catch (e) { toast(errorText(e), true) }
  }
  return (
    <DocPage onClose={onClose} toolbar={<>
      {canStart && !['done', 'cancelled'].includes(po.status) && (po.items.length ? hasLeft : !started) && (
        <button className="btn success" onClick={() => setStart(true)}><Icon name="check" size={16} /> {started ? tr('Qolganini berish') : tr('Ishni boshlash')}</button>
      )}
      {editable && !['done', 'cancelled'].includes(po.status) && po.items.length > 0 && !started && jobs.data && !(po.manual_number && po.client_order) && (po.manual_number || po.items.every((i) => i.techcard)) && (
        <button className="btn" onClick={() => setEdit(true)}><Icon name="edit" size={16} /> {tr('Tahrirlash')}</button>
      )}
      {po.manual_number && !po.client_order && po.status !== 'cancelled' && canEdit(user, 'production.link') && (
        <button className="btn" onClick={() => setLink(true)}>{tr("Buyurtmaga bog'lash")}</button>
      )}
      <button className="btn" onClick={onClose}>{tr('Yopish')}</button>
      <span className="grow" />
      {editable && !['done', 'cancelled'].includes(po.status) && <button className="btn" onClick={cancel}>{tr('Bekor qilish')}</button>}
      {canDelete(user, 'production.orders') && <button className="icon-act danger" title={tr("O'chirish")} onClick={remove}><Icon name="delete" size={18} /></button>}
    </>}>
      <DocTitle label={po.manual_number ? 'Topshiriq' : 'Ishlab chiqarish buyurtmasi'} number={po.code} date={po.date} time={po.time}>
        <Badge kind={BADGE[po.status]}>{tr(po.status_display)}</Badge>
        {po.client_name && <span className="small">{tr('Mijoz')}: <b>{po.client_name}</b></span>}
        {po.client_order && <Link to={`/orders/${po.client_order}`} className="small">{tr('Mijoz buyurtmasi')} №{po.client_order_number}</Link>}
        {po.plan_date && <span className="muted small">{tr('Tayyor bo\'lishi')}: {date(po.plan_date)}</span>}
      </DocTitle>

      {(po.stages || []).length > 0 && (() => {
        const job = (jobs.data || []).find((j) => j.status !== 'cancelled')
        return (
          <div className="card po-item" style={{ marginBottom: 12 }}>
            <div className="po-item-head">
              <div><div className="bold">{po.process_name || tr('Bosqichlar')}</div><div className="muted small">{tr("Mahsulotsiz buyurtma — texjarayon bo'yicha")}</div></div>
              {job && <button className="link-btn small" disabled={!can(user, 'production.jobs')} onClick={() => setOpenJob(job.id)}>{tr('Topshiriq')} №{job.number}</button>}
            </div>
            <StagesTable stages={po.stages} job={job} />
            {job ? <div className="po-item-foot"><Progress value={job.progress} /></div> : <div className="muted small" style={{ marginTop: 6 }}>{tr("Ish hali boshlanmagan")}</div>}
          </div>
        )
      })()}
      <div className="po-items">
        {po.items.map((i) => {
          const itemJobs = (jobs.data || []).filter((j) => j.status !== 'cancelled' && (j.po_item === i.id || (!j.po_item && i.techcard && j.techcard === i.techcard)))
          return (
            <div key={i.id} className="card po-item">
              <div className="po-item-head">
                <div><div className="bold">{i.product_name}</div>
                  <div className="muted small">{i.techcard_name || tr("texjarayon ish boshlanganda tanlanadi")}</div></div>
                <div className="num">
                  <div><b>{qty(i.produced)}</b> / {qty(i.qty)} {tr(i.unit)}</div>
                  <div className="small muted">{tr('berilgan')} {qty(i.started || 0)} · {Number(i.remaining) > 0 ? <span className="bold" style={{ color: 'var(--primary)' }}>{tr('qolgan')} {qty(i.remaining)}</span> : <span className="green">{tr("to'liq berilgan")}</span>}</div>
                </div>
              </div>
              {!itemJobs.length && <div className="muted small">{tr("Ish hali boshlanmagan")}</div>}
              {itemJobs.map((job) => {
                const cur = job.stages?.find((s) => s.status !== 'done')
                return (
                <div key={job.id} className="po-job">
                  <div className="stage-flow">
                    {job.stages.map((s) => (
                      <div key={s.id} className={'stage-chip ' + s.status + (cur?.id === s.id ? ' current' : '')} title={`${s.department}: ${qty(s.done_qty)} / ${qty(s.plan_qty)}`}>
                        <span>{s.status === 'done' ? '✓' : cur?.id === s.id ? '●' : '○'}</span> {s.department}
                        <small>{qty(s.done_qty)}/{qty(s.plan_qty)}</small>
                      </div>
                    ))}
                  </div>
                  <div className="po-item-foot">
                    <Progress value={job.progress} />
                    <span className="small muted">{qty(job.qty)} {tr(i.unit)} · {cur ? tr('Hozir: {d}', { d: cur.department }) : tr('Tayyor')}</span>
                    <button className="link-btn small" disabled={!can(user, 'production.jobs')} onClick={() => setOpenJob(job.id)}>{tr('Topshiriq')} №{job.number}</button>
                  </div>
                </div>
                )
              })}
            </div>
          )
        })}
      </div>

      {po.note && <p className="hint">{po.note}</p>}
      {po.manual_number && can(user, 'production.files') && <div style={{ marginTop: 14 }}><OrderFiles base={`/production/orders/${po.id}`} rights={rightsOf(user, 'production.files')} /></div>}
      {po.manual_number && can(user, 'production.cost') && <TaskCost id={po.id} stamp={stamp} />}
      {can(user, 'production.history') && <div className="card" style={{ marginTop: 14 }}>
        <h3 style={{ marginBottom: 8 }}>{tr('Tarix')}</h3>
        <HistoryList entity="production_order" id={po.id} key={stamp} />
      </div>}

      {edit && po.manual_number && <ManualTaskForm item={po} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); refresh(); toast(tr('Saqlandi')) }} />}
      {edit && !po.manual_number && <ProdOrderForm item={po} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); refresh(); toast(tr('Saqlandi')) }} />}
      {start && canStart && ['new', 'in_progress'].includes(po.status) && hasLeft && <StartModal po={po} onClose={() => setStart(false)} onStarted={() => { setStart(false); refresh() }} />}
      {link && <LinkOrderModal po={po} onClose={() => setLink(false)} onLinked={() => { setLink(false); refresh() }} />}
      {openJob && <JobCard id={openJob} onClose={() => setOpenJob(null)} onChanged={refresh} />}
    </DocPage>
  )
}

/* ------------------------------------------------------------ ro'yxat */
export function ProdOrdersTab() {
  const [params, setParams] = useSearchParams()
  const [stamp, setStamp] = useState(0)
  const [status, setStatus] = useState('')
  const { user } = useAuth()
  const [search, setSearch] = useState('')
  const [kind, setKind] = useState('')
  const [manual, setManual] = useState(false)
  const { data, error } = useFetch('/production/orders/', { status: status || undefined, stamp })
  const rows = useMemo(() => {
    const n = search.trim().toLowerCase()
    return (data || []).filter((po) => !kind || (kind === 'manual') === !!po.manual_number)
      .filter((po) => !n || po.code.toLowerCase().includes(n) || String(po.client_order_number || '').includes(n) || (po.client_name || '').toLowerCase().includes(n) || po.items.some((i) => i.product_name.toLowerCase().includes(n)) || (po.process_name || '').toLowerCase().includes(n))
  }, [data, search, kind])
  const { rows: pageRows, pager } = usePager(rows, 50, status + search + kind)
  const open = params.get('po')
  const setOpen = (v, start) => { const p = new URLSearchParams(params); if (v) p.set('po', v); else p.delete('po'); if (start) p.set('start', '1'); else p.delete('start'); setParams(p) }
  return (
    <>
      <div className="page-head">
        <h2 style={{ margin: 0 }}>{tr('Ishlab chiqarish buyurtmalari')}</h2>
        <span className="grow" />
        {canCreate(user, 'production.orders') && <button className="btn primary" onClick={() => setManual(true)}><Icon name="plus" size={16} /> {tr('Topshiriq')}</button>}
        <select className="chip" value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">{tr('Turi: hammasi')}</option>
          <option value="order">{tr('Buyurtmadan')}</option>
          <option value="manual">{tr("Qo'lda (T-…)")}</option>
        </select>
        <select className="chip" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{tr('Holat: hammasi')}</option>
          {STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <div className="psearch" style={{ maxWidth: 280, minWidth: 200 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={tr('Raqam yoki mahsulot')} value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      </div>
      {!data ? <Loading error={error} /> : (
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>№</th><th>{tr('Sana')}</th><th>{tr('Mahsulotlar')}</th><th>{tr('Mijoz buyurtmasi')}</th><th>{tr('Tayyor bo\'lishi')}</th><th className="num">{tr('Topshiriqlar')}</th><th>{tr('Holat')}</th></tr></thead>
            <tbody>
              {pageRows.map((po) => (
                <tr key={po.id} className="clickable" onClick={() => setOpen(String(po.id))}>
                  <td><span className="link-like">{po.code}</span></td><td className="dt-cell">{dateTime(po.date, po.time || po.created_at)}</td>
                  <td>{po.items.length ? po.items.map((i) => `${i.product_name} = ${qty(i.qty)} ${tr(i.unit || '')}`).join(' · ') : <>{po.process_name || tr('Texjarayon')} <span className="small muted">({(po.stages || []).length} {tr('bosqich')})</span></>}</td>
                  <td>{po.client_order_number ? `№${po.client_order_number}` : po.manual_number ? <span className="muted">{po.client_name || tr("qo'lda")}</span> : '—'}</td>
                  <td>{date(po.plan_date)}</td><td className="num">{po.jobs_count}</td>
                  <td><Badge kind={BADGE[po.status]}>{tr(po.status_display)}</Badge></td>
                </tr>
              ))}
              {!rows.length && <tr><td colSpan={7} className="empty">{tr("Buyurtmalar yo'q")}</td></tr>}
            </tbody>
          </table>
          {pager}
        </div>
      )}

      {manual && <ManualTaskForm onClose={() => setManual(false)} onSaved={(po) => { setManual(false); setStamp((s) => s + 1); toast(tr('Topshiriq {n} yaratildi', { n: po.code })); setOpen(String(po.id), true) }} />}
      {open && open !== 'new' && <ProdOrderCard key={open} id={open} autoStart={params.get('start') === '1'} onClose={() => setOpen(null)} onChanged={() => setStamp((s) => s + 1)} />}
    </>
  )
}
