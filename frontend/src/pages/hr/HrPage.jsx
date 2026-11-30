import { Fragment, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { Field, Loading, Modal, Stat, toast, useFetch } from '../../components/ui'
import { ChipPicker } from '../../components/Controls'
import { can, canCreate, canDelete, canEdit, useAuth, canDo } from '../../auth'
import EntityForm from '../../components/EntityForm'
import { ExportButton } from '../../components/Export'
import Icon, { IconBtn } from '../../components/Icon'
import { confirmDialog } from '../../components/Confirm'
import { NumInput } from '../../components/Inputs'
import { MONTHS, money, monthLabel, monthStartISO, num, qty, dateTime } from '../../format'
import { t as tr } from '../../i18n'

function MonthPicker({ value, onChange }) {
  const opts = []
  const d = new Date()
  for (let i = 0; i < 12; i++) {
    const m = new Date(d.getFullYear(), d.getMonth() - i, 1)
    opts.push(monthStartISO(m))
  }
  return (
    <select className="btn" value={value} onChange={(e) => onChange(e.target.value)}>
      {opts.map((o) => <option key={o} value={o}>{MONTHS[Number(o.slice(5, 7)) - 1]} {o.slice(0, 4)}</option>)}
    </select>
  )
}

const SOURCES = [
  ['manual', "Qo'lda kiritiladi"], ['sales_amount', 'Sotuvlar summasi (sotuvchi)'], ['orders_amount', 'Buyurtmalar summasi (menejer)'],
  ['piece_amount', 'Ishbay haq summasi'], ['done_qty', 'Bajarilgan ish hajmi (bosqichlar)'], ['on_time_pct', 'Muddatida topshirish, %'],
  ['defect_pct', 'Brak ulushi, %'],
]

const KPI_SOURCES = [['sales_amount', tr('Sotuvlar summasi (sotuvchi)')], ['operator_sales', tr('Sotuvlar summasi (operator)')],
  ['orders_amount', tr('Buyurtmalar summasi (menejer)')], ['manual', tr("Qo'lda kiritiladi")]]
const DEFAULT_SCALE = [{ min_pct: '0', rate_pct: '0' }, { min_pct: '80', rate_pct: '1' }, { min_pct: '100', rate_pct: '2' }, { min_pct: '120', rate_pct: '2.5' }]

/* KPI berish: bir nechta xodim, umumiy reja (teng bo'linadi), bajarilish % → bonus % shkalasi. Bonus = fakt × foiz; oklad alohida. */
function KpiAssignForm({ month, item, onClose, onSaved }) {
  const emps = useFetch('/hr/employees/', { is_active: true })
  const empList = emps.data?.results || emps.data || []
  const [name, setName] = useState(item?.name || item?.template_name || tr('Sotuv rejasi'))
  const [source, setSource] = useState(item?.source_code || 'sales_amount')
  const [rows, setRows] = useState(item ? [{ id: item.id, employee: item.employee, plan: String(Number(item.plan)) }] : [])
  const [total, setTotal] = useState('')
  const [scale, setScale] = useState(item?.rate_scale?.length ? item.rate_scale.map((r) => ({ min_pct: String(r.min_pct), rate_pct: String(r.rate_pct) })) : DEFAULT_SCALE)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const setEmployees = (ids) => {
    const keep = rows.filter((r) => ids.includes(Number(r.employee)))
    const added = ids.filter((id) => !rows.some((r) => Number(r.employee) === id)).map((id) => ({ employee: id, plan: '' }))
    const next = [...keep, ...added]
    setRows(total ? split(next, total) : next)
  }
  const split = (rs, sum) => rs.map((r) => ({ ...r, plan: rs.length ? String(Math.round((Number(sum || 0) / rs.length) * 100) / 100) : '' }))
  const name0 = (id) => empList.find((e) => e.id === Number(id))?.full_name || '…'
  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post('/hr/kpi-results/assign/', { month, name, source, rows, scale: scale.filter((r) => r.min_pct !== '' && r.rate_pct !== '') })
      onSaved()
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }
  const sorted = [...scale].sort((a, b) => Number(a.min_pct) - Number(b.min_pct))
  return (
    <Modal title={item ? tr('KPI') : tr('KPI berish')} onClose={onClose} dialog wide>
      {error && <div className="error">{error}</div>}
      <div className="form">
        <Field label={tr("Ko'rsatkich nomi")}><input value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label={tr('Fakt manbai')}>
          <select value={source} onChange={(e) => setSource(e.target.value)}>{KPI_SOURCES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        </Field>
        {!item && <Field label={tr('Xodimlar')} full>
          <ChipPicker value={rows.map((r) => Number(r.employee))} options={empList.map((e) => [e.id, e.full_name, e.position])} onChange={setEmployees} placeholder={tr("+ xodim qo'shish")} />
        </Field>}
        {!item && <Field label={tr("Umumiy reja summasi, so'm (xodimlarga teng bo'linadi)")}>
          <div className="qty-quick">
            <NumInput value={total} onChange={(e) => setTotal(e.target.value)} placeholder="0" />
            <button type="button" className="btn small ghost" disabled={!rows.length || !Number(total)} onClick={() => setRows(split(rows, total))}>{tr("Teng bo'lish")}</button>
          </div>
        </Field>}
      </div>
      {rows.length > 0 && (
        <div className="table-wrap" style={{ marginTop: 6 }}>
          <table className="t">
            <thead><tr><th>{tr('Xodim')}</th><th className="num">{tr("Reja, so'm")}</th></tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={r.employee}><td className="bold">{name0(r.employee)}</td>
                <td className="num"><NumInput className="cell num" style={{ width: 180 }} value={r.plan} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, plan: e.target.value } : x)))} /></td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <h3 style={{ margin: '14px 0 6px' }}>{tr('Bonus shkalasi')}</h3>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{tr('Reja bajarilishi, ≥ %')}</th><th>{tr('Bonus, sotuvdan %')}</th><th /></tr></thead>
          <tbody>
            {scale.map((r, i) => (
              <tr key={i}>
                <td><NumInput className="cell num" style={{ width: 120 }} value={r.min_pct} onChange={(e) => setScale(scale.map((x, j) => (j === i ? { ...x, min_pct: e.target.value } : x)))} /></td>
                <td><NumInput className="cell num" style={{ width: 120 }} value={r.rate_pct} onChange={(e) => setScale(scale.map((x, j) => (j === i ? { ...x, rate_pct: e.target.value } : x)))} /></td>
                <td className="num"><IconBtn icon="delete" danger title="O'chirish" onClick={() => setScale(scale.filter((_, j) => j !== i))} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="link-btn small" style={{ marginTop: 6 }} onClick={() => setScale([...scale, { min_pct: '', rate_pct: '' }])}>{tr("+ qator qo'shish")}</button>
      <p className="hint">{tr('Masalan')}: {sorted.filter((r) => r.min_pct !== '').map((r) => `≥${r.min_pct}% → ${r.rate_pct}%`).join(' · ')}. {tr("Bonus = fakt (sotuv summasi) × shkaladagi foiz; oklad alohida to'lanadi. Bonus oylik vedomostga qo'shiladi.")}</p>
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className="btn primary" disabled={busy || !rows.length} onClick={submit}>{busy ? tr('Saqlanmoqda…') : tr('Saqlash')}</button>
      </div>
    </Modal>
  )
}

function KpiResults({ month, give = false }) {
  const { user } = useAuth()
  const KEYS = ['hr.kpi', 'hr.give']
  const [stamp, setStamp] = useState(0)
  const [form, setForm] = useState(null)
  const [f, setF] = useState({ employee: '', department: '', template: '' })
  const params = Object.fromEntries(Object.entries({ month, stamp, ...f }).filter(([, v]) => v !== ''))
  const { data, error } = useFetch('/hr/kpi-results/', params)
  const tpls = useFetch('/hr/kpi-templates/')
  const emps = useFetch('/hr/employees/', { is_active: true })
  const deps = useFetch('/production/departments/')
  const remove = async (r) => {
    if (!(await confirmDialog(tr("O'chirilsinmi?") + `\n${r.subject} · ${r.template_name}`))) return
    try { await api.delete(`/hr/kpi-results/${r.id}/`); setStamp((x) => x + 1) } catch (e) { toast(errorText(e), true) }
  }
  if (!data) return <Loading error={error} />
  const list = data.results || data
  const empList = emps.data?.results || emps.data || []
  return (
    <>
      <div className="table-wrap">
        <div className="table-toolbar filters">
          {give && canCreate(user, 'hr.give') && <button className="btn primary small" onClick={() => setForm({ item: null, assign: true })}>{tr('+ KPI berish')}</button>}
          <select value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })}>
            <option value="">{tr('Xodim: hammasi')}</option>
            {empList.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
          </select>
          <select value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
            <option value="">{tr("Bo'lim: hammasi")}</option>
            {(deps.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <select value={f.template} onChange={(e) => setF({ ...f, template: e.target.value })}>
            <option value="">{tr("Ko'rsatkich: hammasi")}</option>
            {(tpls.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <span className="muted small">{tr('Oy')}: {tr(MONTHS[Number(month.slice(5, 7)) - 1])} {month.slice(0, 4)}</span>
        </div>
        <table className="t">
          <thead><tr><th>{tr("Xodim / bo'lim")}</th><th>{tr("Ko'rsatkich")}</th><th className="num">{tr("Reja")}</th><th className="num">{tr("Fakt")}</th><th className="num">{tr("Bajarilish")}</th><th className="num">{tr("Bonus")}</th><th /></tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id} className={canEdit(user, KEYS) ? 'clickable' : ''} onClick={() => canEdit(user, KEYS) && setForm({ item: r, assign: !r.template })}>
                <td>{r.subject}</td>
                <td>{r.template_name}</td>
                <td className="num">{qty(r.plan)} {r.unit}</td>
                <td className="num">{qty(r.fact)} {r.unit}{r.source_code !== 'manual' && <span className="kpi-auto" title={tr('Avtomatik hisoblanadi')}>{tr('avto')}</span>}</td>
                <td className={'num ' + (Number(r.achievement_pct) < 90 ? 'red' : Number(r.achievement_pct) >= 110 ? 'green' : '')}>{num(r.achievement_pct, 1)}%</td>
                <td className="num bold">{r.template ? `×${num(r.coefficient, 1)}` : <>{money(r.bonus_amount, 'UZS')}<div className="small muted">{num(r.bonus_rate_pct ?? 0, 2)}%</div></>}</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>{canDelete(user, KEYS) && <IconBtn icon="delete" danger title="O'chirish" onClick={() => remove(r)} />}</td>
              </tr>
            ))}
            {!list.length && (
              <tr><td colSpan={7} className="empty">
                {tr("Bu oy uchun KPI kiritilmagan")}
                {canCreate(user, 'hr.give') && give && <> · <button className="link-btn" onClick={() => setForm({ item: null })}>{tr('KPI berish')}</button></>}
                {!give && <> · {tr("«KPI berish» bo'limida reja bering")}</>}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="legend"><span>{tr("Fakt «avto» belgilida sotuvlardan o'zi hisoblanadi. Bonus = fakt × reja bajarilishiga mos foiz (KPI berishdagi shkala); oklad alohida. Bonus oylik vedomostga qo'shiladi.")}</span></div>
      {form?.assign && <KpiAssignForm month={month} item={form.item} onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((x) => x + 1); toast(tr('Saqlandi')) }} />}
      {form && !form.assign && (
        <EntityForm deletable={canDelete(user, KEYS)} title={form.item ? tr('KPI') : tr('KPI berish')} url="/hr/kpi-results/" item={form.item}
          fields={[
            { name: 'template', label: tr("Ko'rsatkich (shablon)"), type: 'select', required: true, options: (tpls.data || []).map((x) => [x.id, `${x.name}${x.unit ? ` (${x.unit})` : ''}${x.source !== 'manual' ? ' · ' + tr('avto') : ''}`]) },
            { name: 'employee', label: tr('Xodim'), type: 'select', options: empList.map((x) => [x.id, x.full_name]) },
            { name: 'department', label: tr("yoki bo'lim"), type: 'select', options: (deps.data || []).map((x) => [x.id, x.name]) },
            { name: 'plan', label: tr('Reja'), type: 'number', required: true },
            { name: 'fact', label: tr("Fakt (avto ko'rsatkichda o'zi hisoblanadi)"), type: 'number' },
            { name: 'month', label: tr('Oy (1-kun)'), type: 'date', required: true },
          ]}
          defaults={{ month, plan: '', fact: '' }}
          onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((x) => x + 1); toast(tr('Saqlandi')) }} />
      )}
    </>
  )
}

