import { useEffect, useState } from 'react'
import api, { errorText } from '../../api'
import { can, canEdit, useAuth } from '../../auth'
import { FieldForm } from '../../components/CustomFields'
import { STANDARD_FIELDS } from '../../components/FieldConfig'
import EntityForm from '../../components/EntityForm'
import Icon, { IconBtn } from '../../components/Icon'
import { Badge, Field, Loading, Modal, toast, useFetch, DialogMode } from '../../components/ui'
import { dateTime } from '../../format'
import { t } from '../../i18n'
import Currencies from './Currencies'
import { confirmDialog } from '../../components/Confirm'
import { NumInput } from '../../components/Inputs'
import { Avatar, MyProfile, UserModal } from './Profile'

const SECTIONS = [
  { grp: 'Shaxsiy', items: [['profile', t("Mening profilim"), 'user']] },
  { grp: 'Jamoa', items: [['users', t("Foydalanuvchilar"), 'user'], ['roles', t("Rollar va huquqlar"), 'roles']] },
  { grp: 'Tizim', items: [['general', t("Umumiy sozlamalar"), 'sliders'], ['fields', t("Maydonlar"), 'orders'], ['tariffs', t("Tariflar"), 'currency'], ['rates', t("Valyutalar"), 'currency'], ['refs', t("Ma'lumotnomalar"), 'book']] },
]
const ACTIONS = [['view', t("Ko'rish")], ['create', t("Yaratish")], ['edit', t("Tahrirlash")], ['delete', t("O'chirish")]]

