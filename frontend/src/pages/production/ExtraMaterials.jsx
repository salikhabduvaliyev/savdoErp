// Bosqichni bajarishda texkartadan tashqari sarflangan qo'shimcha materiallar.
// Yopiq holatda — kartaning chap tomonida aniq tugma ("Qo'shimcha material"); ochilganda — sarlavha, yopish (×),
// tanlangan materiallar va qidiruv. Materiallar "Bajarildi" bosilganda shu bajarilish bilan ombordan chiqim qilinadi.
// value: [{ key, material, name, unit, qty, pack, packs }] — miqdor tanlangan birlikda, API'ga asosiy birlikda
import { useState } from 'react'
import { SearchSelect } from '../../components/Controls'
import Icon, { IconBtn } from '../../components/Icon'
import { useFetch } from '../../components/ui'
import { t } from '../../i18n'
import { UnitPick, factorOf } from '../../components/Units'

let n = 0

export default function ExtraMaterials({ value, onChange, compact }) {
  const [open, setOpen] = useState(value.length > 0)
  const mats = useFetch(open ? '/warehouse/products/' : null, { type: 'raw,goods,product', is_active: true })
  const byId = Object.fromEntries((mats.data?.results || mats.data || []).map((m) => [String(m.id), m]))
  const add = (id) => {
    if (!id) return
    const m = byId[String(id)]
    if (value.some((r) => String(r.material) === String(id))) return
    onChange([...value, { key: ++n, material: id, name: m?.name || '', unit: m?.unit_display || '', qty: '1', pack: '', packs: m?.packs || [] }])
  }
  const set = (key, qty) => onChange(value.map((r) => (r.key === key ? { ...r, qty } : r)))
  const close = () => { onChange([]); setOpen(false) }

  if (!open) {
    return (
      <button type="button" className="extra-mat-btn" onClick={() => setOpen(true)}>
        <Icon name="plus" size={15} /> {t("Qo'shimcha material")}
        <span className="muted">{t('— texkartadan tashqari sarflangan bo\'lsa')}</span>
      </button>
    )
  }
  return (
    <section className={'extra-mats' + (compact ? ' compact' : '')} aria-label={t("Qo'shimcha material")}>
      <div className="extra-mats-head">
        <b>{t("Qo'shimcha material")}</b>
        {value.length > 0 && <span className="extra-count">{value.length}</span>}
        <span className="grow" />
        <IconBtn icon="close" title={value.length ? t("Bekor qilish (ro'yxat tozalanadi)") : t('Yopish')} onClick={close} />
      </div>
      {value.map((r) => (
        <div key={r.key} className="extra-mat-row">
          <span className="grow">{r.name}</span>
          <input inputMode="decimal" aria-label={`${r.name}: ${t('Miqdor')}`} value={r.qty} className={Number(r.qty) < 0 ? 'red' : ''}
            onChange={(e) => set(r.key, e.target.value.replace(',', '.'))} />
          <span className="muted small unit"><UnitPick unit={r.unit} packs={r.packs} value={r.pack} label={`${r.name}: ${t('Birlik')}`}
            onChange={(pk) => onChange(value.map((x) => (x.key === r.key ? { ...x, pack: pk } : x)))} /></span>
          <IconBtn icon="delete" danger title="O'chirish" onClick={() => onChange(value.filter((x) => x.key !== r.key))} />
        </div>
      ))}
      <SearchSelect value="" onChange={add} placeholder={value.length ? t('Yana material qo\'shish…') : t('Materialni tanlang…')}
        options={Object.values(byId).map((m) => ({ value: m.id, label: m.name, sub: `${m.code || ''} · ${t('omborda')} ${m.stock_qty ?? 0} ${t(m.unit_display || '')}` }))} />
      <div className="muted small">{t("«Bajarildi» bosilganda ombordan chiqim qilinadi. Manfiy (−) miqdor — ortgani omborga qaytariladi.")}</div>
    </section>
  )
}

/** API uchun: [{material, qty}] */
export const extraPayload = (rows) => rows.filter((r) => r.material && Number(r.qty) && !Number.isNaN(Number(r.qty)))
  .map((r) => ({ material: r.material, qty: String(+(Number(r.qty) * factorOf(r.packs, r.pack)).toFixed(3)) }))
