// Ombor va xarid hujjatlari — MoySklad uslubida: ro'yxat (filtr bilan) va hujjat sahifasi
import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import api, { errorText } from '../../api'
import { canCreate, canDelete, canEdit, canPost, useAuth } from '../../auth'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle, newKey, Positions, useLinesTotal } from '../../components/DocEditor'
import Icon from '../../components/Icon'
import { Badge, Loading, Modal, toast, useFetch, ReportMoney } from '../../components/ui'
import { downloadFile } from '../../components/Download'
import { CurrencyOptions, curLabel, currencyOptions, baseCurrency, missingRate, priced, toCurrency, useDocRates } from '../../currency'
import { date, dateTime, money, qty, todayISO } from '../../format'
import { printStockDoc } from '../../components/Print'
import { t } from '../../i18n'
import { ChipPicker, DropMenu, PeriodField, SearchSelect, useLocalTable, usePager } from '../../components/Controls'
import { confirmDialog } from '../../components/Confirm'
import { DateInput } from '../../components/Inputs'
import { newCounterpartyDialog } from '../../components/NewCounterparty'
import PartyBalance from '../../components/PartyBalance'
import { packLine, packPayload } from '../../components/Units'

/* Hujjat turlari sozlamasi */
export const DOC_TYPES = {
  purchase_order: { title: 'Yetkazuvchiga buyurtmalar', one: 'Yetkazuvchiga buyurtma', party: 'Yetkazuvchi', wh: 'Ombor', price: true, planDate: true,
    derive: [['supply', 'Qabul qilish']], module: 'purchase_orders', postedLabel: 'Tasdiqlangan', search: {} },
  supply: { title: 'Qabul qilishlar', one: 'Qabul qilish', party: 'Yetkazuvchi', wh: 'Ombor', price: true,
    derive: [['purchase_return', 'Yetkazuvchiga qaytarish']], module: 'supplies', search: {} },
  purchase_return: { title: 'Yetkazuvchiga qaytarishlar', one: 'Yetkazuvchiga qaytarish', party: 'Yetkazuvchi', wh: 'Qaysi ombordan', price: true,
    module: 'purchase_returns', short: true, search: {} },
  enter: { title: 'Kirimlar', one: 'Kirim', wh: 'Ombor', price: true, discount: false, module: 'stock_enter', search: {},
    hint: "Kirim (MoySklad: Оприходование) — yetkazuvchisiz kirim: ortiqcha chiqqan tovar, boshlang'ich qoldiq." },
  loss: { title: 'Hisobdan chiqarishlar', one: 'Hisobdan chiqarish', wh: 'Qaysi ombordan', price: false, module: 'stock_loss', short: true, search: {},
    hint: "Hisobdan chiqarish (Списание) — brak, yo'qotish, ichki ehtiyoj. Tannarx bo'yicha chiqim." },
  move: { title: "Ko'chirishlar", one: "Ko'chirish", wh: 'Qaysi ombordan', toWh: true, price: false, module: 'stock_move', short: true, search: {} },
  inventory: { title: 'Inventarizatsiyalar', one: 'Inventarizatsiya', wh: 'Ombor', price: false, inventory: true, module: 'stock_inventory', search: {},
    derive: [['loss', 'Hisobdan chiqarish (kamomad)'], ['enter', 'Kirim (ortiqcha)']], noPost: true,
    hint: "Haqiqiy (sanalgan) miqdorni kiriting va saqlang. Inventarizatsiya qoldiqni o'zgartirmaydi — farqlar \"Yaratish\" menyusidan Hisobdan chiqarish va Kirim hujjatlari bilan yoziladi (MoySklad)." },
  sales_return: { title: 'Mijoz qaytarishlari', one: 'Mijoz qaytarishi', party: 'Mijoz', wh: 'Qaysi omborga', price: true, module: 'sales_returns', search: { for_sale: 1 } },
}

const pad = (n) => String(n ?? '').padStart(5, '0')

