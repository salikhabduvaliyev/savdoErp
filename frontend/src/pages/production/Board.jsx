import { useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, canEdit, scopeOf, useAuth } from '../../auth'
import { Badge, Loading, Modal, Progress, Stat, toast, useFetch, ReportMoney } from '../../components/ui'
import { date, money, pct, qty, shortDate, todayISO, dateTime } from '../../format'
import { DateInput } from '../../components/Inputs'
import { cleanNum } from '../../components/DocEditor'
import { t as tr } from '../../i18n'
import { promptDialog } from '../../components/Confirm'
import WageHint from './WageHint'
import ExtraMaterials, { extraPayload } from './ExtraMaterials'

/* Bo'lim ekrani (ishni boshlash): katta tugmalar, ketma-ket bosqichlar, ijrochi — kirgan xodim */
function TaskCard({ t, onDone, employees, me, worker, canWork, canExtra, canOrder }) {
  const ready = Number(t.flow?.ready ?? t.remaining)
  const [done, setDone] = useState('')
  const assigned = (t.assigned || []).map((x) => ({ id: x.id, full_name: x.name }))
  // bir topshiriqni bir necha xodim qismlab bajarishi mumkin: har bir "Bajarildi" shu qismni bajarganga yoziladi
  const self = !!(worker && me)   // ishchi o'zi bosadi — haq faqat o'ziga
  const others = employees.filter((e) => !assigned.some((a) => a.id === e.id))
  const pool = self ? [me] : [...assigned, ...others]
  const myEmp = self ? String(me.id) : t.executor ? String(t.executor) : assigned.length === 1 ? String(assigned[0].id)
    : me && assigned.some((e) => e.id === me.id) ? String(me.id) : ''
  const [extra, setExtra] = useState([])
  const [emp, setEmp] = useState(myEmp)
  const [busy, setBusy] = useState(false)
  const call = async (action, body) => {
    setBusy(true)
    try {
      const { data } = await api.post(`/production/tasks/${t.id}/${action}/`, body)
      toast(`${t.job_number ? '№' + t.job_number : t.order_number}: ${tr(data.status_display)}`)
    } catch (e) {
      const st = e?.response?.status
      toast(st === 409 ? tr('Material yetishmaydi — zayavka ishlab chiqarish menejeriga yuborildi') : errorText(e), true)
    }
    setBusy(false)
    onDone()
  }
  const unit = tr(t.unit)
  const amount = done === '' ? ready : Number(done)
  const running = ['in_progress', 'paused'].includes(t.status)
  const waitingPrev = t.flow?.prev && ready <= 0 && Number(t.remaining) > 0
  return (
    <div className={'tcard ' + t.status + (waitingPrev ? ' waiting-prev' : '')}>
      <div className="tcard-head">
        <div>
          <div className="tcard-title">{t.job_title || `${tr('Buyurtma')} №${t.order_number}`}</div>
          <div className="tcard-sub">
            {t.job_number && <>№{t.job_number}</>}
            {!t.order && t.client_name && <> · {t.client_name}</>}
            {t.order && <> · {canOrder ? <Link to={`/orders/${t.order}`}>{tr('Buyurtma')} №{t.order_number}</Link> : <>{tr('Buyurtma')} №{t.order_number}</>} · {t.client_name}</>}
          </div>
        </div>
        <Badge kind={t.status}>{tr(t.status_display)}</Badge>
      </div>

      <div className="tcard-flow">
        {t.flow?.prev && <span className="muted">{t.flow.prev} ✓ {qty(t.flow.prev_done)}</span>}
        <span className="cur">● {t.operation_name}</span>
        {t.flow?.next && <span className="muted">→ {t.flow.next}</span>}
      </div>

      <div className="tcard-nums">
        <div><small>{tr('Reja')}</small><b>{qty(t.plan_qty)} {unit}</b></div>
        <div><small>{tr('Bajarildi')}</small><b className="green">{qty(t.done_qty)}</b></div>
        <div><small>{tr('Hozir bajarsa bo\'ladi')}</small><b className={ready > 0 ? '' : 'muted'}>{qty(ready)}</b></div>
        <div><small>{tr('Muddat')}</small><b className={t.is_overdue ? 'red' : ''}>{shortDate(t.deadline)}</b></div>
      </div>
      <Progress value={t.progress} big />
      {(t.done_by || []).length > 0 && (
        <div className="tcard-doneby">{tr('Bajarganlar')}: {t.done_by.map((d, i) => <span key={d.id}>{i > 0 && ', '}<b>{d.name}</b> {qty(d.qty)} {unit}</span>)}</div>
      )}

      {(t.materials.length > 0 || t.drawing || (t.order_files || []).length > 0) && (
        <div className="tcard-mats">
          {t.materials.map((m) => <span key={m.name} className="mat-chip">{m.name} <b>{qty(m.qty)} {tr(m.unit)}</b></span>)}
          {t.drawing && <a href={t.drawing} target="_blank" rel="noreferrer">{tr('Chizma')}</a>}
          {(t.order_files || []).map((f) => <a key={f.id} href={f.url} target="_blank" rel="noreferrer" style={{ marginLeft: 8 }}>📎 {f.name}</a>)}
        </div>
      )}
      {t.status === 'blocked' && <div className="warn-box">{t.blocked_reason}</div>}
      {waitingPrev && <div className="hint">{tr('Oldingi bosqich ({d}) tugatishini kuting', { d: t.flow.prev })}</div>}

      {canWork && <div className="tcard-actions">
        {['waiting', 'paused', 'blocked'].includes(t.status) && (
          <button className="btn primary huge" disabled={busy || waitingPrev} onClick={() => call('start')}>
            ▶ {t.status === 'blocked' ? tr('Qayta tekshirish') : t.status === 'paused' ? tr('Davom ettirish') : tr('Boshlash')}
          </button>
        )}
        {running && (
          <>
            <div className="qty-stepper">
              <button onClick={() => setDone(String(Math.max(0, amount - 1)))}>−</button>
              <input inputMode="decimal" value={done === '' ? cleanNum(ready) : done} onChange={(e) => setDone(e.target.value)} />
              <button onClick={() => setDone(String(Math.min(ready, amount + 1)))}>+</button>
              <span className="muted">{unit}</span>
            </div>
            <select className="emp-select" value={emp} disabled={self} onChange={(e) => setEmp(e.target.value)}
              aria-label={tr('Kim bajardi')} title={tr("Shu qismni kim bajardi — ishbay haq shu xodimga yoziladi. Qolganini boshqa xodim yozishi mumkin")}>
              {self ? <option value={me.id}>{me.full_name} ({tr('men')})</option> : <>
                <option value="">{tr('Kim bajardi: tanlang')}</option>
                {assigned.length > 0 && others.length > 0
                  ? <><optgroup label={tr('Bosqich xodimlari')}>{assigned.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}</optgroup>
                    <optgroup label={tr('Boshqa xodimlar')}>{others.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}</optgroup></>
                  : pool.map((x) => <option key={x.id} value={x.id}>{x.full_name}{me && x.id === me.id ? ` (${tr('men')})` : ''}</option>)}
              </>}
            </select>
            <button className="btn success huge" disabled={busy || !(amount > 0) || amount > ready || (!self && !emp)}
              onClick={() => { call('complete', { qty: amount, employee: emp || undefined, extra_materials: extraPayload(extra) }); setDone(''); setExtra([]) }}>
              ✓ {tr('Bajarildi')} {qty(amount)} {unit}{extraPayload(extra).length > 0 && ` · +${extraPayload(extra).length} ${tr('material')}`}
            </button>
            {t.status === 'in_progress' && (
              <button className="btn huge-ghost" disabled={busy} onClick={async () => { const r = await promptDialog(tr("To'xtatish sababi:")); if (r !== null) call('pause', { reason: r }) }}>❚❚ {tr("To'xtatish")}</button>
            )}
          </>
        )}
      </div>}
      {canWork && running && <WageHint rate={t.piece_rate} amount={Math.min(amount, ready)} unit={unit}
        name={pool.find((x) => String(x.id) === String(emp))?.full_name || (!assigned.length && me?.full_name)} />}
      {canWork && canExtra && running && <ExtraMaterials compact value={extra} onChange={setExtra} />}
      {running && amount > ready && <div className="red small">{tr('Oldingi bosqichdan faqat {n} keldi', { n: qty(ready) })}</div>}
    </div>
  )
}

