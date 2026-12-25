// O'lchov birliklari (Sozlamalar → Ma'lumotnomalar) va tovar upakovkalari (MoySklad "Упаковки")
import { t } from '../i18n'
import { useFetch } from './ui'
import { IconBtn } from './Icon'
import Icon from './Icon'
import { NumInput } from './Inputs'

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

/** Tovar kartasi: upakovkalar ro'yxati — nomi (birliklardan tanlash yoki yozish), nechta asosiy birlik, shtrix-kod */
export function PacksEditor({ packs, onChange, unitName, disabled }) {
  const units = useUnits()
  const set = (i, patch) => onChange(packs.map((p, j) => (j === i ? { ...p, ...patch } : p)))
  return (
    <div className="packs-editor">
      {packs.length > 0 && (
        <table className="t compact">
          <thead><tr><th>{t('Upakovka')}</th><th className="num">{t('Nechta')} {unitName}</th><th>{t('Shtrix-kod')}</th>{!disabled && <th />}</tr></thead>
          <tbody>
            {packs.map((p, i) => (
              <tr key={p.id || p.key}>
                <td><input list="unit-names" value={p.name} onChange={(e) => set(i, { name: e.target.value })} disabled={disabled} placeholder={t('quti')} aria-label={t('Upakovka')} /></td>
                <td className="num"><NumInput step="any" min="0" value={p.factor} onChange={(e) => set(i, { factor: e.target.value })} disabled={disabled} aria-label={t('Nechta')} /></td>
                <td><input value={p.barcode || ''} onChange={(e) => set(i, { barcode: e.target.value })} disabled={disabled} aria-label={t('Shtrix-kod')} /></td>
                {!disabled && <td><IconBtn icon="delete" danger title="O'chirish" onClick={() => onChange(packs.filter((_, j) => j !== i))} /></td>}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <datalist id="unit-names">{units.map(([k, l]) => <option key={k} value={l} />)}</datalist>
      {!disabled && <button type="button" className="link-btn" onClick={() => onChange([...packs, { key: Math.random(), name: '', factor: '', barcode: '' }])}>
        <Icon name="plus" size={14} /> {t("Upakovka qo'shish")}</button>}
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
