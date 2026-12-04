// Rollar va huquqlar: dasturning o'z menyusi bo'yicha — bo'lim → sahifa (tab) → sahifa ichidagi qism va amallar.
// Daraxt serverdan keladi (accounts/access.py), shuning uchun yangi sahifa qo'shilsa bu yerda o'zi chiqadi.
import { useEffect, useMemo, useState } from 'react'
import api, { errorText } from '../../api'
import { useAuth } from '../../auth'
import { confirmDialog } from '../../components/Confirm'
import Icon from '../../components/Icon'
import { Field, Loading, Modal, toast, useFetch } from '../../components/ui'
import { t } from '../../i18n'

const EMPTY = { view: false, create: false, edit: false, delete: false, post: false, import: false, export: false }
const rowsOf = (pages) => pages.flatMap((p) => [p, ...p.parts])
const isOn = (p, n) => n.acts.some((a) => p?.[a.key])

/** Bitta sahifa yoki qism: nomi, ko'rish doirasi va amallar (har birining yonida nomi bor) */
function PermRow({ n, p, parentOff, disabled, locked, onSet, part }) {
  const off = disabled || locked
  const hasView = n.acts.some((a) => a.key === 'view')
  const id = `perm-${n.key}`
  return (
    <div className={'perm-row' + (part ? ' part' : '') + (parentOff ? ' dim' : '')} role="group" aria-labelledby={id}>
      <div className="perm-name">
        <span id={id}>{t(n.label)}</span>
        {n.profit && <span className="perm-tag" title={t("Bu huquqni faqat foydani o'zi ko'ra oladigan rahbar beradi")}>{t('foyda')}</span>}
        {n.hint && <small>{t(n.hint)}</small>}
      </div>
      <div className="perm-acts">
        {n.scopes.length > 0 && (
          <label className="perm-scope">{t("Ko'rish")}
            <select value={p.view ? p.scope : 'none'} disabled={off}
              onChange={(e) => (e.target.value === 'none' ? onSet(n, { view: false }) : onSet(n, { view: true, scope: e.target.value }))}>
              <option value="none">{t("Yo'q")}</option>
              {n.scopes.map((s) => <option key={s.key} value={s.key}>{t(s.label)}</option>)}
            </select>
          </label>
        )}
        {n.acts.filter((a) => a.key !== 'view' || !n.scopes.length).map((a) => (
          <label key={a.key} className="perm-act">
            <input type="checkbox" checked={!!p[a.key]} disabled={off || (a.key !== 'view' && hasView && !p.view && n.scopes.length > 0)}
              onChange={(e) => onSet(n, { [a.key]: e.target.checked })} /> {t(a.label)}
          </label>
        ))}
      </div>
    </div>
  )
}

/** Yangi rol: bo'sh yoki kompaniyaning mavjud rolidan nusxa (huquqlari ko'chadi, foydalanuvchilari emas) */
function NewRole({ roles, from, profit, locked, onClose, onSaved }) {
  const nameOf = (id) => roles.find((r) => String(r.id) === id)?.name
  const [v, setV] = useState({ name: from ? t('{n} (nusxa)', { n: nameOf(from) }) : '', description: '', from })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const src = roles.find((r) => String(r.id) === v.from)
  const opened = profit.filter((n) => src?.permissions[n.key]?.view)
  const copied = opened.filter((n) => !locked(n))
  const submit = async (e) => {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(null)
    // o'zi ko'ra olmaydigan foyda huquqini nusxaga ham o'tkaza olmaydi (server ham rad etadi)
    const permissions = src ? Object.fromEntries(Object.entries(src.permissions).filter(([k]) => !opened.some((n) => n.key === k && locked(n)))) : {}
    try {
      const { data } = await api.post('/auth/roles/', { name: v.name.trim(), description: v.description, permissions })
      onSaved(data)
    } catch (err) { setError(errorText(err)); setBusy(false) }
  }
  return (
    <Modal dialog title={t('Yangi rol')} onClose={onClose}>
      {error && <div className="error" role="alert">{error}</div>}
      <form className="form" onSubmit={submit}>
        <Field label={t('Huquqlar')} full>
          <select value={v.from} onChange={(e) => setV({ ...v, from: e.target.value })}>
            <option value="">{t("Bo'sh — hammasini o'zim belgilayman")}</option>
            {roles.map((r) => <option key={r.id} value={r.id}>{t('Nusxa: {n}', { n: r.name })}</option>)}
          </select>
        </Field>
        <Field label={t('Nomi')} full><input autoFocus required maxLength={100} value={v.name} onFocus={(e) => e.target.select()} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
        <Field label={t('Tavsif')} full><input maxLength={300} value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></Field>
        {src && <p className="hint full" style={{ margin: 0 }}>{t("Huquqlar nusxalanadi, foydalanuvchilar eski rolida qoladi. Keyin kerakli joyini o'zgartirasiz.")}
          {src.is_system && <> {t("Foydalanuvchi va rollarni boshqarish nusxaga o'tmaydi.")}</>}</p>}
        {copied.length > 0 && <p className="full small amber" style={{ margin: 0 }}>{t("Diqqat: bu rolda foyda ochiq, nusxada ham ochiq bo'ladi")}: <b>{copied.map((n) => t(n.label)).join(', ')}</b>. {t("Kerak bo'lmasa, nusxa yaratilgach yoping.")}</p>}
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
          <button className="btn primary" disabled={busy || !v.name.trim()}>{busy ? t('Saqlanmoqda…') : t('Rol yaratish')}</button>
        </div>
      </form>
    </Modal>
  )
}

