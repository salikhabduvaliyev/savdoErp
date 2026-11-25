import { useState } from 'react'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, useAuth } from '../../auth'
import EntityForm from '../../components/EntityForm'
import { Badge, Field, Loading, Modal, toast, useFetch } from '../../components/ui'
import { money, qty } from '../../format'
import { t } from '../../i18n'
import Icon, { IconBtn } from '../../components/Icon'
import { DropMenu, SearchSelect } from '../../components/Controls'
import GroupTree, { flatTree } from '../../components/GroupTree'
import { confirmDialog } from '../../components/Confirm'
import { TechCardForm } from './TechCardForm'

const UNITS = [['pcs', t("dona")], ['m', 'm'], ['m2', 'm²'], ['kg', t("kg")], ['set', t("to'plam")]]
const CUR = [['UZS', t("so'm")], ['USD', 'USD']]

/* Texkarta guruhi formasi */
function TechCardGroupForm({ item, groups, onClose, onSaved }) {
  const [v, setV] = useState({ name: item?.name || '', parent: item?.parent || '' })
  const [error, setError] = useState(null)
  const save = async () => {
    try {
      const body = { name: v.name.trim(), parent: v.parent || null }
      item ? await api.patch(`/production/techcard-groups/${item.id}/`, body) : await api.post('/production/techcard-groups/', body)
      onSaved()
    } catch (e) { setError(errorText(e)) }
  }
  return (
    <Modal title={item ? item.name : t('Yangi guruh')} onClose={onClose} dialog>
      {error && <div className="error">{error}</div>}
      <div className="form">
        <Field label={t('Nomi')} full><input autoFocus value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
        <Field label={t('Ichida (ota guruh)')} full>
          <select value={v.parent || ''} onChange={(e) => setV({ ...v, parent: e.target.value })}>
            <option value="">{t('— yuqori daraja —')}</option>
            {flatTree(groups).filter((g) => g.id !== item?.id).map((g) => <option key={g.id} value={g.id}>{'\u00a0'.repeat(g.depth * 3)}{g.name}</option>)}
          </select>
        </Field>
      </div>
      <div className="form-actions">
        <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
        <button type="button" className="btn primary" disabled={!v.name.trim()} onClick={save}>{t('Saqlash')}</button>
      </div>
    </Modal>
  )
}

/* Guruhga ko'chirish (ommaviy) */
function MoveToGroup({ count, groups, onClose, onMove }) {
  const [g, setG] = useState('')
  return (
    <Modal title={t('{n} ta texkartani guruhga ko\'chirish', { n: count })} onClose={onClose} dialog>
      <div className="form">
        <Field label={t('Guruh')} full>
          <select value={g} onChange={(e) => setG(e.target.value)}>
            <option value="">{t('— guruhsiz —')}</option>
            {flatTree(groups).map((x) => <option key={x.id} value={x.id}>{'\u00a0'.repeat(x.depth * 3)}{x.name}</option>)}
          </select>
        </Field>
      </div>
      <div className="form-actions">
        <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
        <button type="button" className="btn primary" onClick={() => onMove(g)}>{t("Ko'chirish")}</button>
      </div>
    </Modal>
  )
}

