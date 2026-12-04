import { useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Field, Loading, Modal, toast, useFetch } from '../../components/ui'
import { NumInput } from '../../components/Inputs'
import { confirmDialog } from '../../components/Confirm'
import Icon, { IconBtn } from '../../components/Icon'
import { money } from '../../format'
import { t } from '../../i18n'

const EMPTY = { name: '', tagline: '', base_price: '', included_users: 5, extra_user_price: 0, max_users: 0, features: '', discount_3: 5, discount_6: 10,
  discount_12: 20, featured: false, is_public: true, is_active: true, order: 0 }

function PlanForm({ plan, onClose, onSaved }) {
  const [v, setV] = useState(plan ? { ...plan, features: (plan.features || []).join('\n') } : EMPTY)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setV({ ...v, [k]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })
  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const body = { ...v, features: v.features.split('\n') }
      if (plan) await api.patch(`/auth/platform/plans/${plan.id}/`, body)
      else await api.post('/auth/platform/plans/', body)
      onSaved()
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  const fee = (n) => Number(v.base_price || 0) + Math.max(0, n - Number(v.included_users || 1)) * Number(v.extra_user_price || 0)
  const inc = Math.max(1, Number(v.included_users || 1))
  const more = Number(v.max_users) ? Math.min(Number(v.max_users), inc + 3) : inc + 3
  return (
    <Modal title={plan ? plan.name : t('Yangi tarif')} onClose={onClose}>
      {error && <div className="error">{error}</div>}
      <form className="form" onSubmit={save}>
        <Field label={t('Nomi')}><input value={v.name} onChange={set('name')} required autoFocus placeholder="Biznes" /></Field>
        <Field label={t('Kimlar uchun')}><input value={v.tagline} onChange={set('tagline')} placeholder={t('Bitta sex yoki savdo nuqtasi')} /></Field>
        <Field label={t("Asosiy narx (so'm / oy)")}><NumInput min="0" value={v.base_price} onChange={set('base_price')} required /></Field>
        <Field label={t('Narxga kiradigan foydalanuvchilar')}><NumInput min="1" value={v.included_users} onChange={set('included_users')} required /></Field>
        <Field label={t("Har bir qo'shimcha foydalanuvchi (so'm / oy)")}><NumInput min="0" value={v.extra_user_price} onChange={set('extra_user_price')} /></Field>
        <Field label={t('Foydalanuvchilar chegarasi (0 — cheklanmagan)')}><NumInput min="0" value={v.max_users} onChange={set('max_users')} /></Field>
        <Field label={t('Tartib (saytda chapdan o\'ngga)')}><NumInput min="0" value={v.order} onChange={set('order')} /></Field>
        <Field label={t('Chegirma: 3 / 6 / 12 oyga, %')} full>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
            <NumInput min="0" max="90" value={v.discount_3} onChange={set('discount_3')} aria-label={t('3 oyga chegirma')} />
            <NumInput min="0" max="90" value={v.discount_6} onChange={set('discount_6')} aria-label={t('6 oyga chegirma')} />
            <NumInput min="0" max="90" value={v.discount_12} onChange={set('discount_12')} aria-label={t('12 oyga chegirma')} />
          </div>
        </Field>
        <Field label={t('Imkoniyatlar (har qatorda bittasi — saytda ro\'yxat bo\'lib chiqadi)')} full>
          <textarea rows={6} value={v.features} onChange={set('features')} placeholder={t("Buyurtma va smeta\nOmbor va inventarizatsiya\nKassa va to'lovlar")} />
        </Field>
        <div className="full" style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
          <label className="check"><input type="checkbox" checked={v.is_active} onChange={set('is_active')} /> {t('Faol')}</label>
          <label className="check"><input type="checkbox" checked={v.is_public} onChange={set('is_public')} /> {t('Saytda ko\'rinadi')}</label>
          <label className="check"><input type="checkbox" checked={v.featured} onChange={set('featured')} /> {t('"Ko\'p tanlanadi" deb ajratish')}</label>
        </div>
        <p className="hint full">{t("Misol: {a} foydalanuvchi — {s} / oy, {b} foydalanuvchi — {s2} / oy. Oylik to'lov = asosiy narx + (faol loginlar − narxga kiradiganlar) × qo'shimcha narx.", { a: inc, s: money(fee(inc)), b: more, s2: money(fee(more)) })}</p>
        <div className="full form-actions">
          <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor qilish')}</button>
          <button className="btn primary" disabled={busy}><Icon name="save" size={16} />{t('Saqlash')}</button>
        </div>
      </form>
    </Modal>
  )
}