/** Login / parol / rol / filiallar — Kompaniya → Xodim formasida ham ishlatiladi */
// eslint-disable-next-line react-refresh/only-export-components
export function AccessFields({ access, setAccess, roles, isNew, branches = [] }) {
  const toggleBranch = (id) => {
    const set = new Set(access.branches || [])
    set.has(id) ? set.delete(id) : set.add(id)
    setAccess({ ...access, branches: [...set] })
  }
  return (
    <>
      <Field label={t("Login")}>
        <input value={access.username} onChange={(e) => setAccess({ ...access, username: e.target.value.trim() })} required autoComplete="off" />
      </Field>
      <Field label={isNew ? 'Parol (kamida 8 belgi)' : "Yangi parol (o'zgartirmasangiz bo'sh qoldiring)"}>
        <input type="password" value={access.password} onChange={(e) => setAccess({ ...access, password: e.target.value })} required={isNew} autoComplete="new-password" />
      </Field>
      <Field label={t("Rol")}>
        <select value={access.role} onChange={(e) => setAccess({ ...access, role: e.target.value })} required>
          <option value="">{t("— tanlang —")}</option>
          {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      </Field>
      {branches.length > 1 && (
        <div className="full">
          <div className="small muted" style={{ marginBottom: 6 }}>{t("Ruxsat etilgan filiallar (hech biri belgilanmasa — barcha filiallar)")}</div>
          <div className="filters">
            {branches.map((b) => (
              <button key={b.id} type="button" className={'chip' + ((access.branches || []).includes(b.id) ? ' on' : '')} onClick={() => toggleBranch(b.id)}>
                {b.name}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="full">
        <label className="check">
          <input type="checkbox" checked={access.is_active} onChange={(e) => setAccess({ ...access, is_active: e.target.checked })} />
          Faol (o'chirilsa — tizimga kira olmaydi)
        </label>
      </div>
    </>
  )
}

/* ---------------- Foydalanuvchilar ---------------- */
function GrantAccess({ roles, branches, employee, onClose, onSaved }) {
  const emps = useFetch(employee ? null : '/hr/employees/', { is_active: true })
  const [emp, setEmp] = useState(employee?.id || '')
  const [access, setAccess] = useState(() => ({
    username: employee?.access?.username || '', password: '', role: employee?.access?.role || '',
    is_active: employee?.access?.is_active ?? true, branches: employee?.access?.branches || [],
  }))
  const [error, setError] = useState(null)
  const candidates = (emps.data || []).filter((e) => !e.access)
  const submit = async (e) => {
    e.preventDefault()
    try {
      await api.post(`/hr/employees/${emp}/access/`, access)
      onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  return (
    <Modal title={employee ? `${employee.full_name}: tizimga kirish` : 'Xodimga tizimga kirish berish'} onClose={onClose} dialog>
      {error && <div className="error">{error}</div>}
      <form className="form" onSubmit={submit}>
        {!employee && (
          <Field label={t("Xodim")} full>
            <select value={emp} onChange={(e) => setEmp(e.target.value)} required>
              <option value="">{t("— loginsiz xodimlar —")}</option>
              {candidates.map((e) => <option key={e.id} value={e.id}>{e.full_name}{e.position ? ` · ${e.position}` : ''}</option>)}
            </select>
          </Field>
        )}
        <AccessFields access={access} setAccess={setAccess} roles={roles} branches={branches} isNew={!employee?.access} />
        {!employee && <p className="hint full" style={{ margin: 0 }}>{t("Xodim ro'yxatda bo'lmasa — avval Kompaniya → Xodimlar bo'limida qo'shing.")}</p>}
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t("Bekor")}</button>
          <button className="btn primary">{t("Saqlash")}</button>
        </div>
      </form>
    </Modal>
  )
}

function Users({ roles, branches, editable }) {
  const { user: me } = useAuth()
  const [stamp, setStamp] = useState(0)
  const [f, setF] = useState({ role: '', is_active: 'true', search: '' })
  const params = Object.fromEntries(Object.entries({ ...f, stamp }).filter(([, v]) => v !== ''))
  const { data, error } = useFetch('/auth/users/', params)
  const [grant, setGrant] = useState(false)
  const [pwFor, setPwFor] = useState(null)
  const [branchFor, setBranchFor] = useState(null)
  const [open, setOpen] = useState(null)
  const reload = () => setStamp((s) => s + 1)

  const patch = async (u, body, msg) => {
    try {
      await api.patch(`/auth/users/${u.id}/`, body)
      toast(msg)
      reload()
    } catch (e) { toast(errorText(e), true) }
  }

  return (
    <>
      <div className="page-head">
        <div><h1>{t("Foydalanuvchilar")}</h1><div className="page-sub">{t("Tizimga kira oladigan xodimlar, ularning roli va filiallari")}</div></div>
        <span className="grow" />
        {editable && <button className="btn primary" onClick={() => setGrant(true)}>{t("+ Foydalanuvchi")}</button>}
      </div>
      <div className="table-wrap">
        <div className="table-toolbar filters">
          <input placeholder={t("Login yoki ism…")} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
          <select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
            <option value="">{t("Rol: hammasi")}</option>
            {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          <select value={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.value })}>
            <option value="true">{t("Faollar")}</option><option value="false">{t("Bloklanganlar")}</option><option value="">{t("Hammasi")}</option>
          </select>
        </div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <thead><tr><th>{t("Foydalanuvchi")}</th><th>{t("Rol")}</th><th>{t("Filiallar")}</th><th>{t("Oxirgi kirish")}</th><th>{t("Holat")}</th><th /></tr></thead>
            <tbody>
              {data.map((u) => (
                <tr key={u.id} className={editable ? 'clickable' : ''} onClick={() => editable && setOpen(u)}>
                  <td>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      <Avatar user={u} />
                      <div>
                        <div className="bold">{u.employee?.full_name || u.full_name}{u.is_owner && <span className="badge b-near_min" style={{ marginLeft: 6 }}>{t("egasi")}</span>}</div>
                        <div className="small muted">{u.username}{u.employee?.position ? ` · ${u.employee.position}` : ''}</div>
                      </div>
                    </div>
                  </td>
                  <td>
                    {u.is_owner ? t('Barcha huquqlar') : (u.role_name || <span className="muted">{t('— rolsiz —')}</span>)}
                  </td>
                  <td className="small">
                    {u.branch_names.length ? u.branch_names.join(', ') : <span className="muted">{t("barchasi")}</span>}
                    {editable && branches.length > 1 && <span onClick={(e) => e.stopPropagation()}> <IconBtn icon="edit" size={14} title="Filiallarni o\'zgartirish" onClick={() => setBranchFor(u)} /></span>}
                  </td>
                  <td className="small">{u.last_login ? dateTime(u.last_login) : <span className="muted">{t("hech qachon")}</span>}</td>
                  <td><Badge kind={u.is_active ? 'ok' : 'low'}>{u.is_active ? 'Faol' : 'Bloklangan'}</Badge></td>
                  <td className="num" onClick={(e) => e.stopPropagation()}>
                    {editable && (
                      <>
                        <IconBtn icon="key" title="Parolni o\'zgartirish" onClick={() => setPwFor(u)} />
                        {u.id !== me.id && !u.is_owner && (
                          <IconBtn icon={u.is_active ? 'lock' : 'check'} danger={u.is_active} title={u.is_active ? 'Bloklash' : 'Faollashtirish'} onClick={() => patch(u, { is_active: !u.is_active }, u.is_active ? 'Bloklandi' : 'Faollashtirildi')} />
                        )}
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="legend"><span>{t("Foydalanuvchi o'chirilmaydi — tarix saqlanishi uchun bloklanadi.")}</span><span>{t("Kompaniya egasi har doim barcha huquqlarga ega.")}</span></div>
      {open && <UserModal user={open} roles={roles} branches={branches} onClose={() => setOpen(null)} onSaved={() => { setOpen(null); reload(); toast(t('Saqlandi')) }} />}
      {grant && <GrantAccess roles={roles} branches={branches} onClose={() => setGrant(false)} onSaved={() => { setGrant(false); reload(); toast('Tizimga kirish berildi') }} />}
      {pwFor && (
        <EntityForm dialog title={`${pwFor.username}: yangi parol`} url={`/auth/users/${pwFor.id}/set_password/`} item={null}
          fields={[{ name: 'password', label: t("Yangi parol (kamida 8 belgi)"), type: 'password', required: true, full: true }]}
          onClose={() => setPwFor(null)} onSaved={() => { setPwFor(null); toast("Parol o'zgartirildi") }} />
      )}
      {branchFor && (
        <BranchPicker user={branchFor} branches={branches} onClose={() => setBranchFor(null)}
          onSave={(ids) => { setBranchFor(null); patch(branchFor, { branches: ids }, 'Filiallar saqlandi') }} />
      )}
    </>
  )
}

function BranchPicker({ user, branches, onClose, onSave }) {
  const [sel, setSel] = useState(() => user.branches || [])
  const toggle = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))
  return (
    <Modal title={`${user.username}: filiallar`} onClose={onClose} dialog>
      <p className="muted" style={{ marginTop: 0 }}>{t("Hech biri belgilanmasa — foydalanuvchi barcha filiallarni ko'radi.")}</p>
      <div style={{ display: 'grid', gap: 8 }}>
        {branches.map((b) => (
          <label key={b.id} className="check"><input type="checkbox" checked={sel.includes(b.id)} onChange={() => toggle(b.id)} /> {b.name}{b.is_main && <span className="small muted"> {t("(bosh)")}</span>}</label>
        ))}
      </div>
      <div className="form-actions">
        <button className="btn ghost" onClick={onClose}>{t("Bekor")}</button>
        <button className="btn primary" onClick={() => onSave(sel)}>{t("Saqlash")}</button>
      </div>
    </Modal>
  )
}

/* ---------------- Rollar va huquqlar ---------------- */
const FULL = { view: true, create: true, edit: true, delete: true, post: true }
const VIEW = { view: true, create: false, edit: false, delete: false, post: false }
const NONE = { view: false, create: false, edit: false, delete: false, post: false }
const PERM_COLS = [['create', t('Yaratish')], ['edit', t('Tahrirlash')], ['delete', t("O'chirish")], ['post', t("O'tkazish")]]

function Roles({ editable, onChanged }) {
  const { user, reloadMe } = useAuth()
  const [stamp, setStamp] = useState(0)
  const roles = useFetch('/auth/roles/', { stamp })
  const meta = useFetch('/auth/modules/')
  const [selId, setSelId] = useState(null)
  const [draft, setDraft] = useState(null)
  const [newRole, setNewRole] = useState(false)
  const [section, setSection] = useState(0)

  const sel = (roles.data || []).find((r) => r.id === selId) || roles.data?.[0]
  useEffect(() => { if (sel) setDraft(JSON.parse(JSON.stringify(sel))) }, [sel?.id, stamp]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!roles.data || !meta.data || !draft) return <Loading error={roles.error || meta.error} />
  const dirty = JSON.stringify(draft) !== JSON.stringify(sel)
  const P = draft.permissions
  const allModules = meta.data.groups.flatMap((g) => g.modules.map((m) => m.key))

  // "Foyda" faqat ko'riladi va uni faqat o'zi ko'ra oladigan rahbar beradi (server ham tekshiradi)
  const viewOnly = meta.data.view_only || []
  const locked = (m) => m === 'profit' && !can(user, 'profit')
  const has = (m, a) => (a === 'post' ? (meta.data.postable || []).includes(m) : !viewOnly.includes(m))

  const setCell = (m, action, value) => {
    const cur = { ...P[m], [action]: value }
    if (action === 'view' && !value) Object.assign(cur, { create: false, edit: false, delete: false, post: false })
    if (action !== 'view' && value) cur.view = true
    setDraft({ ...draft, permissions: { ...P, [m]: cur } })
  }
  const setModules = (mods, preset) => {
    const next = { ...P }
    mods.filter((m) => !locked(m)).forEach((m) => {
      next[m] = { ...next[m], ...preset, ...(viewOnly.includes(m) ? { create: false, edit: false, delete: false, post: false, scope: 'all' } : {}) }
    })
    setDraft({ ...draft, permissions: next })
  }
  const columnAll = (mods, action) => mods.every((m) => P[m]?.[action])
  const toggleColumn = (mods, action) => {
    const value = !columnAll(mods, action)
    const next = { ...P }
    mods.forEach((m) => {
      const cur = { ...next[m], [action]: value }
      if (action === 'view' && !value) Object.assign(cur, { create: false, edit: false, delete: false, post: false })
      if (action !== 'view' && value) cur.view = true
      next[m] = cur
    })
    setDraft({ ...draft, permissions: next })
  }

  const save = async () => {
    try {
      await api.patch(`/auth/roles/${draft.id}/`, {
        name: draft.name, description: draft.description, permissions: draft.permissions, own_department_only: draft.own_department_only,
      })
      toast('Rol saqlandi')
      setStamp((s) => s + 1)
      onChanged()
      reloadMe()
    } catch (e) { toast(errorText(e), true) }
  }
  const remove = async () => {
    if (!await confirmDialog(`"${draft.name}" roli o'chirilsinmi?`)) return
    try {
      await api.delete(`/auth/roles/${draft.id}/`)
      setSelId(null)
      setStamp((s) => s + 1)
      onChanged()
    } catch (e) { toast(errorText(e), true) }
  }

  return (
    <>
      <div className="page-head">
        <div><h1>{t("Rollar va huquqlar")}</h1><div className="page-sub">{t("Har bir rol qaysi bo'limlarni ko'rishi va nima qila olishini belgilang")}</div></div>
        <span className="grow" />
        {editable && <button className="btn primary" onClick={() => setNewRole(true)}>{t("+ Rol")}</button>}
      </div>
      <div className="role-chips">
        {roles.data.map((r) => (
          <button key={r.id} className={'role-chip' + (r.id === draft.id ? ' active' : '')} onClick={() => setSelId(r.id)}>
            <b>{r.name}</b><small>{t('{n} foydalanuvchi', { n: r.users_count })}{r.is_system ? ` · ${t('tizim')}` : ''}</small>
          </button>
        ))}
      </div>
      <div>
        <div className="card">
          <div className="form" style={{ marginBottom: 14 }}>
            <Field label={t("Rol nomi")}><input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} disabled={!editable} /></Field>
            <Field label={t("Tavsif")}><input value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} disabled={!editable} /></Field>
          </div>
          {editable && (
            <div className="filters" style={{ marginBottom: 12 }}>
              <span className="small muted">{t("Butun rol:")}</span>
              <button className="chip" onClick={() => setModules(allModules, FULL)}>{t("Hammasi")}</button>
              <button className="chip" onClick={() => setModules(allModules, VIEW)}>{t("Faqat ko'rish")}</button>
              <button className="chip" onClick={() => setModules(allModules, NONE)}>{t("Hech narsa")}</button>
            </div>
          )}
          <div className="access">
            <div className="access-nav">
              {meta.data.groups.map((g, i) => {
                const on = g.modules.filter((m) => P[m.key]?.view).length
                return (
                  <button key={g.title} className={'access-sec' + (i === section ? ' active' : '')} onClick={() => setSection(i)}>
                    <span>{t(g.title)}</span>
                    <small className={on ? (on === g.modules.length ? 'full' : 'part') : ''}>{on}/{g.modules.length}</small>
                  </button>
                )
              })}
            </div>
            {(() => {
              const g = meta.data.groups[section] || meta.data.groups[0]
              const mods = g.modules.map((m) => m.key)
              return (
                <div className="access-body">
                  <div className="access-head">
                    <h3>{t(g.title)}</h3>
                    {editable && (
                      <div className="filters">
                        <button className="chip" onClick={() => setModules(mods, FULL)}>{t("Hammasi")}</button>
                        <button className="chip" onClick={() => setModules(mods, VIEW)}>{t("Faqat ko'rish")}</button>
                        <button className="chip" onClick={() => setModules(mods, NONE)}>{t("Hech narsa")}</button>
                      </div>
                    )}
                  </div>
                  <table className="t perm-table">
                    <thead>
                      <tr>
                        <th />
                        <th>{t("Ko'rish")}</th>
                        {PERM_COLS.map(([k, l]) => (
                          <th key={k} className="c">
                            {l}
                            {editable && mods.some((m) => has(m, k)) && <div><input type="checkbox" checked={columnAll(mods.filter((m) => has(m, k)), k)}
                              onChange={() => toggleColumn(mods.filter((m) => has(m, k)), k)} title={t("Ustun bo'yicha hammasi")} /></div>}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {g.modules.map((m) => {
                        const p = P[m.key] || {}
                        const scoped = meta.data.scoped.includes(m.key)
                        const viewVal = !p.view ? 'none' : (scoped && p.scope === 'own' ? 'own' : 'all')
                        return (
                          <tr key={m.key}>
                            <td className="bold">{t(m.label)}</td>
                            <td>
                              <select className="perm-select" value={viewVal} disabled={!editable || locked(m.key)}
                                onChange={(e) => {
                                  const val = e.target.value
                                  if (val === 'none') return setCell(m.key, 'view', false)
                                  setDraft({ ...draft, permissions: { ...P, [m.key]: { ...p, view: true, scope: val === 'own' ? 'own' : 'all' } } })
                                }}>
                                <option value="none">{t("Yo'q")}</option>
                                <option value="all">{t('Hammasi')}</option>
                                {scoped && <option value="own">{t("Faqat o'zinikini")}</option>}
                              </select>
                            </td>
                            {PERM_COLS.map(([a]) => (
                              <td key={a} className="c">
                                {!has(m.key, a) ? <span className="muted">—</span>
                                  : <input type="checkbox" disabled={!editable} checked={!!p[a]} onChange={(e) => setCell(m.key, a, e.target.checked)} />}
                              </td>
                            ))}
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                  {mods.includes('profit') && <div className="hint">{t("Ruxsat berilsa: buyurtma va savdo foydasi, tannarxlar, Smetaning jami qismi, Foyda va zarar hisoboti hamda Dashboarddagi foyda ko'rinadi. Bo'lim ham ochiq bo'lishi kerak (Buyurtmalar, Sotuvlar, Moliya, Dashboard). Bu huquqni faqat uni ko'ra oladigan rahbar bera oladi.")}</div>}
                  <div className="hint">{t("\"Faqat o'zinikini\" — foydalanuvchi o'zi mas'ul yoki yaratgan hujjatlarni ko'radi. \"O'tkazish\" — hujjatni qoldiqqa o'tkazish / bekor qilish (MoySklad: Проводить).")}</div>
                </div>
              )
            })()}
          </div>
          <label className="check" style={{ marginTop: 14 }}>
            <input type="checkbox" checked={draft.own_department_only} disabled={!editable}
              onChange={(e) => setDraft({ ...draft, own_department_only: e.target.checked })} />
            {t("Ishlab chiqarishda faqat o'ziga biriktirilgan ishlarni ko'radi (ishchilar uchun — Bo'lim ekrani ochiladi)")}
          </label>
          {editable && (
            <div className="form-actions">
              {draft.code !== 'admin' && <button className="btn danger" onClick={remove}>{t("Rolni o'chirish")}</button>}
              <button className="btn ghost" disabled={!dirty} onClick={() => setDraft(JSON.parse(JSON.stringify(sel)))}>{t("Bekor")}</button>
              <button className="btn primary" disabled={!dirty} onClick={save}>{t("Saqlash")}</button>
            </div>
          )}
        </div>
      </div>

      {newRole && (
        <EntityForm title={t("Yangi rol")} url="/auth/roles/" item={null}
          fields={[
            { name: 'name', label: t("Nomi"), required: true },
            { name: 'code', label: t("Kod (lotincha, masalan: kassir2)"), required: true },
            { name: 'description', label: t("Tavsif"), full: true },
          ]}
          defaults={{ permissions: {} }}
          onClose={() => setNewRole(false)}
          onSaved={(r) => { setNewRole(false); setStamp((s) => s + 1); setSelId(r.id); onChanged() }} />
      )}
    </>
  )
}

/* ---------------- Umumiy sozlamalar ---------------- */
const GENERAL = [
  { name: 'order_number_start', label: t("Buyurtma raqamlari shu sondan keyin boshlanadi"), type: 'number' },
  { name: 'sale_number_start', label: t("Sotuv raqamlari shu sondan keyin boshlanadi"), type: 'number' },
  { name: 'daily_capacity', label: t("Kalendar: kunlik sig'im, m²"), type: 'number', hint: "Yuklama % = kun hajmi / sig'im" },
  { name: 'stock_near_min_ratio', label: t("Ombor: \"Minimalga yaqin\" koeffitsiyenti"), type: 'number', hint: 'Mavjud ≤ minimal × koeff. → ogohlantirish' },
  { name: 'defect_norm_pct', label: t("Brak me'yori, %"), type: 'number' },
  { name: 'kanban_delivered_days', label: t("Kanban: topshirilganlar necha kun ko'rinadi"), type: 'number' },
  { name: 'allow_negative_stock', label: t("Sotuvda qoldiqdan ko'p sotishga ruxsat (manfiy qoldiq)"), type: 'checkbox' },
  { name: 'production_without_stock', label: t("Material omborda yetishmasa ham ishlab chiqarishga ruxsat"), type: 'checkbox' },
]

function General({ editable }) {
  const { data, error, setData } = useFetch('/core/settings/')
  if (!data) return <Loading error={error} />
  const save = async (e) => {
    e.preventDefault()
    try {
      const { data: saved } = await api.patch('/core/settings/', data)
      setData(saved)
      toast('Sozlamalar saqlandi')
    } catch (err) { toast(errorText(err), true) }
  }
  return (
    <>
      <div className="page-head"><div><h1>{t("Umumiy sozlamalar")}</h1><div className="page-sub">{t("Biznes qoidalari — kodda emas, shu yerda boshqariladi")}</div></div></div>
      <form className="card" style={{ maxWidth: 860 }} onSubmit={save}>
        <div className="form">
          {GENERAL.map((g) => (g.type === 'checkbox' ? (
            <label key={g.name} className="check full"><input type="checkbox" checked={!!data[g.name]} disabled={!editable}
              onChange={(e) => setData({ ...data, [g.name]: e.target.checked })} /> {g.label}</label>
          ) : (
            <Field key={g.name} label={g.label}>
              {g.type === 'select' ? (
                <select value={data[g.name]} onChange={(e) => setData({ ...data, [g.name]: e.target.value })} disabled={!editable}>
                  {g.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              ) : (
                <NumInput step="any" value={data[g.name]} onChange={(e) => setData({ ...data, [g.name]: e.target.value })} disabled={!editable} />
              )}
              {g.hint && <span className="small muted">{g.hint}</span>}
            </Field>
          )))}
          <fieldset className="full price-source" disabled={!editable || !data.can_set_price_source}>
            <legend>{t("Ishlab chiqarishga beriladigan tovarlar summasi")}</legend>
            <div className="price-source-opts">
              {[['cost', t('Tannarxda'), t("Ombordagi o'rtacha tannarx, tovar hali kirim qilinmagan bo'lsa — xarid narxi")],
                ['sale', t('Sotuv narxida'), t("Mijozning narx turi, bo'lmasa asosiy narx turi. Tovarda sotuv narxi bo'lmasa — tannarx")]].map(([v, l, h]) => (
                <label key={v} className={data.production_price_source === v ? 'on' : ''}>
                  <input type="radio" name="production_price_source" value={v} checked={data.production_price_source === v}
                    onChange={() => setData({ ...data, production_price_source: v })} />
                  <span><b>{l}</b><small>{h}</small></span>
                </label>
              ))}
            </div>
            <div className="small muted">{t("Smeta, T- topshiriq va sotuvdagi material summasi shu narxda bo'ladi. Sof foyda doim haqiqiy tannarxdan hisoblanadi — faqat tovar va ishlab chiqarish o'rtasidagi taqsimoti o'zgaradi. Yangi qo'shilgan materiallarga ta'sir qiladi; ochiq buyurtmada Smeta → «Narxlarni yangilash»ni bosing.")}
              {!data.can_set_price_source && <b> {t("Buni faqat kompaniya egasi o'zgartiradi.")}</b>}</div>
          </fieldset>
        </div>
        {editable && <div className="form-actions"><button className="btn primary">{t("Saqlash")}</button></div>}
      </form>
    </>
  )
}

/* ---------------- Maydonlar (standart + qo'shimcha) ---------------- */
function StdFieldForm({ f, cfg, onClose, onSave }) {
  const [label, setLabel] = useState(cfg.label || '')
  const [hidden, setHidden] = useState(!!cfg.hidden)
  return (
    <Modal title={t(f.label)} onClose={onClose} dialog>
      <div className="form">
        <Field label={t('Formadagi nomi')} full><input value={label} placeholder={t(f.label)} onChange={(e) => setLabel(e.target.value)} autoFocus /></Field>
        <Field label={t("Bog'langan turi")} full><input value={t(f.type)} readOnly className="muted-input" /></Field>
        {!f.locked && <label className="check full"><input type="checkbox" checked={!hidden} onChange={(e) => setHidden(!e.target.checked)} /> {t("Formada ko'rsatish")}</label>}
        {f.locked && <div className="hint full">{t("Majburiy tizim maydoni — yashirib bo'lmaydi, faqat nomini o'zgartirish mumkin")}</div>}
      </div>
      <div className="form-actions">
        <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
        <button type="button" className="btn primary" onClick={() => onSave({ label: label.trim(), hidden: f.locked ? false : hidden })}>{t('Saqlash')}</button>
      </div>
    </Modal>
  )
}

function FieldsSection({ editable }) {
  const [entity, setEntity] = useState('order')
  const [stamp, setStamp] = useState(0)
  const settings = useFetch('/core/settings/')
  const custom = useFetch('/core/custom-fields/', { entity, stamp })
  const { user } = useAuth()
  const procs = useFetch(entity === 'order' && can(user, 'production') ? '/production/processes/' : null, { is_active: true })
  const procList = procs.data?.results || procs.data || []
  const [std, setStd] = useState(null)
  const [form, setForm] = useState(null)
  if (!settings.data || !custom.data) return <Loading error={settings.error || custom.error} />
  const all = settings.data.field_config || {}
  const cfg = all[entity] || {}
  const saveStd = async (key, patch) => {
    const next = { ...all, [entity]: { ...cfg, [key]: { ...(cfg[key] || {}), ...patch } } }
    try {
      const { data } = await api.patch('/core/settings/', { field_config: next })
      settings.setData(data); setStd(null); toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) }
  }
  const removeStd = async (f) => {
    if (!await confirmDialog(t('"{n}" formadan olib tashlansinmi? Standart maydon o\'chirilmaydi — yashiriladi, keyin tiklash mumkin.', { n: cfg[f.key]?.label || t(f.label) }))) return
    saveStd(f.key, { hidden: true })
  }
  const removeCustom = async (f) => {
    if (!await confirmDialog(t('"{n}" maydoni o\'chirilsinmi? Kiritilgan qiymatlar ko\'rinmay qoladi.', { n: f.name }))) return
    try { await api.delete(`/core/custom-fields/${f.id}/`); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  const stdRows = STANDARD_FIELDS[entity] || []
  // buyurtmaning qaysi sonli maydonlari ishlab chiqarishga beriladi (ПВХ, ТЕРМО, Чемпион, АЛДОХ ...)
  const toggleProduction = async (f, on) => {
    try {
      await api.patch(`/core/custom-fields/${f.id}/`, { production: on, ...(on ? { main: true } : {}) })
      setStamp((s) => s + 1); toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) }
  }
  const setProcess = async (f, process) => {
    try {
      await api.patch(`/core/custom-fields/${f.id}/`, { process: process || null })
      setStamp((s) => s + 1); toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) }
  }
  return (
    <>
      <div className="page-head">
        <div><h1>{t("Maydonlar")}</h1><div className="page-sub">{t("Hujjat formasidagi maydonlar: standartlarini qayta nomlash yoki yashirish, yangi maydon qo'shish — har biri qaysi turga bog'langani ko'rsatiladi")}</div></div>
        <span className="grow" />
        <div className="segmented">
          {[['order', t("Buyurtmalar")], ['sale', t("Sotuvlar")], ['counterparty', t("Kontragentlar")]].map(([k, l]) => (
            <button key={k} className={entity === k ? 'active' : ''} onClick={() => setEntity(k)}>{l}</button>
          ))}
        </div>
      </div>
      <div className="table-wrap">
        <div className="table-toolbar">
          <b>{t('Maydonlar')}</b><span style={{ flex: 1 }} />
          {editable && <button className="btn primary small" onClick={() => setForm({ item: null })}>+ {t('Yangi maydon')}</button>}
        </div>
        <table className="t">
          <thead><tr><th>{t('Maydon')}</th><th>{t("Bog'langan turi")}</th><th>{t('Manba')}</th><th>{t('Holat')}</th>
            {entity === 'order' && <th title={t("Qiymati bo'lsa ishlab chiqarishga zayavka bo'lib tushadi: «Buyurtma №3121 · ПВХ · 30 m²»")}>{t('Ishlab chiqarishga')}</th>}
            {entity === 'order' && <th title={t("Ish boshlanganda shu texjarayon o'zi tanlanadi — kerak bo'lsa o'zgartirasiz")}>{t('Texjarayon')}</th>}<th /></tr></thead>
          <tbody>
            {stdRows.map((f) => {
              const c = cfg[f.key] || {}
              return (
                <tr key={'s' + f.key} className={c.hidden ? 'muted' : ''}>
                  <td className="bold">{c.label || t(f.label)}{c.label && <span className="small muted"> ({t(f.label)})</span>}</td>
                  <td>{t(f.type)}</td>
                  <td><Badge kind="neutral">{t('standart · ixtiyoriy')}</Badge></td>
                  <td>{c.hidden ? <span className="muted">{t('yashirilgan')}</span> : <span className="green">{t("formada")}</span>}</td>
                  {entity === 'order' && <><td className="muted small">—</td><td className="muted small">—</td></>}
                  <td className="num">{editable && <>
                    <IconBtn icon="edit" title="Tahrirlash" onClick={() => setStd(f)} />{' '}
                    {c.hidden
                      ? <button className="btn small" onClick={() => saveStd(f.key, { hidden: false })}>{t('Tiklash')}</button>
                      : !f.locked && <IconBtn icon="delete" danger title="O'chirish" onClick={() => removeStd(f)} />}
                  </>}</td>
                </tr>
              )
            })}
            {custom.data.map((f) => (
              <tr key={'c' + f.id}>
                <td className="bold">{f.name}{f.options?.length > 0 && <div className="small muted">{f.options.join(', ')}</div>}</td>
                <td>{t(f.type_display)}</td>
                <td><Badge kind="draft">{f.production ? t('ishlab chiqarish, m²') : f.main ? t('yangi (asosiy blokda)') : t("qo'shimcha (boshqa maydonlar)")}</Badge>{f.required && <> <Badge kind="low">{t('majburiy')}</Badge></>}</td>
                <td><span className="green">{t('formada')}</span>{f.show_in_list && <span className="small muted"> · {t("ro'yxatda")}</span>}{f.filterable && <span className="small muted"> · {t('filtr')}</span>}</td>
                {entity === 'order' && <td>{f.type === 'number'
                  ? <label className="check"><input type="checkbox" checked={!!f.production} disabled={!editable} onChange={(e) => toggleProduction(f, e.target.checked)} /> {t('m²')}</label>
                  : <span className="muted small">—</span>}</td>}
                {entity === 'order' && <td>{f.production
                  ? <select className="cell" style={{ minWidth: 150 }} aria-label={`${f.name}: ${t('Texjarayon')}`} value={f.process || ''} disabled={!editable || !procs.data}
                    onChange={(e) => setProcess(f, e.target.value)}>
                    <option value="">{t('— tanlanmagan —')}</option>
                    {f.process && !procList.some((p) => p.id === f.process) && <option value={f.process}>{f.process_name}</option>}
                    {procList.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                  : <span className="muted small">—</span>}</td>}
                <td className="num">{editable && <>
                  <IconBtn icon="edit" title="Tahrirlash" onClick={() => setForm({ item: f })} />{' '}
                  <IconBtn icon="delete" danger title="O'chirish" onClick={() => removeCustom(f)} />
                </>}</td>
              </tr>
            ))}
            {!stdRows.length && !custom.data.length && <tr><td colSpan={entity === 'order' ? 7 : 5} className="empty">{t("Maydonlar yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="legend"><span>{t("Standart maydon o'chirilsa formadan yashiriladi (ma'lumot saqlanadi). Yangi maydon qo'shilganda turini tanlang: matn, son, sana, ha/yo'q, ro'yxat yoki xodim.")}</span>
        {entity === 'order' && <span>{t("\"Ishlab chiqarishga\" belgilangan sonli maydonlar (standart: ПВХ, ТЕРМО, Чемпион, АЛДОХ) buyurtmada bir qatorda m² bo'lib chiqadi; qiymati bo'lsa ishlab chiqarishga «Buyurtma №3121 · ПВХ · 30 m²» ko'rinishida zayavka bo'lib tushadi.")}</span>}</div>
      {std && <StdFieldForm f={std} cfg={cfg[std.key] || {}} onClose={() => setStd(null)} onSave={(p) => saveStd(std.key, p)} />}
      {form && <FieldForm entity={entity} item={form.item} onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((s) => s + 1); toast(t('Saqlandi')) }} />}
    </>
  )
}

/* ---------------- Ma'lumotnomalar ---------------- */
function References({ user }) {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/finance/categories/', { stamp })
  const [form, setForm] = useState(null)
  const editable = canEdit(user, 'settings') || canEdit(user, 'finance')
  const remove = async (item) => {
    if (!await confirmDialog(`"${item.name}" o'chirilsinmi?`)) return
    try { await api.delete(`/finance/categories/${item.id}/`); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  return (
    <>
      <div className="page-head"><div><h1>{t("Ma'lumotnomalar")}</h1><div className="page-sub">{t("Xarajat moddalari: foyda-zararga ta'sir qiladi yoki qilmaydi. Tovar guruhlari va narx turlari — \"Tovarlar\" bo'limida.")}</div></div></div>
      <div className="table-wrap" style={{ maxWidth: 760 }}>
        <div className="table-toolbar"><b>{t("Xarajat moddalari")}</b><span style={{ flex: 1 }} />
          {editable && <button className="btn primary small" onClick={() => setForm({ item: null })}>{t("+ Qo'shish")}</button>}</div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td>
                  <td>{r.affects_profit ? <Badge kind="ok">{t("foydaga ta'sir qiladi")}</Badge> : <Badge kind="neutral">{t("foydaga ta'sir qilmaydi")}</Badge>}</td>
                  <td className="num">{editable && <>
                    <IconBtn icon="edit" title="Tahrirlash" onClick={() => setForm({ item: r })} />{' '}
                    <IconBtn icon="delete" danger title="O\'chirish" onClick={() => remove(r)} />
                  </>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {form && <EntityForm title={form.item ? form.item.name : 'Xarajat turi'} url="/finance/categories/" item={form.item}
        fields={[{ name: 'name', label: t("Nomi"), required: true, full: true }, { name: 'affects_profit', label: t("Foydaga ta'sir qiladi (Foyda va zarar hisobotiga kiradi)"), type: 'checkbox', full: true }]}
        defaults={{ affects_profit: true }}
        onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((s) => s + 1); toast('Saqlandi') }} />}
    </>
  )
}

export default function SettingsPage() {
  const { user } = useAuth()
  const editable = canEdit(user, 'settings')
  const [tab, setTab] = useState(() => sessionStorage.getItem('settings.tab') || 'users')
  const [stamp, setStamp] = useState(0)
  const roles = useFetch('/auth/roles/', { stamp })
  const branches = useFetch('/core/branches/')
  const pick = (k) => { setTab(k); sessionStorage.setItem('settings.tab', k) }
  return (
    <DialogMode.Provider value>
    <div className="settings-layout">
      <nav className="settings-nav">
        <div style={{ padding: '6px 10px 4px', fontWeight: 700, fontSize: 18 }}>{t("Sozlamalar")}</div>
        {SECTIONS.map((s) => (
          <div key={s.grp}>
            <div className="grp">{s.grp}</div>
            {s.items.map(([k, l, ic]) => (
              <button key={k} className={tab === k ? 'active' : ''} onClick={() => pick(k)}>
                <span className="ic"><Icon name={ic} size={16} /></span>{l}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div>
        {tab === 'profile' && <MyProfile />}
        {tab === 'users' && <Users roles={roles.data || []} branches={branches.data || []} editable={editable} />}
        {tab === 'roles' && <Roles editable={editable} onChanged={() => setStamp((s) => s + 1)} />}
        {tab === 'general' && <General editable={editable} />}
        {tab === 'fields' && <FieldsSection editable={editable} />}
        {tab === 'tariffs' && <TariffsSection editable={editable} />}
        {tab === 'rates' && <Currencies editable={editable || canEdit(user, 'finance')} />}
        {tab === 'refs' && <References user={user} />}
      </div>
    </div>
    </DialogMode.Provider>
  )
}

/* Tariflar: buyurtmaning "Xodimlar" maydonlari (Montaj komandasi ...) — so'm / m²; buyurtma sotilganda oylikka */
function TariffsSection({ editable }) {
  const [stamp, setStamp] = useState(0)
  const fields = useFetch('/core/custom-fields/', { entity: 'order', stamp })
  const tariffs = useFetch('/core/field-tariffs/', { stamp })
  const [draft, setDraft] = useState({})
  const [busy, setBusy] = useState(false)
  if (!fields.data || !tariffs.data) return <Loading error={fields.error || tariffs.error} />
  const list = (fields.data.results || fields.data).filter((f) => f.type === 'employees')
  const tl = tariffs.data.results || tariffs.data
  const tOf = (f) => tl.find((x) => x.field === f.id)
  const save = async () => {
    setBusy(true)
    try {
      for (const [fid, d] of Object.entries(draft)) {
        const cur = tl.find((x) => String(x.field) === String(fid))
        const body = { field: Number(fid), rate: d.rate ?? cur?.rate ?? 0, is_active: d.is_active ?? cur?.is_active ?? true }
        if (cur) await api.patch(`/core/field-tariffs/${cur.id}/`, body)
        else await api.post('/core/field-tariffs/', body)
      }
      setDraft({}); setStamp((x) => x + 1); toast(t('Saqlandi'))
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const setD = (fid, k, val) => setDraft((d) => ({ ...d, [fid]: { ...(d[fid] || {}), [k]: val } }))
  return (
    <div className="card">
      <h3 style={{ marginTop: 0 }}>{t('Tariflar')}</h3>
      <p className="hint">{t("Buyurtmaning \"Xodimlar\" turidagi maydonlari (masalan, Montaj komandasi) uchun tarif. Buyurtma sotilganda umumiy summa (jami kv × tarif) maydondagi xodimlarga teng taqsimlanib oylikka yoziladi (Oylik vedomost) va buyurtma tannarxining D blokiga tushadi. Tarif birinchi marta kiritilganda joriy va o'tgan oyda sotilgan buyurtmalar ham hisoblanadi; keyingi o'zgarish faqat yangi sotuvlarga ta'sir qiladi. Yangi maydon: Maydonlar → turi \"Xodimlar\".")}</p>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Maydon')}</th><th className="num">{t("Tarif, so'm / m²")}</th><th>{t('Faol')}</th></tr></thead>
          <tbody>
            {list.map((f) => {
              const cur = tOf(f)
              const d = draft[f.id] || {}
              return (
                <tr key={f.id}>
                  <td className="bold">{f.name}</td>
                  <td className="num"><NumInput className={'cell num' + (d.rate !== undefined ? ' changed' : '')} style={{ width: 160 }} disabled={!editable}
                    value={d.rate ?? (cur ? String(Number(cur.rate)) : '')} placeholder="0" onChange={(e) => setD(f.id, 'rate', e.target.value)} /></td>
                  <td><input type="checkbox" disabled={!editable} checked={d.is_active ?? cur?.is_active ?? true} onChange={(e) => setD(f.id, 'is_active', e.target.checked)} /></td>
                </tr>
              )
            })}
            {!list.length && <tr><td colSpan={3} className="empty">{t("\"Xodimlar\" turidagi buyurtma maydoni yo'q — Maydonlar bo'limida yarating (masalan, Montaj komandasi)")}</td></tr>}
          </tbody>
        </table>
      </div>
      {editable && list.length > 0 && <div className="form-actions"><button className="btn primary" disabled={busy || !Object.keys(draft).length} onClick={save}>{busy ? t('Saqlanmoqda…') : t('Saqlash')}</button></div>}
    </div>
  )
}