/* ------------------------------------------------------------ hujjat sahifasi */
export function StockDocForm({ type: type0, id: id0, fromId, onClose, onSaved, onOpen }) {
  const { user } = useAuth()
  const [docId, setDocId] = useState(id0 || null)
  const loaded = useFetch(docId ? `/warehouse/docs/${docId}/` : null, { type: type0 })
  const [doc, setDoc] = useState(null)
  const type = doc?.type || type0
  const cfg = DOC_TYPES[type]
  const warehouses = useFetch('/warehouse/warehouses/')
  const parties = useFetch(cfg.party ? '/crm/counterparties/' : null, { is_active: true })
  const priceTypes = useFetch(type === 'sales_return' ? '/warehouse/price-types/' : null)
  const [v, setV] = useState(null)
  const [lines, setLines] = useState([])
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [changed, setChanged] = useState(false)
  const stockMap = useFetch(v?.warehouse ? '/warehouse/stock/' : null, { warehouse: v?.warehouse })
  const [stockAdd, setStockAdd] = useState(null) // inventarizatsiya: 'all' | 'groups' — ombordan qo'shish oynasi
  const fileRef = useRef(null)
  const [imp, setImp] = useState(null)
  const editable = docId ? canEdit(user, cfg.module) : canCreate(user, cfg.module)
  const [tab, setTab] = useState('items')

  const fill = (d) => {
    setDoc(d)
    setV({
      date: d.date, time: d.time, warehouse: d.warehouse || '', to_warehouse: d.to_warehouse || '', counterparty: d.counterparty || '',
      currency: d.currency, posted: d.posted, plan_date: d.plan_date || '', note: d.note || '',
    })
    setLines((d.items || []).map((i) => ({
      key: newKey(), product: i.material, name: i.material_name, code: i.material_code || '', unit: i.unit, baseUnit: i.unit,
      qty: cleanNum(i.qty), price: cleanNum(i.price), discount_pct: cleanNum(i.discount_pct), stock: null, book: i.book_qty,
      ...packLine(i), ...(i.pack ? { qty: cleanNum(i.pack_qty), price: cleanNum(i.pack_price) } : {}),
    })))
    setDirty(false)
  }
  useEffect(() => { if (loaded.data) fill(loaded.data) }, [loaded.data]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!docId && !v && !fromId) {
      setV({ date: todayISO(), warehouse: '', to_warehouse: '', counterparty: '', currency: baseCurrency(), posted: true, plan_date: '', note: '' })
    }
  }, [docId, v, fromId])
  // asos hujjatdan (inventarizatsiya → hisobdan chiqarish / kirim): ma'lumot tortiladi, saqlanganda qoldiqqa yoziladi
  useEffect(() => {
    if (docId || !fromId) return
    api.post(`/warehouse/docs/${fromId}/derive/?type=inventory`, { type: type0 }).then(({ data }) => {
      setDoc({ source_number: data.source_number, source_type: data.source_type })
      setV({ date: todayISO(), warehouse: data.warehouse || '', to_warehouse: '', counterparty: '', currency: data.currency || baseCurrency(),
        posted: true, plan_date: '', note: data.note || '', source: data.source })
      setLines(data.items.map((i) => ({ key: newKey(), product: i.material, name: i.material_name, code: i.material_code || '', unit: i.unit,
        qty: cleanNum(i.qty), price: cleanNum(i.price), discount_pct: '0', stock: null })))
      setDirty(true)
    }).catch((e) => { toast(errorText(e), true); onClose() })
  }, [fromId]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!docId && v && !v.warehouse && warehouses.data?.length) setV((s) => ({ ...s, warehouse: warehouses.data[0].id }))
  }, [warehouses.data, v, docId])

  // ombordagi qoldiq (tanlangan ombor bo'yicha)
  const stockBy = useMemo(() => {
    const m = {}
    for (const s of stockMap.data?.results || []) m[s.material] = s.qty
    return m
  }, [stockMap.data])
  const reservedBy = useMemo(() => {
    const m = {}
    for (const s of stockMap.data?.results || []) m[s.material] = Number(s.reserved || 0)
    return m
  }, [stockMap.data])
  const linesView = useMemo(() => lines.map((l) => ({ ...l, stock: l.product ? (stockBy[l.product] ?? 0) : null })), [lines, stockBy])
  const total = useLinesTotal(lines)
  const rates = useDocRates(v?.date, (r) => setLines((ls) => ls.map((l) => (l.src ? toCurrency(l, v.currency, v.currency, r) : l))))

  if (!v || ((docId || fromId) && !doc)) return <DocPage onClose={onClose} toolbar={<button className="btn" onClick={onClose}>{t('Yopish')}</button>}><Loading error={loaded.error} /></DocPage>

  const set = (k, val) => { setV((s) => ({ ...s, [k]: val })); setDirty(true) }
  const setL = (fn) => { setLines(fn); setDirty(true) }
  // tovar narxi o'z valyutasida → hujjat valyutasiga (hujjat sanasidagi kurs bo'yicha)
  const priceOf = (p) => {
    if (type === 'sales_return') {
      // sotuv narxi: mijozning narx turi → standart → narxi bor birinchi tur (har tur o'z valyutasida)
      const pts = priceTypes.data || []
      const own = (parties.data || []).find((c) => String(c.id) === String(v.counterparty))?.price_type
      const pt = [pts.find((x) => x.id === own), pts.find((x) => x.is_default), ...pts].find((x) => x && Number(p.prices?.[x.id]))
      return pt ? priced(p.prices[pt.id], pt.currency, v.currency, rates, pt.id) : { price: '', src: null }
    }
    return priced(p.purchase_price, p.currency, v.currency, rates)
  }
  const changeCurrency = (to) => {
    const no = missingRate(lines, v.currency, to, rates)
    if (no) { toast(t("{c} kursi kiritilmagan — Sozlamalar → Valyutalar bo'limida kiriting", { c: no }), true); return }
    setLines((ls) => ls.map((l) => toCurrency(l, v.currency, to, rates)))
    set('currency', to)
  }

  const save = async (close, extra = {}) => {
    setBusy(true)
    setError(null)
    const items = lines.filter((l) => l.product).map((l) => ({
      material: l.product, qty: l.qty || 0, ...(cfg.price ? { price: l.price || 0, discount_pct: l.discount_pct || 0 } : {}),
      ...(cfg.inventory ? {} : packPayload(l)),
    }))
    const payload = {
      type, ...v, ...extra, items, warehouse: v.warehouse || null, to_warehouse: v.to_warehouse || null,
      counterparty: v.counterparty || null, plan_date: v.plan_date || null, source: v.source || doc?.source || undefined,
    }
    try {
      const { data } = docId ? await api.patch(`/warehouse/docs/${docId}/?type=${type}`, payload) : await api.post(`/warehouse/docs/?type=${type}`, payload)
      setDocId(data.id)
      fill(data)
      setChanged(true)
      toast(t('Saqlandi'))
      if (close) onSaved()
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  const togglePosted = async () => {
    if (!docId) { set('posted', !v.posted); return }
    if (dirty) return save(false, { posted: !v.posted })
    setBusy(true)
    try {
      const { data } = await api.post(`/warehouse/docs/${docId}/${v.posted ? 'unpost' : 'post'}/?type=${type}`)
      fill(data)
      setChanged(true)
    } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  const derive = async (target) => {
    if (dirty) { toast(t('Avval saqlang'), true); return }
    if (cfg.inventory) { onOpen ? onOpen('new', target, docId) : onSaved(); return }
    try {
      const { data } = await api.post(`/warehouse/docs/${docId}/derive/?type=${type}`, { type: target })
      toast(t('{d} yaratildi — tekshirib saqlang', { d: t(DOC_TYPES[target].one) }))
      onOpen ? onOpen(data.id, target) : onSaved()
    } catch (err) { setError(errorText(err)) }
  }
  const remove = async () => {
    if (!await confirmDialog(t("Hujjat o'chirilsinmi?") + (v.posted ? `\n${t("Qoldiqlar qaytariladi.")}` : ''))) return
    try { await api.delete(`/warehouse/docs/${docId}/?type=${type}`); toast(t("O'chirildi")); onSaved() } catch (err) { setError(errorText(err)) }
  }
  const close = async () => {
    // saqlanmagan o'zgarish bo'lsa LeaveGuard (DocPage) o'zi so'raydi — bu yerda ikkinchi marta so'ralmaydi
    if (changed) onSaved()
    else onClose()
  }
  // Inventarizatsiya: ombordagi tovarlar (hammasi yoki guruhlar bo'yicha) — haqiqiy miqdor qoldiq bilan yoki 0;
  // pozitsiyalarda bori o'zgarmaydi, yangilari oxiriga qo'shiladi
  const addFromStock = (rows, mode) => {
    const have = new Set(lines.map((l) => String(l.product)))
    const add = rows.filter((r) => !have.has(String(r.material))).map((r) => ({
      key: newKey(), product: r.material, name: r.material_name, code: '', unit: r.unit,
      qty: mode === 'zero' ? '0' : cleanNum(r.qty), price: '', discount_pct: '0',
    }))
    if (add.length) setL((ls) => [...ls, ...add])
    toast(add.length ? t("{n} ta tovar qo'shildi", { n: add.length }) : t("Yangi tovar yo'q — hammasi pozitsiyalarda bor"))
  }

  /* Excel/CSV import (MoySklad "Импорт"): fayl serverda o'qiladi, pozitsiyalar formaga qo'shiladi (saqlash — foydalanuvchida) */
  const importFile = async (file) => {
    if (!file) return
    const fd = new FormData()
    fd.append('file', file)
    try {
      const { data } = await api.post(`/warehouse/docs/import_items/?type=${type}`, fd)
      setL((ls) => {
        const out = [...ls]
        data.lines.forEach((x) => {
          const i = out.findIndex((l) => String(l.product) === String(x.material))
          const price = x.price != null ? { price: cleanNum(x.price), src: null }
            : cfg.price ? priceOf({ purchase_price: x.purchase_price, currency: x.currency, prices: {} }) : { price: '' }
          if (i >= 0) out[i] = { ...out[i], qty: cleanNum(Number(out[i].qty || 0) + Number(x.qty)), ...(x.price != null ? price : {}) }
          else out.push({ key: newKey(), product: x.material, name: x.name, code: x.code || '', unit: x.unit, qty: cleanNum(x.qty), ...price, discount_pct: '0', stock: null })
        })
        return out
      })
      setImp({ name: file.name, added: data.lines.length, errors: data.errors })
    } catch (e) { toast(errorText(e), true) }
    if (fileRef.current) fileRef.current.value = ''
  }

  const whs = warehouses.data || []
  const canSave = editable && !busy && (!cfg.party || v.counterparty) && (cfg.planDate || v.warehouse) && (!cfg.toWh || v.to_warehouse)
  const postedLabel = cfg.postedLabel || "O'tkazilgan"

  return (
    <DocPage
      onClose={close}
      toolbar={<>
        <button type="button" className="btn primary" disabled={!canSave} onClick={() => save(false)}><Icon name="save" size={16} /> {busy ? t('Saqlanmoqda…') : t('Saqlash')}</button>
        <button type="button" className="btn" disabled={!canSave} onClick={() => save(true)}>{t('Saqlash va yopish')}</button>
        <button type="button" className="btn" onClick={close}>{t('Yopish')}</button>
        {editable && (
          <DropMenu label={t('Import')} icon="upload" items={[
            [t("Excel'dan import (.xlsx, .csv)"), () => fileRef.current?.click()],
            [t('Shablonni yuklab olish'), () => downloadFile('/warehouse/docs/import_template/', { type }, `shablon-${type}.xlsx`)],
          ]} />
        )}
        <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv" hidden onChange={(e) => importFile(e.target.files[0])} />
        {docId && cfg.derive?.length > 0 && (
          <DropMenu label={t('Yaratish')} icon="plus" items={cfg.derive.map(([k, l]) => [t(l), () => derive(k), !canCreate(user, DOC_TYPES[k].module)])} />
        )}
        {docId && (
          <DropMenu label={t('Pechat')} icon="print" items={(cfg.inventory
            ? [[t('Inventarizatsiya dalolatnomasi'), 'act'], [t("Sanash varag'i (bo'sh ustun)"), 'count'], [t('Kamomad va ortiqcha'), 'diff']]
            : [[t('{d} (narx bilan)', { d: t(cfg.one) }), 'full'], [t('{d} (narxsiz)', { d: t(cfg.one) }), 'qty']]
          ).map(([l, variant]) => [l, () => printStockDoc({ ...doc, items: lines.map((x) => ({ ...x, reserved: reservedBy[x.product] || 0 })) }, cfg, variant)])} />
        )}
        <span className="grow" />
        {dirty && <span className="small muted">{t("Saqlanmagan o'zgarishlar")}</span>}
        {!cfg.noPost && (
          <label className="check posted-check" title={t('Belgilansa — qoldiqqa ta\'sir qiladi')}>
            <input type="checkbox" checked={!!v.posted} onChange={togglePosted} disabled={!editable || busy || !canPost(user, cfg.module)} /> {t(postedLabel)}
          </label>
        )}
        {docId && canDelete(user, cfg.module) && <button type="button" className="icon-act danger" title={t("O'chirish")} onClick={remove}><Icon name="delete" size={18} /></button>}
      </>}
    >
      <DocTitle label={cfg.one} number={doc ? pad(doc.number) : null} date={v.date} time={v.time} onDate={editable ? (d, tm) => { setV((s) => ({ ...s, date: d, time: tm })); setDirty(true) } : null}>
        {doc && !cfg.noPost && (doc.posted ? <Badge kind="ok">{t(postedLabel)}</Badge> : <Badge kind="draft">{t('Qoralama')}</Badge>)}
        {doc?.source_number && <span className="muted small">{t('Asos')}: {t(DOC_TYPES[doc.source_type]?.one || '')} №{pad(doc.source_number)}</span>}
        {doc?.sale_number && <span className="muted small">{t('Sotuv')} №{doc.sale_number}</span>}
      </DocTitle>
      {error && <div className="error">{error}</div>}
      {cfg.hint && !docId && <div className="hint" style={{ marginBottom: 10 }}>{t(cfg.hint)}</div>}

      <div className="doc-grid">
        <div>
          {cfg.party && (
            <DocField label={cfg.party} required>
              <SearchSelect value={v.counterparty || ''} onChange={(id) => set('counterparty', id)} disabled={!editable}
                options={(parties.data || []).map((c) => ({ value: c.id, label: c.name, sub: c.phone }))}
                onCreate={async (name) => {
                  const cp = await newCounterpartyDialog({ name, group: ['supply', 'purchase_order', 'purchase_return'].includes(type) ? 'Yetkazuvchilar' : 'Mijozlar' })
                  if (!cp) return
                  await parties.reload(); set('counterparty', cp.id)
                }} createLabel={t('Yangi kontragent')} />
              {v.counterparty && <PartyBalance counterparty={v.counterparty} currency={v.currency} />}
            </DocField>
          )}
          <DocField label={cfg.wh} required={!cfg.planDate}>
            <SearchSelect value={v.warehouse || ''} onChange={(id) => set('warehouse', id)} disabled={!editable} options={whs.map((w) => ({ value: w.id, label: w.name }))} />
          </DocField>
          {cfg.toWh && (
            <DocField label="Qaysi omborga" required>
              <SearchSelect value={v.to_warehouse || ''} onChange={(id) => set('to_warehouse', id)} disabled={!editable}
                options={whs.filter((w) => String(w.id) !== String(v.warehouse)).map((w) => ({ value: w.id, label: w.name }))} />
            </DocField>
          )}
        </div>
        <div>
          {cfg.price && (
            <DocField label="Valyuta" required>
              <select value={v.currency} onChange={(e) => changeCurrency(e.target.value)} disabled={!editable}><CurrencyOptions withName value={v.currency} /></select>
            </DocField>
          )}
          {cfg.planDate && <DocField label="Kutilgan sana"><DateInput value={v.plan_date || ''} onChange={(e) => set('plan_date', e.target.value)} disabled={!editable} /></DocField>}
        </div>
        <div>
          {doc?.created_by_name && <DocField label="Muallif"><input value={doc.created_by_name} readOnly className="muted-input" /></DocField>}
        </div>
      </div>

      <div className="doc-tabs">
        <button type="button" className={'doc-tab' + (tab === 'items' ? ' active' : '')} onClick={() => setTab('items')}>{t('Pozitsiyalar')}</button>
        {docId && <button type="button" className={'doc-tab' + (tab === 'related' ? ' active' : '')} onClick={() => setTab('related')}>
          {t("Bog'liq hujjatlar")}{doc?.related?.length ? ` (${doc.related.length})` : ''}</button>}
        {tab === 'items' && cfg.inventory && editable && v.warehouse && <span style={{ marginLeft: 'auto', alignSelf: 'center', display: 'flex', gap: 8 }}>
          <button type="button" className="btn small" onClick={() => setStockAdd('groups')}><Icon name="list-plus" size={15} /> {t("Guruhlar bo'yicha qo'shish")}</button>
          <button type="button" className="btn small" onClick={() => setStockAdd('all')}><Icon name="list-plus" size={15} /> {t("Ombordagi barcha tovarlarni qo'shish")}</button>
        </span>}
      </div>
      {tab === 'related' && (
        <div className="rel-docs">
          <div className="rel-card current">
            <div className="rel-title">{t(cfg.one)}</div><div>№{pad(doc?.number)}</div>
            <div className="muted small">{dateTime(doc?.date, doc?.time || doc?.created_at)}</div>
          </div>
          {(doc?.related || []).map((r) => (
            <button key={r.id} type="button" className="rel-card" onClick={() => (onOpen ? onOpen(r.id, r.type) : null)}>
              <div className="rel-title">{r.posted ? '✓ ' : ''}{t(DOC_TYPES[r.type]?.one || r.type_display)}{r.role === 'source' ? ` · ${t('asos')}` : ''}</div>
              <div>№{pad(r.number)}</div>
              <div className="muted small">{dateTime(r.date, r.time || r.created_at)}</div>
              {DOC_TYPES[r.type]?.price && <b>{money(r.total, r.currency)}</b>}
            </button>
          ))}
          {!doc?.related?.length && <div className="muted">{t("Bog'liq hujjatlar yo'q")}{cfg.derive ? ` — ${t('"Yaratish" menyusidan yarating')}` : ''}</div>}
        </div>
      )}
      {tab === 'items' && <Positions
        lines={linesView} setLines={setL} currency={v.currency} readOnly={!editable} allowFree={false} searchParams={cfg.search}
        priceOf={cfg.price ? priceOf : null}
        stockOf={(p) => stockBy[p.id] ?? 0}
        showPrice={cfg.price} showDiscount={cfg.discount !== false}
        qtyLabel={cfg.inventory ? 'Haqiqiy' : 'Miqdor'} stockLabel={cfg.inventory ? 'Hisobda' : 'Qoldiq'}
        warnShort={!!cfg.short}
        merge={!!cfg.inventory}
        extraCols={cfg.inventory ? {
          head: <><th className="num" style={{ width: 100 }} title={t('Buyurtmalar uchun band qilingan (rezerv)')}>{t('Rezervda')}</th><th className="num" style={{ width: 100 }}>{t('Farq')}</th></>,
          cell: (l) => {
            const book = doc?.posted && l.book !== null && l.book !== undefined ? Number(l.book) : Number(l.stock || 0)
            const d = Number(l.qty || 0) - book
            const r = l.product ? reservedBy[l.product] || 0 : 0
            return <>
              <td className={'num ' + (r ? 'bold' : 'muted')}>{r ? qty(r) : '—'}</td>
              <td className={'num bold ' + (d > 0 ? 'green' : d < 0 ? 'red' : 'muted')}>{d > 0 ? '+' : ''}{qty(d)}</td>
            </>
          },
        } : null}
      />}

      <DocFooter
        comment={v.note}
        onComment={editable ? (note) => set('note', note) : null}
        rows={cfg.price ? [['Pozitsiyalar', lines.length], ['Jami', money(total, v.currency), true]] : [['Pozitsiyalar', lines.length], ['Jami miqdor', qty(lines.reduce((a, l) => a + Number(l.qty || 0), 0)), true]]}
      />
      {imp && (
        <Modal noGuard dialog title={t('Import natijasi')} onClose={() => setImp(null)}>
          <p style={{ marginTop: 0 }}><b>{imp.name}</b></p>
          <p className="green">{t("Qo'shildi: {n} ta pozitsiya", { n: imp.added })}</p>
          {imp.errors.length > 0 && <>
            <p className="red" style={{ marginBottom: 0 }}>{t('Xatoliklar: {n} ta qator', { n: imp.errors.length })}</p>
            <ul className="doc-import-err">{imp.errors.map((e) => <li key={e}>{e}</li>)}</ul>
          </>}
          <p className="muted small">{t("Pozitsiyalarni tekshirib, hujjatni saqlang.")}</p>
          <div className="form-actions"><button className="btn primary" onClick={() => setImp(null)}>{t('OK')}</button></div>
        </Modal>
      )}
      {stockAdd && <FillFromStock groupsMode={stockAdd === 'groups'} warehouse={v.warehouse} all={stockMap.data?.results || []} lines={lines}
        onClose={() => setStockAdd(null)} onAdd={(rows, mode) => { addFromStock(rows, mode); setStockAdd(null) }} />}
    </DocPage>
  )
}

/* ------------------------------------------------------------ ro'yxat */
export function DocList({ type }) {
  const { user } = useAuth()
  const cfg = DOC_TYPES[type]
  const [params, setParams] = useSearchParams()
  const [stamp, setStamp] = useState(0)
  const [showFilter, setShowFilter] = useState(false)
  const empty = { date_from: '', date_to: '', warehouse: '', counterparty: '', posted: '', search: '' }
  const [f, setF] = useState(empty)
  const [applied, setApplied] = useState(empty)
  // filtr boshqa ro'yxatlardagidek darhol qo'llanadi (qidiruv — kichik kechikish bilan)
  useEffect(() => { const h = setTimeout(() => setApplied(f), 250); return () => clearTimeout(h) }, [f])
  const q = useMemo(() => Object.fromEntries(Object.entries({ ...applied, type, stamp }).filter(([, x]) => x !== '')), [applied, type, stamp])
  const { data, error } = useFetch('/warehouse/docs/', q)
  // ustun sarlavhasida saralash va filtr
  const cols = useMemo(() => ({
    number: { get: (d) => d.number }, date: { get: (d) => d.date, type: 'date' }, wh: { get: (d) => d.warehouse_name }, to_wh: { get: (d) => d.to_warehouse_name },
    party: { get: (d) => d.counterparty_name }, total: { get: (d) => d.total, type: 'number' }, items: { get: (d) => d.items_count, type: 'number' },
    currency: { get: (d) => d.currency, type: 'select', options: currencyOptions().map(([value, label]) => ({ value, label })) },
    posted: { get: (d) => (d.posted ? '1' : '0'), type: 'select', options: [{ value: '1', label: t('ha') }, { value: '0', label: t('qoralama') }] },
    plan: { get: (d) => d.plan_date, type: 'date' }, note: { get: (d) => d.note },
  }), [])
  const tb = useLocalTable(data?.results, cols)
  const { rows: pageRows, pager } = usePager(tb.rows, 50, JSON.stringify(q) + tb.rows.length)
  const warehouses = useFetch('/warehouse/warehouses/')
  const parties = useFetch(cfg.party ? '/crm/counterparties/' : null, { is_active: true })
  const open = params.get('open')
  const openType = params.get('otype') || type
  const openFrom = params.get('from')
  const setOpen = (id, otype, from) => {
    const p = new URLSearchParams(params)
    if (id) { p.set('open', id); if (otype && otype !== type) p.set('otype', otype); else p.delete('otype') } else { p.delete('open'); p.delete('otype') }
    if (from) p.set('from', from); else p.delete('from')
    setParams(p)
  }
  const reload = () => setStamp((s) => s + 1)

  return (
    <>
      <div className="page-head">
        <h1>{t(cfg.title)}</h1>
        {canCreate(user, cfg.module) && <button className="btn primary" onClick={() => setOpen('new')}><Icon name="plus" size={16} /> {t(cfg.one)}</button>}
        <button className={'btn' + (showFilter ? ' active' : '')} onClick={() => setShowFilter((s) => !s)}><Icon name="filter" size={15} /> {t('Filtr')}</button>
        <span className="grow" />
        <div className="psearch" style={{ maxWidth: 320, minWidth: 220 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={t('Raqam yoki izoh')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && setApplied({ ...f })} />
        </div>
      </div>

      {showFilter && (
        <div className="filter-panel card">
          <div className="filter-grid">
            <label>{t('Davr')}
<PeriodField from={f.date_from || ''} to={f.date_to || ''} onChange={(p) => setF({ ...f, ...p })} clearable />
            </label>
            <label>{t('Ombor')}
              <select value={f.warehouse} onChange={(e) => setF({ ...f, warehouse: e.target.value })}>
                <option value="">{t('hammasi')}</option>
                {(warehouses.data || []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </select>
            </label>
            {cfg.party && (
              <label>{t(cfg.party)}
                <SearchSelect value={f.counterparty} onChange={(id) => setF({ ...f, counterparty: id })} empty={t('hammasi')}
                  options={(parties.data || []).map((c) => ({ value: c.id, label: c.name }))} />
              </label>
            )}
            <label>{t(cfg.postedLabel || "O'tkazilgan")}
              <select value={f.posted} onChange={(e) => setF({ ...f, posted: e.target.value })}>
                <option value="">{t('hammasi')}</option><option value="1">{t('ha')}</option><option value="0">{t("yo'q (qoralama)")}</option>
              </select>
            </label>
          </div>
          <div className="filter-actions">
            <span className="grow" />
            <button className="btn small" onClick={() => { setF(empty); setApplied(empty) }}>{t('Tozalash')}</button>
          </div>
        </div>
      )}

      {!data ? <Loading error={error} /> : (
        <div className="table-wrap">
          <div className="table-toolbar"><b>{t('Hammasi')} {data.count}</b></div>
          <table className="t">
            <thead>
              <tr>
                {tb.head('number', '№')}{tb.head('date', t('Sana'))}
                {tb.head('wh', t(cfg.toWh ? 'Qaysi ombordan' : cfg.wh))}
                {cfg.toWh && tb.head('to_wh', t('Qaysi omborga'))}
                {cfg.party && tb.head('party', t(cfg.party))}
                {cfg.price ? tb.head('total', t('Summa'), 'num') : tb.head('items', t('Pozitsiyalar'), 'num')}
                {cfg.price && tb.head('currency', t('Valyuta'))}
                {tb.head('posted', t(cfg.postedLabel || "O'tkazilgan"))}
                {cfg.planDate && tb.head('plan', t('Kutilgan sana'))}
                {tb.head('note', t('Izoh'))}
              </tr>
            </thead>
            <tbody>
              {pageRows.map((d) => (
                <tr key={d.id} className="clickable" onClick={() => setOpen(d.id)}>
                  <td><span className="link-like">{pad(d.number)}</span></td>
                  <td className="dt-cell">{dateTime(d.date, d.time || d.created_at)}</td>
                  <td>{d.warehouse_name || '—'}</td>
                  {cfg.toWh && <td>{d.to_warehouse_name || '—'}</td>}
                  {cfg.party && <td>{d.counterparty_name || '—'}</td>}
                  {cfg.price ? <td className="num bold">{money(d.total, d.currency)}</td> : <td className="num">{d.items_count}</td>}
                  {cfg.price && <td>{curLabel(d.currency)}</td>}
                  <td>{d.posted ? <Badge kind="ok">{t('ha')}</Badge> : <Badge kind="draft">{t('qoralama')}</Badge>}</td>
                  {cfg.planDate && <td>{date(d.plan_date)}</td>}
                  <td className="small muted ellipsis">{d.note}</td>
                </tr>
              ))}
              {!tb.rows.length && <tr><td colSpan={10} className="empty">{t("Hujjatlar yo'q")}</td></tr>}
            </tbody>
            {cfg.price && data.results.length > 0 && (
              <tfoot><tr><td colSpan={cfg.party ? 4 : 3}>{t('Jami')}</td><td className="num"><ReportMoney bag={data.totals} /></td><td colSpan={5} /></tr></tfoot>
            )}
          </table>
          {pager}
        </div>
      )}
      {cfg.hint && <p className="hint">{t(cfg.hint)}</p>}

      {open && (
        <StockDocForm
          key={open + openType + (openFrom || '')}
          type={openType}
          id={open === 'new' ? null : open}
          fromId={open === 'new' ? openFrom : null}
          onClose={() => setOpen(null)}
          onSaved={() => { setOpen(null); reload() }}
          onOpen={(id, otype, from) => { reload(); setOpen(id, otype, from) }}
        />
      )}
    </>
  )
}

/** Inventarizatsiya: ombordagi tovarlarni qo'shish — hammasi yoki tanlangan guruhlar (ichki guruhlari bilan) */
function FillFromStock({ groupsMode, warehouse, all, lines, onClose, onAdd }) {
  const groups = useFetch(groupsMode ? '/warehouse/groups/' : null)
  const [sel, setSel] = useState([])
  const [mode, setMode] = useState('stock')
  const [rows, setRows] = useState(groupsMode ? [] : all)
  const [busy, setBusy] = useState(false)
  const tree = useMemo(() => {
    const by = {}
    for (const g of groups.data || []) (by[g.parent || 0] ||= []).push(g)
    const out = []
    // ichki guruh yonida yo'li ko'rinadi: "Profil › Akfa"
    const walk = (pid, path) => (by[pid] || []).sort((a, b) => a.name.localeCompare(b.name)).forEach((g) => {
      out.push({ ...g, path }); walk(g.id, path ? `${path} › ${g.name}` : g.name)
    })
    walk(0, '')
    return out
  }, [groups.data])
  // tanlangan guruhlar qoldig'i serverdan (ichki guruhlar ham kiradi)
  useEffect(() => {
    if (!groupsMode) return undefined
    if (!sel.length) { setRows([]); return undefined }
    let alive = true
    setBusy(true)
    Promise.all(sel.map((g) => api.get('/warehouse/stock/', { params: { warehouse, group: g || 'none' } }).then(({ data }) => data.results || data)))
      .then((parts) => {
        if (!alive) return
        const seen = new Set()
        setRows(parts.flat().filter((r) => !seen.has(r.material) && seen.add(r.material)))
      })
      .catch(() => alive && setRows([]))
      .finally(() => alive && setBusy(false))
    return () => { alive = false }
  }, [sel, groupsMode, warehouse])
  const have = new Set(lines.map((l) => String(l.product)))
  const fresh = rows.filter((r) => !have.has(String(r.material)))
  return (
    <Modal noGuard title={groupsMode ? t("Guruhlar bo'yicha qo'shish") : t("Ombordagi barcha tovarlarni qo'shish")} onClose={onClose} dialog>
      {groupsMode && (
        <div className="fill-groups">
          <div className="fill-label" aria-hidden="true">{t('Tovar guruhlari')}</div>
          {!groups.data ? <Loading error={groups.error} /> : (
            <ChipPicker label={t('Tovar guruhlari')} value={sel} onChange={setSel} placeholder={t('Guruhlarni tanlang…')}
              options={[[0, t('Guruhsiz tovarlar')], ...tree.map((g) => [g.id, g.name, g.path])]} />
          )}
          <div className="small muted">{t('Guruh tanlansa, uning ichki guruhlari ham kiradi')}</div>
        </div>
      )}
      <fieldset className="price-source" style={{ marginTop: 12 }}>
        <legend>{t('Haqiqiy miqdor')}</legend>
        <div className="price-source-opts">
          {[['stock', t("Hisobdagi qoldiq bilan"), t("Farq 0 bo'ladi — sanaganda faqat farq qilganini o'zgartirasiz")],
            ['zero', t('0 bilan'), t("Har birini sanab kiritasiz; kiritilmagani kamomad bo'lib chiqadi")]].map(([k, l, h]) => (
            <label key={k} className={mode === k ? 'on' : ''}>
              <input type="radio" name="fill-mode" checked={mode === k} onChange={() => setMode(k)} />
              <span><b>{l}</b><small>{h}</small></span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="small" role="status" style={{ margin: '12px 0 0' }}>
        {busy ? t('Yuklanmoqda…') : groupsMode && !sel.length ? <span className="muted">{t('Guruhlarni tanlang')}</span>
          : <>{t("{n} ta tovar qo'shiladi", { n: fresh.length })}{rows.length > fresh.length && <span className="muted"> · {t("{n} tasi pozitsiyalarda bor — o'zgarmaydi", { n: rows.length - fresh.length })}</span>}</>}
      </p>
      <div className="form-actions">
        <button type="button" className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
        <button type="button" className="btn primary" disabled={busy || !fresh.length} onClick={() => onAdd(fresh, mode)}>{t("Qo'shish")}</button>
      </div>
    </Modal>
  )
}