/* Texkartalar ro'yxati — MoySklad uslubida: chapda guruhlar, yuqorida + Texkarta / + Guruh / Filtr / qidiruv / O'zgartirish */
export function TechCardsTab() {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const empty = { search: '', group: '', product: '', process: '', is_active: 'true' }
  const [f, setF] = useState(empty)
  const [showFilter, setShowFilter] = useState(false)
  const params = Object.fromEntries(Object.entries({ ...f, stamp }).filter(([, x]) => x !== ''))
  const { data, error } = useFetch('/production/techcards/', params)
  const groups = useFetch('/production/techcard-groups/', { stamp })
  const processes = useFetch(showFilter ? '/production/processes/' : null)
  const products = useFetch(showFilter ? '/warehouse/products/' : null, { type: 'product,goods' })
  const [form, setForm] = useState(null)
  const [groupForm, setGroupForm] = useState(null)
  const [moving, setMoving] = useState(false)
  const [sel, setSel] = useState([])
  const rows = data || []
  const gList = groups.data?.results || groups.data || []
  const reload = () => { setStamp((s) => s + 1); setSel([]) }
  const editable = canEdit(user, 'production')
  const toggle = (id) => setSel((x) => (x.includes(id) ? x.filter((y) => y !== id) : [...x, id]))
  const allOn = rows.length > 0 && rows.every((r) => sel.includes(r.id))
  const bulk = async (action, extra = {}) => {
    if (action === 'delete' && !await confirmDialog(t('{n} ta texkarta o\'chirilsinmi?', { n: sel.length }))) return
    try {
      const { data: r } = await api.post('/production/techcards/bulk/', { ids: sel, action, ...extra })
      toast(t('Bajarildi: {n} ta', { n: r.updated }) + (r.errors?.length ? ` · ${r.errors.join('; ')}` : ''), !!r.errors?.length)
      reload()
    } catch (e) { toast(errorText(e), true) }
  }
  const removeGroup = async (g) => {
    if (!await confirmDialog(t('«{n}» guruhi o\'chirilsinmi? Texkartalari guruhsiz qoladi.', { n: g.name }))) return
    try { await api.delete(`/production/techcard-groups/${g.id}/`); if (String(f.group) === String(g.id)) setF({ ...f, group: '' }); reload() } catch (e) { toast(errorText(e), true) }
  }
  const active = Object.entries(f).filter(([k, x]) => !['search', 'group'].includes(k) && x !== empty[k]).length
  const cur = (tc) => tc.cost?.currency || tc.product_currency

  return (
    <>
      <div className="page-head">
        {canCreate(user, 'production') && <button className="btn primary" onClick={() => setForm({ item: null })}><Icon name="plus" size={16} /> {t('Texkarta')}</button>}
        {canCreate(user, 'production') && <button className="btn" onClick={() => setGroupForm({ item: null })}><Icon name="plus" size={16} /> {t('Guruh')}</button>}
        <button className={'btn' + (showFilter ? ' active' : '')} onClick={() => setShowFilter((x) => !x)}>
          <Icon name="filter" size={15} /> {t('Filtr')}{active > 0 && <span className="filter-count">{active}</span>}
        </button>
        <div className="psearch" style={{ maxWidth: 320, minWidth: 220 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={t('Nomi, mahsulot yoki izoh')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
        </div>
        {editable && (
          <DropMenu label={<>{t("O'zgartirish")} <span className="filter-count" style={{ background: sel.length ? 'var(--primary)' : 'var(--muted)' }}>{sel.length}</span></>} items={sel.length ? [
            [t("Guruhga ko'chirish"), () => setMoving(true)],
            [t('Faol qilish'), () => bulk('activate')],
            [t('Nofaol qilish (arxiv)'), () => bulk('deactivate')],
            canDelete(user, 'production') && [t("O'chirish"), () => bulk('delete')],
          ] : []} />
        )}
      </div>

      {showFilter && (
        <div className="filter-panel card">
          <div className="filter-grid">
            <label>{t('Mahsulot')}
              <SearchSelect value={f.product} onChange={(id) => setF({ ...f, product: id || '' })} empty={t('hammasi')}
                options={(products.data?.results || products.data || []).map((p) => ({ value: p.id, label: p.name, sub: p.code }))} />
            </label>
            <label>{t('Texjarayon')}
              <select value={f.process} onChange={(e) => setF({ ...f, process: e.target.value })}>
                <option value="">{t('hammasi')}</option>
                {(processes.data?.results || processes.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
            <label>{t('Holat')}
              <select value={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.value })}>
                <option value="true">{t('Faollar')}</option><option value="false">{t('Nofaollar (arxiv)')}</option><option value="">{t('hammasi')}</option>
              </select>
            </label>
          </div>
          <div className="filter-actions"><span className="grow" /><button className="btn small" onClick={() => setF({ ...empty, group: f.group, search: f.search })}>{t('Tozalash')}</button></div>
        </div>
      )}

      <div className="catalog">
        <GroupTree groups={gList} value={f.group} onPick={(g) => { setF({ ...f, group: g }); setSel([]) }} rootLabel="Texkartalar" rootIcon="production"
          countKey="techcards_count" editable={editable} onEdit={(g) => setGroupForm({ item: g })} onDelete={removeGroup} />
        <div className="table-wrap">
          {!data ? <Loading error={error} /> : (
            <table className="t">
              <thead><tr>
                <th style={{ width: 34 }}><input type="checkbox" checked={allOn} onChange={() => setSel(allOn ? [] : rows.map((r) => r.id))} /></th>
                <th style={{ minWidth: 260 }}>{t('Nomi')}</th>
                <th className="num">{t('Chiqish')}</th>
                <th className="num">{t('Materiallar')}</th>
                <th className="num th-wrap">{t('Mehnat haqi')}</th>
                <th className="num th-wrap">{t('Ishlab chiqarish xarajatlari')}</th>
                <th className="num th-wrap">{t('Tannarx / birlik')}</th>
                <th>{t('Izoh')}</th>
              </tr></thead>
              <tbody>
                {rows.map((tc) => (
                  <tr key={tc.id} className={(editable ? 'clickable' : '') + (sel.includes(tc.id) ? ' selected' : '')} onClick={() => editable && setForm({ item: tc })}>
                    <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={sel.includes(tc.id)} onChange={() => toggle(tc.id)} /></td>
                    <td>
                      <div className="bold">{tc.name}{!tc.is_active && <span className="muted small"> · {t('arxiv')}</span>}</div>
                      <div className="small muted">{tc.product_name}{tc.process_name ? ` · ${tc.process_name}` : ''}{!f.group && tc.group_name ? ` · ${tc.group_name}` : ''}</div>
                    </td>
                    <td className="num">{qty(tc.output_qty)} {t(tc.product_unit)}</td>
                    <td className="num">{tc.cost ? money(tc.cost.materials, cur(tc)) : '—'}</td>
                    <td className="num">{tc.cost ? money(tc.cost.labor, cur(tc)) : '—'}</td>
                    <td className="num">{tc.cost ? money(tc.cost.extra, cur(tc)) : '—'}</td>
                    <td className="num bold">{tc.cost ? money(tc.cost.total, cur(tc)) : '—'}</td>
                    <td className="small muted">{tc.note || ''}</td>
                  </tr>
                ))}
                {!rows.length && <tr><td colSpan={8} className="empty">{f.group || f.search || active ? t("Topilmadi") : t("Texkartalar yo'q. Avval \"Bosqichlar\" va \"Texjarayonlar\"ni to'ldiring.")}</td></tr>}
              </tbody>
            </table>
          )}
        </div>
      </div>
      <div className="legend"><span>{t("Texkarta — mahsulotni ishlab chiqarish retsepti: qaysi materialdan qancha va qaysi bosqichda sarflanadi. Summalar 1 birlik mahsulot uchun.")}</span></div>
      {form && <TechCardForm item={form.item} groups={gList} defaultGroup={f.group && f.group !== 'none' ? f.group : ''}
        onClose={() => { setForm(null); reload() }} onSaved={(d) => { setForm(null); reload(); toast(d ? t('Texkarta saqlandi') : t("O'chirildi")) }} />}
      {groupForm && <TechCardGroupForm item={groupForm.item} groups={gList} onClose={() => setGroupForm(null)} onSaved={() => { setGroupForm(null); reload(); toast(t('Saqlandi')) }} />}
      {moving && <MoveToGroup count={sel.length} groups={gList} onClose={() => setMoving(false)} onMove={(g) => { setMoving(false); bulk('move', { group: g || null }) }} />}
    </>
  )
}

function ProcessForm({ item, onClose, onSaved }) {
  const ops = useFetch('/production/operations/')
  const [v, setV] = useState({ name: item?.name || '', description: item?.description || '', is_active: item?.is_active ?? true })
  const [stages, setStages] = useState(() => item?.stages?.map((s) => ({ key: s.id, operation: s.operation })) || [])
  const [add, setAdd] = useState('')
  const [error, setError] = useState(null)
  const opById = Object.fromEntries((ops.data || []).map((o) => [String(o.id), o]))
  const move = (i, d) => {
    const next = [...stages]
    const j = i + d
    if (j < 0 || j >= next.length) return
    ;[next[i], next[j]] = [next[j], next[i]]
    setStages(next)
  }
  const submit = async (e) => {
    e.preventDefault()
    const payload = { ...v, stages: stages.map((s) => ({ operation: s.operation })) }
    try {
      item ? await api.patch(`/production/processes/${item.id}/`, payload) : await api.post('/production/processes/', payload)
      onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  return (
    <Modal title={item ? `Texjarayon: ${item.name}` : 'Yangi texjarayon'} onClose={onClose}>
      {error && <div className="error">{error}</div>}
      <form onSubmit={submit}>
        <div className="form">
          <Field label={t("Nomi")} full><input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} required autoFocus /></Field>
          <Field label={t("Tavsif")} full><input value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></Field>
        </div>
        <div className="section-title">{t("Bosqichlar ketma-ketligi")}</div>
        <ol style={{ paddingLeft: 22, margin: '8px 0' }}>
          {stages.map((s, i) => (
            <li key={s.key} style={{ padding: '6px 0', borderBottom: '1px solid var(--border)' }}>
              <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <b style={{ flex: 1 }}>{opById[String(s.operation)]?.name || '…'} <span className="muted small">· {opById[String(s.operation)]?.department_name}</span></b>
                <button type="button" className="btn small ghost" onClick={() => move(i, -1)} disabled={i === 0}>↑</button>
                <button type="button" className="btn small ghost" onClick={() => move(i, 1)} disabled={i === stages.length - 1}>↓</button>
                <IconBtn icon="delete" danger title="O\'chirish" onClick={() => setStages(stages.filter((x) => x.key !== s.key))} />
              </span>
            </li>
          ))}
        </ol>
        <div className="filters">
          <div style={{ flex: 1 }}><SearchSelect value={add} onChange={(id) => setAdd(id)} placeholder={t("— bosqich qo'shish —")}
            options={(ops.data || []).map((o) => ({ value: o.id, label: o.name, sub: o.department_name }))} /></div>
          <button type="button" className="btn small" disabled={!add} onClick={() => { setStages([...stages, { key: Math.random(), operation: add }]); setAdd('') }}>{t("Qo'shish")}</button>
        </div>
        <div className="form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t("Bekor")}</button>
          <button className="btn primary" disabled={!stages.length}>{t("Saqlash")}</button>
        </div>
      </form>
    </Modal>
  )
}

export function ProcessesTab() {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/production/processes/', { stamp })
  const [form, setForm] = useState(null)
  const remove = async (p) => {
    if (!await confirmDialog(`"${p.name}" o'chirilsinmi?`)) return
    try { await api.delete(`/production/processes/${p.id}/`); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  if (!data) return <Loading error={error} />
  return (
    <>
      <div className="table-wrap">
        <div className="table-toolbar">{canCreate(user, 'production') && <button className="btn primary small" onClick={() => setForm({ item: null })}>{t("+ Texjarayon")}</button>}</div>
        <table className="t">
          <thead><tr><th>{t("Nomi")}</th><th>{t("Bosqichlar")}</th><th /></tr></thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.id} className="clickable" onClick={() => canEdit(user, 'production') && setForm({ item: p })}>
                <td className="bold">{p.name}{p.description && <div className="small muted">{p.description}</div>}</td>
                <td>{p.stages.map((s, i) => <span key={s.id}>{i > 0 && <span className="muted"> → </span>}<Badge kind="draft">{s.operation_name}</Badge></span>)}</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>{canDelete(user, 'production') && <IconBtn icon="delete" danger title="O\'chirish" onClick={() => remove(p)} />}</td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={3} className="empty">{t("Texjarayonlar yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      {form && <ProcessForm item={form.item} onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((s) => s + 1); toast('Saqlandi') }} />}
    </>
  )
}

/* ------------------------------------------------------------ bosqichlar */
export function StagesTab() {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/production/operations/', { stamp })
  const deps = useFetch('/production/departments/', { stamp, production: 1 })
  const emps = useFetch('/hr/employees/', { is_active: true })
  const [form, setForm] = useState(null)
  const [depForm, setDepForm] = useState(null)
  const remove = async (o) => {
    if (!await confirmDialog(`"${o.name}" o'chirilsinmi?`)) return
    try { await api.delete(`/production/operations/${o.id}/`); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  if (!data || !deps.data) return <Loading error={error || deps.error} />
  return (
    <>
      <div className="table-wrap">
        <div className="table-toolbar">
          {canCreate(user, 'production') && <button className="btn primary small" onClick={() => setForm({ item: null })}>{t("+ Bosqich")}</button>}
        </div>
        <table className="t">
          <thead><tr><th>{t("Bosqich")}</th><th>{t("Bajaruvchi xodimlar")}</th><th>{t("Birlik")}</th><th className="num">{t("Ishbay stavka")}</th><th className="num">{t("Xizmat narxi (smeta)")}</th><th /></tr></thead>
          <tbody>
            {data.map((o) => (
              <tr key={o.id} className="clickable" onClick={() => canEdit(user, 'production') && setForm({ item: o })}>
                <td className="bold">{o.name}{o.description && <div className="small muted">{o.description}</div>}</td>
                <td>{(o.employees_names || []).length ? o.employees_names.join(', ') : <span className="red small">{t('biriktirilmagan')}</span>}</td>
                <td>{t(o.unit_display)}</td>
                <td className="num">{money(o.piece_rate, 'UZS')}</td>
                <td className="num">{money(o.default_rate, o.rate_currency)}</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>{canDelete(user, 'production') && <IconBtn icon="delete" danger title="O\'chirish" onClick={() => remove(o)} />}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="legend"><span>{t("Bosqich — ishlab chiqarishning bitta qadami. Ishbay stavka × bajarilgan miqdor bosqichga biriktirilgan xodimning oyligi va KPI'siga yoziladi.")}</span></div>
      {form && (
        <EntityForm title={form.item ? form.item.name : 'Yangi bosqich'} url="/production/operations/" item={form.item ? { ...form.item, employees: form.item.employees?.length ? form.item.employees : (form.item.employee ? [form.item.employee] : []) } : null}
          fields={[
            { name: 'name', label: t("Nomi"), required: true },
            { name: 'unit', label: t("O'lchov birligi"), type: 'select', options: UNITS, noEmpty: true },
            { name: 'piece_rate', label: t("Ishbay stavka, so'm / birlik"), type: 'number' },
            { name: 'employees', label: t("Bajaruvchi xodimlar (topshiriqda avtomatik tanlanadi, ishbay haq bajargan xodimga)"), type: 'multi', full: true, placeholder: t("+ xodim qo'shish"), options: (emps.data?.results || emps.data || []).map((x) => [x.id, x.full_name]) },
            { name: 'default_rate', label: t("Xizmat narxi (smeta B blok)"), type: 'number' },
            { name: 'rate_currency', label: t("Xizmat narxi valyutasi"), type: 'select', options: CUR, noEmpty: true },
            { name: 'description', label: t("Tavsif"), full: true },
          ]}
          defaults={{ unit: 'pcs', rate_currency: 'UZS', default_rate: 0, piece_rate: 0 }}
          onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((s) => s + 1); toast('Saqlandi') }} />
      )}
      {depForm && (
        <EntityForm title={t("Yangi bo'lim")} url="/production/departments/" item={depForm.item}
          fields={[
            { name: 'name', label: t("Nomi"), required: true },
            { name: 'sequence', label: t("Tartib (10, 20, …)"), type: 'number', required: true },
            { name: 'daily_capacity', label: t("Kunlik sig'im"), type: 'number' },
          ]}
          defaults={{ sequence: (deps.data.length + 1) * 10, daily_capacity: 0 }}
          onClose={() => setDepForm(null)} onSaved={() => { setDepForm(null); setStamp((s) => s + 1); toast('Saqlandi') }} />
      )}
    </>
  )
}
