import { useState } from 'react'
import api, { errorText } from '../../api'
import { canEdit, useAuth } from '../../auth'
import { Loading, MoneyBag, toast, useFetch } from '../../components/ui'
import { date, money, price, qty, dateTime } from '../../format'
import { t } from '../../i18n'
import { GuardBox } from '../../components/LeaveGuard'
import { SearchSelect } from '../../components/Controls'
import { ProductPicker, ProductSearch } from '../../components/DocEditor'
import { NumInput } from '../../components/Inputs'
import Icon from '../../components/Icon'
import { IconBtn } from '../../components/Icon'
import { curLabel } from '../../currency'
import { confirmDialog } from '../../components/Confirm'

/* A blok: qidiruv va ma'lumotnoma orqali material qo'shish; narx — Sozlamalar → tannarx yoki sotuv narxi (backend) */
function MaterialAdder({ estimateId, onAdded }) {
  const [picker, setPicker] = useState(false)
  const add = async (p, n = 1) => {
    try {
      await api.post('/orders/estimate-materials/', { estimate: estimateId, material: p.id, qty: n || 1, waste_pct: 0 })
      toast(t("{n} qo'shildi va saqlandi", { n: p.name }))
      onAdded()
    } catch (e) { toast(errorText(e), true) }
  }
  return (
    <div className="positions-add est-add">
      <ProductSearch onPick={(p) => add(p, 1)} params={{ type: 'raw,goods,product' }} />
      <button type="button" className="btn" onClick={() => setPicker(true)}><Icon name="book" size={16} /> {t("Ma'lumotnomadan qo'shish")}</button>
      {picker && <ProductPicker onPick={add} onClose={() => setPicker(false)} params={{ type: 'raw,goods,product' }} />}
    </div>
  )
}

/* Qatordagi qiymat — qoralama; "Saqlash" bosilganda hammasi birga saqlanadi */
function CellNum({ value, draft, onChange, width = 100 }) {
  const v = draft !== undefined ? draft : String(Number(value))
  return <NumInput className={'cell num' + (draft !== undefined ? ' changed' : '')} style={{ width }} value={v}
    onChange={(e) => onChange(String(Number(value)) === String(Number(e.target.value || 0)) ? undefined : e.target.value)} />
}

