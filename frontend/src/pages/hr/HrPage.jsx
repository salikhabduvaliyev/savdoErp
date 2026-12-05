import { Fragment, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { Badge, Field, Loading, Modal, Stat, toast, useFetch } from '../../components/ui'
import { ChipPicker, DropMenu } from '../../components/Controls'
import { can, canCreate, canDelete, canEdit, useAuth, canDo } from '../../auth'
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

/* KPI turlari: qoidalar o'ng tomonda (rasmdagi kabi). rate_pct — sotuvchi/operatorda foiz, ishlab chiqarishda koeffitsiyent */
const KINDS = {
  seller: {
    title: tr('Sotuvchi'), unit: "so'm", plan: tr("Jami reja summasi, so'm"), rules: tr("Hajm bo'yicha %"), value: tr('Buyurtmalardan'), suffix: '%',
    floor: true, scale: [{ min_pct: '80', rate_pct: '2' }, { min_pct: '100', rate_pct: '2' }], floorPct: '50',
    hint: tr("Reja bajarilishi % bo'yicha stavka aniqlanadi va xodim buyurtmalari (shartnoma summasi) hajmidan olinadi. Pastki chegaradan kam bo'lsa — bonus yo'q."),
  },
  operator: {
    title: tr('Operator'), unit: "so'm", plan: tr("Jami reja summasi, so'm"), rules: tr('Koeffitsiyent tizimi'), value: tr('Koeffitsiyent, %'), suffix: '%',
    scale: [{ min_pct: '50', rate_pct: '0.8' }, { min_pct: '80', rate_pct: '1' }, { min_pct: '100', rate_pct: '1.1' }, { min_pct: '120', rate_pct: '1.2' }],
    hint: tr("Operatorning oy ichidagi buyurtmalari (shartnoma summasi) dan koeffitsiyent % olinadi. Eng past pog'onadan kam bo'lsa — bonus yo'q."),
  },
  production: {
    title: tr('Ishlab chiqarish'), unit: 'kv', plan: tr('Jami reja, kv'), rules: tr('Koeffitsiyent'), value: tr('Oylikka koeffitsiyent'), suffix: '×',
    scale: [{ min_pct: '80', rate_pct: '1' }, { min_pct: '100', rate_pct: '1.1' }, { min_pct: '120', rate_pct: '1.2' }],
    hint: tr("Xodim bajargan hajm (kv) reja bilan solishtiriladi. Oylik (oklad + bajarilgan ish) koeffitsiyentga ko'paytiriladi: 1.1 → +10%, 0.9 → −10%. Eng past pog'onadan kam bo'lsa — o'zgarmaydi."),
  },
}
const KIND_LIST = Object.entries(KINDS)

/* KPI berish: turi (sotuvchi / operator / ishlab chiqarish), jami reja xodimlarga teng bo'linadi, o'ngda shu turning qoidalari */
function KpiAssignForm({ month, kind, item, onClose, onSaved }) {
  const k = KINDS[kind]
  const emps = useFetch('/hr/employees/', { is_active: true })
  const empList = emps.data?.results || emps.data || []
  const saved = useFetch(item ? null : '/hr/kpi-results/rules/')
  const [rows, setRows] = useState(item ? [{ id: item.id, employee: item.employee, plan: String(Number(item.plan)) }] : [])
  const [total, setTotal] = useState('')
  const [rules, setRules] = useState(item?.rate_scale?.length
    ? { scale: item.rate_scale.map((r) => ({ min_pct: String(r.min_pct), rate_pct: String(r.rate_pct) })), floor: String(Number(item.floor_pct || 0)) }
    : null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  // qoidalar: oxirgi berilgani (keyingi oyda o'zi to'ldiriladi), bo'lmasa — namunaviy
  useEffect(() => {
    if (rules || !(saved.data || saved.error)) return
    const last = saved.data?.[kind]
    setRules(last?.scale?.length
      ? { scale: last.scale.map((r) => ({ min_pct: String(r.min_pct), rate_pct: String(r.rate_pct) })), floor: String(Number(last.floor_pct || 0)) }
      : { scale: k.scale, floor: k.floorPct || '0' })
  }, [saved.data, saved.error]) // eslint-disable-line react-hooks/exhaustive-deps
  const split = (rs, sum) => rs.map((r) => ({ ...r, plan: rs.length && Number(sum) ? String(Math.round((Number(sum) / rs.length) * 100) / 100) : r.plan }))
  const setEmployees = (ids) => {
    const keep = rows.filter((r) => ids.includes(Number(r.employee)))
    const added = ids.filter((id) => !rows.some((r) => Number(r.employee) === id)).map((id) => ({ employee: id, plan: '' }))
    setRows(split([...keep, ...added], total))
  }
  const setTotalPlan = (v) => { setTotal(v); setRows((rs) => split(rs, v)) }
  const name0 = (id) => empList.find((e) => e.id === Number(id))?.full_name || '…'
  const scale = rules?.scale || []
  const setScale = (fn) => setRules((r) => ({ ...r, scale: fn(r.scale) }))
  const filled = scale.filter((r) => r.min_pct !== '' && r.rate_pct !== '')
  const sum = rows.reduce((a, r) => a + Number(r.plan || 0), 0)
  const noPlan = rows.filter((r) => !(Number(r.plan) > 0)).map((r) => name0(r.employee))
  const dup = new Set(filled.map((r) => Number(r.min_pct))).size !== filled.length
  const why = !rows.length ? tr('Xodimlarni tanlang') : noPlan.length ? `${tr('Reja kiritilmagan')}: ${noPlan.join(', ')}`
    : !filled.length ? tr("Kamida bitta qoida qatorini to'ldiring") : dup ? tr('Bir xil «reja ≥ %» ikki marta yozilgan') : ''
  const submit = async () => {
    setBusy(true)
    setError(null)
    try {
      await api.post('/hr/kpi-results/assign/', { month, kind, rows, scale: filled, floor_pct: k.floor ? rules.floor || 0 : 0 })
      onSaved()
    } catch (e) { setError(errorText(e)) } finally { setBusy(false) }
  }
  const unit = k.unit === 'kv' ? tr('kv') : tr("so'm")
  return (
    <Modal title={`${item ? tr('KPI') : tr('KPI berish')} — ${k.title}`} onClose={onClose} dialog wide>
      {error && <div className="error">{error}</div>}
      <div className="kpi-give">
        <div className="kpi-give-main">
          {!item && <>
            <label className="kpi-lbl">{k.plan}
              <NumInput className="kpi-total" value={total} onChange={(e) => setTotalPlan(e.target.value)} placeholder="0" />
            </label>
            <label className="kpi-lbl">{tr('Xodimlar')}
              <ChipPicker value={rows.map((r) => Number(r.employee))} options={empList.map((e) => [e.id, e.full_name, e.position])} onChange={setEmployees}
                placeholder={tr("+ xodim qo'shish")} label={tr('Xodimlar')} />
            </label>
          </>}
          {rows.length > 0 && (
            <div className="kpi-plans">
              <div className="kpi-plans-head"><span>{tr('Xodim')}</span><span>{tr('Reja')}, {unit}</span></div>
              {rows.map((r, i) => (
                <div key={r.employee} className="kpi-plan-row">
                  <span className="bold">{name0(r.employee)}</span>
                  <NumInput className="cell num" value={r.plan} aria-label={`${name0(r.employee)}: ${tr('Reja')}`}
                    onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, plan: e.target.value } : x)))} />
                </div>
              ))}
              {rows.length > 1 && <div className="kpi-plan-row total"><span>{tr('Jami')}</span><b>{qty(sum)} {unit}</b></div>}
            </div>
          )}
          {!item && !rows.length && <p className="muted small">{tr("Jami reja tanlangan xodimlarga teng bo'linadi — keyin har biriniki alohida o'zgartiriladi.")}</p>}
        </div>
        <section className="kpi-rules" aria-label={k.rules}>
          <h3>{k.title} — {k.rules}</h3>
          {!rules ? <Loading /> : <>
            {k.floor && (
              <label className="kpi-rule"><span>{tr("Pastki chegara, reja ≥ %")}</span>
                <NumInput className="cell num" value={rules.floor} onChange={(e) => setRules({ ...rules, floor: e.target.value })} /></label>
            )}
            <div className="kpi-tier kpi-tier-head" aria-hidden="true"><span>{tr('Reja bajarilishi')}</span><span>{k.value}</span></div>
            {scale.map((r, i) => (
              <div key={i} className="kpi-tier">
                <span className="kpi-ge">≥</span>
                <NumInput className="cell num" value={r.min_pct} aria-label={`${i + 1}: ${tr('Reja ≥ %')}`}
                  onChange={(e) => setScale((sc) => sc.map((x, j) => (j === i ? { ...x, min_pct: e.target.value } : x)))} />
                <span className="kpi-unit">% →</span>
                <NumInput className="cell num" value={r.rate_pct} aria-label={`${i + 1}: ${k.value}`}
                  onChange={(e) => setScale((sc) => sc.map((x, j) => (j === i ? { ...x, rate_pct: e.target.value } : x)))} />
                <span className="kpi-unit">{k.suffix}</span>
                <IconBtn icon="delete" danger title={tr("Qatorni o'chirish")} onClick={() => setScale((sc) => sc.filter((_, j) => j !== i))} />
              </div>
            ))}
            <button type="button" className="link-btn small" onClick={() => setScale((sc) => [...sc, { min_pct: '', rate_pct: '' }])}>{tr("+ qator qo'shish")}</button>
            <p className="hint">{k.hint}</p>
          </>}
        </section>
      </div>
      <div className="form-actions">
        {why && <span className="small amber grow" role="status">{why}</span>}
        <button className="btn ghost" onClick={onClose}>{tr('Bekor')}</button>
        <button className="btn primary" disabled={busy || !!why || !rules} onClick={submit}>{busy ? tr('Saqlanmoqda…') : tr('Saqlash')}</button>
      </div>
    </Modal>
  )
}

