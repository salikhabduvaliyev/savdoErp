import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, useAuth, can, canDo } from '../../auth'
import { CustomFieldFilter, CustomFieldsManager, formatExtra, useCustomFields } from '../../components/CustomFields'
import { ExportMenu, ImportMenu } from '../../components/Export'
import EntityForm from '../../components/EntityForm'
import PageSettings, { usePageSettings } from '../../components/PageSettings'
import { Loading, Modal, Stat, toast, useFetch } from '../../components/ui'
import { money } from '../../format'
import { ReportCurrencySwitch, useReportCurrency } from '../../currency'
import { t } from '../../i18n'
import { IconBtn } from '../../components/Icon'
import { useLocalTable, usePager } from '../../components/Controls'
import { confirmDialog } from '../../components/Confirm'
import Icon from '../../components/Icon'

const COLUMNS = [
  { key: 'name', label: t("Nomi"), fixed: true },
  { key: 'status', label: t("Holat") },
  { key: 'groups', label: t("Guruhlar") },
  { key: 'phone', label: t("Telefon") },
  { key: 'email', label: t("Email"), hidden: true },
  { key: 'contact', label: t("Mas'ul shaxs"), hidden: true },
  { key: 'inn', label: t("STIR") },
  { key: 'address', label: t("Manzil"), hidden: true },
  { key: 'owner', label: t("Mas'ul xodim"), hidden: true },
  { key: 'orders', label: t("Buyurtmalar") },
  { key: 'receivable', label: t("Bizga qarzi") },
  { key: 'payable', label: t("Bizning qarzimiz") },
]
const SECTIONS = [{ key: 'stats', label: t("Ko'rsatkichlar kartochkalari") }, { key: 'filters', label: t("Filtrlar paneli") }]

