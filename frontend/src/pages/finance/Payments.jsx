// Pul (MoySklad "Платежи"): kirim/chiqim orderlari, kiruvchi/chiquvchi to'lovlar, hisoblar orasida ko'chirish
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, canCreate, canDelete, canEdit, useAuth } from '../../auth'
import { BulkMenu, ColHead, DropMenu, PeriodField, SearchSelect, SelectPage, useDebounced, useServerPager } from '../../components/Controls'
import { cleanNum, DocField, DocPage, DocTitle } from '../../components/DocEditor'
import Icon from '../../components/Icon'
import { Badge, Loading, Modal, Stat, toast, useFetch, ReportMoney } from '../../components/ui'
import { curLabel } from '../../currency'
import PartyBalance from '../../components/PartyBalance'

import PartyPicker from '../../components/PartyPicker'
import { money, todayISO, dateTime } from '../../format'
import { t } from '../../i18n'
import { confirmDialog } from '../../components/Confirm'
import { DateInput, NumInput, DateTimeInput } from '../../components/Inputs'
import { newCounterpartyDialog } from '../../components/NewCounterparty'

/* Xodim bilan hisob: oylik vedomost bilan bir xil (hisoblangan − avans/ushlanma − to'langan), avvalgi oylar qoldig'i bilan */
function EmployeeBalance({ employee, day, stamp, amount }) {
  const { user } = useAuth()
  const open = can(user, ['hr.payroll', 'finance.payments'])
  const { data } = useFetch(open && employee ? '/hr/payroll/balance/' : null, { employee, date: day, _: stamp || 0 })
  const hint = <div className="party-bal muted small">{t("Ish haqi to'lovi — oylik vedomostda «To'langan» ustuniga tushadi")}</div>
  if (!open) return hint
  if (!data) return <div className="party-bal muted small">{t('Balans')}: …</div>
  const bal = Number(data.balance)
  const after = bal - Number(amount || 0)
  const tone = (n) => (n > 0 ? 'green' : n < 0 ? 'red' : 'muted')
  return (
    <div className="emp-bal small" role="status">
      <div><span className="muted">{t('Balans')}:</span> <b className={tone(bal)}>{money(bal, 'UZS')}</b>
        <span className="muted"> {bal > 0 ? t('(xodimga qarzimiz)') : bal < 0 ? t("(ortiqcha berilgan)") : ''}</span></div>
      <div className="muted">{t('Shu oy')}: {t('hisoblangan')} {money(Number(data.accrued) + Number(data.bonus), 'UZS')}
        {Number(data.advance) + Number(data.deduction) > 0 && <> · {t('ushlangan')} {money(Number(data.advance) + Number(data.deduction), 'UZS')}</>}
        {' '}· {t("to'langan")} {money(data.paid, 'UZS')}
        {Number(data.before) !== 0 && <> · {t('oldingi oylardan')} {money(data.before, 'UZS')}</>}</div>
      {Number(amount) > 0 && !stamp && <div className="muted">{t("Shu to'lovdan keyin")}: <b className={tone(after)}>{money(after, 'UZS')}</b></div>}
      {hint}
    </div>
  )
}

/* Hujjat turlari: yo'nalish + hisob turi (kassa/bank) */
const DOC = {
  'in:cash': { title: 'Kirim orderi', icon: 'plus' },
  'in:bank': { title: "Kiruvchi to'lov", icon: 'plus' },
  'out:cash': { title: 'Chiqim orderi', icon: 'plus' },
  'out:bank': { title: "Chiquvchi to'lov", icon: 'plus' },
}
// Chiqim moddasi: maxsus turlar + xarajat moddalari (MoySklad "Статья расходов")
const SPECIAL_OUT = [['__supplier', "Tovar xaridi (yetkazuvchiga to'lov)"], ['__salary', 'Ish haqi']]