function KpiResults({ month, give = false }) {
  const { user } = useAuth()
  const KEYS = ['hr.kpi', 'hr.give']
  const [stamp, setStamp] = useState(0)
  const [form, setForm] = useState(null)
  const [f, setF] = useState({ employee: '', department: '', kind: '' })
  const params = Object.fromEntries(Object.entries({ month, stamp, ...f }).filter(([, v]) => v !== ''))
  const { data, error } = useFetch('/hr/kpi-results/', params)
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
          {give && canCreate(user, 'hr.give') && <DropMenu label={tr('KPI berish')} icon="plus" items={KIND_LIST.map(([kk, x]) => [x.title, () => setForm({ item: null, kind: kk })])} />}
          <select value={f.employee} onChange={(e) => setF({ ...f, employee: e.target.value })}>
            <option value="">{tr('Xodim: hammasi')}</option>
            {empList.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
          </select>
          <select value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
            <option value="">{tr("Bo'lim: hammasi")}</option>
            {(deps.data || []).map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
          </select>
          <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label={tr('KPI turi')}>
            <option value="">{tr('KPI turi: hammasi')}</option>
            {KIND_LIST.map(([kk, x]) => <option key={kk} value={kk}>{x.title}</option>)}
          </select>
          <span className="muted small">{tr('Oy')}: {tr(MONTHS[Number(month.slice(5, 7)) - 1])} {month.slice(0, 4)}</span>
        </div>
        <table className="t">
          <thead><tr><th>{tr("Xodim / bo'lim")}</th><th>{tr("Ko'rsatkich")}</th><th className="num">{tr("Reja")}</th><th className="num">{tr("Fakt")}</th><th className="num">{tr("Bajarilish")}</th><th className="num">{tr("Bonus")}</th><th /></tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id} className={canEdit(user, KEYS) && !r.template ? 'clickable' : ''} onClick={() => canEdit(user, KEYS) && !r.template && setForm({ item: r, kind: r.kind || 'seller' })}>
                <td>{r.subject}</td>
                <td>{r.template_name}{KINDS[r.kind] && <div className="small muted">{KINDS[r.kind].title}</div>}</td>
                <td className="num">{qty(r.plan)} {r.unit}</td>
                <td className="num">{qty(r.fact)} {r.unit}{r.source_code !== 'manual' && <span className="kpi-auto" title={tr('Avtomatik hisoblanadi')}>{tr('avto')}</span>}</td>
                <td className={'num ' + (Number(r.achievement_pct) < 90 ? 'red' : Number(r.achievement_pct) >= 110 ? 'green' : '')}>{num(r.achievement_pct, 1)}%</td>
                <td className="num bold">{r.template ? `×${num(r.coefficient, 1)}` : r.wage_coefficient !== null && r.wage_coefficient !== undefined
                  ? <>×{num(r.wage_coefficient, 2)}<div className="small muted">{tr('oylikka')}</div></> : <>{money(r.bonus_amount, 'UZS')}<div className="small muted">{num(r.bonus_rate_pct ?? 0, 2)}%</div></>}</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>{canDelete(user, KEYS) && <IconBtn icon="delete" danger title="O'chirish" onClick={() => remove(r)} />}</td>
              </tr>
            ))}
            {!list.length && (
              <tr><td colSpan={7} className="empty">
                {tr("Bu oy uchun KPI kiritilmagan")}
                {canCreate(user, 'hr.give') && give && <> · {tr('KPI berish')}: {KIND_LIST.map(([kk, x], n) => (
                  <Fragment key={kk}>{n > 0 && ' · '}<button className="link-btn" onClick={() => setForm({ item: null, kind: kk })}>{x.title}</button></Fragment>))}</>}
                {!give && <> · {tr("«KPI berish» bo'limida reja bering")}</>}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="legend"><span>{tr("Fakt «avto» belgilida o'zi hisoblanadi: sotuvchi va operator — buyurtmalar (shartnoma summasi), ishlab chiqarish — bajarilgan hajm. Sotuvchi va operator bonusi = fakt × foiz; ishlab chiqarishda oylik koeffitsiyentga ko'paytiriladi. Hammasi oylik vedomostga qo'shiladi.")}</span></div>
      {form?.kind && <KpiAssignForm month={month} kind={form.kind} item={form.item} onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((x) => x + 1); toast(tr('Saqlandi')) }} />}
    </>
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
      {data.closed && <div className="ok-box mclose-banner"><Icon name="check" size={16} /> {tr("Oy yopilgan — vedomost {d} holatida qotirilgan; to'langan summa kassadan yangilanadi", { d: dateTime(data.closed.at) })}</div>}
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
                <td className="num nowrap">
                  {/* qo'lda yozilgan — qalin va yonida "avtomatikka qaytarish" ikonkasi; avtomatik — bo'sh maydon, son placeholder'da */}
                  {r.timesheet && editable && <IconBtn icon="refresh" size={15} title="Avtomatikka qaytarish" onClick={() => save(r, '')} />}
                  <input className={'cell num' + (r.timesheet ? ' bold' : '')} style={{ width: 90 }} inputMode="numeric" disabled={!editable} aria-label={`${r.name}: ${tr('Ishlagan kun')}`}
                    title={r.timesheet ? tr("qo'lda") : tr('avtomatik')}
                    defaultValue={r.timesheet ? r.days : ''} placeholder={String(r.days)} key={`${r.employee}-${month}-${stamp}`}
                    onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                    onBlur={(e) => e.target.value.trim() !== (r.timesheet ? String(r.days) : '') && save(r, e.target.value)} />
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
      <div className="hint">{tr("Ish kuni faqat okladga ta'sir qiladi, shuning uchun ishbay xodimlar bu yerda ko'rinmaydi. Kunlar Kompaniya → Ish kunlari bo'yicha bugungacha o'zi hisoblanadi. Xodim kelmagan kuni bo'lsa, ishlagan kunini qo'lda yozing: u oy oxirigacha shu son bo'lib turadi (qalin raqam). Avtomatikka qaytarish — raqam yonidagi ↺ belgisi.")}</div>
    </>
  )
}