function GroupsManager({ onClose, onChanged, editable }) {
  const [stamp, setStamp] = useState(0)
  const groups = useFetch('/crm/groups/', { stamp })
  const statuses = useFetch('/crm/statuses/', { stamp })
  const [form, setForm] = useState(null)
  const refresh = () => { setStamp((s) => s + 1); onChanged() }
  const remove = async (url, name) => {
    if (!await confirmDialog(t('"{n}" o\'chirilsinmi?', { n: name }))) return
    try { await api.delete(url); refresh() } catch (e) { toast(errorText(e), true) }
  }
  const list = (title, rows, url, kind) => (
    <div className="table-wrap" style={{ boxShadow: 'none' }}>
      <div className="table-toolbar"><b>{t(title)}</b><span style={{ flex: 1 }} />
        {editable && <button className="btn primary small" onClick={() => setForm({ kind, item: null })}><Icon name="plus" size={15} /> {t("Qo'shish")}</button>}</div>
      <table className="t">
        <tbody>
          {(rows || []).map((r) => (
            <tr key={r.id}>
              <td><span className="chip-group" style={{ borderColor: r.color, color: r.color }}>{r.name}</span>{r.count !== undefined && <span className="small muted"> · {r.count}</span>}</td>
              <td className="num">{editable && <>
                <IconBtn icon="edit" title="Tahrirlash" onClick={() => setForm({ kind, item: r })} />{' '}
                <IconBtn icon="delete" danger title="O\'chirish" onClick={() => remove(`${url}${r.id}/`, r.name)} />
              </>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  return (
    <Modal noGuard title={t('Guruhlar va holatlar')} onClose={onClose} wide>
      <div className="grid-2" style={{ gridTemplateColumns: '1fr 1fr' }}>
        {list('Guruhlar', groups.data, '/crm/groups/', 'group')}
        {list('Holatlar (voronka)', statuses.data, '/crm/statuses/', 'status')}
      </div>
      {form && (
        <EntityForm title={form.item ? form.item.name : t(form.kind === 'group' ? 'Yangi guruh' : 'Yangi holat')}
          url={form.kind === 'group' ? '/crm/groups/' : '/crm/statuses/'} item={form.item}
          fields={[
            { name: 'name', label: t('Nomi'), required: true },
            { name: 'color', label: t('Rang'), type: 'color' },
            ...(form.kind === 'status' ? [{ name: 'position', label: t('Tartib'), type: 'number' }] : []),
          ]}
          defaults={{ color: form.kind === 'group' ? '#2563eb' : '#f59e0b', position: 0 }}
          onClose={() => setForm(null)} onSaved={() => { setForm(null); refresh() }} />
      )}
    </Modal>
  )
}

export default function CounterpartiesPage() {
  const { user } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ search: '', group: '', status: '', kind: '', is_active: 'true', debt: false })
  const [xf, setXf] = useState({})
  const [stamp, setStamp] = useState(0)
  const [manage, setManage] = useState(false)
  const [fieldsMgr, setFieldsMgr] = useState(false)
  const groups = useFetch('/crm/groups/', { stamp })
  const statuses = useFetch('/crm/statuses/', { stamp })
  const users = useFetch('/auth/users-lookup/')
  const fields = useCustomFields('counterparty', stamp)
  const listFields = fields.filter((x) => x.show_in_list)
  const view = usePageSettings('counterparties', {
    columns: [...COLUMNS, ...listFields.map((x) => ({ key: `x_${x.key}`, label: x.name }))],
    sections: SECTIONS,
  })
  // qarzlar MoySklad kabi bitta saldo — hisobot valyutasida (bugungi kurs)
  const display = useReportCurrency()
  const params = useMemo(() => {
    const p = { with_debt: 1, display, stamp, ...Object.fromEntries(Object.entries(xf).filter(([, v]) => v !== '').map(([k, v]) => [`x_${k}`, v])) }
    for (const k of ['search', 'group', 'status', 'kind', 'is_active']) if (f[k]) p[k] = f[k]
    return p
  }, [f.search, f.group, f.status, f.kind, f.is_active, xf, stamp, display]) // eslint-disable-line react-hooks/exhaustive-deps
  const { data, error } = useFetch('/crm/counterparties/', params)

  const nz = (bag) => bag && Object.values(bag).some((v) => Number(v) !== 0)
  const rows = (data || []).filter((r) => !f.debt || nz(r.receivable) || nz(r.payable))
  // ustun sarlavhasida saralash va filtr (qarz — valyutalar yig'indisi bo'yicha taxminiy tartib)
  const bagSum = (b) => Object.values(b || {}).reduce((a, v) => a + Number(v || 0), 0)
  const cols = useMemo(() => ({
    name: { get: (r) => `${r.name} ${r.code || ''}` }, status: { get: (r) => r.status_name }, groups: { get: (r) => r.group_list.map((g) => g.name).join(', ') },
    phone: { get: (r) => r.phone }, email: { get: (r) => r.email }, contact: { get: (r) => r.contact_person }, inn: { get: (r) => r.inn },
    address: { get: (r) => r.address }, owner: { get: (r) => r.owner_name }, orders: { get: (r) => r.orders_count, type: 'number' },
    receivable: { get: (r) => bagSum(r.receivable), type: 'number' }, payable: { get: (r) => bagSum(r.payable), type: 'number' },
  }), [])
  const tb = useLocalTable(rows, cols)
  const { rows: pageRows, pager } = usePager(tb.rows, 50, JSON.stringify(f) + tb.rows.length)
  const sum = (key) => rows.reduce((a, r) => {
    for (const [c, v] of Object.entries(r[key] || {})) a[c] = (a[c] || 0) + Number(v || 0)
    return a
  }, {})
  const seeDebt = can(user, 'counterparties.balance')
  const show = (k) => (seeDebt || !['receivable', 'payable'].includes(k)) && view.show(k)

  const remove = async (item) => {
    if (!await confirmDialog(t('"{n}" o\'chirilsinmi?', { n: item.name }))) return
    try { await api.delete(`/crm/counterparties/${item.id}/`); toast(t("O'chirildi")); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  const debtCell = (bag) => (
    <>
      {Object.entries(bag || {}).filter(([, v]) => Number(v)).map(([c, v], i) => <div key={c} className={i ? 'usd-line' : ''}>{money(v, c)}</div>)}
      {!nz(bag) && <span className="muted">—</span>}
    </>
  )

  return (
    <>
      <div className="page-head">
        <h1>{t('Kontragentlar')}</h1>
        <span className="grow" />
        {seeDebt && <ReportCurrencySwitch compact />}
        {canDo(user, 'counterparties', 'import') && <ImportMenu url="/crm/counterparties/" name="kontragentlar" canUpdate={canEdit(user, 'counterparties')} canCreate={canCreate(user, 'counterparties')}
          onDone={() => setStamp((s) => s + 1)} />}
        {canDo(user, 'counterparties', 'export') && <ExportMenu url="/crm/counterparties/" name="kontragentlar" params={{ ...params, debt: f.debt ? 1 : undefined }} />}
        {canEdit(user, 'counterparties.groups') && <button className="btn" onClick={() => setManage(true)}>{t('Guruhlar va holatlar')}</button>}
        {canCreate(user, 'counterparties') && <button className="btn primary" onClick={() => nav('/counterparties/new')}><Icon name="plus" size={16} /> {t('Kontragent')}</button>}
        <PageSettings view={view} extra={canEdit(user, 'settings.fields') && (
          <button className="link-btn small" onClick={() => setFieldsMgr(true)}>{t("Qo'shimcha maydonlar…")}</button>
        )} />
      </div>

      {show('stats') && (
        <div className="stats">
          <Stat label={t('Kontragentlar')} value={rows.length} />
          {seeDebt && <Stat label={t('Bizga qarzi (debitor)')} bag={sum('receivable')} />}
          {seeDebt && <Stat label={t('Bizning qarzimiz (kreditor)')} bag={sum('payable')} />}
        </div>
      )}

      <div className="filters" style={{ marginBottom: 10 }}>
        <button className={'chip' + (!f.group ? ' on' : '')} onClick={() => setF({ ...f, group: '' })}>{t('Hammasi')}</button>
        {(groups.data || []).map((g) => (
          <button key={g.id} className={'chip' + (String(f.group) === String(g.id) ? ' on' : '')} onClick={() => setF({ ...f, group: String(f.group) === String(g.id) ? '' : g.id })}>
            <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: 4, background: g.color, marginRight: 6 }} />{g.name} <span className="muted">{g.count}</span>
          </button>
        ))}
      </div>

      <div className="table-wrap">
        {show('filters') && (
          <div className="table-toolbar filters">
            <input placeholder={t('Nomi, telefon, STIR…')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} style={{ width: 220 }} />
            <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
              <option value="">{t('Holat: hammasi')}</option>
              {(statuses.data || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="">{t('Turi: hammasi')}</option>
              <option value="individual">{t('Jismoniy shaxs')}</option>
              <option value="legal">{t('Yuridik shaxs')}</option>
            </select>
            <select value={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.value })}>
              <option value="true">{t('Faollar')}</option><option value="false">{t('Nofaollar')}</option><option value="">{t('Hammasi')}</option>
            </select>
            {fields.filter((x) => x.filterable).map((x) => (
              <CustomFieldFilter key={x.id} f={x} value={xf[x.key]} users={users.data || []} onChange={(v) => setXf({ ...xf, [x.key]: v })} />
            ))}
            {seeDebt && <button className={'chip' + (f.debt ? ' on' : '')} onClick={() => setF({ ...f, debt: !f.debt })}>{t('Qarzi borlar')}</button>}
          </div>
        )}
        {!data ? <Loading error={error} /> : (
          <table className={view.tableClass}>
            <thead>
              <tr>
                {tb.head('name', t('Nomi'))}
                {show('status') && tb.head('status', t('Holat'))}
                {show('groups') && tb.head('groups', t('Guruhlar'))}
                {show('phone') && tb.head('phone', t('Telefon'))}
                {show('email') && tb.head('email', t('Email'))}
                {show('contact') && tb.head('contact', t("Mas'ul shaxs"))}
                {show('inn') && tb.head('inn', t('STIR'))}
                {show('address') && tb.head('address', t('Manzil'))}
                {show('owner') && tb.head('owner', t("Mas'ul xodim"))}
                {listFields.filter((x) => show(`x_${x.key}`)).map((x) => <th key={x.id}>{x.name}</th>)}
                {show('orders') && tb.head('orders', t('Buyurtmalar'), 'num')}
                {show('receivable') && tb.head('receivable', t('Bizga qarzi'), 'num')}
                {show('payable') && tb.head('payable', t('Bizning qarzimiz'), 'num')}
                <th />
              </tr>
            </thead>
            <tbody>
              {pageRows.map((r) => (
                <tr key={r.id} className="clickable" onClick={() => nav(`/counterparties/${r.id}`)}>
                  <td><div className="bold">{r.name}{!r.is_active && <span className="muted small"> ({t('nofaol')})</span>}</div><div className="small muted">{t(r.kind_display)}{r.code ? ` · ${r.code}` : ''}</div></td>
                  {show('status') && <td>{r.status_name ? <span className="status-pill" style={{ background: r.status_color }}>{r.status_name}</span> : '—'}</td>}
                  {show('groups') && <td>{r.group_list.map((g) => <span key={g.id} className="chip-group" style={{ borderColor: g.color, color: g.color, marginRight: 4 }}>{g.name}</span>)}</td>}
                  {show('phone') && <td>{r.phone || '—'}</td>}
                  {show('email') && <td>{r.email || '—'}</td>}
                  {show('contact') && <td>{r.contact_person || '—'}</td>}
                  {show('inn') && <td>{r.inn || '—'}</td>}
                  {show('address') && <td className="small">{r.address || '—'}</td>}
                  {show('owner') && <td>{r.owner_name || '—'}</td>}
                  {listFields.filter((x) => show(`x_${x.key}`)).map((x) => <td key={x.id}>{formatExtra(x, r.extra?.[x.key], users.data || [])}</td>)}
                  {show('orders') && <td className="num">{r.orders_count || '—'}</td>}
                  {show('receivable') && <td className="num bold">{debtCell(r.receivable)}</td>}
                  {show('payable') && <td className="num bold">{debtCell(r.payable)}</td>}
                  <td className="num" onClick={(e) => e.stopPropagation()}>
                    {canDelete(user, 'counterparties') && <IconBtn icon="delete" danger title="O\'chirish" onClick={() => remove(r)} />}
                  </td>
                </tr>
              ))}
              {!tb.rows.length && <tr><td colSpan={20} className="empty">{t('Topilmadi')}</td></tr>}
            </tbody>
          </table>
        )}
        {pager}
      </div>
      <div className="legend">{seeDebt && <span>{t('Manfiy (yashil) qarz — avans (ortiqcha to\'lov).')}</span>}<span>{t("Hujjatlarda ishlatilgan kontragentni o'chirib bo'lmaydi — nofaol qiling.")}</span></div>
      {manage && <GroupsManager editable={canEdit(user, 'counterparties.groups')} onClose={() => setManage(false)} onChanged={() => setStamp((s) => s + 1)} />}
      {fieldsMgr && (
        <Modal noGuard title={t("Qo'shimcha maydonlar")} onClose={() => { setFieldsMgr(false); setStamp((s) => s + 1) }} wide>
          <CustomFieldsManager entity="counterparty" />
        </Modal>
      )}
    </>
  )
}
