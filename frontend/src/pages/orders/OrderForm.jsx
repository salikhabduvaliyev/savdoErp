// Buyurtma hujjati — MoySklad "Заказ покупателя" uslubida
import { useEffect, useState } from 'react'
import api, { errorText } from '../../api'
import { can, canEdit, rightsOf, useAuth } from '../../auth'
import { CrewPay, CustomFieldInput, CustomFieldInputs, useCustomFields } from '../../components/CustomFields'
import { useFieldConfig } from '../../components/FieldConfig'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle, newKey, Positions, useLinesTotal } from '../../components/DocEditor'
import Icon from '../../components/Icon'
import { SearchSelect } from '../../components/Controls'
import { Badge, toast, useFetch } from '../../components/ui'
import { money, todayISO } from '../../format'
import { t } from '../../i18n'
import { baseCurrency, missingRate, priced, toCurrency, toPriceType, useDocRates } from '../../currency'
import { CurrencyOptions } from '../../currency'
import { DateInput, NumInput } from '../../components/Inputs'
import { newCounterpartyDialog } from '../../components/NewCounterparty'
import PartyBalance from '../../components/PartyBalance'
import { OrderFiles } from './OrderJobs'
import { packLine, packPayload } from '../../components/Units'

const toLines = (items) => (items || []).map((i) => ({
  key: newKey(), product: i.product, name: i.name, code: i.product_code || '', unit: i.unit, baseUnit: i.unit, qty: cleanNum(i.qty),
  price: cleanNum(i.price), discount_pct: cleanNum(i.discount_pct), stock: null,
  ...packLine(i), ...(i.pack ? { qty: cleanNum(i.pack_qty), price: cleanNum(i.pack_price) } : {}),
}))