/* Bo'lim ekrani: tablar — bosqichlar (bosqich yaratilsa o'zi chiqadi). Ishchi faqat o'ziga biriktirilganini ko'radi (backend cheklaydi) */
export function DeptBoard() {
  const { user } = useAuth()
  const me = user.employee
  const worker = scopeOf(user, 'production.board') === 'own'
  const canWork = canEdit(user, 'production.board')
  const canExtra = canEdit(user, 'production.extra')
  const [op, setOp] = useState('')
  const [stamp, setStamp] = useState(0)
  const ops = useFetch('/production/operations/')
  const tasks = useFetch('/production/tasks/', { active: 1, stamp })
  const employees = useFetch('/hr/employees/', { is_active: true, department: worker ? user.department || '' : '' })

  const all = tasks.data || []
  const count = (id) => all.filter((x) => x.operation === id).length
  const stages = (ops.data?.results || ops.data || [])
    .filter((o) => !worker || count(o.id) > 0 || (me && (o.employees || []).includes(me.id)))
  const current = stages.find((o) => o.id === op)
  const order = { in_progress: 0, paused: 1, waiting: 2, blocked: 3 }
  const list = all.filter((x) => !current || x.operation === current.id).sort((a, b) => order[a.status] - order[b.status])

  return (
    <>
      <div className="board-head">
        <div>
          <h1>{current ? current.name : worker ? tr('Mening ishlarim') : tr('Barcha bosqichlar')}</h1>
          <div className="muted">{tr('Bugun')}, {date(todayISO())} · {me ? me.full_name : user.full_name}</div>
        </div>
        <span className="grow" />
        {stages.length > 1 && (
          <div className="dep-tabs">
            <button className={current ? '' : 'active'} onClick={() => setOp('')}>{tr('Hammasi')} ({all.length})</button>
            {stages.map((o) => (
              <button key={o.id} className={current?.id === o.id ? 'active' : ''} onClick={() => setOp(o.id)}>{o.name} ({count(o.id)})</button>
            ))}
          </div>
        )}
      </div>
      {worker && !me && <div className="warn-box" style={{ marginBottom: 12 }}>{tr("Login xodimga bog'lanmagan — ishlar ko'rinishi uchun Kompaniya → Xodimlar'da xodimga shu loginni bering")}</div>}
      {!tasks.data ? <Loading error={tasks.error} /> : list.length ? (
        <div className="tcards">
          {list.map((t) => <TaskCard key={t.id + ':' + stamp} t={t} me={me} worker={worker} canWork={canWork} canExtra={canExtra} canOrder={can(user, 'orders')} employees={employees.data?.results || employees.data || []} onDone={() => setStamp((s) => s + 1)} />)}
        </div>
      ) : (
        <div className="card empty">{worker ? tr("Sizga biriktirilgan faol ish yo'q") : tr("Faol topshiriqlar yo'q")}</div>
      )}
    </>
  )
}

