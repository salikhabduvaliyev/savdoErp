// Sotuv hujjati — MoySklad "Отгрузка" uslubida
import { useEffect, useRef, useState } from 'react'
import api, { errorText } from '../../api'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle, newKey, Positions, useLinesTotal } from '../../components/DocEditor'
import Icon from '../../components/Icon'
import { Badge, toast, useFetch } from '../../components/ui'
import { money, price, qty, todayISO } from '../../format'
import { t as tr } from '../../i18n'
import { curLabel, CurrencyOptions, baseCurrency, missingRate, priced, roundTo, toCurrency, toPriceType, useDocRates } from '../../currency'
import { SearchSelect } from '../../components/Controls'
import { confirmDialog } from '../../components/Confirm'
import { NumInput } from '../../components/Inputs'
import { newCounterpartyDialog } from '../../components/NewCounterparty'
import PartyBalance from '../../components/PartyBalance'
import { useFieldConfig } from '../../components/FieldConfig'

const cur = curLabel

/* order berilsa — buyurtmadan yangi sotuv: qiymatlar buyurtmadan (o'zgartirish mumkin), qoralamasiz — saqlanganda o'tkaziladi */
export default function SaleForm({ sale, order, onClose, onSaved }) {
  const clients = useFetch('/crm/counterparties/', { is_active: true, with_debt: 1 })
  const warehouses = useFetch('/warehouse/warehouses/')
  const priceTypes = useFetch('/warehouse/price-types/')
  const fc = useFieldConfig('sale')
  const fromOrder = !!sale?.order || !!order
  const [v, setV] = useState(() => (order ? {
    client: order.client, warehouse: '', price_type: '', currency: order.currency, date: todayISO(), discount: '0',
    note: tr('Buyurtma №{n} asosida', { n: order.number }),
  } : {
    client: sale?.client || '', warehouse: sale?.warehouse || '', price_type: sale?.price_type || '',
    currency: sale?.currency || baseCurrency(), date: sale?.date || todayISO(), time: sale?.time || undefined, discount: sale?.discount || '0', note: sale?.note || '',
  }))
  const orderLines = (sale?.items || []).filter((i) => i.order)
  const [lines, setLines] = useState(() => (order ? order.items : (sale?.items || []).filter((i) => !i.order)).map((i) => ({
    key: newKey(), product: i.product, name: i.name, code: '', unit: i.unit, qty: cleanNum(i.qty), price: cleanNum(i.price),
    discount_pct: cleanNum(i.discount_pct), stock: null,
  })))
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  // buyurtmadan (ish tugagach): umumiy materiallar + bitta xizmat — shartnoma summasiga tenglanadi
  const [preset, setPreset] = useState(null)
  const services = useFetch(order ? '/warehouse/products/' : null, { type: 'service', is_active: true })
  const [svc, setSvc] = useState('')
  useEffect(() => {
    if (!order) return
    api.get(`/orders/${order.id}/sale_preset/`).then(({ data }) => {
      setPreset(data)
      if (Number(data.discount) > 0) setV((x) => ({ ...x, discount: cleanNum(data.discount) }))
      // buyurtma materiallari — har material bitta qatorda; qayta yuklansa takrorlanmaydi
      // Sozlamalar → Sotuv xizmatlari: belgilangan narxlilar va summaga tenglovchi xizmat
      const svcs = data.services || (data.service ? [data.service] : [])
      setLines((ls) => [...ls.filter((l) => !l.preset), ...data.materials.map((m) => ({
        key: newKey(), product: m.product, name: m.name, code: '', unit: m.unit, qty: cleanNum(m.qty), price: cleanNum(m.price),
        discount_pct: '0', stock: null, preset: true,
      })), ...svcs.filter((s) => Number(s.price) > 0).map((s) => ({
        key: newKey(), product: s.product, name: s.name, code: '', unit: s.unit, qty: cleanNum(s.qty), price: cleanNum(s.price),
        discount_pct: '0', stock: null, preset: true, service: s.mode !== 'fixed',
      }))])
    }).catch(() => {})
  }, [order?.id]) // eslint-disable-line react-hooks/exhaustive-deps
  const addBalancingService = () => {
    const p = (services.data?.results || services.data || []).find((x) => String(x.id) === String(svc))
    if (!p || !preset) return
    const others = lines.filter((l) => !l.service).reduce((a, l) => a + Number(l.qty || 0) * Number(l.price || 0) * (1 - Number(l.discount_pct || 0) / 100), 0)
    const rest = Math.max(0, Number(preset.contract) + Number(v.discount || 0) - others)
    setL((ls) => [...ls, { key: newKey(), product: p.id, name: p.name, code: p.code || '', unit: p.unit_display || '', qty: '1', price: String(roundTo(rest, 2)), discount_pct: '0', stock: null }])
    setSvc('')
  }
  const setF = (k, val) => { setV((s) => ({ ...s, [k]: val })); setDirty(true) }
  const setL = (fn) => { setLines(fn); setDirty(true) }

  // standart narx turi va ombor
  useEffect(() => {
    if (!sale && !order && priceTypes.data && !v.price_type) {
      const def = priceTypes.data.find((p) => p.is_default) || priceTypes.data[0]
      if (def) setV((s) => ({ ...s, price_type: def.id, currency: def.currency }))
    }
  }, [priceTypes.data]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!sale && warehouses.data?.length && !v.warehouse) setV((s) => ({ ...s, warehouse: warehouses.data[0].id }))
  }, [warehouses.data]) // eslint-disable-line react-hooks/exhaustive-deps

  // chegirma summasi ham asl qiymatidan o'giriladi (qo'lda o'zgartirilsa — yangi asl qiymat)
  const discSrc = useRef(null)
  const discountTo = (x, to, r) => {
    const d = toCurrency({ price: x.discount ?? '', src: discSrc.current }, x.currency, to, r)
    discSrc.current = d.src || null
    return d.price === '' ? x.discount : String(roundTo(d.price, 2))
  }
  const rates = useDocRates(v.date, (r) => {
    setLines((ls) => ls.map((l) => (l.src ? toCurrency(l, v.currency, v.currency, r) : l)))
    if (discSrc.current) setV({ ...v, discount: discountTo(v, v.currency, r) })
  })
  // narx turi valyutasidagi narx → hujjat valyutasiga (hujjat sanasidagi kurs)
  const ptOf = (id) => (priceTypes.data || []).find((p) => String(p.id) === String(id))
  const priceOf = (p) => {
    const pt = ptOf(v.price_type)
    return pt ? priced(p.prices?.[pt.id], pt.currency, v.currency, rates, pt.id) : { price: '', src: null }
  }
  // valyuta va narx turi birga almashadi; kursi yo'q valyutaga o'tib bo'lmaydi
  const switchTo = (to, patch, fn) => {
    const amounts = [...lines, ...(Number(v.discount) ? [{ price: v.discount, src: discSrc.current }] : [])]
    const no = to !== v.currency && missingRate(amounts, v.currency, to, rates)
    if (no) { toast(tr("{c} kursi kiritilmagan — Sozlamalar → Valyutalar bo'limida kiriting", { c: no }), true); return }
    setLines((ls) => ls.map(fn))
    const discount = to !== v.currency && Number(v.discount) ? discountTo(v, to, rates) : v.discount
    setV((x) => ({ ...x, ...patch, currency: to, discount }))
    setDirty(true)
  }
  const changeCurrency = (to) => switchTo(to, {}, (l) => toCurrency(l, v.currency, to, rates))
  const changePriceType = (ptId) => {
    const pt = ptOf(ptId)
    const to = fromOrder ? v.currency : pt?.currency || v.currency
    switchTo(to, { price_type: ptId }, (l) => toPriceType(l, pt, v.currency, to, rates))
  }
  const pickClient = (id) => {
    const c = (clients.data || []).find((x) => String(x.id) === String(id))
    setF('client', id)
    if (c?.price_type && !fromOrder) changePriceType(c.price_type)
  }

  const client = (clients.data || []).find((c) => String(c.id) === String(v.client))
  const own = useLinesTotal(lines)
  const subtotal = orderLines.reduce((a, l) => a + Number(l.amount), 0) + own
  const total = subtotal - Number(v.discount || 0)

  const submit = async (complete) => {
    setBusy(true)
    setError(null)
    const items = lines.filter((l) => l.product || l.name?.trim()).map((l) => ({
      product: l.product || null, name: l.name, qty: l.qty, price: l.price || 0, discount_pct: l.discount_pct || 0, no_stock: !!l.no_stock,
    }))
    const payload = { ...v, warehouse: v.warehouse || null, price_type: v.price_type || null, items }
    try {
      if (order) {
        const { data } = await api.post('/sales/from_order/', { ...payload, order: order.id, complete: true })
        onSaved(data.id, true)
        return
      }
      const { data } = sale ? await api.patch(`/sales/${sale.id}/`, payload) : await api.post('/sales/', payload)
      if (complete) await api.post(`/sales/${data.id}/complete/`)
      onSaved(data.id, complete)
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  const close = async () => { if (!dirty || await confirmDialog(tr("Saqlanmagan o'zgarishlar bor. Yopilsinmi?"))) onClose() }
  const ok = !busy && v.client

  return (
    <DocPage
      onClose={close}
      toolbar={<>
        <button type="button" className="btn primary" disabled={!ok || (order && !lines.length)} onClick={() => submit(!!order)}><Icon name="save" size={16} /> {busy ? tr('Saqlanmoqda…') : tr('Saqlash')}</button>
        {!order && <button type="button" className="btn success" disabled={!ok} onClick={() => submit(true)}><Icon name="check" size={16} /> {tr('Saqlash va yakunlash')}</button>}
        <button type="button" className="btn" onClick={close}>{tr('Yopish')}</button>
        <span className="grow" />
        {dirty && <span className="small muted">{tr("Saqlanmagan o'zgarishlar")}</span>}
      </>}
    >
      <DocTitle label="Sotuv" number={sale?.number} date={v.date} time={v.time} onDate={(d, tm) => { setV((s) => ({ ...s, date: d, time: tm })); setDirty(true) }}>
        {!order && <Badge kind="draft">{tr('Qoralama')}</Badge>}
      </DocTitle>
      {error && <div className="error">{error}</div>}
      {fromOrder && <div className="hint" style={{ marginBottom: 10 }}>{tr('Buyurtma asosida:')} <b>№{order ? order.number : sale.order_number}</b>{order && <> · {tr("qiymatlarni o'zgartirish mumkin; saqlanganda sotuv o'tkaziladi (tovar ombordan chiqadi)")}</>}</div>}

      <div className="doc-grid">
        <div>
          <DocField label="Mijoz" required>
            <SearchSelect value={v.client} onChange={(id) => pickClient(id)} disabled={fromOrder} placeholder={tr('Mijozni tanlang…')}
              options={(clients.data || []).map((c) => ({ value: c.id, label: c.name, sub: c.phone }))}
              onCreate={async (name) => {
                const cp = await newCounterpartyDialog({ name, group: 'Mijozlar' })
                if (!cp) return
                await clients.reload(); pickClient(cp.id)
              }} createLabel={tr('Yangi mijoz')} />
            {v.client && <PartyBalance counterparty={v.client} currency={v.currency} />}
          </DocField>
          {client && (
            <div className="party-card">
              {client.phone && <div><Icon name="user" size={14} /> {client.phone}</div>}
              {client.price_type_name && <div className="muted small">{tr('Narx turi')}: {client.price_type_name}</div>}
            </div>
          )}
        </div>
        <div>
          <DocField label="Ombor" required>
            <SearchSelect value={v.warehouse ?? ''} onChange={(id) => setF('warehouse', id)} options={(warehouses.data || []).map((w) => ({ value: w.id, label: w.name }))} />
          </DocField>
          {!fc.hidden('price_type') && <DocField label={fc.label('price_type', 'Narx turi')}>
            <SearchSelect value={v.price_type ?? ''} onChange={(id) => changePriceType(id)} empty="—"
              options={(priceTypes.data || []).map((p) => ({ value: p.id, label: p.name, sub: cur(p.currency) }))} />
          </DocField>}
        </div>
        <div>
          <DocField label="Valyuta" required>
            <select value={v.currency} onChange={(e) => changeCurrency(e.target.value)} disabled={fromOrder}>
              <CurrencyOptions withName value={v.currency} />
            </select>
          </DocField>
        </div>
      </div>

      {order && preset && (
        <div className="card" style={{ marginBottom: 12 }}>
          <div className="filters">
            <span className="small">{tr('Shartnoma summasi')}: <b>{money(preset.contract, preset.currency)}</b></span>
            {Number(preset.positions_total) > 0 && <span className="small muted">· {tr('pozitsiyalar')}: {money(preset.positions_total, preset.currency)}</span>}
            <span className="small muted">· {tr('materiallar')}: {money(preset.materials_total, preset.currency)}</span>
            {(preset.services || (preset.service ? [preset.service] : [])).map((s) => <span key={s.product} className="small muted">· {s.name}: {qty(s.qty)} {tr(s.unit || '')} × {price(s.price, preset.currency)}</span>)}
            <span className="grow" />
            {!lines.some((l) => l.service) && <>
              <SearchSelect value={svc} onChange={setSvc} placeholder={tr('Xizmat tanlang…')}
                options={(services.data?.results || services.data || []).map((p) => ({ value: p.id, label: p.name, sub: p.code }))} />
              <button type="button" className="btn small primary" disabled={!svc} onClick={addBalancingService}>{tr("Xizmat qo'shish (summaga tenglash)")}</button>
            </>}
          </div>
          <div className="hint" style={{ marginTop: 6 }}>{preset.price_source === 'sale' ? tr("Buyurtma materiallari sotuv narxida qo'shildi (ishlab chiqarishda chiqarilgani ombordan qayta chiqim qilinmaydi).") : tr("Buyurtma materiallari tannarx bo'yicha qo'shildi (ishlab chiqarishda chiqarilgani ombordan qayta chiqim qilinmaydi).")}{' '}
            {tr("Xizmatlar — Sozlamalar → Sotuv xizmatlari bo'yicha: summaga tenglovchi xizmat narxi = (shartnoma − pozitsiyalar − materiallar − boshqa xizmatlar) ÷ miqdor. Ortiqcha qismi chegirmaga yoziladi.")}</div>
          {preset.no_sale_price?.length > 0 && <div className="small amber" style={{ marginTop: 6 }}>
            {tr("Sotuv narxi yo'q, tannarxda olindi")}: {preset.no_sale_price.join(', ')}</div>}
          {Math.abs(total - Number(preset.contract)) >= 0.01 && <div className="small amber" style={{ marginTop: 6 }}>
            {tr('Sotuv summasi shartnomadan farq qiladi')}: {money(total - Number(preset.contract), preset.currency, { sign: true })}</div>}
        </div>
      )}
      <div className="doc-tabs"><span className="active">{tr('Pozitsiyalar')}</span></div>
      <Positions
        lines={lines} setLines={setL} currency={v.currency} priceOf={priceOf} searchParams={{ for_sale: 1 }}
        extraRows={orderLines.length ? orderLines.map((l) => (
          <tr key={'o' + l.id} className="locked-row">
            <td className="muted">—</td>
            <td><b>{l.name}</b> <span className="small muted">{tr('(buyurtmadan)')}</span></td>
            <td className="num">{qty(l.qty)}</td><td className="muted small">{tr(l.unit)}</td><td />
            <td className="num">{price(l.price, v.currency)}</td><td />
            <td className="num bold">{money(l.amount, v.currency)}</td><td />
          </tr>
        )) : null}
      />

      <DocFooter
        comment={v.note}
        onComment={(note) => setF('note', note)}
        rows={[
          ['Oraliq jami', money(subtotal, v.currency)],
          !fc.hidden('discount') && [fc.label('discount', 'Chegirma'), <NumInput key="d" className="cell num" style={{ width: 140 }} value={v.discount} onChange={(e) => { discSrc.current = null; setF('discount', e.target.value) }} />],
          ["To'lanadi", money(total, v.currency), true],
        ].filter(Boolean)}
      />
    </DocPage>
  )
}