export default function OrderForm({ refs, order: initial, fields: fieldsProp, onClose, onSaved, onCreated }) {
  const loaded = useCustomFields(fieldsProp ? null : 'order')
  const fc = useFieldConfig('order')
  const { user } = useAuth()
  const [order, setOrder] = useState(initial || null)
  // rolda summa yopiq: yangi buyurtmada kiritiladi, mavjudida ko'rinmaydi va o'zgarmaydi (server ham shunday)
  const seeMoney = can(user, 'orders.amount') || !order
  const canItems = canEdit(user, 'orders.items') && seeMoney
  const fileRights = rightsOf(user, 'orders.files')
  const fields = (fieldsProp || loaded).filter((f) => seeMoney || !f.is_contract)
  // asosiy blok: oddiy qo'shimcha maydonlar (masalan, Шартнома суммаси) va ishlab chiqarish kv maydonlari (ПВХ, ТЕРМО ...)
  const kvFields = fields.filter((f) => f.production)
  // haq qatori: ОЙНА, m² → Oyna ustalari → Montaj komandasi (o'z kv'i bo'yicha tarifli komanda oldin)
  const tariffs = useFetch('/core/field-tariffs/')
  const tfList = tariffs.data?.results || tariffs.data || []
  const ownKv = (f) => (tfList.find((x) => x.field === f.id)?.kv_field ? 0 : 1)
  const isGlass = (f) => f.key === 'oyna' || (f.type === 'number' && f.in_total === false && !f.is_contract)
  const crewFields = [
    ...fields.filter((f) => f.main && !f.production && isGlass(f)),
    ...fields.filter((f) => f.main && f.type === 'employees').sort((a, b) => ownKv(a) - ownKv(b)),
  ]
  const mainFields = fields.filter((f) => f.main && !f.production && !crewFields.includes(f))
  const otherFields = fields.filter((f) => !f.main && !f.production)
  const priceTypes = useFetch('/warehouse/price-types/')
  const [v, setV] = useState(() => ({
    date: todayISO(), currency: baseCurrency(), amount: '', volume: '0', plan_date: '', production_date: '', client: '',
    manager: '', operator: '', note: '', extra: {}, ...(initial || {}),
  }))
  const [lines, setLines] = useState(() => toLines(initial?.items))
  // ishlab chiqarish hajmi (Akfa): tur — texjarayon (Termo, PVX, Aldox ...), kv
  const setExtra = (key, val) => { setV((s) => ({ ...s, extra: { ...(s.extra || {}), [key]: val } })); setDirty(true) }
  const kvTotal = kvFields.filter((f) => f.in_total !== false).reduce((a, f) => a + Number(String(v.extra?.[f.key] ?? '').replace(/\s/g, '') || 0), 0)
  const [pendingFiles, setPendingFiles] = useState([])
  const [newClient, setNewClient] = useState(null) // null — tanlash rejimi
  const [showMore, setShowMore] = useState(false)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [saved, setSaved] = useState(false)
  const total = useLinesTotal(lines)
  // buyurtma summasi va qarz — faqat shartnoma summasidan (pozitsiyalardan olinmaydi)
  const hasContract = fields.some((f) => f.is_contract)
  const sold = !!order?.is_sold   // sotilgan — summa o'zgarmaydi (backend ham rad etadi)
  const contract = fields.filter((f) => f.is_contract).map((f) => Number(String(v.extra?.[f.key] ?? '').replace(/\s/g, '').replace(',', '.')) || 0).find((x) => x) || 0

  const set = (k) => (e) => { setV((s) => ({ ...s, [k]: e.target.value })); setDirty(true) }
  const setL = (fn) => { setLines(fn); setDirty(true) }

  // tovar narxi: mijozning narx turi → valyutasi mos standart narx turi
  const client = refs.clients.find((c) => String(c.id) === String(v.client))
  const pts = priceTypes.data || []
  const pt = pts.find((p) => p.id === client?.price_type && p.currency === v.currency)
    || pts.find((p) => p.is_default && p.currency === v.currency) || pts.find((p) => p.currency === v.currency)
  const ptAny = pt || pts.find((p) => p.id === client?.price_type) || pts.find((p) => p.is_default) || pts[0]
  const rates = useDocRates(v.date, (r) => setLines((ls) => ls.map((l) => (l.src ? toCurrency(l, v.currency, v.currency, r) : l))))
  const priceOf = (p) => (ptAny ? priced(p.prices?.[ptAny.id], ptAny.currency, v.currency, rates, ptAny.id) : { price: '', src: null })
  const changeCurrency = (to) => {
    const no = missingRate(lines, v.currency, to, rates)
    if (no) { toast(t("{c} kursi kiritilmagan — Sozlamalar → Valyutalar bo'limida kiriting", { c: no }), true); return }
    setLines((ls) => ls.map((l) => toCurrency(l, v.currency, to, rates)))
    setV((s) => ({ ...s, currency: to }))
    setDirty(true)
  }
  // mijoz yoki valyuta almashib narx turi o'zgarsa — qo'lda o'zgartirilmagan narxlar ham shu turdan
  useEffect(() => {
    if (ptAny) setLines((ls) => ls.map((l) => (l.prices ? toPriceType(l, ptAny, v.currency, v.currency, rates) : l)))
  }, [ptAny?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!dirty) return undefined
    const h = (e) => { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', h)
    return () => window.removeEventListener('beforeunload', h)
  }, [dirty])

  const save = async (close) => {
    setBusy(true)
    setError(null)
    try {
      let clientId = v.client
      if (!clientId && newClient?.trim()) {
        const { data } = await api.post('/crm/counterparties/', { name: newClient.trim() })
        clientId = data.id
        refs.reloadClients?.()
      }
      const items = lines.filter((l) => l.product || l.name?.trim()).map((l) => ({
        product: l.product || null, name: l.name || '', qty: l.qty || 0, price: l.price || 0, discount_pct: l.discount_pct || 0,
        ...packPayload(l),
      }))
      const payload = {
        ...v, client: clientId, items, production_date: v.production_date || null, operator: v.operator || null,
        manager: v.manager || null, amount: items.length ? undefined : (v.amount || 0),
      }
      delete payload.items_count
      delete payload.volumes
      const isNew = !order
      const { data } = order ? await api.patch(`/orders/${order.id}/`, payload) : await api.post('/orders/', payload)
      // yangi buyurtmaga tanlangan fayllar — saqlangandan keyin yuklanadi
      for (const f of pendingFiles) {
        const fd = new FormData()
        fd.append('file', f)
        await api.post(`/orders/${data.id}/files/`, fd).catch(() => toast(t('Fayl yuklanmadi: {n}', { n: f.name }), true))
      }
      setPendingFiles([])
      setOrder(data)
      setV((s) => ({ ...s, ...data, client: data.client }))
      setNewClient(null)
      setDirty(false)
      setSaved(true)
      toast(t('Saqlandi'))
      if (close) onSaved(data)
      // yangi buyurtma "Saqlash"dan keyin darhol kartochkasi ochiladi (Smeta, Ishlab chiqarish, To'lovlar, Material)
      else if (isNew && onCreated) onCreated(data)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }
  const close = async () => {
    // saqlanmagan o'zgarish bo'lsa LeaveGuard (DocPage) o'zi so'raydi — bu yerda ikkinchi marta so'ralmaydi
    if (saved) onSaved(order)
    else onClose()
  }
  const canSave = !busy && (v.client || newClient?.trim()) && v.plan_date

  return (
    <DocPage
      onClose={close}
      toolbar={<>
        <button type="button" className="btn primary" disabled={!canSave} onClick={() => save(false)}><Icon name="save" size={16} /> {busy ? t('Saqlanmoqda…') : t('Saqlash')}</button>
        <button type="button" className="btn" disabled={!canSave} onClick={() => save(true)}>{t('Saqlash va yopish')}</button>
        <button type="button" className="btn" onClick={close}>{t('Yopish')}</button>
        <span className="grow" />
        {dirty && <span className="small muted">{t("Saqlanmagan o'zgarishlar")}</span>}
        {canEdit(user, 'orders.reserve') && <label className="check posted-check" title={t("Belgilansa — pozitsiyalardagi tovarlar va smeta materiallari shu buyurtma uchun omborda band qilinadi")}>
          <input type="checkbox" checked={!!v.reserve} onChange={(e) => { setV((s) => ({ ...s, reserve: e.target.checked })); setDirty(true) }} /> {t('Rezerv')}
        </label>}
      </>}
    >
      <DocTitle label="Buyurtma" number={order?.number} date={v.date} time={v.time} onDate={(d, tm) => { setV((s) => ({ ...s, date: d, time: tm })); setDirty(true) }}>
        {order && <Badge kind={order.status}>{order.status_display}</Badge>}
      </DocTitle>
      {error && <div className="error">{error}</div>}

      <div className="doc-grid">
        <div>
          <DocField label="Mijoz" required>
            {newClient === null ? (
              <SearchSelect value={v.client || ''} onChange={(id) => { setV((x) => ({ ...x, client: id })); setDirty(true) }}
                placeholder={t('Mijozni tanlang…')} options={refs.clients.map((c) => ({ value: c.id, label: c.name, sub: c.phone }))}
                onCreate={async (name) => {
                  const cp = await newCounterpartyDialog({ name, group: 'Mijozlar' })
                  if (!cp) return
                  await refs.reloadClients?.()
                  setV((x) => ({ ...x, client: cp.id })); setDirty(true)
                }} createLabel={t('Yangi mijoz')} />
            ) : (
              <div className="inline-pick">
                <input autoFocus placeholder={t('Yangi mijoz nomi')} value={newClient} onChange={(e) => { setNewClient(e.target.value); setDirty(true) }} />
                <button type="button" className="icon-act" title={t("Ro'yxatdan tanlash")} onClick={() => setNewClient(null)}><Icon name="close" size={16} /></button>
              </div>
            )}
          </DocField>
          {v.client && <PartyBalance counterparty={v.client} currency={v.currency} />}
          {!fc.hidden('manager') && <DocField label={fc.label('manager', 'Sotuvchi')}>
            <SearchSelect value={v.manager || ''} onChange={(id) => { setV((x) => ({ ...x, manager: id })); setDirty(true) }} empty={t('— men —')}
              options={refs.users.map((u) => ({ value: u.id, label: u.full_name }))} />
          </DocField>}
          {!fc.hidden('operator') && <DocField label={fc.label('operator', 'Operator')}>
            <SearchSelect value={v.operator || ''} onChange={(id) => { setV((x) => ({ ...x, operator: id })); setDirty(true) }} empty="—"
              options={refs.users.map((u) => ({ value: u.id, label: u.full_name }))} />
          </DocField>}
        </div>
        <div>
          <DocField label="Topshirish muddati" required><DateInput value={v.plan_date || ''} onChange={set('plan_date')} /></DocField>
          {!fc.hidden('production_date') && <DocField label={fc.label('production_date', 'Ishlab chiqarish kuni')}><DateInput value={v.production_date || ''} onChange={set('production_date')} /></DocField>}
          {/* m² maydonlari bo'lmasa — kalendar yuklamasi uchun qo'lda hajm */}
          {!kvFields.length && <DocField label={t('Hajm, m²')}>
            <NumInput step="0.001" min="0" value={v.volume ?? ''} onChange={set('volume')} />
          </DocField>}
          {mainFields.map((f) => (
            <DocField key={f.id} label={f.name} required={f.required}>
              {sold && f.is_contract ? <>
                <NumInput value={v.extra?.[f.key] ?? ''} readOnly className="muted-input" onChange={() => {}} />
                <div className="small muted">{t("Buyurtma sotilgan — summa o'zgarmaydi. O'zgartirish uchun sotuvda \"O'tkazilgan\" belgisini oling")}</div>
              </> : <CustomFieldInput f={f} value={v.extra?.[f.key]} users={refs.users} onChange={(val) => setExtra(f.key, val)} />}
            </DocField>
          ))}
        </div>
        <div>
          {seeMoney && <DocField label="Valyuta" required>
            <select value={v.currency} onChange={(e) => changeCurrency(e.target.value)} disabled={!!order}>
              <CurrencyOptions withName value={v.currency} />
            </select>
          </DocField>}
          {!fc.hidden('price_type') && <DocField label={fc.label('price_type', 'Narx turi')}><input value={ptAny ? `${ptAny.name}${ptAny.currency !== v.currency ? ` (${ptAny.currency} → ${v.currency})` : ''}` : '—'} readOnly className="muted-input" title={t("Mijozning narx turi yoki standart narx turi")} /></DocField>}
        </div>
      {crewFields.length > 0 && (
        <div className="crew-row">
          {crewFields.map((f) => (
            <DocField key={f.id} label={f.name} required={f.required}>
              <CustomFieldInput f={f} value={v.extra?.[f.key]} users={refs.users} onChange={(val) => setExtra(f.key, val)} />
              {f.type === 'employees' && <CrewPay field={f} value={v.extra?.[f.key]} kv={kvTotal} sold={sold} extra={v.extra} fields={fields} />}
            </DocField>
          ))}
        </div>
      )}
      {kvFields.length > 0 && (
        <div className="kv-row">
          {kvFields.map((f) => (
            <DocField key={f.id} label={`${f.name}, m²`} required={f.required}>
              <NumInput step="0.001" min="0" placeholder="0" value={v.extra?.[f.key] ?? ''} onChange={(e) => setExtra(f.key, e.target.value)} />
            </DocField>
          ))}
          <DocField label={t('Jami, m²')}><input value={kvTotal ? kvTotal.toLocaleString('ru-RU') : '0'} readOnly className="muted-input" /></DocField>
        </div>
      )}
      </div>

      {otherFields.length > 0 && (
        <div className="doc-more">
          <button type="button" className="link-btn" onClick={() => setShowMore((s) => !s)}>
            <Icon name={showMore ? 'chevron-down' : 'chevron-right'} size={15} /> {t('Boshqa maydonlar')} <span className="muted">({otherFields.length})</span>
          </button>
          {showMore && (
            <div className="form three" style={{ marginTop: 10 }}>
              <CustomFieldInputs fields={otherFields} values={v.extra || {}} onChange={(extra) => { setV((s) => ({ ...s, extra })); setDirty(true) }} users={refs.users} />
            </div>
          )}
        </div>
      )}

      {(order ? can(user, 'orders.files') : fileRights.create) && <><div className="doc-tabs"><span className="active">{t('Fayllar')}</span></div>
      <div style={{ marginBottom: 14 }}>
        {order ? <OrderFiles orderId={order.id} rights={fileRights} /> : (
          <div className="card">
            <label className="btn small">
              <Icon name="plus" size={14} /> {t('Fayl biriktirish')}
              <input type="file" multiple hidden accept=".pdf,.doc,.docx,.xls,.xlsx,.png,.jpg,.jpeg,.dwg,.dxf,.zip" onChange={(e) => { setPendingFiles([...pendingFiles, ...e.target.files]); e.target.value = '' }} />
            </label>
            {pendingFiles.length > 0 && <div className="small" style={{ marginTop: 6 }}>{pendingFiles.map((f, i) => (
              <span key={i} className="stage-chip" style={{ marginRight: 6 }}>📎 {f.name}
                <button type="button" className="link-btn" onClick={() => setPendingFiles(pendingFiles.filter((_, j) => j !== i))}>✕</button></span>
            ))}</div>}
            <div className="hint" style={{ marginTop: 6 }}>{t('Fayllar buyurtma saqlanganda biriktiriladi (chizma, PDF, Word)')}</div>
          </div>
        )}
      </div></>}

      {canItems && <><div className="doc-tabs"><span className="active">{t('Pozitsiyalar')}</span></div>
      <Positions readOnly={sold && !hasContract} lines={lines} setLines={setL} currency={v.currency} priceOf={priceOf} searchParams={{ for_sale: 1 }} /></>}

      <DocFooter
        comment={v.note}
        onComment={(note) => { setV((s) => ({ ...s, note })); setDirty(true) }}
        rows={!seeMoney ? [] : hasContract ? [
          ['Jami (shartnoma summasi)', money(contract, v.currency), true],
          !contract && ['Diqqat', <span key="w" className="small amber">{t('Shartnoma summasi kiritilmagan — summa va qarz 0')}</span>],
        ].filter(Boolean) : lines.length ? [
          ['Pozitsiyalar', lines.length],
          ['Jami', money(total, v.currency), true],
        ] : [
          ['Summa (pozitsiyasiz)', <NumInput key="a" className="cell num" style={{ width: 160 }} value={v.amount ?? ''} disabled={sold} onChange={set('amount')} placeholder="0" />],
          ['Jami', money(v.amount || 0, v.currency), true],
        ]}
      />
    </DocPage>
  )
}