function StatusOrders({ st, onClose }) {
  return (
    <Modal noGuard title={`${tr(st.label)} — ${st.count} ${tr('ta buyurtma')}`} onClose={onClose} dialog wide>
      <div className="small muted" hidden={!st.amount} style={{ marginBottom: 8 }}>{tr('Summa')}: <ReportMoney bag={st.amount} inline /> · {tr('Qarz')}: <ReportMoney bag={st.debt} inline /></div>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>№</th><th>{tr('Mijoz')}</th><th>{tr('Sana')}</th><th>{tr('Muddat')}</th><th>{tr('Menejer')}</th><th className="num">{tr('Summa')}</th><th className="num">{tr('Qarz')}</th></tr></thead>
          <tbody>
            {st.orders.map((o) => (
              <tr key={o.id}>
                <td><Link to={`/orders/${o.id}`}>{o.number}</Link></td>
                <td>{o.client}</td>
                <td className="small dt-cell">{dateTime(o.date, o.time)}</td>
                <td className={'small' + (o.overdue_days ? ' red' : '')}>{date(o.plan_date)}{o.overdue_days ? ` · ${o.overdue_days} ${tr('kun kechikkan')}` : ''}</td>
                <td className="small">{o.manager || '—'}</td>
                <td className="num bold">{o.amount === null ? '—' : money(o.amount, o.currency)}</td>
                <td className={'num' + (Number(o.debt) > 0 ? ' red' : '')}>{o.debt === null ? '—' : money(o.debt, o.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Modal>
  )
}

/* Muddat ogohlantirishi: qizil — topshirish kuni bugun yoki o'tgan, sariq — yaqin kunlarda. Bor bo'lsa yurakdek "urib" turadi */
function dayText(n) {
  if (n < 0) return tr("{n} kun kechikkan", { n: -n })
  if (n === 0) return tr("bugun topshiriladi")
  if (n === 1) return tr("ertaga")
  return tr("{n} kun qoldi", { n })
}

function DeadlineCard({ kind, title, rows }) {
  const [all, setAll] = useState(false)
  const shown = all ? rows : rows.slice(0, 5)
  return (
    <section className={`card deadline-card is-${kind}` + (rows.length ? ' is-pulse' : ' is-empty')} aria-live="polite">
      <div className="deadline-head">
        <span className="deadline-heart" aria-hidden="true" />
        <h2>{title}</h2>
        <span className="deadline-count">{rows.length}</span>
      </div>
      {rows.length ? (
        <ul className="deadline-list">
          {shown.map((r) => (
            <li key={r.order}>
              <Link to={`/orders/${r.order}`}>№{r.number}</Link>
              <span className="deadline-client">{r.client}</span>
              <span className="deadline-days">{dayText(r.days)}</span>
              <span className="small muted">{date(r.plan_date)} · {tr(r.status)}</span>
            </li>
          ))}
        </ul>
      ) : <div className="muted small">{tr("Yo'q")}</div>}
      {rows.length > 5 && (
        <button type="button" className="btn small ghost" onClick={() => setAll(!all)}>
          {all ? tr("Qisqartirish") : tr("Yana {n} ta", { n: rows.length - 5 })}
        </button>
      )}
    </section>
  )
}

function DeadlineAlerts({ d }) {
  if (!d) return null
  return (
    <div className="deadline-grid">
      <DeadlineCard kind="late" title={tr("Muddati bugun yoki o'tib ketgan")} rows={d.late} />
      <DeadlineCard kind="soon" title={tr("Muddati yaqin: {n} kun ichida", { n: d.soon_days })} rows={d.soon} />
    </div>
  )
}

/* boss — rahbar (asosiy Dashboard): buyurtmalar statuslari summalari bilan; aks holda — xodimlar uchun, pulsiz */
export function ProductionDashboard({ title = true, boss = false }) {
  const [f, setF] = useState({ date_from: '', date_to: '', manager: '', department: '' })
  const params = Object.fromEntries(Object.entries({ ...f, boss: boss ? 1 : '' }).filter(([, v]) => v))
  const { data, error } = useFetch('/dashboard/production/', params)
  const users = useFetch(boss ? '/auth/users-lookup/' : null)
  const deps = useFetch(boss ? null : '/production/departments/', { production: 1 })
  const [open, setOpen] = useState(null)
  if (!data) return <Loading error={error} />
  const defectBad = data.defect_pct !== null && data.defect_pct > data.defect_norm_pct
  const tone = (p) => (p >= 90 ? 'ok' : p < 50 ? 'warn' : '')
  return (
    <>
      {title && <div className="page-head"><h1>{tr("Ishlab chiqarish dashboardi")}</h1></div>}
      <DeadlineAlerts d={data.deadlines} />
      {boss && <>
      <div className="filters" style={{ marginBottom: 12 }}>
        <span className="small muted">{tr('Buyurtma sanasi')}:</span>
        <DateInput value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} placeholder={tr('dan')} style={{ width: 150 }} />
        <DateInput value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} placeholder={tr('gacha')} style={{ width: 150 }} />
        <select value={f.manager} onChange={(e) => setF({ ...f, manager: e.target.value })}>
          <option value="">{tr('Menejer: hammasi')}</option>
          {(users.data || []).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}
        </select>
        {(f.date_from || f.date_to || f.manager) && <button className="btn small ghost" onClick={() => setF({ date_from: '', date_to: '', manager: '' })}>{tr('Tozalash')}</button>}
        <span className="small muted">{f.date_from || f.date_to ? tr('davrdagi barcha buyurtmalar') : tr('osilib turgan (topshirilmagan) buyurtmalar')}</span>
      </div>
      <div className="status-tiles">
        {data.statuses.map((s) => (
          <button key={s.id} type="button" className="card status-tile" onClick={() => setOpen(s)} title={tr("Ko'rish")}>
            <div className="status-tile-head"><span className="grp-dot" style={{ background: s.color }} /> {tr(s.label)}</div>
            <div className="status-tile-count">{s.count} <span className="small muted">{tr('ta')}</span></div>
            {s.amount && <div className="small"><ReportMoney bag={s.amount} inline /></div>}
            {Object.values(s.debt || {}).some((x) => Number(x) > 0) && <div className="small red">{tr('qarz')}: <ReportMoney bag={s.debt} inline /></div>}
          </button>
        ))}
        {!data.statuses.length && <div className="card muted">{tr("Buyurtmalar yo'q")}</div>}
      </div>
      </>}
      {!boss && (() => {
        const ts = data.tasks_by_status || {}
        const tiles = [['waiting', tr('Kutilmoqda'), 'var(--muted)'], ['in_progress', tr('Jarayonda'), 'var(--primary)'],
          ['paused', tr("To'xtatilgan"), '#d97706'], ['blocked', tr("Material yo'q"), 'var(--red)'], ['done_today', tr('Bugun tugatildi'), 'var(--green)']]
        return <>
          <div className="filters" style={{ marginBottom: 12 }}>
            <select value={f.department} onChange={(e) => setF({ ...f, department: e.target.value })}>
              <option value="">{tr("Bo'lim: hammasi")}</option>
              {(deps.data?.results || deps.data || []).map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
          </div>
          <div className="status-tiles">
            {tiles.map(([k, l, c]) => (
              <div key={k} className="card status-tile" style={{ cursor: 'default' }}>
                <div className="status-tile-head"><span className="grp-dot" style={{ background: c }} /> {l}</div>
                <div className="status-tile-count">{ts[k] || 0} <span className="small muted">{tr('ta ish')}</span></div>
              </div>
            ))}
          </div>
        </>
      })()}
      {open && <StatusOrders st={open} onClose={() => setOpen(null)} />}
      <div className="stats">
        <Stat label={tr("Reja bajarilishi")} value={pct(data.plan_completion_pct)} sub={tr("bugungi reja / fakt")} />
        <Stat label={tr("Muddatida topshirish")} value={pct(data.on_time_pct)} sub={tr("oxirgi 30 kun")} />
        <Stat label={tr("Brak")} value={pct(data.defect_pct)} valueClass={defectBad ? 'red' : ''} sub={tr("me'yor: {n}%", { n: data.defect_norm_pct })} />
      </div>
      <div className="grid-2">
        <div className="card">
          <h2>{tr("Bo'limlar yuklamasi / bajarilish")}</h2>
          {data.departments.map((d) => (
            <div key={d.id} className="dept-row">
              <div className="top"><span>{d.name}</span><span className="muted">{pct(d.progress_pct)} · {tr("navbatda {n} ta", { n: d.queue })}</span></div>
              <Progress value={(d.progress_pct || 0) / 100} big tone={tone(d.progress_pct)} />
            </div>
          ))}
          {!data.departments.length && <div className="muted">{tr("Bo'limlar hali yaratilmagan")}</div>}
        </div>
        <div>
          <div className="card">
            <h2>{tr("To'xtab qolgan buyurtmalar")}</h2>
            <ul className="list-plain">
              {data.stalled.map((s, i) => (
                <li key={i}><Link to={`/orders/${s.order}`}>{s.number}</Link> · {s.client} · <span className="red">{s.reason}</span></li>
              ))}
              {!data.stalled.length && <li className="muted">{tr("Yo'q")}</li>}
            </ul>
          </div>
          <div className="card">
            <h2>{tr("Material sarfi: me'yor va haqiqat")}</h2>
            <ul className="list-plain">
              {data.consumption.map((c) => (
                <li key={c.material}>
                  {c.material}: <span className={c.deviation_pct > 0 ? 'red' : 'green'}>{c.deviation_pct > 0 ? '+' : ''}{pct(c.deviation_pct)}</span>
                  <span className="muted small"> ({qty(c.fact)} / {qty(c.norm)})</span>
                </li>
              ))}
              {!data.consumption.length && <li className="muted">{tr("Ma'lumot yo'q")}</li>}
            </ul>
          </div>
        </div>
      </div>
      {!boss && (
        <div className="card" style={{ marginTop: 16 }}>
          <h2>{tr('Navbatdagi ishlar')}</h2>
          <div className="table-wrap" style={{ boxShadow: 'none' }}>
            <table className="t">
              <thead><tr><th>{tr('Ish')}</th><th>{tr('Bosqich')}</th><th>{tr("Bo'lim")}</th><th>{tr('Xodim')}</th><th className="num">{tr('Bajarildi / reja')}</th><th>{tr('Muddat')}</th><th>{tr('Holat')}</th></tr></thead>
              <tbody>
                {(data.queue || []).map((q) => (
                  <tr key={q.id}>
                    <td>{q.order ? <Link to={`/orders/${q.order}`}>{q.title}</Link> : q.title}</td>
                    <td>{q.operation}</td><td className="small">{q.department}</td><td className="small">{q.employee || '—'}</td>
                    <td className="num">{qty(q.done_qty)} / {qty(q.plan_qty)} {tr(q.unit)}</td>
                    <td className={q.is_overdue ? 'red' : ''}>{date(q.deadline)}</td>
                    <td><Badge kind={q.status}>{tr(q.status_display)}</Badge></td>
                  </tr>
                ))}
                {!data.queue?.length && <tr><td colSpan={7} className="empty">{tr("Navbatda ish yo'q")}</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  )
}
