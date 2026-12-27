import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, useAuth } from '../../auth'
import { Drawer } from '../../components/EntityForm'
import { Badge, Field, Loading, Modal, Progress, Stat, toast, useFetch } from '../../components/ui'
import { date, dateTime, monthStartISO, money, num, qty, todayISO } from '../../format'
import { t as tr } from '../../i18n'
import Icon, { IconBtn } from '../../components/Icon'
import { SearchSelect, useDebounced, useLocalTable, usePager } from '../../components/Controls'
import { confirmDialog } from '../../components/Confirm'
import ManualTaskForm from './ManualTask'
import WageHint from './WageHint'
import ExtraMaterials, { extraPayload } from './ExtraMaterials'
import { DateInput, NumInput, DateTimeInput } from '../../components/Inputs'

const JOB_STATUSES = [['new', tr("Yangi")], ['in_progress', tr("Jarayonda")], ['done', tr("Bajarildi")], ['cancelled', tr("Bekor qilindi")]]
const JOB_BADGE = { new: 'new', in_progress: 'in_production', done: 'done', cancelled: 'cancelled' }

/* ------------------------------------------------------------ bosqichni bajarish */
export function CompleteStageModal({ task, onClose, onSaved }) {
  const { user } = useAuth()
  const emps = useFetch('/hr/employees/', { is_active: true })
  const assigned = task.assigned || []
  const pool = assigned.length ? assigned.map((x) => ({ id: x.id, full_name: x.name })) : (emps.data?.results || emps.data || [])
  const [v, setV] = useState({ qty: String(Number(task.remaining ?? (task.plan_qty - task.done_qty))), defect_qty: '0', employee: assigned.length === 1 ? String(assigned[0].id) : '', date: todayISO(), note: '' })
  const [extra, setExtra] = useState([])
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const remaining = Number(task.remaining ?? (task.plan_qty - task.done_qty))
  const over = Number(v.qty) > remaining
  const submit = async (e) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    try {
      await api.post(`/production/tasks/${task.id}/complete/`, { ...v, employee: v.employee || undefined, extra_materials: extraPayload(extra) })
      onSaved()
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  return (
    <Modal title={`${tr('Bosqichni bajarish')}: ${task.operation_name || task.operation}`} onClose={onClose} dialog wide>
      {error && <div className="error">{error}</div>}
      <p className="muted" style={{ marginTop: 0 }}>{tr('Reja')}: {qty(task.plan_qty)} · {tr('Bajarilgan')}: {qty(task.done_qty)} · {tr('Qolgan')}: <b>{qty(remaining)}</b> {task.unit}</p>
      <form className="form" onSubmit={submit}>
        <Field label={`${tr('Bajarildi')}, ${task.unit || ''}`}>
          <div className="qty-quick">
            <NumInput step="any" min="0" value={v.qty} onChange={(e) => setV({ ...v, qty: e.target.value })} required autoFocus />
            {remaining > 0 && String(Number(v.qty)) !== String(remaining) && <button type="button" className="btn small ghost" onClick={() => setV({ ...v, qty: String(remaining) })}>{tr('Qolganini')} ({qty(remaining)})</button>}
          </div>
          {over && <div className="small red">{tr("Qolgandan ko'p — {n} {u}", { n: qty(remaining), u: task.unit || '' })}</div>}
        </Field>
        <Field label={tr("Brak")}><NumInput step="any" min="0" value={v.defect_qty} onChange={(e) => setV({ ...v, defect_qty: e.target.value })} /></Field>
        <Field label={tr("Ijrochi (ishbay haq hisoblanadi)")}>
          <select value={v.employee} required={assigned.length > 1} disabled={!!task.executor}
            title={task.executor ? tr("Ish boshlanganda tanlangan. Almashtirish: topshiriq → Tahrirlash") : ''} onChange={(e) => setV({ ...v, employee: e.target.value })}>
            <option value="">{assigned.length ? tr('— bajaruvchini tanlang —') : tr("— men —")}</option>
            {pool.map((x) => <option key={x.id} value={x.id}>{x.full_name}{x.department_name ? ` · ${x.department_name}` : ''}</option>)}
          </select>
        </Field>
        <Field label={tr("Sana")}><DateTimeInput date={v.date} time={v.time} onChange={(date, time) => setV((x) => ({ ...x, date, time }))} /></Field>
        <Field label={tr("Izoh")} full><input value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} /></Field>
        {task.piece_rate !== undefined && <div className="full"><WageHint rate={task.piece_rate} amount={v.qty} unit={task.unit}
          name={pool.find((x) => String(x.id) === String(v.employee))?.full_name || (!assigned.length && user.employee?.full_name)} /></div>}
        {canEdit(user, 'production.extra') && <div className="full"><ExtraMaterials value={extra} onChange={setExtra} /></div>}
        <p className="hint full" style={{ margin: 0 }}>{tr("Bajarilganda: shu bosqich materiallari ombordan chiqim qilinadi; oxirgi bosqichda tayyor mahsulot omborga kirim qilinadi.")}</p>
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{tr("Bekor")}</button>
          <button className="btn primary" disabled={busy || !(Number(v.qty) > 0) || over}>{busy ? tr('Saqlanmoqda…') : tr("Bajarildi")}</button>
        </div>
      </form>
    </Modal>
  )
}