/* ------------------------------------------------------------ to'lov hujjati */
export function PaymentDoc({ direction, accountKind, item, presetOrder, presetSale, onClose, onSaved }) {
  const { user } = useAuth()
  const accounts = useFetch('/finance/accounts/')
  const cps = useFetch('/crm/counterparties/', { is_active: true })
  const cats = useFetch('/finance/categories/')
  const groups = useFetch('/crm/groups/')
  const dir = item?.direction || direction
  const emps = useFetch(dir === 'out' ? '/hr/employees/' : null, { is_active: true })
  const [v, setV] = useState(() => item ? {
    date: item.date, time: item.time, account: item.account, amount: cleanNum(item.amount), description: item.description || '',
    counterparty: item.employee ? `e:${item.employee}` : (item.client || item.supplier || 'c:self'), category: item.kind === 'supplier_payment' ? '__supplier' : item.kind === 'salary' ? '__salary' : (item.category || ''),
    order: item.order || '', sale: item.sale || '', stock_doc: item.stock_doc || '', order_amount: cleanNum(item.order_amount), other: item.kind === 'other_income', accrual_date: item.accrual_date || '',
  } : { date: todayISO(), account: '', amount: presetSale ? String(Number(presetSale.debt) || '') : '', description: '', counterparty: presetSale?.client || presetOrder?.client || '', category: '', order: presetOrder?.id || '', sale: presetSale?.id || '', stock_doc: '', order_amount: '', other: false, accrual_date: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [alloc, setAlloc] = useState({}) // yangi to'lov: {"type:id": summa} — bir nechta hujjatga taqsimlash
  const isEmp = String(v.counterparty || '').startsWith('e:')
  const isCo = v.counterparty === 'c:self' // kompaniyaning o'zi: o'z xarajati / boshqa kirim
  const cpId = v.counterparty && !isEmp && !isCo ? v.counterparty : null
  const docs = useFetch(cpId ? '/finance/transactions/open_documents/' : null, { counterparty: cpId, direction: dir })
  const accs = (accounts.data || []).filter((a) => a.is_active)
  const kindOf = item?.account_kind || accountKind || 'cash'
  const acc = accs.find((a) => String(a.id) === String(v.account)) || null
  // asosiy valyuta (so'm) hisoblari birinchi
  const accOpts = accs.filter((a) => !accountKind || item || a.kind === accountKind).sort((a, b) => (a.currency === 'UZS' ? 0 : 1) - (b.currency === 'UZS' ? 0 : 1))
  if (!v.account && accOpts.length && !item) setV((s) => ({ ...s, account: accOpts[0].id }))
  const docKey = `${dir}:${acc?.kind || kindOf}`
  const title = DOC[docKey]?.title || "To'lov"
  const linked = v.order ? { type: 'order', id: v.order } : v.sale ? { type: 'sale', id: v.sale } : v.stock_doc ? { type: 'supply', id: v.stock_doc } : null
  const linkedDoc = (docs.data || []).find((d) => linked && d.type === linked.type && String(d.id) === String(linked.id))
  const editable = item ? canEdit(user, 'finance.payments')
    : canCreate(user, dir === 'in' ? ['finance.income', ...(presetSale ? ['sales.payments'] : [])] : 'finance.expense')
  const set = (k, val) => setV((s) => ({ ...s, [k]: val }))

  const kind = dir === 'in'
    ? (v.other || isCo || (!v.counterparty && !v.order && !v.sale) ? 'other_income' : 'client_payment')
    : isEmp || v.category === '__salary' ? 'salary' : v.category === '__supplier' ? 'supplier_payment' : 'expense'

  const save = async (close) => {
    setBusy(true)
    setError(null)
    try { await send(close) } catch (err) { setError(errorText(err)) } finally { setBusy(false) }
  }
  const send = async (close) => {
    const payload = {
      date: v.date, ...(v.time ? { time: v.time } : {}), account: v.account, amount: v.amount, description: v.description, kind,
      client: dir === 'in' ? cpId : null,
      supplier: dir === 'out' ? cpId : null,
      employee: isEmp ? Number(v.counterparty.slice(2)) : null,
      category: kind === 'expense' || kind === 'salary' ? (String(v.category || '').startsWith('__') ? null : v.category || null) : null,
      accrual_date: showAccrual ? (v.accrual_date || null) : null,
      order: v.order || null, sale: v.sale || null, stock_doc: v.stock_doc || null,
      ...(linkedDoc && acc && linkedDoc.currency !== acc.currency && v.order_amount ? { order_amount: v.order_amount } : {}),
    }
    const parts = Object.entries(alloc).filter(([, a]) => Number(a) > 0)
    if (!item && parts.length) {
      delete payload.order; delete payload.sale; delete payload.stock_doc
      await api.post('/finance/transactions/allocate/', { ...payload, allocations: parts.map(([k, a]) => ({ type: k.split(':')[0], id: k.split(':')[1], amount: a })) })
    } else {
      item ? await api.patch(`/finance/transactions/${item.id}/`, payload) : await api.post('/finance/transactions/', payload)
    }
    toast(t('Saqlandi'))
    onSaved(close)
  }
  const remove = async () => {
    if (!await confirmDialog(t("O'chirilsinmi?"))) return
    try { await api.delete(`/finance/transactions/${item.id}/`); toast(t("O'chirildi")); onSaved(true) } catch (err) { setError(errorText(err)) }
  }
  // bir nechta hujjat (faqat yangi to'lovda, kassa valyutasidagi hujjatlar)
  const multiOk = (d) => !item && acc && d.currency === acc.currency
  const keyOf = (d) => `${d.type}:${d.id}`
  const allocated = Object.values(alloc).reduce((a, x) => a + Number(x || 0), 0)
  const rest = Math.round((Number(v.amount || 0) - allocated) * 100) / 100
  const toggleAlloc = (d) => {
    const k = keyOf(d)
    setV((s) => ({ ...s, order: '', sale: '', stock_doc: '' }))
    setAlloc((m) => {
      const next = { ...m }
      if (k in next) { delete next[k]; return next }
      const free = Number(v.amount || 0) - Object.values(next).reduce((a, x) => a + Number(x || 0), 0)
      const part = Number(v.amount) ? Math.max(0, Math.min(Number(d.debt), free)) : Number(d.debt)
      next[k] = cleanNum(part)
      if (!Number(v.amount)) setTimeout(() => setV((s) => ({ ...s, amount: cleanNum(Object.values(next).reduce((a, x) => a + Number(x || 0), 0)) })), 0)
      return next
    })
    if (d.type === 'supply') setV((s) => ({ ...s, category: '__supplier' }))
  }
  const autoAlloc = () => {
    let left = Number(v.amount || 0)
    const next = {}
    for (const d of (docs.data || []).filter(multiOk)) {
      if (left <= 0) break
      const part = Math.min(Number(d.debt), left)
      next[keyOf(d)] = cleanNum(part)
      left -= part
    }
    setAlloc(next)
    setV((s) => ({ ...s, order: '', sale: '', stock_doc: '', category: Object.keys(next).some((k) => k.startsWith('supply')) ? '__supplier' : s.category }))
  }
  const pick = (d) => {
    if (multiOk(d)) { toggleAlloc(d); return }
    setAlloc({})
    const reset = { order: '', sale: '', stock_doc: '' }
    if (linked && linked.type === d.type && String(linked.id) === String(d.id)) { setV((s) => ({ ...s, ...reset })); return }
    setV((s) => ({ ...s, ...reset, [d.type === 'supply' ? 'stock_doc' : d.type]: d.id, amount: s.amount || (acc && acc.currency === d.currency ? cleanNum(d.debt) : s.amount),
      category: d.type === 'supply' ? '__supplier' : s.category }))
  }
  const cat = (cats.data || []).find((c) => String(c.id) === String(v.category))
  const showAccrual = dir === 'out' && (kind === 'salary' || (kind === 'expense' && cat?.affects_profit))
  const catOpts = [...SPECIAL_OUT.map(([k, l]) => ({ value: k, label: t(l) })), ...(cats.data || []).map((c) => ({ value: c.id, label: c.name, sub: c.affects_profit ? '' : t("foydaga ta'sir qilmaydi") }))]
  const ok = editable && !busy && v.account && Number(v.amount) > 0 && (dir === 'in' || v.category || isEmp)
    && Object.values(alloc).reduce((a, x) => a + Number(x || 0), 0) <= Number(v.amount) + 0.001

  return (
    <DocPage onClose={onClose} toolbar={<>
      <button className="btn primary" disabled={!ok} onClick={() => save(false)}><Icon name="save" size={16} /> {t('Saqlash')}</button>
      <button className="btn" disabled={!ok} onClick={() => save(true)}>{t('Saqlash va yopish')}</button>
      <button className="btn" onClick={onClose}>{t('Yopish')}</button>
      <span className="grow" />
      {item && canDelete(user, 'finance.payments') && <button className="icon-act danger" title={t("O'chirish")} onClick={remove}><Icon name="delete" size={18} /></button>}
    </>}>
      <DocTitle label={title} number={item?.number} date={v.date} time={v.time} onDate={editable ? (d, tm) => { set('date', d); set('time', tm) } : null}>
        <Badge kind={dir === 'in' ? 'ok' : 'cancelled'}>{dir === 'in' ? t('Kirim') : t('Chiqim')}</Badge>
      </DocTitle>
      {error && <div className="error">{error}</div>}
      <div className="doc-grid">
        <div>
          <DocField label={acc?.kind === 'bank' ? 'Bank hisobi' : 'Kassa'} required>
            <SearchSelect value={v.account} onChange={(id) => { setAlloc({}); set('account', id) }} disabled={!editable}
              options={accOpts.map((a) => ({ value: a.id, label: a.name, sub: `${money(a.balance, a.currency)}` }))} />
          </DocField>
          <DocField label="Kontragent" required={dir === 'in' && !v.other && !isCo}>
            <PartyPicker value={v.counterparty} disabled={!editable}
              onChange={(id) => setAlloc({}) || setV((s) => ({ ...s, counterparty: id, order: '', sale: '', stock_doc: '', other: id === 'c:self' ? true : s.other,
                category: String(id).startsWith('e:') ? '__salary' : s.category === '__salary' || (id === 'c:self' && s.category === '__supplier') ? '' : s.category }))}
              empty={dir === 'in' ? undefined : '—'} placeholder={t('Kontragentni tanlang…')}
              counterparties={cps.data?.results || cps.data || []} groups={groups.data?.results || groups.data || []} company={user.company?.name || t('Kompaniya')}
              employees={dir === 'out' ? (emps.data?.results || emps.data || null) : null}
              onCreate={async (name) => {
                const cp = await newCounterpartyDialog({ name })
                if (!cp) return
                await cps.reload(); set('counterparty', String(cp.id))
              }} />
            {cpId && <PartyBalance counterparty={cpId} currency={acc?.currency} stamp={item?.id} />}
            {isEmp && <EmployeeBalance employee={v.counterparty.slice(2)} day={v.date} stamp={item?.id} amount={v.amount} />}
          </DocField>
        </div>
        <div>
          <DocField label="Summa" required>
            <div className="inline-pick"><NumInput step="any" min="0" value={v.amount} onChange={(e) => set('amount', e.target.value)} disabled={!editable} className="big-num" />
              <span className="muted">{acc ? curLabel(acc.currency) : ''}</span></div>
          </DocField>
          {dir === 'out' && (
            <DocField label="Xarajat moddasi" required>
              <SearchSelect value={v.category} onChange={(id) => set('category', id)} disabled={!editable} options={catOpts} placeholder={t('Moddani tanlang…')} />
            </DocField>
          )}
          {dir === 'in' && (
            <DocField label="Turi">
              <label className="check"><input type="checkbox" checked={v.other} onChange={(e) => set('other', e.target.checked)} disabled={!editable} /> {t("Boshqa kirim (mijoz to'lovi emas)")}</label>
            </DocField>
          )}
        </div>
        <div>
          {showAccrual && (
            <DocField label="Hisoblash sanasi">
              <DateInput value={v.accrual_date} placeholder={t("to'lov sanasi")} onChange={(e) => set('accrual_date', e.target.value)} disabled={!editable} />
              <div className="small muted" style={{ marginTop: 4 }}>{t("Foyda va zararda xarajat shu sanada hisoblanadi (bo'sh — to'lov sanasi)")}</div>
            </DocField>
          )}
        </div>
      </div>

      <div className="doc-tabs"><span className="active">{t("To'lanayotgan hujjat")}</span></div>
      <div className="positions">
        {isEmp ? <div className="empty">{t("Xodimga ish haqi — hujjat biriktirilmaydi")}</div> : isCo ? <div className="empty">{v.order || v.sale || v.stock_doc ? t("Kompaniyaning o'z xarajati — quyidagi hujjatga bog'langan") : dir === 'in' ? t("Kompaniyaning boshqa kirimi — hujjat biriktirilmaydi") : t("Kompaniyaning o'z xarajati — hujjat biriktirilmaydi")}</div> : !v.counterparty ? <div className="empty">{t("Kontragentni tanlang — uning to'lanmagan hujjatlari chiqadi")}</div> : !docs.data ? <Loading error={docs.error} /> : (
          <div className="table-wrap">
            <table className="t">
              <thead><tr><th style={{ width: 40 }} /><th>{t('Hujjat')}</th><th>{t('Sana')}</th><th className="num">{t('Summa')}</th><th className="num">{t("To'langan")}</th><th className="num">{t("To'lanmagan")}</th>{!item && <th className="num" style={{ width: 170 }}>{t("Shu to'lovdan")}</th>}</tr></thead>
              <tbody>
                {docs.data.map((d) => {
                  const k = keyOf(d)
                  const on = (linked && linked.type === d.type && String(linked.id) === String(d.id)) || k in alloc
                  return (
                    <tr key={d.type + d.id} className={'clickable' + (on ? ' picked' : '')} onClick={() => editable && pick(d)}>
                      <td><input type={multiOk(d) ? 'checkbox' : 'radio'} readOnly checked={!!on} /></td>
                      <td className="bold">{t(d.label.split(' №')[0])} №{d.label.split('№')[1]}</td>
                      <td className="dt-cell">{dateTime(d.date, d.time || d.created_at)}</td>
                      <td className="num">{money(d.amount, d.currency)}</td>
                      <td className="num muted">{Number(d.paid) ? money(d.paid, d.currency) : '—'}</td>
                      <td className="num red bold">{money(d.debt, d.currency)}</td>
                      {!item && (
                        <td className="num" onClick={(e) => e.stopPropagation()}>
                          {k in alloc ? <NumInput className="cell num" value={alloc[k]} onChange={(e) => setAlloc((m) => ({ ...m, [k]: e.target.value }))} /> : ''}
                        </td>
                      )}
                    </tr>
                  )
                })}
                {!docs.data.length && <tr><td colSpan={7} className="empty">{t("To'lanmagan hujjatlar yo'q — to'lov avans sifatida yoziladi")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        {!item && docs.data?.some(multiOk) && (
          <div className="positions-add alloc-bar">
            <button type="button" className="btn small" disabled={!Number(v.amount)} onClick={autoAlloc}><Icon name="zap" size={16} />{t('Avtomatik taqsimlash')}</button>
            <span className="muted small">{t("eng eski hujjatdan boshlab, summa yetguncha")}</span>
            <span className="grow" />
            {Object.keys(alloc).length > 0 && <>
              <span>{t('Taqsimlandi')}: <b>{money(allocated, acc?.currency)}</b></span>
              <span className={rest < 0 ? 'red' : 'muted'}>{rest < 0 ? t("To'lov summasidan oshib ketdi") : `${t('Qoldi (avans)')}: ${money(rest, acc?.currency)}`}</span>
            </>}
          </div>
        )}
        {linkedDoc && acc && linkedDoc.currency !== acc.currency && (
          <div className="positions-add">
            <span>{t('Hujjat valyutasida ({c})', { c: curLabel(linkedDoc.currency) })}:</span>
            <NumInput step="any" style={{ width: 160 }} value={v.order_amount} placeholder={t('bo\'sh — kurs bo\'yicha')} onChange={(e) => set('order_amount', e.target.value)} />
          </div>
        )}
        {item && (item.order || item.sale) && !linkedDoc && (
          <div className="positions-add small">{t("Bog'langan")}: {item.order ? <Link to={`/orders/${item.order}`}>{t('Buyurtma')} №{item.order_number}</Link> : `${t('Sotuv')} №${item.sale_number}`}</div>
        )}
      </div>
      <div className="doc-comment">
        <textarea rows={3} value={v.description} placeholder={t('Asos / izoh')} onChange={(e) => set('description', e.target.value)} disabled={!editable} />
      </div>
    </DocPage>
  )
}

/* ------------------------------------------------------------ ko'chirish (Перемещение) */
function TransferForm({ onClose, onSaved }) {
  const accounts = useFetch('/finance/accounts/')
  const [v, setV] = useState({ from_account: '', to_account: '', amount: '', to_amount: '', date: todayISO(), description: '' })
  const [error, setError] = useState(null)
  const accs = (accounts.data || []).filter((a) => a.is_active)
  const src = accs.find((a) => String(a.id) === String(v.from_account))
  const dst = accs.find((a) => String(a.id) === String(v.to_account))
  const opts = accs.map((a) => ({ value: a.id, label: a.name, sub: a.balance === null ? '' : money(a.balance, a.currency) }))
  const submit = async () => {
    try { await api.post('/finance/transactions/transfer/', { ...v, to_amount: v.to_amount || undefined }); toast(t("Ko'chirildi")); onSaved() } catch (e) { setError(errorText(e)) }
  }
  return (
    <Modal title="Hisoblar orasida ko'chirish" onClose={onClose} dialog>
      {error && <div className="error">{error}</div>}
      <div className="form">
        <label className="field"><span>{t('Qaysi hisobdan')}</span><SearchSelect value={v.from_account} onChange={(id) => setV({ ...v, from_account: id })} options={opts} /></label>
        <label className="field"><span>{t('Qaysi hisobga')}</span><SearchSelect value={v.to_account} onChange={(id) => setV({ ...v, to_account: id })} options={opts.filter((o) => String(o.value) !== String(v.from_account))} /></label>
        <label className="field"><span>{t('Summa')}{src ? ` (${curLabel(src.currency)})` : ''}</span><NumInput step="any" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} /></label>
        {src && dst && src.currency !== dst.currency && (
          <label className="field"><span>{t('Kelgan summa')} ({curLabel(dst.currency)})</span><NumInput step="any" placeholder={t("bo'sh — kurs bo'yicha")} value={v.to_amount} onChange={(e) => setV({ ...v, to_amount: e.target.value })} /></label>
        )}
        <label className="field"><span>{t('Sana')}</span><DateTimeInput date={v.date} time={v.time} onChange={(date, time) => setV((x) => ({ ...x, date, time }))} /></label>
        <label className="field full"><span>{t('Izoh')}</span><input value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} /></label>
        <div className="full form-actions">
          <button className="btn ghost" onClick={onClose}>{t('Bekor')}</button>
          <button className="btn primary" disabled={!v.from_account || !v.to_account || !(Number(v.amount) > 0)} onClick={submit}><Icon name="check" size={16} /> {t("Ko'chirish")}</button>
        </div>
      </div>
    </Modal>
  )
}

/* ------------------------------------------------------------ ro'yxat */
// Kirim/Chiqim tugmasi: ro'yxat faqat tashqariga bosilganda yoki Esc bilan yopiladi (sichqoncha chiqib ketsa emas)
function DropBtn({ label, primary, items }) {
  return <DropMenu label={label} icon="plus" primary={primary} items={items} />
}

export default function Payments({ onChanged, title }) {
  const { user } = useAuth()
  const [stamp, setStamp] = useState(0)
  const [showFilter, setShowFilter] = useState(false)
  const empty = { date_from: '', date_to: '', account: '', direction: '', counterparty: '', search: '', category: '',
    number: '', cp_name: '', account_name: '', basis: '', purpose: '', in_min: '', in_max: '', out_min: '', out_max: '', kind: '', ordering: '' }
  const [f, setF] = useState(empty)
  const search = useDebounced(f.search)
  const q = useMemo(() => Object.fromEntries(Object.entries({ ...f, search }).filter(([, x]) => x !== '')), [f, search])
  const pg = useServerPager(JSON.stringify(q))
  const { data, error, loading } = useFetch('/finance/transactions/', { ...q, stamp, ...pg.params })
  const accounts = useFetch('/finance/accounts/', { stamp })
  const cps = useFetch(showFilter ? '/crm/counterparties/' : null, { is_active: true })
  const cats = useFetch(showFilter ? '/finance/categories/' : null)
  const [doc, setDoc] = useState(null)
  const [transfer, setTransfer] = useState(false)
  const [selected, setSelected] = useState([])
  const reload = () => { setStamp((s) => s + 1); onChanged?.() }
  // ustun sarlavhasi: ▲▼ saralash va filtr (serverda)
  const setK = (k) => (v) => setF((x) => ({ ...x, [k]: v }))
  const txt = (k) => ({ type: 'text', value: f[k], onChange: setK(k) })
  const range = (k) => ({ type: 'number', value: { min: f[`${k}_min`], max: f[`${k}_max`] }, onChange: (r) => setF((x) => ({ ...x, [`${k}_min`]: r.min || '', [`${k}_max`]: r.max || '' })) })
  const head = (label, sortKey, filter, className) => <ColHead label={label} sortKey={sortKey} ordering={f.ordering} onOrder={setK('ordering')} filter={filter} className={className} />
  const removeSel = async () => {
    if (!await confirmDialog(t("Tanlangan to'lovlar o'chirilsinmi?"))) return
    let n = 0
    for (const id of selected) { try { await api.delete(`/finance/transactions/${id}/`); n++ } catch (e) { toast(errorText(e), true) } }
    toast(t('Bajarildi: {n} ta', { n }))
    setSelected([])
    reload()
  }

  return (
    <>
      <div className="page-head">
        {title && <h1>{title}</h1>}
        {canCreate(user, 'finance.income') && <DropBtn primary label={t('Kirim')} items={[[t('Kirim orderi (kassa)'), () => setDoc({ direction: 'in', kind: 'cash' })], [t("Kiruvchi to'lov (bank)"), () => setDoc({ direction: 'in', kind: 'bank' })]]} />}
        {canCreate(user, 'finance.expense') && <DropBtn primary label={t('Chiqim')} items={[[t('Chiqim orderi (kassa)'), () => setDoc({ direction: 'out', kind: 'cash' })], [t("Chiquvchi to'lov (bank)"), () => setDoc({ direction: 'out', kind: 'bank' })]]} />}
        {canCreate(user, 'finance.transfer') && <button className="btn" onClick={() => setTransfer(true)}><Icon name="transfer" size={16} /> {t("Ko'chirish")}</button>}
        <button className={'btn' + (showFilter ? ' active' : '')} onClick={() => setShowFilter((x) => !x)}><Icon name="filter" size={15} /> {t('Filtr')}</button>
        <span className="grow" />
        <div className="psearch" style={{ maxWidth: 320, minWidth: 220 }}>
          <Icon name="search" size={16} className="psearch-ic" />
          <input placeholder={t('Izoh yoki kontragent')} value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
        </div>
      </div>
      {accounts.data && (
        <div className="stats stats-compact">
          {accounts.data.filter((a) => a.is_active).map((a) => <Stat key={a.id} label={a.name} value={money(a.balance, a.currency)} valueClass={Number(a.balance) < 0 ? 'red' : ''} />)}
        </div>
      )}
      {showFilter && (
        <div className="filter-panel card">
          <div className="filter-grid">
            <label>{t('Davr')}<PeriodField from={f.date_from || ''} to={f.date_to || ''} onChange={(p) => setF({ ...f, ...p })} clearable /></label>
            <label>{t('Yo\'nalish')}
              <select value={f.direction} onChange={(e) => setF({ ...f, direction: e.target.value })}><option value="">{t('hammasi')}</option><option value="in">{t('Kirim')}</option><option value="out">{t('Chiqim')}</option></select>
            </label>
            <label>{t('Hisob')}
              <select value={f.account} onChange={(e) => setF({ ...f, account: e.target.value })}><option value="">{t('hammasi')}</option>{(accounts.data || []).map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
            </label>
            <label>{t('Kontragent')}<SearchSelect value={f.counterparty} onChange={(id) => setF({ ...f, counterparty: id })} empty={t('hammasi')} options={(cps.data || []).map((c) => ({ value: c.id, label: c.name }))} /></label>
            <label>{t('Xarajat moddasi')}<SearchSelect value={f.category} onChange={(id) => setF({ ...f, category: id })} empty={t('hammasi')} options={(cats.data || []).map((c) => ({ value: c.id, label: c.name }))} /></label>
          </div>
          <div className="filter-actions"><span className="grow" /><button className="btn small" onClick={() => setF(empty)}>{t('Tozalash')}</button></div>
        </div>
      )}
      {!data ? <Loading error={error} /> : (
        <div className={'table-wrap' + (loading ? ' is-loading' : '')} aria-busy={loading}>
          <div className="table-toolbar">
            <b>{t('Hammasi')} {data.count}</b>
            {canDelete(user, 'finance.payments') && <BulkMenu count={selected.length} items={[{ label: t("O'chirish"), danger: true, onClick: removeSel }]} />}
          </div>
          <table className="t">
            <thead>
              <tr>
                <th style={{ width: 30 }}><SelectPage rows={data.results} selected={selected} setSelected={setSelected} /></th>
                {head(t('Hujjat turi'), 'kind', { type: 'select', value: f.direction, onChange: setK('direction'), options: [{ value: 'in', label: t('Kirim') }, { value: 'out', label: t('Chiqim') }] })}
                {head('№', 'number', txt('number'))}
                {head(t('Sana'), 'date', { type: 'date', value: { from: f.date_from, to: f.date_to }, onChange: (r) => setF((x) => ({ ...x, date_from: r.from || '', date_to: r.to || '' })) })}
                {head(t('Kontragent'), 'client__name', txt('cp_name'))}
                {head(t('Hisob'), 'account__name', { type: 'select', value: String(f.account || ''), onChange: setK('account'), options: (accounts.data || []).map((a) => ({ value: String(a.id), label: a.name })) })}
                {head(t('Kirim'), 'amount', range('in'), 'num')}{head(t('Chiqim'), 'amount', range('out'), 'num')}
                {head(t('Asos'), null, txt('basis'))}{head(t("To'lov maqsadi"), null, txt('purpose'))}
              </tr>
            </thead>
            <tbody>
              {data.results.map((x) => (
                <tr key={x.id} className="clickable" onClick={() => !x.pair && setDoc({ item: x })}>
                  <td onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={selected.includes(x.id)} onChange={() => setSelected((s) => (s.includes(x.id) ? s.filter((y) => y !== x.id) : [...s, x.id]))} /></td>
                  <td className="nowrap">{t(x.doc_type)}</td>
                  <td><span className="link-like">{String(x.number || '').padStart(5, '0')}</span></td>
                  <td className="dt-cell">{dateTime(x.date, x.time || x.created_at)}</td>
                  <td>{x.counterparty || (x.pair_account ? `→ ${x.pair_account}` : <span className="muted">{user.company?.name || '—'}</span>)}</td>
                  <td className="small nowrap">{x.account_name}</td>
                  <td className="num green">{x.direction === 'in' ? money(x.amount, x.currency) : ''}</td>
                  <td className="num red">{x.direction === 'out' ? money(x.amount, x.currency) : ''}</td>
                  <td className="small nowrap" onClick={(e) => e.stopPropagation()}>
                    {x.order ? <Link to={`/orders/${x.order}`}>{t('Buyurtma')} №{x.order_number}</Link>
                      : x.sale ? <Link to={`/sales?open=${x.sale}`}>{t('Sotuv')} №{x.sale_number}</Link>
                        : x.stock_doc ? <Link to={`/purchases/supplies?open=${x.stock_doc}`}>{t('Qabul qilish')} №{x.stock_doc_number}</Link> : <span className="muted">—</span>}
                  </td>
                  <td className="small muted ellipsis">{[x.category_name || (x.kind !== 'client_payment' && x.kind !== 'expense' ? t(x.kind_display) : ''), x.description].filter(Boolean).join(' · ')}</td>
                </tr>
              ))}
              {!data.results.length && <tr><td colSpan={10} className="empty">{t("To'lovlar yo'q")}</td></tr>}
            </tbody>
            <tfoot>
              <tr><td colSpan={6}>{t('Jami')}</td><td className="num green"><ReportMoney bag={data.in} /></td><td className="num red"><ReportMoney bag={data.out} /></td><td colSpan={2} /></tr>
            </tfoot>
          </table>
          {pg.bar(data.count)}
        </div>
      )}
      {doc && <PaymentDoc key={doc.item?.id || doc.direction + doc.kind} direction={doc.direction} accountKind={doc.kind} item={doc.item}
        onClose={() => setDoc(null)} onSaved={(close) => { reload(); if (close || !doc.item) setDoc(null) }} />}
      {transfer && <TransferForm onClose={() => setTransfer(false)} onSaved={() => { setTransfer(false); reload() }} />}
    </>
  )
}