function AddServiceRow({ estimateId, operations, employees, onAdded }) {
  const [v, setV] = useState({ operation: '', employee: '', qty: '', rate: '' })
  const op = operations.find((o) => String(o.id) === String(v.operation))
  const add = async () => {
    try {
      // xodim tanlanmasa — bosqichga biriktirilgan xodim avtomatik (backend)
      const payload = { estimate: estimateId, operation: v.operation, qty: v.qty, ...(v.employee ? { employee: v.employee } : {}) }
      if (v.rate) payload.rate = v.rate
      await api.post('/orders/estimate-services/', payload)
      setV({ operation: '', employee: '', qty: '', rate: '' })
      onAdded()
    } catch (e) { toast(errorText(e), true) }
  }
  const defRate = op ? Number(op.default_rate) || Number(op.piece_rate) : 0
  return (
    <tr className="est-add-row">
      <td>
        <SearchSelect value={v.operation} placeholder={t('Xizmat tanlang…')}
          onChange={(id) => setV({ ...v, operation: id, employee: '' })}
          options={operations.map((o) => ({ value: o.id, label: o.name, sub: o.department_name }))} />
      </td>
      <td className="small">{op?.department_name || ''}</td>
      <td>
        <select className="cell" value={v.employee} onChange={(e) => setV({ ...v, employee: e.target.value })} disabled={!op}>
          <option value="">{op?.employee_name ? `${t('Avtomatik')} — ${op.employee_name}` : t('— xodim —')}</option>
          {employees.filter((x) => String(x.id) !== String(op?.employee)).map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
        </select>
      </td>
      <td className="num"><NumInput className="cell num" style={{ width: 90 }} placeholder={t('miqdor')} value={v.qty} onChange={(e) => setV({ ...v, qty: e.target.value })} /></td>
      <td>{op ? t(op.unit_display) : ''}</td>
      <td className="num"><NumInput className="cell num" style={{ width: 110 }} placeholder={op ? String(defRate) : t('tarif')} value={v.rate} onChange={(e) => setV({ ...v, rate: e.target.value })} /></td>
      <td>{op ? curLabel(Number(op.default_rate) ? op.rate_currency : 'UZS') : ''}</td>
      <td className="num">{op && v.qty ? money(Number(v.qty) * Number(v.rate || defRate), Number(op.default_rate) ? op.rate_currency : 'UZS') : ''}</td>
      <td className="num"><button className="btn small primary" disabled={!v.operation || !Number(v.qty)} onClick={add}><Icon name="plus" size={16} />{t("Qo'shish")}</button></td>
    </tr>
  )
}

const cur = curLabel

export default function Estimate({ order }) {
  const { data, error, reload } = useFetch(`/orders/${order.id}/costing/`)
  const operations = useFetch('/production/operations/')
  const employees = useFetch('/hr/employees/', { is_active: true })
  const empList = employees.data?.results || employees.data || []
  const [draft, setDraft] = useState({})   // { "materials:5": { qty: "2" } }
  const [saving, setSaving] = useState(false)
  const { user } = useAuth()
  const editing = canEdit(user, 'orders.estimate')

  if (!data) return <Loading error={error} />
  const est = data.estimate
  const A = data.blocks.A, B = data.blocks.B, C = data.blocks.C, Dd = data.blocks.D
  const full = !data.restricted // foyda va tannarx faqat rahbarga (Rollar → Foyda)
  const profit = Number(data.profit)
  const sm = data.summary || {}

  const dv = (kind, id, f) => draft[`${kind}:${id}`]?.[f]
  const setD = (kind, id, f, v) => setDraft((d) => {
    const k = `${kind}:${id}`
    const row = { ...(d[k] || {}) }
    if (v === undefined) delete row[f]; else row[f] = v
    const out = { ...d }
    if (Object.keys(row).length) out[k] = row; else delete out[k]
    return out
  })
  const dirty = Object.keys(draft).length > 0
  const saveAll = async () => {
    setSaving(true)
    try {
      for (const [k, body] of Object.entries(draft)) {
        const [kind, id] = k.split(':')
        await api.patch(`/orders/estimate-${kind}/${id}/`, Object.fromEntries(Object.entries(body).map(([f, v]) => [f, v === '' ? (f === 'employee' ? null : 0) : v])))
      }
      setDraft({}); toast(t('Saqlandi')); reload()
    } catch (e) { toast(errorText(e), true) } finally { setSaving(false) }
  }
  const saleMode = data.price_source === 'sale'
  const refreshPrices = async () => {
    if (!await confirmDialog(saleMode ? t("Hamma material narxi hozirgi sotuv narxiga almashtirilsinmi? Qo'lda kiritilgan narxlar ham almashadi.")
      : t("Hamma material narxi hozirgi tannarxga almashtirilsinmi? Qo'lda kiritilgan narxlar ham almashadi."))) return
    setSaving(true)
    try {
      const { data: r } = await api.post(`/orders/${order.id}/refresh_prices/`)
      if (r.missing.length) toast(t("Narxi topilmadi: {n}. Tovar kartochkasida kiriting", { n: r.missing.join(', ') }), true)
      else toast(t('Narxlar yangilandi: {n}', { n: r.updated }))
      reload()
    } catch (e) { toast(errorText(e), true) } finally { setSaving(false) }
  }
  const del = async (kind, id) => {
    try {
      await api.delete(`/orders/estimate-${kind}/${id}/`)
      reload()
    } catch (e) { toast(errorText(e), true) }
  }
  const blockTotal = (blk) => (
    <span className="small muted"> {t("Jami:")} <MoneyBag bag={blk.total} inline /> {Object.values(blk.total).some((x) => Number(x)) && `≈ ${money(blk.converted, data.currency)}`}</span>
  )

  return (
    <GuardBox style={{ display: 'contents' }}>
      <div className="est-head">
        {/* qator qo'shish/o'chirish darhol saqlanadi; tugma faqat qatordagi qiymat o'zgarganda kerak */}
        {editing && (dirty
          ? <button className="btn primary" disabled={saving} onClick={saveAll}><Icon name="save" size={15} /> {t('Saqlash')}</button>
          : <span className="saved-mark" title={t("Qo'shilgan va o'chirilgan qatorlar darhol saqlanadi")}><Icon name="check" size={15} /> {t('Hammasi saqlangan')}</span>)}
        {dirty && <button className="btn" disabled={saving} onClick={() => setDraft({})}>{t('Bekor')}</button>}
        <div>
          <h2 style={{ display: 'inline', marginRight: 8 }}>{t('Smeta')}</h2>
          <span className="muted small">{t('Buyurtma valyutasi')}: {cur(data.currency)} · {t('Kurs')}: {data.rate ? `1 USD = ${qty(data.rate)} ${t("so'm")} (${date(order.date)})` : t('kiritilmagan')}</span>
          {est?.note && <div className="small muted">{t('Izoh')}: {est.note}</div>}
        </div>
      </div>
      {data.warnings.map((w) => <div key={w} className="error">{w}</div>)}

      <div className="card">
        <div className="card-head"><h3>{t("A. Materiallar (ombordan)")} <span className="muted small">{saleMode ? t('sotuv narxida') : t('tannarxda')}</span></h3>
          <span className="grow" />
          {editing && data.sold_total === null && A.rows.length > 0 && (
            <button type="button" className="btn small" disabled={saving || dirty} onClick={refreshPrices}
              title={dirty ? t("Avval o'zgarishlarni saqlang") : t("Narxlar sozlama va joriy narxlar bo'yicha yangilanadi")}>{t('Narxlarni yangilash')}</button>
          )}
          {blockTotal(A)}</div>
        <table className="t est-t">
          <thead><tr><th>{t("Material")}</th><th className="num">{t("Omborda")}</th><th className="num">{t("Sarf")}</th><th className="num">{t("Chiqindi, %")}</th><th className="num">{t("Narx")}</th><th>{t("Valyuta")}</th><th className="num">{t("Summa")}</th><th /></tr></thead>
          <tbody>
            {A.rows.map((r) => (
              <tr key={r.id}>
                <td>{r.material_name}</td>
                <td className={'num ' + (Number(r.stock) < Number(r.qty_with_waste) ? 'red' : 'muted')} title={t('Ombordagi qoldiq')}>{qty(r.stock || 0)} {t(r.unit)}</td>
                <td className="num">{editing ? <><CellNum value={r.qty} width={90} draft={dv('materials', r.id, 'qty')} onChange={(x) => setD('materials', r.id, 'qty', x)} /> {t(r.unit)}</> : <>{qty(r.qty)} {t(r.unit)}</>}</td>
                <td className="num">{editing ? <CellNum value={r.waste_pct} width={70} draft={dv('materials', r.id, 'waste_pct')} onChange={(x) => setD('materials', r.id, 'waste_pct', x)} /> : `${qty(r.waste_pct)}%`}</td>
                <td className="num">{editing ? <CellNum value={r.price} width={120} draft={dv('materials', r.id, 'price')} onChange={(x) => setD('materials', r.id, 'price', x)} /> : price(r.price, r.currency)}
                  {!Number(r.price) ? <div className="small amber">{t('narx 0')}</div>
                    : r.price_basis === 'sale' ? full && <div className={'small ' + (Number(r.cost_price) ? 'muted' : 'amber')}>{Number(r.cost_price) ? `${t('tannarx')}: ${price(r.cost_price, r.currency)}` : t('tannarxi kiritilmagan')}</div>
                      : saleMode && <div className="small amber" title={t("Tovarga sotuv narxini kiriting va «Narxlarni yangilash»ni bosing")}>{t('hozircha tannarxda')}</div>}</td>
                <td>{cur(r.currency)}</td>
                <td className="num">{money(r.amount, r.currency)}</td>
                <td className="num">{editing && <IconBtn icon="delete" danger title="O'chirish" onClick={() => del('materials', r.id)} />}</td>
              </tr>
            ))}
            {!A.rows.length && <tr><td colSpan={8} className="muted small">{t("Materiallar yo'q")}</td></tr>}
          </tbody>
        </table>
        {editing && est && <MaterialAdder estimateId={est.id} onAdded={reload} />}
      </div>

      <div className="card">
        <div className="card-head"><h3>{t("B. Xizmatlar (operatsiyalar)")}</h3>{blockTotal(B)}</div>
        <table className="t est-t">
          <thead><tr><th>{t("Xizmat")}</th><th>{t("Bo'lim")}</th><th>{t("Xodim")}</th><th className="num">{t("Miqdor")}</th><th>{t("Birlik")}</th><th className="num">{t("Tarif")}</th><th>{t("Valyuta")}</th><th className="num">{t("Summa")}</th><th /></tr></thead>
          <tbody>
            {B.rows.map((r) => (
              <tr key={r.id}>
                <td>{r.operation_name}</td>
                <td className="small">{r.department}</td>
                <td>{editing ? (
                  <select className="cell" value={dv('services', r.id, 'employee') ?? (r.employee || '')} onChange={(e) => setD('services', r.id, 'employee', String(e.target.value) === String(r.employee || '') ? undefined : e.target.value)}>
                    <option value="">{t('— xodim —')}</option>
                    {empList.map((x) => <option key={x.id} value={x.id}>{x.full_name}</option>)}
                  </select>
                ) : (r.employee_name || <span className="muted">—</span>)}</td>
                <td className="num">{editing ? <CellNum value={r.qty} width={90} draft={dv('services', r.id, 'qty')} onChange={(x) => setD('services', r.id, 'qty', x)} /> : qty(r.qty)}</td>
                <td>{t(r.unit)}</td>
                <td className="num">{editing ? <CellNum value={r.rate} width={110} draft={dv('services', r.id, 'rate')} onChange={(x) => setD('services', r.id, 'rate', x)} /> : money(r.rate, r.currency)}</td>
                <td>{cur(r.currency)}</td>
                <td className="num">{money(r.amount, r.currency)}</td>
                <td className="num">{editing && <IconBtn icon="delete" danger title="O'chirish" onClick={() => del('services', r.id)} />}</td>
              </tr>
            ))}
            {editing && est && <AddServiceRow estimateId={est.id} operations={operations.data || []} employees={empList} onAdded={reload} />}
            {!B.rows.length && !editing && <tr><td colSpan={9} className="muted small">{t("Xizmatlar yo'q")}</td></tr>}
          </tbody>
        </table>
        <div className="hint" style={{ marginTop: 8 }}>{t("Ishbay haq (bosqichning ishbay stavkasi × miqdor) avtomatik bosqichga biriktirilgan xodimga yoziladi — kerak bo'lsa boshqa xodimni tanlang. Oylik vedomost va KPI'ga tushadi, D blokida ko'rinadi. Tarif — tannarxdagi xizmat narxi.")}</div>
      </div>

      {full && <div className="card">
        <div className="card-head">
          <h3>{t("C. Biriktirilgan xarajatlar")} <span className="muted small">{t("(Moliyadan — sana va summa bitta manbadan)")}</span></h3>
          {blockTotal(C)}
        </div>
        <table className="t est-t">
          <thead><tr><th>{t("Xarajat")}</th><th>{t("Sana")}</th><th>{t("Valyuta")}</th><th className="num">{t("Summa")}</th></tr></thead>
          <tbody>
            {C.rows.map((r) => (
              <tr key={r.id}><td>{r.name}</td><td className="dt-cell">{dateTime(r.date, r.time)}</td><td>{cur(r.currency)}</td><td className="num">{money(r.amount, r.currency)}</td></tr>
            ))}
            {!C.rows.length && <tr><td colSpan={4} className="muted small">{t("Xarajat yo'q. Moliya → Chiqim/Xarajat kiritishda shu buyurtmani tanlang.")}</td></tr>}
          </tbody>
        </table>
      </div>}

      {full && <div className="card">
        <div className="card-head"><h3>{t("D. Ish haqi ulushi (xizmatlar va topshiriqlar)")}</h3>{blockTotal(Dd)}</div>
        <table className="t est-t">
          <thead><tr><th>{t('Xodim')}</th><th>{t('Ish')}</th><th>{t('Manba')}</th><th>{t('Sana')}</th><th className="num">{t('Miqdor')}</th><th className="num">{t('Stavka')}</th><th className="num">{t('Summa')}</th></tr></thead>
          <tbody>
            {Dd.rows.map((r) => (
              <tr key={r.id}>
                <td>{r.employee}</td><td>{r.operation}</td>
                <td className="small muted">{r.source === 'estimate' ? t('smeta xizmati (tannarx B blokida)') : r.source === 'tariff' ? t('tarif (sotuvda)') : t('ishlab chiqarish topshirig\'i')}</td>
                <td className="dt-cell">{dateTime(r.date, r.time)}</td><td className="num">{qty(r.qty)}</td>
                <td className="num">{money(r.rate, 'UZS')}</td><td className="num">{money(r.amount, 'UZS')}</td>
              </tr>
            ))}
            {!Dd.rows.length && <tr><td colSpan={7} className="muted small">{t("Ishbay yozuvlar hali yo'q")}</td></tr>}
          </tbody>
        </table>
      </div>}

      {data.blocks.P?.rows.length > 0 && (
        <div className="card">
          <div className="card-head"><h3>{t("P. Pozitsiyalar tannarxi (tovar va mahsulotlar)")}</h3>{blockTotal(data.blocks.P)}</div>
          <table className="t est-t">
            <thead><tr><th>{t('Nomi')}</th><th className="num">{t('Miqdor')}</th><th className="num">{t("Jo'natilgan")}</th><th>{t('Asos')}</th><th className="num">{t('1 birlik tannarxi')}</th><th className="num">{t('Tannarx')}</th></tr></thead>
            <tbody>
              {data.blocks.P.rows.map((r) => (
                <tr key={r.id}><td>{r.name}</td><td className="num">{qty(r.qty)} {t(r.unit)}</td><td className="num">{qty(r.shipped)}</td>
                  <td className={'small ' + (r.basis === 'tannarx topilmadi' ? 'red' : 'muted')}>{t(r.basis)}</td>
                  <td className="num">{price(r.unit_cost, r.currency)}</td>
                  <td className="num">{r.in_total === false ? <span className="muted" title={t("Smeta bloklarida hisoblangan — jamiga qayta qo'shilmaydi")}>({money(r.amount, r.currency)})</span> : money(r.amount, r.currency)}</td></tr>
              ))}
            </tbody>
          </table>
          {data.blocks.P.rows.some((r) => r.in_total === false) && <div className="hint" style={{ marginTop: 8 }}>{t("Texkartasiz (o'lchamli) tovar tannarxi smetadan (A–C bloklar) olinadi va pozitsiyalarga sotuv summasi ulushida taqsimlanadi; qavsdagi summa jamiga qayta qo'shilmaydi.")}</div>}
        </div>
      )}

      {data.blocks.X?.rows.length > 0 && (
        <div className="card">
          <div className="card-head"><h3>{t("A+. Qo'shimcha materiallar (ishlab chiqarishda sarflangan)")}</h3>{blockTotal(data.blocks.X)}</div>
          <table className="t est-t">
            <thead><tr><th>{t('Material')}</th><th className="num">{t('Miqdor')}</th><th>{t('Valyuta')}</th><th className="num">{t('Summa')}</th></tr></thead>
            <tbody>
              {data.blocks.X.rows.map((r) => (
                <tr key={r.id}><td>{r.name} <span className="extra-tag">{t("qo'shimcha")}</span></td><td className="num">{qty(r.qty)} {t(r.unit)}</td><td>{cur(r.currency)}</td><td className="num">{money(r.amount, r.currency)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {full && <div className="card" style={{ borderColor: profit < 0 ? 'var(--red)' : 'var(--border)' }}>
        <h3 style={{ marginBottom: 10 }}>{t("Jami tannarx va foyda")}</h3>
        <table className="t cost-sum">
          <tbody>
            <tr><td>{t("Materiallar (smeta A + qo'shimcha)")}</td><td className="num">{money(sm.materials, data.currency)}</td></tr>
            {Math.abs(Number(sm.markup)) >= 1 && <tr><td>{t('Tovardan foyda (sotuv narxi − tannarx)')}</td><td className="num">{money(-Number(sm.markup), data.currency, { sign: true })}</td></tr>}
            <tr><td><b>{t('Ishlab chiqarish xizmati')}</b>
              <div className="small muted">{Number(sm.service_norm) > 0
                ? t("Ish jarayoni hali yo'q — kirim narxida: {k} m² × {p}", { k: qty(sm.kv), p: money(sm.service_unit, data.currency) })
                : t("ish jarayonlari, qo'shimcha xizmatlar va montaj bo'yicha")}</div></td>
              <td className="num bold">{money(sm.service_total, data.currency)}</td></tr>
            {data.works.map((w, i) => (
              <tr key={'w' + i} className="cost-sub"><td>{w.work ? `${w.work} · ` : ''}{w.operation}
                <div className="small muted">{w.started ? t('{d} / {q} {u} bajarildi', { d: qty(w.done), q: qty(w.qty), u: t(w.unit) }) : t('{q} {u} · hali boshlanmagan', { q: qty(w.qty), u: t(w.unit) })}
                  {' · '}{Number(w.rate) > 0 ? t('stavka {r}', { r: money(w.rate, 'UZS') }) : <span className="amber">{t('stavka kiritilmagan')}</span>}
                  {Number(w.planned) > 0 && Number(w.fact) > 0 && <> · {t('yozilgan {f}, reja {p}', { f: money(w.fact, 'UZS'), p: money(w.planned, 'UZS') })}</>}</div></td>
                <td className="num">{money(w.amount, 'UZS')}</td></tr>
            ))}
            {data.not_planned.length > 0 && <tr className="cost-sub"><td colSpan={2} className="small amber">
              {t("Texjarayoni noma'lum, hisobga kirmagan")}: {data.not_planned.join(', ')}. {t("Ish boshlanganda qo'shiladi yoki Sozlamalar → Maydonlar'da texjarayon biriktiring")}</td></tr>}
            {Number(sm.services) > 0 && <tr className="cost-sub"><td>{t("Qo'shimcha xizmatlar (B)")}</td><td className="num">{money(sm.services, data.currency)}</td></tr>}
            {data.crews.map((c) => (
              <tr key={c.name} className="cost-sub"><td>{c.name}: {c.people.join(', ')}
                {Number(c.rate) > 0
                  ? <div className="small muted">{qty(c.kv)} m² × {money(c.rate, 'UZS')}{c.people.length > 1 && <> ÷ {c.people.length}</>}</div>
                  : <div className="small amber">{t("Tarif kiritilmagan — haq hisoblanmaydi (Sozlamalar → Tariflar)")}</div>}
                {c.pending && Number(c.amount) > 0 && <div className="small amber">⚠ {t("Ish haqi hali yozilmagan — sotuvdan keyin yoziladi")}</div>}</td>
                <td className="num">{money(c.amount, 'UZS')}</td></tr>
            ))}
            {Number(sm.other_services) > 0 && <tr><td>{t('Boshqa xizmatlar (kirim narxida)')}</td><td className="num">{money(sm.other_services, data.currency)}</td></tr>}
            <tr><td>{t('Xarajatlar (C)')}</td><td className="num">{money(sm.expenses, data.currency)}</td></tr>
            {Number(sm.goods) > 0 && <tr><td>{t('Tovar va mahsulotlar (P)')}</td><td className="num">{money(sm.goods, data.currency)}</td></tr>}
            {Math.abs(Number(sm.fact_diff)) >= 1 && <tr><td>{t("Ombordagi haqiqiy sarf bilan farqi")}</td><td className="num">{money(sm.fact_diff, data.currency, { sign: true })}</td></tr>}
            <tr className="bold"><td>{t('Jami tannarx')}</td><td className="num">{money(data.cost, data.currency)}</td></tr>
            <tr><td>{t('Shartnoma summasi')}</td><td className="num">{money(data.amount, data.currency)}</td></tr>
            {data.sold_total !== null && Math.abs(Number(data.sold_total) - Number(data.amount)) >= 1 && (
              <tr className="amber"><td>{t('Sotuv summasi (foyda shundan)')}</td><td className="num">{money(data.sold_total, data.currency)}</td></tr>
            )}
            <tr className={'bold big ' + (profit < 0 ? 'red' : 'green')}><td>{t('Sof foyda')} · {t('rentabellik')} {data.margin_pct}%</td><td className="num">{money(data.profit, data.currency)}</td></tr>
          </tbody>
        </table>
        {Object.keys(data.total).length > 1 && <div className="small muted" style={{ marginTop: 6 }}>{t("Tannarx (valyuta bo'yicha)")}: <MoneyBag bag={data.total} inline /></div>}
        {data.sold_total === null && Math.abs(Number(sm.markup)) >= 1 && (
          <div className="small" style={{ marginTop: 8 }}>{t('Sof foydadan')}: {t('tovardan')} <b>{money(sm.markup, data.currency)}</b> · {t('ishlab chiqarishdan')} <b>{money(profit - Number(sm.markup), data.currency)}</b></div>
        )}
        {data.sold_total !== null && <div className="hint">{t("Buyurtma sotilgan: material va tovarlar ombordan haqiqatda chiqqan tannarxda. Shu foyda «Buyurtmalar foydasi»da ham ko'rinadi; savdo Foydaliligi esa tovar va xizmatning o'z tannarxidan hisoblanadi.")}</div>}
        <div className="hint">{t("Sof foyda = Shartnoma summasi − (Materiallar + Ishlab chiqarish xizmati + Xarajatlar + Tovarlar). Xizmat: bajarilgan ish — yozilgan haq, qolgani — miqdor × bosqich stavkasi; montaj tanlangan bo'lsa qo'shiladi. Ish jarayoni ham, montaj ham bo'lmasa — kv × kirim narxi. A, B — buyurtma sanasidagi kurs; C — xarajat sanasidagi kurs; D — ishbay yozuvi sanasidagi kurs.")}</div>
      </div>}
    </GuardBox>
  )
}