/* Oyni yopish: tekshiruv → yopish (vedomost va KPI qotiriladi) → kerak bo'lsa qayta ochish (ega yoki Direktor, sababi bilan) */
function MonthClose({ onOpenPayroll }) {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const list = useFetch('/hr/month-close/list/', { stamp })
  const months = list.data || []
  const [sel, setSel] = useState(null)
  const month = sel || months.find((m) => !m.current && !m.closed)?.month || months[0]?.month
  const { data, error } = useFetch(month ? '/hr/month-close/' : null, { month, stamp })
  const [reopen, setReopen] = useState(null)
  const [busy, setBusy] = useState(false)
  const act = async (body) => {
    setBusy(true)
    try {
      await api.post('/hr/month-close/action/', { month, ...body })
      toast(body.action === 'close' ? tr('{m} yopildi', { m: monthLabel(month.slice(0, 7)) }) : tr('{m} qayta ochildi', { m: monthLabel(month.slice(0, 7)) }))
      setReopen(null)
      setStamp((s) => s + 1)
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const close = async () => {
    const warn = (data.checks || []).filter((c) => c.level === 'warn').length
    if (!await confirmDialog(tr("{m} yopilsinmi? Shu oy uchun tabel, KPI, avans, ushlanma va bajarilgan ish o'zgartirilmaydi; vedomost shu holatda qotiriladi. Kassadan to'lov qilish mumkin.", { m: monthLabel(month.slice(0, 7)) })
      + (warn ? `\n\n${tr('Diqqat: {n} ta ogohlantirish bor', { n: warn })}` : ''))) return
    act({ action: 'close' })
  }
  if (!list.data) return <Loading error={list.error} />
  const st = data?.state
  const t = data?.totals || {}
  return (
    <div className="mclose">
      <nav className="mclose-list" aria-label={tr('Oylar')}>
        {months.map((m) => (
          <button key={m.month} type="button" className={'mclose-m' + (m.month === month ? ' active' : '')} aria-current={m.month === month ? 'true' : undefined}
            onClick={() => setSel(m.month)}>
            <span>{monthLabel(m.month.slice(0, 7))}</span>
            {m.closed ? <Badge kind="ok">{tr('Yopilgan')}</Badge> : m.current ? <Badge kind="draft">{tr('Joriy')}</Badge> : <Badge kind="neutral">{tr('Ochiq')}</Badge>}
          </button>
        ))}
      </nav>
      <section className="mclose-main card">
        {!data ? <Loading error={error} /> : <>
          <div className="mclose-head">
            <h2>{monthLabel(month.slice(0, 7))}</h2>
            {st?.closed ? <Badge kind="ok">{tr('Yopilgan')}</Badge> : <Badge kind="neutral">{tr('Ochiq')}</Badge>}
            <span className="grow" />
            <button type="button" className="btn" onClick={() => onOpenPayroll(month)}>{tr('Vedomostni ochish')}</button>
            {!st?.closed && canEdit(user, 'hr.close') && (
              <button type="button" className="btn primary" disabled={busy || !data.can_close} title={data.why ? tr(data.why) : ''} onClick={close}>
                <Icon name="check" size={16} /> {tr('Oyni yopish')}</button>
            )}
            {st?.closed && user.is_company_admin && <button type="button" className="btn" disabled={busy} onClick={() => setReopen('')}>{tr('Qayta ochish')}</button>}
          </div>
          {st?.closed && <p className="muted small">{tr('Yopgan')}: <b>{st.closed_by || '—'}</b> · {dateTime(st.closed_at)}. {tr("Vedomost shu holatda qotirilgan; to'langan summa kassadan yangilanib turadi.")}</p>}
          {!st?.closed && data.why && <p className="small amber">{tr(data.why)}</p>}
          <div className="stats mclose-stats">
            <Stat label={tr('Hisoblangan')} value={money(t.accrued, 'UZS')} sub={tr('{n} xodim', { n: data.employees })} />
            <Stat label={tr('KPI bonus')} value={money(t.bonus, 'UZS')} />
            <Stat label={tr("Avans va ushlanma")} value={money(Number(t.advance || 0) + Number(t.deduction || 0), 'UZS')} />
            <Stat label={tr("To'langan")} value={money(t.paid, 'UZS')} />
            <Stat label={tr("To'lanadi")} value={money(t.net, 'UZS')} valueClass={Number(t.net) < 0 ? 'red' : ''} />
          </div>
          {!st?.closed && (
            <div className="mclose-checks">
              <h3>{tr('Yopishdan oldin tekshiring')}</h3>
              {!data.checks.length && <div className="ok-box">✓ {tr("Hammasi joyida — oyni yopish mumkin")}</div>}
              {data.checks.map((c) => (
                <details key={c.key} className={'mclose-check ' + c.level} open={c.level === 'warn' && c.items.length <= 6}>
                  <summary><Icon name={c.level === 'warn' ? 'alert' : 'info'} size={15} /> {tr(c.title)}{c.items.length > 0 && <b> · {c.items.length}</b>}</summary>
                  {c.items.length > 0 && <ul>{c.items.map((x) => <li key={x}>{x}</li>)}</ul>}
                </details>
              ))}
              <p className="hint">{tr("Ogohlantirishlar yopishga to'sqinlik qilmaydi. Yopilgan oyga keyin tabel, KPI, avans/ushlanma va bajarilgan ish yozib bo'lmaydi; xodimga qarz kassadan to'lanaveradi.")}</p>
            </div>
          )}
          {st?.history?.length > 0 && (
            <div className="mclose-hist">
              <h3>{tr('Tarix')}</h3>
              {st.history.slice().reverse().map((h, i) => (
                <div key={i} className="small"><b>{h.action === 'close' ? tr('Yopildi') : tr('Qayta ochildi')}</b> · {h.by} · {dateTime(h.at)}{h.reason && <span className="muted"> — {h.reason}</span>}</div>
              ))}
            </div>
          )}
        </>}
      </section>
      {reopen !== null && (
        <Modal title={tr('{m}: qayta ochish', { m: monthLabel(month.slice(0, 7)) })} onClose={() => setReopen(null)} dialog>
          <label className="kpi-lbl">{tr('Sababi (tarixda qoladi)')}
            <textarea rows={3} value={reopen} onChange={(e) => setReopen(e.target.value)} autoFocus placeholder={tr('Masalan: tabel xato kiritilgan')} />
          </label>
          <div className="form-actions">
            <button className="btn ghost" onClick={() => setReopen(null)}>{tr('Bekor')}</button>
            <button className="btn primary" disabled={busy || reopen.trim().length < 3} onClick={() => act({ action: 'reopen', reason: reopen.trim() })}>{tr('Qayta ochish')}</button>
          </div>
        </Modal>
      )}
    </div>
  )
}

export default function HrPage() {
  const { user } = useAuth()
  const tabs = [['kpi', tr("KPI natijalar"), 'hr.kpi'], ['give', tr("KPI berish"), 'hr.give'], ['payroll', tr("Oylik vedomost"), 'hr.payroll'],
    ['tabel', tr("Davomat (tabel)"), 'hr.timesheet'], ['close', tr('Oyni yopish'), 'hr.close']].filter(([, , key]) => can(user, key))
  const [tab, setTab] = useState(tabs[0]?.[0])
  const [month, setMonth] = useState(monthStartISO())
  return (
    <>
      <div className="tabs section-tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      <div className="page-head">
        <h1>{tabs.find(([k]) => k === tab)?.[1]}</h1>
        <span className="grow" />
        {tab !== 'payroll' && tab !== 'close' && <MonthPicker value={month} onChange={setMonth} />}
      </div>
      {tab === 'kpi' && <KpiResults month={month} />}
      {tab === 'give' && <KpiResults month={month} give />}
      {tab === 'payroll' && <Payroll month={month} onMonth={setMonth} />}
      {tab === 'tabel' && <Timesheets month={month} />}
      {tab === 'close' && <MonthClose onOpenPayroll={(m) => { setMonth(m); setTab('payroll') }} />}
    </>
  )
}