/** Platforma tariflari: asosiy narx (N foydalanuvchigacha) + har bir qo'shimcha foydalanuvchi, oyiga.
 *  Saytdagi "Narxlar" shu ro'yxatdan chiqadi. Tarifsiz kompaniya — avtomatik: faol foydalanuvchilariga mos eng arzon ochiq tarif. */
export default function Plans() {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/auth/platform/plans/', { stamp })
  const [form, setForm] = useState(null)
  const reload = () => setStamp((s) => s + 1)
  const remove = async (p) => {
    if (!(await confirmDialog(t('«{n}» tarifi o\'chirilsinmi?', { n: p.name }), { danger: true, okText: t("O'chirish") }))) return
    try { await api.delete(`/auth/platform/plans/${p.id}/`); toast(t("O'chirildi")); reload() } catch (e) { toast(errorText(e), true) }
  }
  if (!data) return <Loading error={error} />
  return (
    <>
      <div className="table-wrap">
        <div className="table-toolbar filters">
          <span className="muted small">{t("Saytdagi \"Narxlar\" bo'limida faol va ochiq tariflar ko'rinadi. Tarifsiz (avtomatik) kompaniyaga shulardan eng arzoni olinadi.")}</span>
          <span style={{ flex: 1 }} />
          <a className="btn small" href="/#narxlar" target="_blank" rel="noreferrer"><Icon name="external" size={15} />{t("Saytda ko'rish")}</a>
          <button type="button" className="btn primary small" onClick={() => setForm({})}><Icon name="plus" size={15} /> {t('Tarif')}</button>
        </div>
        <table className="t">
          <thead><tr><th>{t('Tarif')}</th><th className="num">{t('Asosiy narx / oy')}</th><th className="num">{t('Narxga kiradi')}</th><th className="num">{t("Qo'shimcha foyd.")}</th><th className="num">{t('Chegara')}</th><th>{t('Chegirmalar')}</th><th className="num">{t('Kompaniyalar')}</th><th>{t('Holat')}</th><th /></tr></thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.id} className="clickable" onClick={() => setForm({ plan: p })}>
                <td><div className="bold">{p.name} {p.featured && <Badge kind="new">{t("ajratilgan")}</Badge>}</div><div className="small muted">{p.tagline}</div></td>
                <td className="num bold">{money(p.base_price)}</td>
                <td className="num">{t('{n} tagacha', { n: p.included_users })}</td>
                <td className="num">{Number(p.extra_user_price) ? '+' + money(p.extra_user_price) : '—'}</td>
                <td className="num">{p.max_users || '∞'}</td>
                <td className="small nowrap">{p.discount_3}% · {p.discount_6}% · {p.discount_12}%</td>
                <td className="num">{p.companies_count}</td>
                <td>{!p.is_active ? <Badge kind="low">{t('Faol emas')}</Badge> : p.is_public ? <Badge kind="ok">{t('Saytda')}</Badge> : <Badge kind="neutral">{t('Yashirin')}</Badge>}</td>
                <td className="num" onClick={(e) => e.stopPropagation()}>
                  {!p.companies_count && <IconBtn icon="delete" title={t("O'chirish")} danger onClick={() => remove(p)} />}
                </td>
              </tr>
            ))}
            {!data.length && <tr><td colSpan={9} className="empty">{t("Tariflar yo'q. Birinchi tarifni qo'shing — u saytdagi Narxlar bo'limida chiqadi.")}</td></tr>}
          </tbody>
        </table>
      </div>
      {form && <PlanForm plan={form.plan} onClose={() => setForm(null)} onSaved={() => { setForm(null); reload(); toast(t('Saqlandi')) }} />}
    </>
  )
}
