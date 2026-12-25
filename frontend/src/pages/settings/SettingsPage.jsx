import { useState } from 'react'
import api, { errorText } from '../../api'
import { can, canEdit, useAuth } from '../../auth'
import { FieldForm } from '../../components/CustomFields'
import { STANDARD_FIELDS } from '../../components/FieldConfig'
import EntityForm from '../../components/EntityForm'
import Icon, { IconBtn } from '../../components/Icon'
import { Badge, Field, Loading, Modal, toast, useFetch, DialogMode } from '../../components/ui'
import { dateTime } from '../../format'
import { t } from '../../i18n'
import { GuardBox } from '../../components/LeaveGuard'
import Currencies from './Currencies'
import { confirmDialog } from '../../components/Confirm'
import { NumInput } from '../../components/Inputs'
import { AccessLimits, Avatar, MyProfile, UserModal } from './Profile'
import Roles from './Roles'

const SECTIONS = [
  { grp: 'Shaxsiy', items: [['profile', t("Mening profilim"), 'user']] },
  { grp: 'Jamoa', items: [['users', t("Foydalanuvchilar"), 'team'], ['roles', t("Rollar va huquqlar"), 'roles']] },
  { grp: 'Tizim', items: [['general', t("Umumiy sozlamalar"), 'sliders'], ['fields', t("Maydonlar"), 'orders'], ['tariffs', t("Tariflar"), 'calculator'], ['rates', t("Valyutalar"), 'currency'], ['refs', t("Ma'lumotnomalar"), 'book']] },
]