function KpiTemplates() {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const [form, setForm] = useState(null)
  const [row, setRow] = useState({ min_pct: '', coefficient: '' })
  const { data, error } = useFetch('/hr/kpi-templates/', { stamp })
  const scale = useFetch('/hr/kpi-scale/', { stamp })
  const editable = canEdit(user, 'hr.give')
  if (!data) return <Loading error={error} />
  const global = (scale.data || []).filter((x) => !x.template).sort((a, b) => Number(b.min_pct) - Number(a.min_pct))
  const reload = () => setStamp((x) => x + 1)
  const removeTpl = async (x) => {
    if (!(await confirmDialog(tr("O'chirilsinmi?") + `\n${x.name}`))) return
    try { await api.delete(`/hr/kpi-templates/${x.id}/`); reload() } catch (e) { toast(errorText(e), true) }
  }
  const addScale = async () => {
    if (row.min_pct === '' || row.coefficient === '') return
    try { await api.post('/hr/kpi-scale/', row); setRow({ min_pct: '', coefficient: '' }); reload() } catch (e) { toast(errorText(e), true) }
  }
  const removeScale = async (x) => {
    try { await api.delete(`/hr/kpi-scale/${x.id}/`); reload() } catch (e) { toast(errorText(e), true) }
  }
  return (
    <div className="grid-2">
      <div className="table-wrap">
        <div className="table-toolbar"><b>{tr("Ko'rsatkichlar (shablonlar)")}</b><span className="grow" />{canCreate(user, 'hr.give') && <button className="btn small" onClick={() => setForm({ item: null })}>{tr('+ Shablon')}</button>}</div>
        <table className="t">
          <thead><tr><th>{tr("Ko'rsatkich")}</th><th>{tr("Birlik")}</th><th>{tr("Fakt manbai")}</th><th>{tr("Formula")}</th><th className="num">{tr("Yuqori chegara")}</th><th /></tr></thead>
          <tbody>
            {data.map((x) => (
              <tr key={x.id} className={editable ? 'clickable' : ''} onClick={() => editable && setForm({ item: x })}>
                <td>{x.name}</td><td>{tr(x.unit)}</td><td className="small">{tr(x.source_display)}</td>
                <td className="small muted">{x.direction === 'higher' ? tr('fakt / reja') : tr('reja / fakt')}</td>
                <td className="num">{num(x.cap_pct)}%</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>{canDelete(user, 'hr.give') && <IconBtn icon="delete" danger title="O'chirish" onClick={() => removeTpl(x)} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h2>{tr("Koeffitsiyentlar shkalasi")}</h2>
        <table className="t">
          <tbody>
            {global.map((x) => (
              <tr key={x.id}>
                <td>{tr('Bajarilish')} ≥ {num(x.min_pct)}%</td>
                <td className="num bold">×{num(x.coefficient, 1)}</td>
                <td className="num">{editable && <IconBtn icon="delete" danger title="O'chirish" onClick={() => removeScale(x)} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {editable && (
          <div className="kpi-scale-add">
            <span>≥</span><NumInput value={row.min_pct} placeholder="%" onChange={(e) => setRow({ ...row, min_pct: e.target.value })} />
            <span>% → ×</span><NumInput value={row.coefficient} placeholder="1.0" onChange={(e) => setRow({ ...row, coefficient: e.target.value })} />
            <button className="btn small" onClick={addScale}>{tr("Qo'shish")}</button>
          </div>
        )}
        <div className="hint">{tr("KPI bonus = xodimning bonus bazasi × koeffitsiyent. Xodimning shaxsiy KPI'si bo'lmasa — bo'lim KPI'lari o'rtachasi.")}</div>
      </div>
      {form && (
        <EntityForm deletable={canDelete(user, 'hr.give')} title={form.item ? form.item.name : tr('Yangi KPI shablon')} url="/hr/kpi-templates/" item={form.item}
          fields={[
            { name: 'name', label: tr('Nomi'), required: true },
            { name: 'unit', label: tr('Birlik (mln, %, dona…)') },
            { name: 'direction', label: tr("Yo'nalish"), type: 'select', noEmpty: true, options: [['higher', tr("Ko'p — yaxshi (fakt / reja)")], ['lower', tr('Kam — yaxshi (reja / fakt)')]] },
            { name: 'source', label: tr('Fakt manbai'), type: 'select', noEmpty: true, options: SOURCES.map(([k, l]) => [k, tr(l)]) },
            { name: 'cap_pct', label: tr('Yuqori chegara, %'), type: 'number' },
          ]}
          defaults={{ direction: 'higher', cap_pct: 150, source: 'manual' }}
          onClose={() => setForm(null)} onSaved={() => { setForm(null); reload(); toast(tr('Saqlandi')) }} />
      )}
    </div>
  )
}

const PAY_KEYS = ['salary', 'piece', 'accrued', 'bonus', 'advance', 'deduction', 'paid', 'net']

const WORK_KIND = { task: tr('Bosqich'), tariff: tr('Tarif (sotuvda)'), estimate: tr('Smeta xizmati'), other: tr('Boshqa') }

/* Bajarilgan ish tafsiloti: ish turlari bo'yicha jami va har bir yozuv (qaysi buyurtma, miqdor × stavka) */
function WorkDetails({ employee, month, name }) {
  const { user } = useAuth()
  const { data, error } = useFetch('/hr/payroll/works/', { employee, month })
  const [pick, setPick] = useState('')
  if (!data) return <Loading error={error} />
  const key = (x) => `${x.kind}|${x.name}|${x.unit}`
  const rows = data.rows.filter((r) => !pick || key(r) === pick)
  const sum = rows.reduce((a, r) => a + Number(r.amount), 0)
  return (
    <div className="pw">
      <div className="pw-groups" role="group" aria-label={tr('{n}: ish turlari', { n: name })}>
        {data.groups.map((g) => (
          <button key={key(g)} type="button" aria-pressed={pick === key(g)} className={'pw-group' + (pick === key(g) ? ' on' : '')}
            onClick={() => setPick(pick === key(g) ? '' : key(g))} title={tr("Bosing — faqat shu ish ko'rinadi")}>
            <span>{g.name}</span><b>{num(g.amount)}</b>
            <small>{qty(g.qty)} {tr(g.unit)} · {tr('{n} ta yozuv', { n: g.count })}</small>
          </button>
        ))}
      </div>
      <ul className="pw-list">
        {rows.map((r) => (
          <li key={r.id}>
            <span className="pw-date">{dateTime(r.date, r.time)}</span>
            <span className="pw-what"><b>{r.work ? `${r.work} · ` : ''}{r.name}</b>
              <small>{WORK_KIND[r.kind]}
                {r.code && <> · {r.order && can(user, 'orders') ? <Link to={`/orders/${r.order}`}>{tr('Buyurtma')} {r.code}</Link>
                  : !r.order && r.job && can(user, 'production.jobs') ? <Link to={`/production?tab=jobs&job=${r.job}`}>{r.code}</Link> : r.code}</>}
                {r.client && <> · {r.client}</>}</small></span>
            <span className="pw-calc">{r.team
              ? <>{num(r.team.amount)} ÷ {tr('{n} xodim', { n: r.team.people })}<small>{qty(r.team.qty)} {tr(r.unit)} × {num(r.rate)}</small></>
              : <>{qty(r.qty)} {tr(r.unit)} × {num(r.rate)}</>}</span>
            <b className="pw-sum">{num(r.amount)}</b>
          </li>
        ))}
      </ul>
      <div className="pw-total"><span>{pick ? tr('Tanlangan ish') : tr('Jami bajarilgan ish')}</span><b>{money(sum, 'UZS')}</b></div>
    </div>
  )
}

const taken = (r) => Number(r.advance) + Number(r.deduction) + Number(r.paid)

function Payroll({ month, onMonth }) {
  const { user } = useAuth()
  const { data, error } = useFetch('/hr/payroll/', { month })
  const [f, setF] = useState({ search: '', department: '', system: '', due: false })
  const [openWork, setOpenWork] = useState(null)   // bajarilgan ish tafsiloti ochilgan xodim
  if (!data) return <Loading error={error} />
  const deps = [...new Set(data.rows.map((r) => r.department).filter(Boolean))].sort()
  const systems = [...new Map(data.rows.map((r) => [r.pay_system, r.pay_system_display])).entries()]
  const rows = data.rows.filter((r) => (!f.search.trim() || r.name.toLowerCase().includes(f.search.trim().toLowerCase()))
    && (!f.department || (f.department === '__none' ? !r.department : r.department === f.department))
    && (!f.system || r.pay_system === f.system) && (!f.due || Number(r.net) > 0))
  const t = Object.fromEntries(PAY_KEYS.map((k) => [k, rows.reduce((a, r) => a + Number(r[k] || 0), 0)]))
  const filtered = rows.length !== data.rows.length
  const report = () => ({
    title: `${tr('Oylik vedomost')}: ${monthLabel(month)}`, name: `oylik-vedomost-${month.slice(0, 7)}`,
    info: [`${tr('{n} xodim', { n: rows.length })} · ${tr("so'm")}`,
      ...(f.department ? [`${tr("Bo'lim")}: ${f.department === '__none' ? tr("Bo'limsiz") : f.department}`] : []),
      ...(f.system ? [`${tr('Tizim')}: ${tr(Object.fromEntries(systems)[f.system])}`] : []),
      ...(f.search.trim() ? [`${tr('Qidiruv')}: ${f.search.trim()}`] : []), ...(f.due ? [tr("Faqat to'lanadiganlar")] : [])],
    columns: [[tr('Xodim')], [tr("Bo'lim")], [tr('Tizim')], [tr('Kun'), 'int'], [tr('Norma'), 'int'], [tr('Oklad'), 'money'], [tr('Bajarilgan ish'), 'money'],
      [tr('Hisoblangan'), 'money'], [tr('KPI bonus'), 'money'], [tr('Avans'), 'money'], [tr('Ushlanma'), 'money'], [tr("Kassadan to'langan"), 'money'],
      [tr("To'lanadi"), 'money'], [tr('Imzo')]],
    rows: rows.map((r) => [r.name + (r.is_active ? '' : ` (${tr('ishdan ketgan')})`), r.department, tr(r.pay_system_display), r.days, r.norm, r.days === null ? null : r.salary,
      r.piece, r.accrued, r.bonus, r.advance, r.deduction, r.paid, r.net]),
    total: [tr('Jami'), null, null, null, null, t.salary, t.piece, t.accrued, t.bonus, t.advance, t.deduction, t.paid, t.net],
  })
  return (
    <>
      <div className="table-toolbar filters payroll-filter">
        <label className="payroll-month">{tr('Hisoblash oyi')}: <MonthPicker value={month} onChange={onMonth} /></label>
        <input placeholder={tr('Xodim ismi…')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
        <select value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
          <option value="">{tr("Bo'lim: hammasi")}</option>
          {deps.map((d) => <option key={d} value={d}>{d}</option>)}
          <option value="__none">{tr("Bo'limsiz")}</option>
        </select>
        <select value={f.system} onChange={(e) => setF({ ...f, system: e.target.value })}>
          <option value="">{tr('Tizim: hammasi')}</option>
          {systems.map(([k, l]) => <option key={k} value={k}>{tr(l)}</option>)}
        </select>
        <label className="check"><input type="checkbox" checked={f.due} onChange={(e) => setF({ ...f, due: e.target.checked })} /> {tr("Faqat to'lanadiganlar")}</label>
        {filtered && <button type="button" className="link-btn small" onClick={() => setF({ search: '', department: '', system: '', due: false })}>{tr('Tozalash')}</button>}
        <span className="grow" />{canDo(user, 'hr.payroll', 'export') && <ExportButton build={report} />}
      </div>
      <div className="stats">
        <Stat label={tr("Jami hisoblangan")} value={money(t.accrued, 'UZS')} sub={`${tr('{n} xodim', { n: rows.length })} · ${tr('oklad')} ${num(t.salary)} + ${tr('bajarilgan ish')} ${num(t.piece)}`} />
        <Stat label={tr("KPI bonus")} value={money(t.bonus, 'UZS')} />
        <Stat label={tr("Avans, ushlanma va to'langan")} value={money(Number(t.advance) + Number(t.deduction) + Number(t.paid || 0), 'UZS')} />
        <Stat label={tr("To'lanadi")} value={money(t.net, 'UZS')} />
      </div>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{tr("Xodim")}</th><th>{tr("Tizim")}</th><th className="num" title={tr("Ish kuni faqat okladga ta'sir qiladi")}>{tr("Kun")}</th><th className="num" title={tr('Oklad × kun ÷ norma')}>{tr('Oklad')}</th><th className="num" title={tr("Bosqichlar (miqdor × stavka) va montaj tarifi — ish kuni ta'sir qilmaydi")}>{tr('Bajarilgan ish')}</th><th className="num">{tr("Hisoblangan")}</th><th className="num">{tr("KPI bonus")}</th><th className="num">{tr("Olingan va ushlangan")}</th><th className="num">{tr("To'lanadi")}</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <Fragment key={r.employee}>
              <tr className={openWork === r.employee ? 'pw-open' : ''}>
                <td>{r.name}{r.department && ` · ${r.department}`}{!r.is_active && <span className="small muted"> ({tr('ishdan ketgan')})</span>}</td>
                <td>{tr(r.pay_system_display)}</td>
                <td className="num">{r.days === null ? <span className="muted">—</span> : <>{r.days}<span className="muted"> / {r.norm}</span>
                  <div className="small muted">{r.timesheet ? tr("qo'lda") : tr('avtomatik')}</div></>}</td>
                <td className="num">{r.days === null ? <span className="muted">—</span> : num(r.salary)}</td>
                <td className="num">{Number(r.piece) ? (
                  <button type="button" className="pw-btn" aria-expanded={openWork === r.employee} title={tr("Nima ishdan qancha — ko'rish")}
                    aria-label={tr('{n}: bajarilgan ish {s} — tafsiloti', { n: r.name, s: num(r.piece) })}
                    onClick={() => setOpenWork(openWork === r.employee ? null : r.employee)}>
                    {num(r.piece)} <Icon name="chevron-down" size={15} />
                  </button>
                ) : <span className="muted">—</span>}</td>
                <td className="num bold">{num(r.accrued)}</td>
                <td className="num"><span className="green">+ {num(r.bonus)}</span>
                  {r.kpi?.map((k) => <div key={k.name} className="small muted pay-kpi">{k.name}: {qty(k.plan)} → {qty(k.fact)} <b className={Number(k.pct) < 90 ? 'red' : 'green'}>{num(k.pct, 0)}%</b></div>)}
                  {r.kpi_coefficient && <div className="small muted">{tr('KPI koeff.')} ×{num(r.kpi_coefficient, 2)}</div>}</td>
                <td className="num">{taken(r) ? '− ' + num(taken(r)) : '—'}
                  {[['Avans', r.advance], ['Ushlanma', r.deduction], ["Kassadan to'langan", r.paid]].filter(([, v]) => Number(v)).map(([l, v]) => (
                    <div key={l} className="small muted">{tr(l)}: {num(v)}</div>
                  ))}</td>
                <td className="num bold">{num(r.net)}</td>
              </tr>
              {openWork === r.employee && Number(r.piece) > 0 && (
                <tr className="pw-row"><td colSpan={9}><WorkDetails key={month} employee={r.employee} month={month} name={r.name} /></td></tr>
              )}
              </Fragment>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <td colSpan={3}>{tr("Jami")}</td>
              <td className="num">{num(t.salary)}</td><td className="num">{num(t.piece)}</td>
              <td className="num">{num(t.accrued)}</td>
              <td className="num">{num(t.bonus)}</td>
              <td className="num">{num(taken(t))}</td>
              <td className="num">{num(t.net)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <div className="hint">{tr("Hammasi avtomatik: oklad — ish kunlari bo'yicha (bugungacha, Davomatda tuzatish mumkin); bajarilgan ish — hajm × stavka, unga ish kuni ta'sir qilmaydi. Okladli xodim ish bajarsa, u okladga qo'shiladi.")}</div>
      <div className="hint">{tr("Ish haqi so'mda yuritiladi. «Kassadan to'langan» — Pul bo'limida chiqim orderi orqali xodimga berilgan ish haqi (kontragent tanlashda «Xodimlar» guruhi).")}</div>
    </>
  )
}

/* Davomat: faqat okladli xodimlar. Kun o'zi hisoblanadi; kelmagan kuni bo'lsa qo'lda yoziladi, bo'shatilsa yana avtomatik */
function Timesheets({ month }) {
  const { user } = useAuth()
  const editable = canEdit(user, 'hr.timesheet')
  const seePay = can(user, 'hr.payroll')   // faqat Davomat ochiq bo'lsa summalar kelmaydi
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/hr/payroll/', { month, stamp })
  if (!data) return <Loading error={error} />
  const list = data.rows.filter((r) => r.days !== null)
  const save = async (r, raw) => {
    const days = raw.trim()
    try {
      if (days === '') {
        if (!r.timesheet) return
        await api.delete(`/hr/timesheets/${r.timesheet}/`)
      } else if (r.timesheet) await api.patch(`/hr/timesheets/${r.timesheet}/`, { days_worked: days })
      else await api.post('/hr/timesheets/', { employee: r.employee, month, days_worked: days })
      toast(days === '' ? tr('Avtomatik hisobga qaytarildi') : tr('Tabel saqlandi'))
    } catch (e) { toast(errorText(e), true) }
    setStamp((s) => s + 1)
  }
  return (
    <>
      <div className="table-wrap" style={{ maxWidth: 900 }}>
        <table className="t">
          <thead><tr><th>{tr("Xodim")}</th><th>{tr("Tizim")}</th><th className="num">{tr("Ishlagan kun")}</th><th className="num">{tr("Norma")}</th>{seePay && <><th className="num">{tr('Oklad, oyiga')}</th><th className="num">{tr('Hisoblangan oklad')}</th></>}</tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.employee}>
                <td>{r.name}</td>
                <td>{tr(r.pay_system_display)}</td>
                <td className="num">
                  <input className="cell num" style={{ width: 90 }} inputMode="numeric" disabled={!editable} aria-label={`${r.name}: ${tr('Ishlagan kun')}`}
                    defaultValue={r.timesheet ? r.days : ''} placeholder={String(r.days)} key={`${r.employee}-${month}-${stamp}`}
                    onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                    onBlur={(e) => e.target.value.trim() !== (r.timesheet ? String(r.days) : '') && save(r, e.target.value)} />
                  <div className="small muted">{r.timesheet ? <>{tr("qo'lda")}{editable && <> · <button type="button" className="link-btn small" onClick={() => save(r, '')}>{tr('avtomatikka qaytarish')}</button></>}</> : tr('avtomatik')}</div>
                </td>
                <td className="num muted">{r.norm}</td>
                {seePay && <><td className="num">{Number(r.base_salary) ? num(r.base_salary) : <span className="amber">{tr('kiritilmagan')}</span>}</td>
                <td className="num bold">{num(r.salary)}</td></>}
              </tr>
            ))}
            {!list.length && <tr><td colSpan={6} className="empty">{tr("Okladli xodim yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="hint">{tr("Ish kuni faqat okladga ta'sir qiladi, shuning uchun ishbay xodimlar bu yerda ko'rinmaydi. Kunlar Kompaniya → Ish kunlari bo'yicha bugungacha o'zi hisoblanadi. Xodim kelmagan kuni bo'lsa, ishlagan kunini qo'lda yozing: u oy oxirigacha shu son bo'lib turadi.")}</div>
    </>
  )
}

export default function HrPage() {
  const { user } = useAuth()
  const tabs = [['kpi', tr("KPI natijalar"), 'hr.kpi'], ['give', tr("KPI berish"), 'hr.give'], ['payroll', tr("Oylik vedomost"), 'hr.payroll'],
    ['tabel', tr("Davomat (tabel)"), 'hr.timesheet']].filter(([, , key]) => can(user, key))
  const [tab, setTab] = useState(tabs[0]?.[0])
  const [month, setMonth] = useState(monthStartISO())
  return (
    <>
      <div className="page-head">
        <h1>{tab === 'payroll' || tab === 'tabel' ? 'Oylik (maosh)' : 'KPI'}</h1>
        <span className="grow" />
        {tab !== 'payroll' && <MonthPicker value={month} onChange={setMonth} />}
      </div>
      <div className="tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {tab === 'kpi' && <KpiResults month={month} />}
      {tab === 'give' && <><KpiResults month={month} give /><details className="kpi-old" style={{ marginTop: 16 }}>
        <summary className="muted small">{tr("Shablonli KPI (koeffitsiyent bo'yicha, ixtiyoriy)")}</summary>
        <div style={{ marginTop: 10 }}><KpiTemplates /></div>
      </details></>}
      {tab === 'payroll' && <Payroll month={month} onMonth={setMonth} />}
      {tab === 'tabel' && <Timesheets month={month} />}
    </>
  )
}