export default function Roles({ onChanged }) {
  const { user, reloadMe } = useAuth()
  const [stamp, setStamp] = useState(0)
  const roles = useFetch('/auth/roles/', { stamp })
  const meta = useFetch('/auth/modules/')
  const [selId, setSelId] = useState(null)
  const [draft, setDraft] = useState(null)
  const [newRole, setNewRole] = useState(null)   // { from: nusxa olinadigan rol id si yoki '' }
  const [section, setSection] = useState('Buyurtmalar')
  const [busy, setBusy] = useState(false)

  const sel = (roles.data || []).find((r) => r.id === selId) || roles.data?.[0]
  useEffect(() => { if (sel) setDraft(JSON.parse(JSON.stringify(sel))) }, [sel?.id, stamp, roles.data]) // eslint-disable-line react-hooks/exhaustive-deps

  const menu = useMemo(() => meta.data?.menu || [], [meta.data])
  const sections = menu.flatMap((g) => g.sections)
  const parentOf = useMemo(() => Object.fromEntries(menu.flatMap((g) => g.sections).flatMap((s) => s.pages)
    .flatMap((p) => p.parts.map((x) => [x.key, p]))), [menu])

  if (!roles.data || !meta.data || !draft) return <Loading error={roles.error || meta.error} />
  const dirty = JSON.stringify(draft) !== JSON.stringify(sel)
  const P = draft.permissions
  const cur = sections.find((s) => s.title === section) || sections[0]
  const locked = (n) => n.profit && !user.permissions?.[n.key]?.view

  // bitta o'zgarish: ko'rish o'chsa — hamma amal (va ichki qismlar) ham o'chadi; amal yoqilsa — ko'rish (va sahifa) ham yonadi
  const change = (perms, n, patch) => {
    const next = { ...perms }
    const row = { ...EMPTY, scope: 'all', ...next[n.key], ...patch }
    const hasView = n.acts.some((a) => a.key === 'view')
    if (hasView && patch.view === false) Object.assign(row, EMPTY)
    else if (hasView && Object.entries(patch).some(([k, v]) => k !== 'scope' && v)) row.view = true
    next[n.key] = row
    if (hasView && !row.view) n.parts.filter((x) => !locked(x)).forEach((x) => { next[x.key] = { ...EMPTY, scope: 'all' } })
    const parent = parentOf[n.key]
    if (parent && isOn(row, n) && !next[parent.key]?.view) next[parent.key] = { ...EMPTY, scope: 'all', ...next[parent.key], view: true }
    return next
  }
  const onSet = (n, patch) => setDraft((d) => ({ ...d, permissions: change(d.permissions, n, patch) }))
  const preset = (pages, kind) => setDraft((d) => {
    let next = { ...d.permissions }
    rowsOf(pages).filter((n) => !locked(n)).forEach((n) => {
      const acts = Object.fromEntries(n.acts.map((a) => [a.key, kind === 'all' || (kind === 'view' && a.key === 'view')]))
      next = { ...next, [n.key]: { ...EMPTY, scope: next[n.key]?.scope || 'all', ...acts } }
    })
    return { ...d, permissions: next }
  })

  const save = async () => {
    setBusy(true)
    try {
      await api.patch(`/auth/roles/${draft.id}/`, { name: draft.name, description: draft.description, permissions: draft.permissions })
      toast(t('Rol saqlandi'))
      setStamp((s) => s + 1)
      onChanged()
      reloadMe()
    } catch (e) { toast(errorText(e), true) } finally { setBusy(false) }
  }
  const remove = async () => {
    if (!await confirmDialog(t('"{n}" roli o\'chirilsinmi?', { n: draft.name }))) return
    try {
      await api.delete(`/auth/roles/${draft.id}/`)
      setSelId(null)
      setStamp((s) => s + 1)
      onChanged()
    } catch (e) { toast(errorText(e), true) }
  }
  const openNew = async (from) => {
    if (dirty && !await confirmDialog(t("Saqlanmagan o'zgarishlar bor. Saqlamasdan yangi rol ochilsinmi?"))) return
    if (dirty) setDraft(JSON.parse(JSON.stringify(sel)))
    setNewRole({ from })
  }
  const pickRole = async (id) => {
    if (id === draft.id) return
    if (dirty && !await confirmDialog(t("Saqlanmagan o'zgarishlar bor. Boshqa rolga o'tilsinmi?"))) return
    setSelId(id)
  }
  const presets = (pages) => (
    <div className="filters">
      <button type="button" className="chip" onClick={() => preset(pages, 'all')}>{t('Hammasi')}</button>
      <button type="button" className="chip" onClick={() => preset(pages, 'view')}>{t("Faqat ko'rish")}</button>
      <button type="button" className="chip" onClick={() => preset(pages, 'none')}>{t('Hech narsa')}</button>
    </div>
  )

  return (
    <>
      <div className="page-head">
        <div><h1>{t('Rollar va huquqlar')}</h1><div className="page-sub">{t("Har bir bo'lim, uning ichidagi sahifalar va qismlar bo'yicha nima ko'rinishi va nima qilish mumkinligini belgilang")}</div></div>
        <span className="grow" />
        <button className="btn primary" onClick={() => openNew('')}><Icon name="plus" size={16} /> {t('Rol')}</button>
      </div>
      <div className="role-chips">
        {roles.data.map((r) => (
          <button key={r.id} aria-pressed={r.id === draft.id} className={'role-chip' + (r.id === draft.id ? ' active' : '')} onClick={() => pickRole(r.id)}>
            <b>{r.name}</b><small>{t('{n} foydalanuvchi', { n: r.users_count })}{r.is_system ? ` · ${t('standart')}` : ''}</small>
          </button>
        ))}
      </div>
      <div className="card">
        <div className="form" style={{ marginBottom: 14 }}>
          <Field label={t('Rol nomi')}><input value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
          <Field label={t('Tavsif')}><input value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></Field>
        </div>
        <div className="perm-top">
          <span className="small muted">{t('Butun rol:')}</span>
          {presets(sections.flatMap((s) => s.pages))}
        </div>
        <div className="access">
          <div className="access-nav">
            {menu.map((g) => (
              <div key={g.title}>
                <div className="access-grp">{t(g.title)}</div>
                {g.sections.map((s) => {
                  const all = rowsOf(s.pages)
                  const on = all.filter((n) => isOn(P[n.key], n)).length
                  return (
                    <button key={s.title} type="button" aria-pressed={s.title === cur.title} className={'access-sec' + (s.title === cur.title ? ' active' : '')} onClick={() => setSection(s.title)}>
                      <span>{t(s.title)}</span>
                      <small className={on ? (on === all.length ? 'full' : 'part') : ''}>{on}/{all.length}</small>
                    </button>
                  )
                })}
              </div>
            ))}
          </div>
          <div className="access-body">
            <div className="access-head"><h3>{t(cur.title)}</h3>{presets(cur.pages)}</div>
            {cur.pages.map((pg) => (
              <div key={pg.key} className="perm-page">
                <PermRow n={pg} p={P[pg.key] || EMPTY} locked={locked(pg)} onSet={onSet} />
                {pg.parts.length > 0 && (
                  <div className="perm-parts">
                    <div className="perm-parts-title"><Icon name="chevron-down" size={13} /> {t('Sahifa ichida')}</div>
                    {pg.parts.map((x) => <PermRow key={x.key} n={x} p={P[x.key] || EMPTY} part parentOff={!P[pg.key]?.view} locked={locked(x)} onSet={onSet} />)}
                  </div>
                )}
              </div>
            ))}
            {cur.title === 'Sozlamalar' && (
              <div className="perm-page"><div className="perm-row"><div className="perm-name"><span>{t('Foydalanuvchilar, Rollar va huquqlar')}</span>
                <small>{t('Faqat kompaniya egasi va Direktor roli uchun ochiq — boshqa rolga berilmaydi')}</small></div></div></div>
            )}
            <div className="hint">{t("Yopiq qism ekranda ham, serverdan keladigan ma'lumotda ham bo'lmaydi. \"O'z bo'limi\" va \"O'z filiali\" xodim kartasidagi bo'lim va filial bo'yicha ishlaydi; o'zi mas'ul bo'lgan yozuvlar har doim ko'rinadi. Bir nechta roli bor xodimda huquqlar qo'shiladi.")}</div>
          </div>
        </div>
        <div className="form-actions perm-save">
          {!draft.is_system && <button className="btn danger" onClick={remove}><Icon name="delete" size={16} />{t("Rolni o'chirish")}</button>}
          <button type="button" className="btn" disabled={busy} onClick={() => openNew(String(sel.id))}><Icon name="plus" size={15} /> {t('Nusxa olish')}</button>
          <span className="grow" />
          {dirty && <span className="small muted">{t("Saqlanmagan o'zgarishlar")}</span>}
          <button className="btn ghost" disabled={!dirty || busy} onClick={() => setDraft(JSON.parse(JSON.stringify(sel)))}>{t('Bekor')}</button>
          <button className="btn primary" disabled={!dirty || busy} onClick={save}>{busy ? t('Saqlanmoqda…') : t('Saqlash')}</button>
        </div>
      </div>

      {newRole && (
        <NewRole roles={roles.data} from={newRole.from} profit={rowsOf(sections.flatMap((s) => s.pages)).filter((n) => n.profit)} locked={locked}
          onClose={() => setNewRole(null)}
          onSaved={(r) => { setNewRole(null); setStamp((x) => x + 1); setSelId(r.id); onChanged(); toast(t('Rol yaratildi')) }} />
      )}
    </>
  )
}
