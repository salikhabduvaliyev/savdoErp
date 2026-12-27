// O'lchov birliklari (Sozlamalar → Ma'lumotnomalar) va tovar upakovkalari (MoySklad "Упаковки")
import { t } from '../i18n'
import { IconBtn } from './Icon'
import Icon from './Icon'
import { NumInput } from './Inputs'
import api, { errorText } from '../api'
import { toast, useFetch } from './ui'
import { promptDialog } from './Confirm'

const BUILTIN = [['pcs', 'dona'], ['m', 'm'], ['m2', 'm²'], ['kg', 'kg'], ['set', "to'plam"]]

/** [[kod, nom]] — ma'lumotnoma yuklanguncha standart birliklar; `keep` — ro'yxatda yo'q joriy kod ham ko'rinsin */
// eslint-disable-next-line react-refresh/only-export-components
export function useUnits(keep) {
  const { data } = useFetch('/warehouse/units/')
  const list = data ? data.map((u) => [u.code, u.name]) : BUILTIN.map(([k, l]) => [k, t(l)])
  return keep && !list.some(([k]) => k === keep) ? [...list, [keep, keep]] : list
}

export function UnitSelect({ value, onChange, disabled }) {
  const units = useUnits(value)
  return <select value={value} onChange={onChange} disabled={disabled}>{units.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
}

/** Tovar kartasi → "Upakovka" yorlig'i (MoySklad "Упаковка"): nomi — o'lchov birliklaridan (＋ yangi birlik),
 *  miqdori — nechta asosiy birlik, asosiy birlik, shtrix-kod */
export function PacksEditor({ packs, onChange, unitName, disabled }) {
  const { data, reload } = useFetch('/warehouse/units/')
  const names = data ? data.map((u) => u.name) : BUILTIN.map(([, l]) => t(l))
  const set = (i, patch) => onChange(packs.map((p, j) => (j === i ? { ...p, ...patch } : p)))
  const addUnit = async (i) => {
    const name = (await promptDialog(t("Yangi o'lchov birligi nomi"), ''))?.trim()
    if (!name) return
    // ma'lumotnomaga yozish — Ma'lumotnomalar huquqi kerak; huquq bo'lmasa ham upakovka nomi qo'yiladi
    if (!names.some((n) => n.toLowerCase() === name.toLowerCase())) {
      try { await api.post('/warehouse/units/', { name }); reload() } catch (e) { if (e?.response?.status !== 403) toast(errorText(e), true) }
    }
    set(i, { name })
  }
  return (
    <div className="packs-editor card">
      <table className="t">
        <thead><tr><th>{t('Nomi')}</th><th className="num">{t('Miqdori')}</th><th>{t('Birlik')}</th><th>{t('Shtrix-kod')}</th>{!disabled && <th />}</tr></thead>
        <tbody>
          {packs.map((p, i) => (
            <tr key={p.id || p.key}>
              <td><div className="pack-name">
                <select value={p.name} onChange={(e) => set(i, { name: e.target.value })} disabled={disabled} aria-label={t('Nomi')}
                  className={p.name ? '' : 'invalid'}>
                  <option value="">{t('— tanlang —')}</option>
                  {[...names, ...(p.name && !names.includes(p.name) ? [p.name] : [])].filter((n) => n !== unitName || n === p.name)
                    .map((n) => <option key={n} value={n}>{n}</option>)}
                </select>
                {!disabled && <IconBtn icon="plus" title={t("Yangi o'lchov birligi")} onClick={() => addUnit(i)} />}
              </div></td>
              <td className="num"><NumInput step="any" min="0" value={p.factor} onChange={(e) => set(i, { factor: e.target.value })} disabled={disabled} aria-label={t('Miqdori')} /></td>
              <td className="muted">{unitName}</td>
              <td><input value={p.barcode || ''} onChange={(e) => set(i, { barcode: e.target.value })} disabled={disabled} aria-label={t('Shtrix-kod')} /></td>
              {!disabled && <td><IconBtn icon="delete" danger title="O'chirish" onClick={() => onChange(packs.filter((_, j) => j !== i))} /></td>}
            </tr>
          ))}
          {!packs.length && <tr><td colSpan={5} className="muted small">{t("Upakovka yo'q")}</td></tr>}
        </tbody>
      </table>
      {!disabled && <button type="button" className="btn small" onClick={() => onChange([...packs, { key: Math.random(), name: '', factor: '', barcode: '' }])}>
        <Icon name="plus" size={14} /> {t('Upakovka')}</button>}
      <div className="hint">{t("Masalan: quti = 12 dona, hivich = 6 m. Hujjatlarda qatorga upakovka tanlansa miqdor va narx shu upakovkada kiritiladi; qoldiq va tannarx asosiy birlikda yuritiladi.")}</div>
    </div>
  )
}

/** Qatordagi upakovka koeffitsiyenti (asosiy birlik — 1) */
// eslint-disable-next-line react-refresh/only-export-components
export const packFactor = (l) => {
  const p = l.pack && (l.packs || []).find((x) => String(x.id) === String(l.pack))
  return p ? Number(p.factor) || 1 : 1
}

/** Serverga qator: upakovka tanlangan bo'lsa pack/pack_qty/pack_price (asosiy qty/price — server hisoblaydi) */
// eslint-disable-next-line react-refresh/only-export-components
export const packPayload = (l) => (l.pack && l.product
  ? { pack: l.pack, pack_qty: l.qty || 0, pack_price: l.price || 0 }
  : { pack: null })

/** Serverdan qator: upakovkada bo'lsa miqdor/narx upakovkada ko'rsatiladi */
// eslint-disable-next-line react-refresh/only-export-components
export const packLine = (i) => (i.pack
  ? { pack: i.pack, packs: i.packs || [], qty: i.pack_qty, price: i.pack_price, unit: i.pack_name, baseUnit: i.unit }
  : { pack: '', packs: i.packs || [] })

/** Ko'rsatish uchun (jadval, pechat): upakovkadagi qatorda miqdor/narx/birlik upakovkada */
// eslint-disable-next-line react-refresh/only-export-components
export const packShown = (i) => (i.pack ? { ...i, qty: i.pack_qty, price: i.pack_price, unit: i.pack_name } : i)

/** Birlikni almashtirish (asosiy birlik yoki upakovka) — smeta, texkarta, material berish va h.k.
 *  value — upakovka id ('' — asosiy birlik). Upakovkasi bo'lmasa oddiy matn. */
export function UnitPick({ unit, packs, value, onChange, disabled, label }) {
  if (!packs?.length || disabled) {
    const p = value && (packs || []).find((x) => String(x.id) === String(value))
    return <span className="muted">{p ? p.name : t(unit || '')}</span>
  }
  return (
    <select className="cell pack-select" value={value || ''} aria-label={label || t('Birlik')} onChange={(e) => onChange(e.target.value)}>
      <option value="">{t(unit || '')}</option>
      {packs.map((p) => <option key={p.id} value={p.id}>{p.name} ({Number(p.factor)} {t(unit || '')})</option>)}
    </select>
  )
}

/** Tanlangan upakovka koeffitsiyenti (asosiy birlik — 1) */
// eslint-disable-next-line react-refresh/only-export-components
export const factorOf = (packs, pack) => Number((pack && (packs || []).find((x) => String(x.id) === String(pack)))?.factor) || 1