/* ------------------------------------------------------------ topshiriq yaratish */
function JobEditModal({ job, tasks, onClose, onSaved }) {
  const [v, setV] = useState({ plan_start: job.plan_start || '', plan_end: job.plan_end || '', note: job.note || '' })
  const [rows, setRows] = useState(() => [...tasks].sort((a, b) => a.position - b.position || a.id - b.id)
    .map((t) => ({ id: t.id, name: t.operation_name, dep: t.department_name, unit: t.unit, done: t.done_qty, plan_qty: cleanQty(t.plan_qty), deadline: t.deadline || '',
      executor: t.executor, employee: t.executor || '', finished: t.status === 'done',
      people: [...(t.people || []), ...(t.assigned || []).filter((a) => a.id === t.executor && !(t.people || []).some((p) => p.id === a.id))] })))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const save = async () => {
    setBusy(true); setError(null)
    try {
      await api.post(`/production/jobs/${job.id}/edit/`, { ...v, plan_start: v.plan_start || null, plan_end: v.plan_end || null,
        stages: rows.map((r) => ({ id: r.id, plan_qty: r.plan_qty, deadline: r.deadline || null,
          ...(r.employee && String(r.employee) !== String(r.executor) ? { employee: r.employee } : {}) })) })
      onSaved()
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }
  return (
    <Modal title={tr('Topshiriq №{n} — tahrirlash', { n: job.number })} onClose={onClose} dialog wide>
      {error && <div className="error">{error}</div>}
      <div className="form">
        <Field label={tr('Boshlash (reja)')}><DateInput value={v.plan_start} onChange={(e) => setV({ ...v, plan_start: e.target.value })} /></Field>
        <Field label={tr('Tugatish (reja)')}><DateInput value={v.plan_end} onChange={(e) => setV({ ...v, plan_end: e.target.value })} /></Field>
        <Field label={tr('Izoh (ishchilarga)')} full><input value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} /></Field>
      </div>
      <div className="table-wrap" style={{ marginTop: 10 }}>
        <table className="t">
          <thead><tr><th>#</th><th>{tr('Bosqich')}</th><th title={tr("Almashtirilsa, keyingi bajarilgan ish haqi yangi ijrochiga yoziladi")}>{tr('Ijrochi')}</th><th className="num">{tr('Bajarildi')}</th><th className="num">{tr('Reja')}</th><th>{tr('Muddat')}</th></tr></thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={r.id}>
                <td className="muted">{i + 1}</td><td className="bold">{r.name}</td>
                <td><select className="cell" style={{ minWidth: 140 }} aria-label={`${r.name}: ${tr('Ijrochi')}`} value={r.employee} disabled={r.finished || !r.people.length}
                  onChange={(e) => setRows(rows.map((x) => (x.id === r.id ? { ...x, employee: e.target.value } : x)))}>
                  {!r.executor && <option value="">{tr('— tanlanmagan —')}</option>}
                  {r.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select></td>
                <td className="num muted">{qty(r.done)} {tr(r.unit)}</td>
                <td className="num"><NumInput className="cell num" style={{ width: 100 }} value={r.plan_qty} onChange={(e) => setRows(rows.map((x) => (x.id === r.id ? { ...x, plan_qty: e.target.value } : x)))} /></td>
                <td><DateInput value={r.deadline} onChange={(e) => setRows(rows.map((x) => (x.id === r.id ? { ...x, deadline: e.target.value } : x)))} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className="btn primary" disabled={busy} onClick={save}>{busy ? tr('Saqlanmoqda…') : tr('Saqlash')}</button>
      </div>
    </Modal>
  )
}
const cleanQty = (x) => String(Number(x || 0))

/* Topshiriqlar ro'yxati qatori (buyurtma ichida — "child": ish nomi bilan) */
// guruh (bitta buyurtmaning ishlari) holati — ro'yxatdagi kabi
function groupStatus(jobs) {
  const act = jobs.filter((j) => j.status !== 'cancelled')
  const base = act.length ? act : jobs
  return base.every((j) => j.status === 'done') ? 'done' : base.some((j) => ['in_progress', 'done'].includes(j.status)) ? 'in_progress' : base.every((j) => j.status === 'cancelled') ? 'cancelled' : 'new'
}
// ustun sarlavhasida saralash va filtr (guruhlar bo'yicha)
const JOB_COLS = {
  number: { get: (g) => g.code || g.jobs[0].number }, date: { get: (g) => g.jobs[0].date, type: 'date' },
  title: { get: (g) => [g.title, g.client, ...g.jobs.map((j) => `${j.work_name || ''} ${j.title || ''}`)].join(' ') },
  plan: { get: (g) => g.jobs.reduce((a, j) => a + Number(j.qty || 0), 0), type: 'number' },
  progress: { get: (g) => g.jobs.reduce((a, j) => a + j.progress, 0) / g.jobs.length * 100, type: 'number' },
  end: { get: (g) => g.jobs.map((j) => j.plan_end).filter(Boolean).sort().pop() || '', type: 'date' },
  status: { get: (g) => groupStatus(g.jobs), type: 'select', options: JOB_STATUSES.map(([value, label]) => ({ value, label })) },
}

function JobRow({ j, onOpen, child }) {
  return (
    <tr className={'clickable' + (child ? ' job-child' : '')} onClick={() => onOpen(j.id)}>
      <td className="bold">{child ? <span className="muted small">№{j.number}</span> : j.number}</td>
      <td className="dt-cell">{dateTime(j.date, j.time)}</td>
      <td>{child ? <b>{j.work_name || j.title}</b> : j.title}{!child && !j.manual_code && j.production_order_number && <div className="small muted">{tr('Ishlab chiqarish buyurtmasi №{n}', { n: j.production_order_number })}</div>}</td>
      <td className="num">{qty(j.qty)} {j.product_unit}</td>
      <td style={{ minWidth: 200 }}>
        <div style={{ display: 'flex', gap: 3 }}>
          {j.stages.map((s) => (
            <span key={s.id} title={`${s.operation}: ${qty(s.done_qty)}/${qty(s.plan_qty)}`}
              style={{ flex: 1, height: 8, borderRadius: 4, background: s.status === 'done' ? '#12a05c' : s.progress > 0 ? 'var(--primary)' : 'var(--surface-3)' }} />
          ))}
        </div>
        <div className="small muted">{Math.round(j.progress * 100)}%{child && (() => { const c = j.stages.find((s) => s.status !== 'done'); return c ? ` · ${tr('hozir')}: ${c.operation}` : '' })()}</div>
      </td>
      <td className={j.plan_end && j.plan_end < todayISO() && !['done', 'cancelled'].includes(j.status) ? 'red' : ''}>{date(j.plan_end)}</td>
      <td><Badge kind={JOB_BADGE[j.status]}>{j.status_display}</Badge></td>
    </tr>
  )
}

/* ------------------------------------------------------------ topshiriq kartasi */
export function JobCard({ id, onClose, onChanged }) {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const { data: j, error } = useFetch(`/production/jobs/${id}/`, { stamp })
  const tasks = useFetch('/production/tasks/', { job: id, stamp })
  const mats = useFetch(`/production/jobs/${id}/materials/`, { stamp })
  const [complete, setComplete] = useState(null)
  const [editing, setEditing] = useState(false)
  if (!j) return <Drawer onClose={onClose}><Loading error={error} /></Drawer>
  const refresh = () => { setStamp((s) => s + 1); onChanged?.() }
  const cancel = async () => {
    if (!await confirmDialog('Topshiriq bekor qilinsinmi?')) return
    try { await api.post(`/production/jobs/${id}/cancel/`); toast('Bekor qilindi'); refresh() } catch (e) { toast(errorText(e), true) }
  }
  const editable = canEdit(user, 'production.jobs')
  const canWork = canEdit(user, 'production.board')
  const removable = canDelete(user, 'production.jobs')
  const remove = async () => {
    if (!await confirmDialog(tr("Topshiriq №{n} o'chirilsinmi? Zayavkadan berilgan bo'lsa, miqdori zayavkada yana «qolgan»ga qaytadi.", { n: j.number }))) return
    try { await api.delete(`/production/jobs/${id}/`); toast(tr("O'chirildi")); onChanged?.(); onClose() } catch (e) { toast(errorText(e), true) }
  }
  return (
    <Drawer onClose={onClose}>
      <div className="page-head">
        <div>
          <h1>Topshiriq №{j.number}</h1>
          <div className="page-sub">{j.title}{j.techcard_name ? ` · texkarta: ${j.techcard_name}` : ''}</div>
        </div>
        <Badge kind={JOB_BADGE[j.status]}>{j.status_display}</Badge>
        <span className="grow" />
        {editable && !['done', 'cancelled'].includes(j.status) && <button className="btn" onClick={() => setEditing(true)}><Icon name="edit" size={16} /> {tr('Tahrirlash')}</button>}
        {editable && ['new', 'in_progress'].includes(j.status) && <button className="btn" onClick={cancel}>{tr("Bekor qilish")}</button>}
        {removable && <button className="icon-act danger" title={tr("O'chirish")} onClick={remove}><Icon name="delete" size={18} /></button>}
        <button className="btn" onClick={onClose}><Icon name="back" size={16} /> {tr("Orqaga")}</button>
      </div>
      <div className="stats">
        <Stat label={tr("Reja")} value={`${qty(j.qty)} ${j.product_unit}`} sub={j.plan_end ? `Muddat: ${date(j.plan_end)}` : null} />
        {j.techcard && <Stat label={tr("Ishlab chiqarildi")} value={`${qty(j.produced_qty)} ${j.product_unit}`} valueClass="green" sub={j.products_warehouse_name ? `→ ${j.products_warehouse_name}` : null} />}
        {j.techcard && Number(j.produced_qty) > 0 && <Stat label={tr("Haqiqiy tannarx")} value={num(Number(j.capitalized) / Number(j.produced_qty), 2)} sub={tr('jami {n}', { n: num(j.capitalized) })} />}
        <Stat label={tr("Bajarilish")} value={`${Math.round(j.progress * 100)}%`} />
      </div>
      {j.order && <div className="card" style={{ marginBottom: 12 }}>{tr("Mijoz buyurtmasi:")} <Link to={`/orders/${j.order}`}>№{j.order_number}</Link>
        {j.process_name && <> · {tr('texjarayon')}: <b>{j.process_name}</b></>}
        {j.note && <div className="small muted">{j.note}</div>}
        {(j.order_files || []).length > 0 && <div className="small" style={{ marginTop: 6 }}>{j.order_files.map((f) => <a key={f.id} href={f.url} target="_blank" rel="noreferrer" style={{ marginRight: 10 }}>📎 {f.name}</a>)}</div>}
      </div>}
      {!j.order && j.manual_code && <div className="card" style={{ marginBottom: 12 }}>{tr("Qo'lda topshiriq")}: <b>{j.manual_code}</b>{j.client_name && <> · {j.client_name}</>}
        {j.process_name && <> · {tr('texjarayon')}: <b>{j.process_name}</b></>}
        {(j.order_files || []).length > 0 && <div className="small" style={{ marginTop: 6 }}>{j.order_files.map((f) => <a key={f.id} href={f.url} target="_blank" rel="noreferrer" style={{ marginRight: 10 }}>📎 {f.name}</a>)}</div>}
      </div>}
      <h2>{tr("Bosqichlar")}</h2>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>#</th><th>{tr("Bosqich")}</th><th>{tr('Ijrochi')}</th><th className="num">{tr("Reja")}</th><th className="num">{tr("Bajarildi")}</th><th className="num">{tr("Brak")}</th><th style={{ width: 160 }}>{tr("Holat")}</th><th /></tr></thead>
          <tbody>
            {(tasks.data || []).sort((a, b) => a.position - b.position).map((t, i) => (
              <tr key={t.id}>
                <td className="muted">{i + 1}</td>
                <td className="bold">{t.operation_name}</td>
                <td>{(t.assigned || []).map((a) => a.name).join(', ') || <span className="muted">—</span>}</td>
                <td className="num">{qty(t.plan_qty)} {t.unit}</td>
                <td className="num">{qty(t.done_qty)}</td>
                <td className="num">{Number(t.defect_qty) ? qty(t.defect_qty) : '—'}</td>
                <td><Badge kind={t.status}>{t.status_display}</Badge><Progress value={t.progress} /></td>
                <td className="num">{canWork && t.status !== 'done' && j.status !== 'cancelled' && <button className="btn small primary" onClick={() => setComplete(t)}>{tr("Bajarish")}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2 style={{ marginTop: 18 }}>{tr("Materiallar")}</h2>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{tr("Material")}</th><th className="num">{tr("Me'yor")}</th><th className="num">{tr("Sarflandi")}</th><th className="num">{tr("Qoldi")}</th><th className="num">{tr("Omborda")}</th><th className="num">{tr("Yetishmaydi")}</th></tr></thead>
          <tbody>
            {(mats.data || []).map((m) => (
              <tr key={m.material_id}>
                <td>{m.material}</td>
                <td className="num">{qty(m.need)} {m.unit}</td>
                <td className="num">{qty(m.spent)}</td>
                <td className="num">{qty(m.remaining)}</td>
                <td className="num">{qty(m.available)}</td>
                <td className={'num ' + (Number(m.shortage) > 0 ? 'red bold' : 'green')}>{Number(m.shortage) > 0 ? qty(m.shortage) : tr('Yetarli')}</td>
              </tr>
            ))}
            {mats.data && !mats.data.length && <tr><td colSpan={6} className="empty">{tr("Materiallar yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      {complete && <CompleteStageModal task={complete} onClose={() => setComplete(null)} onSaved={() => { setComplete(null); refresh(); toast('Bosqich bajarildi') }} />}
      {editing && <JobEditModal job={j} tasks={tasks.data?.results || tasks.data || []} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); refresh(); toast(tr('Saqlandi')) }} />}
    </Drawer>
  )
}

/* ------------------------------------------------------------ ro'yxat */
export function JobsTab({ onManual }) {
  const { user } = useAuth()
  const [manual, setManual] = useState(false)
  const [stamp, setStamp] = useState(0)
  const [f, setF] = useState({ search: '', status: '', kind: '' })
  const search = useDebounced(f.search)
  const params = useMemo(() => Object.fromEntries(Object.entries({ ...f, search, stamp }).filter(([, v]) => v !== '')), [f, search, stamp])
  const { data, error } = useFetch('/production/jobs/', params)
  const [sp, setSp] = useSearchParams()
  const [open, setOpen] = useState(() => Number(sp.get('job')) || null)   // havoladan: /production?tab=jobs&job=5
  const closeJob = () => {
    setOpen(null)
    if (sp.get('job')) { const p = new URLSearchParams(sp); p.delete('job'); setSp(p, { replace: true }) }
  }
  const [exp, setExp] = useState({})
  const rows = data || []
  // bitta buyurtma — bitta qator; ichida har bir ish (ПВХ, ТЕРМО…)
  const groups = []
  const byOrder = {}
  for (const j of rows) {
    const key = j.order ? 'o' + j.order : j.manual_code ? 'm' + j.production_order : null   // m — qo'lda (T-…)
    if (!key) { groups.push({ key: 'j' + j.id, jobs: [j] }); continue }
    if (!byOrder[key]) {
      byOrder[key] = { key, code: j.order ? j.order_number : j.manual_code, title: j.order ? tr('Buyurtma №{n}', { n: j.order_number }) + (j.manual_code ? ` (${j.manual_code})` : '') : j.manual_code, client: j.client_name, jobs: [] }
      groups.push(byOrder[key])
    }
    byOrder[key].jobs.push(j)
  }
  const tb = useLocalTable(groups, JOB_COLS)
  const { rows: pageGroups, pager } = usePager(tb.rows, 50, f.status + f.kind + search + tb.rows.length)
  return (
    <>
      <div className="stats">
        <Stat label={tr("Faol topshiriqlar")} value={rows.filter((j) => ['new', 'in_progress'].includes(j.status)).length} />
        <Stat label={tr("Muddati o'tgan")} value={rows.filter((j) => j.plan_end && j.plan_end < todayISO() && !['done', 'cancelled'].includes(j.status)).length} valueClass="red" />
        <Stat label={tr('Bajarilgan topshiriqlar')} value={rows.filter((j) => j.status === 'done').length} valueClass="green" />
      </div>
      <div className="table-wrap">
        <div className="table-toolbar filters">
          {canCreate(user, 'production.orders') && <button className="btn primary small" onClick={() => setManual(true)}><Icon name="plus" size={15} /> {tr('Topshiriq')}</button>}
          <input placeholder={tr("Raqam (3215, T-1) yoki mijoz…")} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
          <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
            <option value="">{tr("Holat: hammasi")}</option>
            <option value="new,in_progress">{tr("Faollar")}</option>
            {JOB_STATUSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
            <option value="">{tr('Turi: hammasi')}</option>
            <option value="order">{tr('Buyurtmadan')}</option>
            <option value="manual">{tr("Qo'lda (T-…)")}</option>
          </select>
        </div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <thead><tr>{tb.head('number', '№')}{tb.head('date', tr('Sana'))}{tb.head('title', tr('Mahsulot / buyurtma'))}{tb.head('plan', tr('Reja'), 'num')}{tb.head('progress', tr('Bosqichlar'))}{tb.head('end', tr('Muddat'))}{tb.head('status', tr('Holat'))}</tr></thead>
            <tbody>
              {pageGroups.map((g) => {
                if (!g.code || g.jobs.length === 1) return <JobRow key={g.jobs[0].id} j={g.jobs[0]} onOpen={setOpen} />
                const isOpen = !!exp[g.key]
                const act = g.jobs.filter((j) => j.status !== 'cancelled')
                const base = act.length ? act : g.jobs
                const prog = base.reduce((a, j) => a + j.progress, 0) / base.length
                const st = groupStatus(g.jobs)
                const ends = base.map((j) => j.plan_end).filter(Boolean).sort()
                const end = ends[ends.length - 1]
                const late = end && end < todayISO() && !['done', 'cancelled'].includes(st)
                return [
                  <tr key={g.key} className="clickable job-group" onClick={() => setExp((e) => ({ ...e, [g.key]: !e[g.key] }))}>
                    <td className="bold"><Icon name={isOpen ? 'chevron-down' : 'chevron-right'} size={13} /> {g.code}</td>
                    <td className="dt-cell">{dateTime(g.jobs[0].date, g.jobs[0].time)}</td>
                    <td>
                      <b>{g.title}</b>{g.client && <span className="muted"> · {g.client}</span>}
                      <div className="small muted">{g.jobs.map((j) => `${j.work_name || j.title} ${qty(j.qty)} ${tr(j.product_unit || '')}${j.status === 'cancelled' ? ' (' + tr('bekor') + ')' : ''}`).join(' · ')}</div>
                    </td>
                    <td className="num">{tr('{n} ta ish', { n: g.jobs.length })}</td>
                    <td style={{ minWidth: 200 }}>
                      <div className="prog-bar"><span style={{ width: `${Math.round(prog * 100)}%` }} /></div>
                      <div className="small muted">{Math.round(prog * 100)}%</div>
                    </td>
                    <td className={late ? 'red' : ''}>{date(end)}</td>
                    <td><Badge kind={JOB_BADGE[st]}>{JOB_STATUSES.find(([k]) => k === st)?.[1]}</Badge></td>
                  </tr>,
                  ...(isOpen ? g.jobs.map((j) => <JobRow key={j.id} j={j} onOpen={setOpen} child />) : []),
                ]
              })}
              {!rows.length && <tr><td colSpan={7} className="empty">{tr("Topshiriqlar yo'q — buyurtmani ishlab chiqarishga yuboring yoki «+ Topshiriq» bosing, so'ng ishni boshlang")}</td></tr>}
            </tbody>
          </table>
        )}
        {data && pager}
      </div>
      {open && <JobCard id={open} onClose={closeJob} onChanged={() => setStamp((s) => s + 1)} />}
      {manual && <ManualTaskForm onClose={() => setManual(false)} onSaved={(po) => { setManual(false); toast(tr('Topshiriq {n} yaratildi', { n: po.code })); onManual?.(po) }} />}
    </>
  )
}

export function CompletionsTab() {
  const [f, setF] = useState({ date_from: monthStartISO(), date_to: todayISO(), employee: '' })
  const params = Object.fromEntries(Object.entries(f).filter(([, v]) => v !== ''))
  const { data, error } = useFetch('/production/completions/', params)
  const emps = useFetch('/hr/employees/')
  const total = (data || []).reduce((a, c) => a + Number(c.amount), 0)
  return (
    <div className="table-wrap">
      <div className="table-toolbar filters">
        <DateInput value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <DateInput value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        <select value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })}>
          <option value="">{tr("Ijrochi: hammasi")}</option>
          {(emps.data || []).map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
        </select>
      </div>
      {!data ? <Loading error={error} /> : (
        <table className="t">
          <thead><tr><th>{tr("Sana")}</th><th>{tr("Topshiriq")}</th><th>{tr("Bosqich")}</th><th>{tr("Bo'lim")}</th><th className="num">{tr("Miqdor")}</th><th className="num">{tr("Brak")}</th><th>{tr("Ijrochi")}</th><th className="num">{tr("Ishbay haq")}</th></tr></thead>
          <tbody>
            {data.map((c) => (
              <tr key={c.id}>
                <td className="dt-cell">{dateTime(c.date, c.time)}</td>
                <td>{c.job_number ? `№${c.job_number} · ` : ''}{c.job_title}</td>
                <td className="bold">{c.operation_name}</td>
                <td>{c.department_name}</td>
                <td className="num">{qty(c.qty)} {c.unit}</td>
                <td className="num">{Number(c.defect_qty) ? qty(c.defect_qty) : '—'}</td>
                <td>{c.employee_name || <span className="muted">—</span>}</td>
                <td className="num">{Number(c.amount) ? money(c.amount, 'UZS') : '—'}</td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={8} className="empty">{tr("Davr bo'yicha yozuvlar yo'q")}</td></tr>}
          </tbody>
          <tfoot><tr><td colSpan={7}>{tr("Jami ishbay haq")}</td><td className="num">{money(total, 'UZS')}</td></tr></tfoot>
        </table>
      )}
    </div>
  )
}

/* ------------------------------------------------------------ mehnatga haq */
export function LaborTab() {
  const [f, setF] = useState({ date_from: monthStartISO(), date_to: todayISO() })
  const { data, error } = useFetch('/production/labor/', f)
  return (
    <>
      <div className="filters" style={{ marginBottom: 12 }}>
        <DateInput value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <DateInput value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        {data && <span className="muted">{tr("Jami:")} <b>{money(data.total, 'UZS')}</b></span>}
      </div>
      {!data ? <Loading error={error} /> : (
        <div className="table-wrap">
          <table className="t">
            <thead><tr><th>{tr("Xodim")}</th><th>{tr("Bosqichlar (miqdor · summa)")}</th><th className="num">{tr("Hisoblangan")}</th></tr></thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.employee}>
                  <td className="bold">{r.name}</td>
                  <td className="small">{r.operations.map((o) => `${o.operation}: ${qty(o.qty)} · ${num(o.amount)}`).join('  |  ')}</td>
                  <td className="num bold">{money(r.amount, 'UZS')}</td>
                </tr>
              ))}
              {!data.rows.length && <tr><td colSpan={3} className="empty">{tr("Davr bo'yicha ishbay yozuvlari yo'q")}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <div className="legend"><span>{tr("Ishbay haq — bosqich bajarilganda (ijrochi tanlansa) bosqich stavkasi × miqdor. Oylik vedomostga avtomatik tushadi.")}</span></div>
    </>
  )
}

/* ------------------------------------------------------------ ishlab chiqarish holati */
export function StatusTab() {
  const [all, setAll] = useState(false)
  const { data, error } = useFetch('/production/status/', { all: all ? 1 : undefined })
  const [open, setOpen] = useState(null)
  if (!data) return <Loading error={error} />
  const color = { done: '#12a05c', active: 'var(--primary)', blocked: 'var(--red)', waiting: 'var(--surface-3)' }
  return (
    <>
      <div className="filters" style={{ marginBottom: 10 }}>
        <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> {tr("Bajarilganlarni ham ko'rsatish")}</label>
      </div>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{tr("Topshiriq")}</th>{data.departments.map((d) => <th key={d.id} style={{ textAlign: 'center' }}>{d.name}</th>)}<th>{tr("Muddat")}</th><th className="num">{tr("Jami")}</th></tr></thead>
          <tbody>
            {data.jobs.map((j) => (
              <tr key={j.id} className="clickable" onClick={() => setOpen(j.id)}>
                <td><b>№{j.number}</b> <span className="small">{j.title}</span></td>
                {data.departments.map((d) => {
                  const c = j.cells[d.id]
                  return (
                    <td key={d.id} style={{ textAlign: 'center' }}>
                      {c ? (
                        <span title={`${Math.round(c.progress * 100)}%`} style={{ display: 'inline-block', minWidth: 44, padding: '2px 6px', borderRadius: 6, fontSize: 11.5, fontWeight: 600,
                          background: color[c.done], color: c.done === 'waiting' ? 'var(--muted)' : '#fff' }}>{Math.round(c.progress * 100)}%</span>
                      ) : <span className="muted">·</span>}
                    </td>
                  )
                })}
                <td className={j.plan_end && j.plan_end < todayISO() && j.status !== 'done' ? 'red' : ''}>{date(j.plan_end)}</td>
                <td className="num bold">{Math.round(j.progress * 100)}%</td>
              </tr>
            ))}
            {!data.jobs.length && <tr><td colSpan={data.departments.length + 3} className="empty">{tr("Faol topshiriqlar yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="legend"><span>{tr("Yashil — bajarildi")}</span><span>{tr("Ko'k — jarayonda")}</span><span>{tr("Qizil — material yo'q")}</span><span>{tr("Kulrang — kutilmoqda")}</span></div>
      {open && <JobCard id={open} onClose={() => setOpen(null)} />}
    </>
  )
}