/** Login / parol / rol / filiallar — Kompaniya → Xodim formasida ham ishlatiladi */
// eslint-disable-next-line react-refresh/only-export-components
export function AccessFields({ access, setAccess, roles, isNew, branches = [], current = '' }) {
  const { user } = useAuth()
  const sfx = user?.company?.login_suffix
  // login firmaning qo'shimchasi bilan: work1 → work1@romax (firmalar orasida chalkashmaydi); eski login o'zgartirilmasa — qoladi
  const legacy = !!current && !current.toLowerCase().endsWith(`@${sfx}`) && access.username === current
  const local = legacy ? access.username : access.username.replace(new RegExp(`@${sfx}$`, 'i'), '')
  return (
    <>
      <Field label={t("Login")}>
        <div className="login-sfx">
          <input value={local} onChange={(e) => setAccess({ ...access, username: e.target.value.trim().toLowerCase() })} required autoComplete="off"
            aria-describedby="login-sfx-hint" placeholder="work1" />
          {sfx && !legacy && <span aria-hidden="true">@{sfx}</span>}
        </div>
        <small id="login-sfx-hint" className="muted">{legacy
          ? t("Eski login. O'zgartirilsa — {l}@{s} ko'rinishida bo'ladi", { l: t('login'), s: sfx })
          : t('Tizimga kirishda: {l}', { l: `${local || '…'}@${sfx}` })}</small>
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
      <AccessLimits value={access} onChange={(patch) => setAccess({ ...access, ...patch })} roles={roles} branches={branches} />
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
    extra_roles: employee?.access?.extra_roles || [], accounts: employee?.access?.accounts || [],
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
        <AccessFields access={access} setAccess={setAccess} roles={roles} branches={branches} isNew={!employee?.access} current={employee?.access?.username} />
        {!employee && <p className="hint full" style={{ margin: 0 }}>{t("Xodim ro'yxatda bo'lmasa — avval Kompaniya → Xodimlar bo'limida qo'shing.")}</p>}
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t("Bekor")}</button>
          <button className="btn primary"><Icon name="save" size={16} />{t("Saqlash")}</button>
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
        {editable && <button className="btn primary" onClick={() => setGrant(true)}><Icon name="plus" size={16} /> {t("Foydalanuvchi")}</button>}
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
                    {!u.is_owner && u.extra_role_names.map((n) => <div key={n} className="small">+ {n}</div>)}
                    {u.account_names.length > 0 && <div className="small muted">{t('Kassalar')}: {u.account_names.join(', ')}</div>}
                  </td>
                  <td className="small">
                    <span className="cell-with-act">
                      <span>{u.branch_names.length ? u.branch_names.join(', ') : <span className="muted">{t("barchasi")}</span>}</span>
                      {editable && branches.length > 1 && <span onClick={(e) => e.stopPropagation()}><IconBtn icon="edit" size={14} title="Filiallarni o\'zgartirish" onClick={() => setBranchFor(u)} /></span>}
                    </span>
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

/* ---------------- Umumiy sozlamalar ---------------- */
const GENERAL = [
  { name: 'order_number_start', label: t("Buyurtma raqamlari shu sondan keyin boshlanadi"), type: 'number', hint: t("Yangi buyurtma raqami = eng katta raqam + 1, lekin bu sondan kichik bo'lmaydi. Eski dasturdan o'tganda davom ettirish uchun: 3200 → keyingisi №3201") },
  { name: 'sale_number_start', label: t("Sotuv raqamlari shu sondan keyin boshlanadi"), type: 'number', hint: t("Sotuv (jo'natish) hujjatlari uchun xuddi shunday: 1000 → keyingisi №1001. Mavjud raqamlar o'zgarmaydi") },
  { name: 'daily_capacity', label: t("Kalendar: kunlik sig'im, m²"), type: 'number', hint: t("Buyurtmalar → Kalendar: kunning yuklamasi % = shu kunga rejalangan buyurtmalar kv ÷ sig'im. 100% dan oshsa kun qizil bo'ladi") },
  { name: 'stock_near_min_ratio', label: t("Ombor: \"Minimalga yaqin\" koeffitsiyenti"), type: 'number', hint: t("Qoldiq ≤ minimal qoldiq × koeffitsiyent bo'lsa, tovar ombor ro'yxatida \"Minimalga yaqin\" (sariq) bo'ladi. Masalan minimal 100, koeff. 1.2 → 120 dan kam qolsa ogohlantiradi") },
  { name: 'defect_norm_pct', label: t("Brak me'yori, %"), type: 'number', hint: t("Ishlab chiqarish dashboardida: davrdagi brak foizi shu me'yordan oshsa qizil bilan ko'rsatiladi") },
  { name: 'kanban_delivered_days', label: t("Kanban: topshirilganlar necha kun ko'rinadi"), type: 'number', hint: t("Buyurtmalar → Ustunlar: topshirilgan buyurtmalar shuncha kun ustunda turadi, keyin yashiriladi (ro'yxatda qoladi)") },
  { name: 'allow_negative_stock', label: t("Sotuvda qoldiqdan ko'p sotishga ruxsat (manfiy qoldiq)"), type: 'checkbox', hint: t("Yoqilsa, omborda yetmasa ham sotuv o'tkaziladi; qoldiq minusga tushadi va keyingi kirimda tannarx qayta hisoblanadi") },
  { name: 'production_without_stock', label: t("Material omborda yetishmasa ham ishlab chiqarishga ruxsat"), type: 'checkbox', hint: t("Yoqilsa, material yetmasa ham bosqich to'xtamaydi, sarf manfiy qoldiqqa yoziladi. O'chiq bo'lsa bosqich \"Material yo'q\" bilan to'xtaydi") },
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
      <GuardBox as="form" className="card" style={{ maxWidth: 860 }} onSubmit={save}>
        <div className="form">
          {GENERAL.map((g) => (g.type === 'checkbox' ? (
            <div key={g.name} className="full">
              <label className="check"><input type="checkbox" checked={!!data[g.name]} disabled={!editable} aria-describedby={`h-${g.name}`}
                onChange={(e) => setData({ ...data, [g.name]: e.target.checked })} /> {g.label}</label>
              {g.hint && <div id={`h-${g.name}`} className="small muted" style={{ marginLeft: 26 }}>{g.hint}</div>}
            </div>
          ) : (
            <Field key={g.name} label={g.label}>
              {g.type === 'select' ? (
                <select value={data[g.name]} onChange={(e) => setData({ ...data, [g.name]: e.target.value })} disabled={!editable}>
                  {g.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              ) : (
                <NumInput step="any" value={data[g.name]} onChange={(e) => setData({ ...data, [g.name]: e.target.value })} disabled={!editable} />
              )}
              {g.hint && <span className="small muted">{t(g.hint)}</span>}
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
        {editable && <div className="form-actions"><button className="btn primary"><Icon name="save" size={16} />{t("Saqlash")}</button></div>}
      </GuardBox>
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
  const procs = useFetch(entity === 'order' ? '/production/processes/' : null, { is_active: true })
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
          {editable && <button className="btn primary small" onClick={() => setForm({ item: null })}><Icon name="plus" size={15} /> {t('Yangi maydon')}</button>}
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
                <td><Badge kind="draft">{f.production ? t('ishlab chiqarish, m²') : f.main ? t('yangi (asosiy blokda)') : t("qo'shimcha (boshqa maydonlar)")}</Badge>{f.production && f.in_total === false && <> <Badge kind="neutral">{t("jami kv'ga qo'shilmaydi")}</Badge></>}{f.required && <> <Badge kind="low">{t('majburiy')}</Badge></>}</td>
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
  const editable = canEdit(user, 'settings.refs')
  const remove = async (item) => {
    if (!await confirmDialog(`"${item.name}" o'chirilsinmi?`)) return
    try { await api.delete(`/finance/categories/${item.id}/`); setStamp((s) => s + 1) } catch (e) { toast(errorText(e), true) }
  }
  return (
    <>
      <div className="page-head"><div><h1>{t("Ma'lumotnomalar")}</h1><div className="page-sub">{t("Xarajat moddalari va o'lchov birliklari. Tovar guruhlari va narx turlari — \"Tovarlar\" bo'limida.")}</div></div></div>
      <div className="table-wrap" style={{ maxWidth: 760 }}>
        <div className="table-toolbar"><b>{t("Xarajat moddalari")}</b><span style={{ flex: 1 }} />
          {editable && <button className="btn primary small" onClick={() => setForm({ item: null })}><Icon name="plus" size={15} /> {t("Qo'shish")}</button>}</div>
        {!data ? <Loading error={error} /> : (
          <table className="t">
            <tbody>
              {data.map((r) => (
                <tr key={r.id}>
                  <td>{r.name}</td>
                  <td>{r.affects_profit ? <Badge kind="ok">{t("foydaga ta'sir qiladi")}</Badge> : <Badge kind="neutral">{t("foydaga ta'sir qilmaydi")}</Badge>}
                    {r.is_tax && <> <Badge kind="draft">{t("soliqlar va yig'imlar")}</Badge></>}</td>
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
      <UnitsRef editable={editable} />
      {form && <EntityForm title={form.item ? form.item.name : 'Xarajat turi'} url="/finance/categories/" item={form.item}
        fields={[{ name: 'name', label: t("Nomi"), required: true, full: true }, { name: 'affects_profit', label: t("Foydaga ta'sir qiladi (Foyda va zarar hisobotiga kiradi)"), type: 'checkbox', full: true },
          { name: 'is_tax', label: t("Soliqlar va yig'imlar (Foyda va zararda operatsion foydadan keyin alohida qatorda)"), type: 'checkbox', full: true }]}
        defaults={{ affects_profit: true, is_tax: false }}
        onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((s) => s + 1); toast('Saqlandi') }} />}
    </>
  )
}

/* O'lchov birliklari: dona, m, m², kg, to'plam + o'zimiznikilar (litr, rulon ...). Tovarlar shu birliklarda yuritiladi */
function UnitsRef({ editable }) {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/warehouse/units/', { stamp })
  const [form, setForm] = useState(null)
  const remove = async (u) => {
    if (!await confirmDialog(t('"{n}" o\'chirilsinmi?', { n: u.name }))) return
    try { await api.delete(`/warehouse/units/${u.id}/`); setStamp((x) => x + 1) } catch (e) { toast(errorText(e), true) }
  }
  return (
    <div className="table-wrap" style={{ maxWidth: 760, marginTop: 16 }}>
      <div className="table-toolbar"><b>{t("O'lchov birliklari")}</b><span style={{ flex: 1 }} />
        {editable && <button className="btn primary small" onClick={() => setForm({ item: null })}><Icon name="plus" size={15} /> {t("Qo'shish")}</button>}</div>
      {!data ? <Loading error={error} /> : (
        <table className="t">
          <tbody>
            {data.map((u) => (
              <tr key={u.id}>
                <td>{u.name}</td>
                <td className="small muted">{u.used ? t('{n} ta tovarda', { n: u.used }) : t('ishlatilmagan')}</td>
                <td className="num">{editable && <>
                  <IconBtn icon="edit" title="Tahrirlash" onClick={() => setForm({ item: u })} />{' '}
                  {!u.used && <IconBtn icon="delete" danger title="O'chirish" onClick={() => remove(u)} />}
                </>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="hint" style={{ padding: '8px 12px' }}>{t("Nomi o'zgartirilsa, shu birlikdagi barcha tovarlarda yangi nom ko'rinadi. Tovar upakovkalari (quti, pachka ...) — tovar kartasida.")}</div>
      {form && <EntityForm title={form.item ? form.item.name : t("O'lchov birligi")} url="/warehouse/units/" item={form.item}
        fields={[{ name: 'name', label: t("Nomi"), required: true, full: true }]}
        onClose={() => setForm(null)} onSaved={() => { setForm(null); setStamp((x) => x + 1); toast(t('Saqlandi')) }} />}
    </div>
  )
}

export default function SettingsPage() {
  const { user } = useAuth()
  // foydalanuvchi va rollar — faqat kompaniya egasi va Direktor; profil — hammaga; qolgani rolga qarab
  const open = (k) => k === 'profile' || (['users', 'roles'].includes(k) ? user.is_company_admin : can(user, `settings.${k}`))
  const sections = SECTIONS.map((s) => ({ ...s, items: s.items.filter(([k]) => open(k)) })).filter((s) => s.items.length)
  const keys = sections.flatMap((s) => s.items.map(([k]) => k))
  const [tab, setTab] = useState(() => {
    const v = sessionStorage.getItem('settings.tab') || 'users'
    return keys.includes(v) ? v : keys.find((k) => k !== 'profile') || 'profile'
  })
  const [stamp, setStamp] = useState(0)
  const roles = useFetch(user.is_company_admin ? '/auth/roles/' : null, { stamp })
  const branches = useFetch('/core/branches/')
  const pick = (k) => { setTab(k); sessionStorage.setItem('settings.tab', k) }
  const editable = !['profile', 'users', 'roles'].includes(tab) && canEdit(user, `settings.${tab}`)
  return (
    <DialogMode.Provider value>
    <div className="settings-layout">
      <nav className="settings-nav">
        <div style={{ padding: '6px 10px 4px', fontWeight: 700, fontSize: 18 }}>{t("Sozlamalar")}</div>
        {sections.map((s) => (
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
        {tab === 'users' && <Users roles={roles.data || []} branches={branches.data || []} editable />}
        {tab === 'roles' && <Roles onChanged={() => setStamp((s) => s + 1)} />}
        {tab === 'general' && <General editable={editable} />}
        {tab === 'fields' && <FieldsSection editable={editable} />}
        {tab === 'tariffs' && <TariffsSection editable={editable} />}
        {tab === 'rates' && <Currencies editable={editable} />}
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
  const all = fields.data.results || fields.data
  const list = all.filter((f) => f.type === 'employees')
  // kv asosi: ishlab chiqarish kv maydonlari va ishlab chiqarishga berilmaydigan kv maydonlari (ОЙНА, m²)
  const kvFields = all.filter((f) => f.type === 'number' && (f.production || f.key === 'oyna' || /m²|кв|\bkv\b/i.test(f.name)))
  const tl = tariffs.data.results || tariffs.data
  const tOf = (f) => tl.find((x) => x.field === f.id)
  const save = async () => {
    setBusy(true)
    try {
      for (const [fid, d] of Object.entries(draft)) {
        const cur = tl.find((x) => String(x.field) === String(fid))
        const kv = d.kv_field !== undefined ? d.kv_field : cur?.kv_field ?? null
        const body = { field: Number(fid), rate: d.rate ?? cur?.rate ?? 0, is_active: d.is_active ?? cur?.is_active ?? true, kv_field: kv }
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
      <p className="hint">{t("Buyurtmaning \"Xodimlar\" turidagi maydonlari (masalan, Montaj komandasi) uchun tarif. Buyurtma sotilganda umumiy summa (kv × tarif) maydondagi xodimlarga teng taqsimlanib oylikka yoziladi (Oylik vedomost) va buyurtma tannarxining D blokiga tushadi. Tarif birinchi marta kiritilganda joriy va o'tgan oyda sotilgan buyurtmalar ham hisoblanadi; keyingi o'zgarish faqat yangi sotuvlarga ta'sir qiladi. Yangi maydon: Maydonlar → turi \"Xodimlar\".")}</p>
      <p className="hint">{t("«Qaysi kv bo'yicha»: Montaj komandasi — jami kv (ОЙНА kirmaydi); Oyna ustalari — ОЙНА kv. Maydon ixtiyoriy: xodim tanlanmasa, haqi yozilmaydi.")}</p>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Maydon')}</th><th>{t("Qaysi kv bo'yicha")}</th><th className="num">{t("Tarif, so'm / m²")}</th><th>{t('Faol')}</th></tr></thead>
          <tbody>
            {list.map((f) => {
              const cur = tOf(f)
              const d = draft[f.id] || {}
              return (
                <tr key={f.id}>
                  <td className="bold">{f.name}</td>
                  <td><select className={'cell' + (d.kv_field !== undefined ? ' changed' : '')} disabled={!editable} style={{ width: 180 }}
                    value={String((d.kv_field !== undefined ? d.kv_field : cur?.kv_field) ?? '')}
                    onChange={(e) => setD(f.id, 'kv_field', e.target.value ? Number(e.target.value) : null)}>
                    <option value="">{t('Jami kv')}</option>
                    {kvFields.map((k) => <option key={k.id} value={k.id}>{k.name}</option>)}
                  </select></td>
                  <td className="num"><NumInput className={'cell num' + (d.rate !== undefined ? ' changed' : '')} style={{ width: 160 }} disabled={!editable}
                    value={d.rate ?? (cur ? String(Number(cur.rate)) : '')} placeholder="0" onChange={(e) => setD(f.id, 'rate', e.target.value)} /></td>
                  <td><input type="checkbox" disabled={!editable} checked={d.is_active ?? cur?.is_active ?? true} onChange={(e) => setD(f.id, 'is_active', e.target.checked)} /></td>
                </tr>
              )
            })}
            {!list.length && <tr><td colSpan={4} className="empty">{t("\"Xodimlar\" turidagi buyurtma maydoni yo'q — Maydonlar bo'limida yarating (masalan, Montaj komandasi)")}</td></tr>}
          </tbody>
        </table>
      </div>
      {editable && list.length > 0 && <div className="form-actions"><button className="btn primary" disabled={busy || !Object.keys(draft).length} onClick={save}>{busy ? t('Saqlanmoqda…') : t('Saqlash')}</button></div>}
    </div>
  )
}

