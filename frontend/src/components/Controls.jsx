// Umumiy boshqaruv elementlari: qidiruvli tanlash, sahifalash, ommaviy amallar menyusi
import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { t } from '../i18n'
import Icon from './Icon'
import { DateInput } from './Inputs'
import { PERIODS, periodKind, periodRange } from '../format'

const FOCUSABLE = 'input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
/** el'dan keyingi (back — oldingi) ko'rinib turgan maydonga o'tish; ochiq oyna bo'lsa — faqat uning ichida */
export function focusNext(el, back = false) {
  if (!el) return
  const scope = el.closest('.modal, .fullpage') || document
  const all = [...scope.querySelectorAll(FOCUSABLE)].filter((x) => x === el || (x.offsetParent !== null && x.tabIndex >= 0))
  const i = all.indexOf(el)
  const next = all[i + (back ? -1 : 1)]
  ;(next || el).focus()
  if (next?.select && next.tagName === 'INPUT') next.select()
}

const norm = (s) => String(s ?? '').toLowerCase().replace(/[ʻʼ‘’`']/g, "'")

/**
 * Qidiruvli tanlash (MoySklad uslubi): <SearchSelect value onChange options=[{value,label,sub}] placeholder empty />
 * `empty` — bo'sh qiymat matni (masalan "— hammasi —"); berilmasa bo'sh qiymat tanlanmaydi.
 */
export function SearchSelect({ value, onChange, options, placeholder, empty, disabled, className = '', onCreate, createLabel }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const box = useRef(null)
  const input = useRef(null)
  const selected = options.find((o) => String(o.value) === String(value ?? ''))

  const list = useMemo(() => {
    const n = norm(q.trim())
    const rows = n ? options.filter((o) => norm(o.label).includes(n) || norm(o.sub).includes(n)) : options
    return rows.slice(0, 300)
  }, [q, options])
  const all = empty !== undefined ? [{ value: '', label: empty, isEmpty: true }, ...list] : list

  useEffect(() => {
    if (!open) return undefined
    const h = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false) }
    document.addEventListener('mousedown', h)
    setTimeout(() => input.current?.focus(), 0)
    return () => document.removeEventListener('mousedown', h)
  }, [open])

  const btn = useRef(null)
  // tanlangach kursor maydonning o'zida qoladi (Tab bilan keyingisiga o'tiladi — MoySklad)
  const close = (move = 0) => {
    setOpen(false); setQ('')
    setTimeout(() => { if (move) focusNext(btn.current, move < 0); else btn.current?.focus() }, 0)
  }
  const pick = (o, move = 0) => { onChange(o.value, o); close(move) }
  const openWith = (text = '') => {
    if (disabled) return
    setQ(text)
    const i = all.findIndex((o) => String(o.value) === String(value ?? ''))
    setActive(text ? 0 : Math.max(0, i))
    setOpen(true)
  }
  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive((a) => Math.min(a + 1, all.length - 1)) }
    if (e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)) }
    if (e.key === 'Enter') {
      e.preventDefault()
      if (all[active] && !(all[active].isEmpty && q.trim() && onCreate)) pick(all[active])
      else if (onCreate && q.trim()) { onCreate(q.trim()); close() } // topilmadi — yaratish oynasi
    }
    if (e.key === 'Tab') {
      // Tab: yozilgan bo'lsa belgilangani tanlanadi, keyin keyingi maydonga o'tiladi
      e.preventDefault()
      if (q.trim() && all[active] && !all[active].isEmpty) pick(all[active], e.shiftKey ? -1 : 1)
      else close(e.shiftKey ? -1 : 1)
    }
    if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); close() }
  }
  // yopiq maydonda yozishni boshlasa — qidiruv shu harf bilan ochiladi
  const onBtnKey = (e) => {
    if (open || e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openWith() } else if (e.key.length === 1) { e.preventDefault(); openWith(e.key) }
  }

  return (
    <div className={'ss ' + className + (disabled ? ' disabled' : '') + (open ? ' open' : '')} ref={box}>
      <button type="button" ref={btn} className="ss-btn" onClick={() => (open ? close() : openWith())} onKeyDown={onBtnKey} disabled={disabled}>
        <span className={selected ? 'ss-val' : 'ss-ph'}>{selected ? selected.label : (value ? String(value) : (empty ?? placeholder ?? t('— tanlang —')))}</span>
        <Icon name="chevron-down" size={16} />
      </button>
      {open && (
        <div className="ss-pop">
          <div className="ss-search">
            <Icon name="search" size={15} />
            <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setActive(0) }} onKeyDown={onKey} placeholder={t('Qidirish…')} />
          </div>
          <div className="ss-list">
            {all.map((o, i) => (
              <button type="button" key={String(o.value) + i} className={'ss-item' + (i === active ? ' active' : '') + (String(o.value) === String(value ?? '') ? ' sel' : '') + (o.isEmpty ? ' muted' : '')}
                onMouseEnter={() => setActive(i)} onClick={() => pick(o)}>
                <span>{o.label}</span>{o.sub && <small>{o.sub}</small>}
              </button>
            ))}
            {!list.length && <div className="ss-empty">{t('Topilmadi')}</div>}
          </div>
          {onCreate && (
            <button type="button" className="ss-create" onClick={() => { onCreate(q.trim()); setOpen(false); setQ('') }}>
              <Icon name="plus" size={15} /> {q.trim() ? t('«{q}» — yangi yaratish', { q: q.trim() }) : (createLabel || t('Yangi yaratish'))}
            </button>
          )}
        </div>
      )}
    </div>
  )
}

const PAGE_KEY = 'erp.pageSize'
const readSize = (d) => { try { return Number(localStorage.getItem(PAGE_KEY)) || d } catch { return d } }

function PagerBar({ total, page: p, size, setPage, setSize }) {
  if (!total) return null
  const pages = Math.max(1, Math.ceil(total / size))
  return (
    <div className="pager">
      <span className="pager-sizes">
        {[25, 50, 100].map((n) => <button key={n} className={n === size ? 'active' : ''} onClick={() => setSize(n)}>{n}</button>)}
      </span>
      <span className="grow" />
      <button className="icon-act" disabled={p === 0} onClick={() => setPage(0)} title={t('Birinchi')}>«</button>
      <button className="icon-act" disabled={p === 0} onClick={() => setPage(p - 1)} title={t('Oldingi')}><Icon name="chevron" size={15} /></button>
      <span>{p * size + 1}–{Math.min(total, (p + 1) * size)} / {total}</span>
      <button className="icon-act" disabled={p >= pages - 1} onClick={() => setPage(p + 1)} title={t('Keyingi')}><Icon name="chevron-right" size={15} /></button>
      <button className="icon-act" disabled={p >= pages - 1} onClick={() => setPage(pages - 1)} title={t('Oxirgi')}>»</button>
    </div>
  )
}

/** Qiymat yozib bo'linguncha kutadi (qidiruvda har harfga so'rov ketmasin) */
export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms)
    return () => clearTimeout(id)
  }, [value, ms])
  return v
}

/** Serverdan sahifalab olinadigan ro'yxat: const pg = useServerPager(filtr kaliti) → so'rovga ...pg.params, pastda pg.bar(data?.count).
 *  stamp (qayta yuklash belgisi) kalitga kirmaydi — saqlashdan keyin shu sahifada qolinadi. */
export function useServerPager(resetKey, size0 = 50) {
  const [page, setPage] = useState(0)
  const [size, setSizeState] = useState(() => readSize(size0))
  const setSize = (n) => { setSizeState(n); setPage(0); try { localStorage.setItem(PAGE_KEY, String(n)) } catch { /* ignore */ } }
  const [prevKey, setPrevKey] = useState(resetKey)
  const changed = prevKey !== resetKey
  if (changed) { setPrevKey(resetKey); setPage(0) }
  const p = changed ? 0 : page
  return {
    params: { page: p + 1, page_size: size },
    bar: (total) => {
      const last = Math.max(0, Math.ceil((total || 0) / size) - 1) // oxirgi sahifadagi yozuvlar o'chirilgan bo'lsa server oxirgisini beradi
      return <PagerBar total={total || 0} page={Math.min(p, last)} size={size} setPage={setPage} setSize={setSize} />
    },
  }
}

/** Sarlavhadagi belgi: ko'rinib turgan sahifadagi qatorlarni tanlash / bekor qilish */
export function SelectPage({ rows, selected, setSelected }) {
  const ids = rows.map((r) => r.id)
  const all = ids.length > 0 && ids.every((id) => selected.includes(id))
  return <input type="checkbox" checked={all} title={t('Shu sahifadagi hammasi')} aria-label={t('Shu sahifadagi hammasi')}
    onChange={() => setSelected((s) => (all ? s.filter((id) => !ids.includes(id)) : [...new Set([...s, ...ids])]))} />
}

/** Sahifalash (MoySklad: 1–50 / 345, 25 · 50 · 100): const { rows, pager } = usePager(data, 50, resetKey) */
export function usePager(items, size0 = 50, resetKey) {
  const [page, setPage] = useState(0)
  const [size, setSizeState] = useState(() => readSize(size0))
  const setSize = (n) => { setSizeState(n); setPage(0); try { localStorage.setItem(PAGE_KEY, String(n)) } catch { /* ignore */ } }
  const total = items?.length || 0
  const pages = Math.max(1, Math.ceil(total / size))
  const [prevKey, setPrevKey] = useState(resetKey)
  if (prevKey !== resetKey) { setPrevKey(resetKey); setPage(0) }
  const p = Math.min(page, pages - 1)
  const rows = (items || []).slice(p * size, p * size + size)
  const pager = <PagerBar total={total} page={p} size={size} setPage={setPage} setSize={setSize} />
  return { rows, pager, page: p, size }
}

/** "O'zgartirish ▾" — tanlanganlar uchun amallar menyusi. items: [{label, onClick, danger, sub: [{label,onClick}]}] */
export function BulkMenu({ count, items, label }) {
  const [open, setOpen] = useState(false)
  const [sub, setSub] = useState(null)
  const box = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    const h = (e) => { if (box.current && !box.current.contains(e.target)) { setOpen(false); setSub(null) } }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [open])
  return (
    <div className="bulk" ref={box}>
      <span className="bulk-count">{count}</span>
      <button className="btn small" disabled={!count} onClick={() => setOpen((o) => !o)}>{label || t("O'zgartirish")} <Icon name="chevron-down" size={14} /></button>
      {open && (
        <div className="bulk-menu">
          {items.map((it, i) => (it.divider ? <hr key={i} /> : (
            <div key={i} className="bulk-row" onMouseEnter={() => setSub(it.sub ? i : null)}>
              <button className={'bulk-item' + (it.danger ? ' danger' : '')} disabled={it.disabled}
                onClick={() => { if (it.sub) { setSub(i); return } setOpen(false); it.onClick() }}>
                {it.label}{it.sub && <Icon name="chevron-right" size={14} />}
              </button>
              {it.sub && sub === i && (
                <div className="bulk-menu bulk-sub">
                  {it.sub.map((s, j) => <button key={j} className="bulk-item" onClick={() => { setOpen(false); setSub(null); s.onClick() }}>{s.label}</button>)}
                </div>
              )}
            </div>
          )))}
        </div>
      )}
    </div>
  )
}

/** Tugma + ochiladigan menyu (MoySklad "Создать документ ▾", "Печать ▾", "Импорт ▾").
 *  items: [[label, onClick, disabled?], ...] — false/null elementlar tashlab yuboriladi */
export function DropMenu({ label, icon, items, align = 'left', primary }) {
  const [pos, setPos] = useState(null) // ochiq bo'lsa — tugma joyi
  const ref = useRef(null)
  const btn = useRef(null)
  const menu = useRef(null)
  const open = !!pos
  const close = (focus) => { setPos(null); if (focus) btn.current?.focus() }
  useEffect(() => {
    if (!open) return undefined
    const h = (e) => { if (!ref.current?.contains(e.target) && !menu.current?.contains(e.target)) setPos(null) }
    const off = () => setPos(null) // aylantirilsa yoki oyna o'lchami o'zgarsa — yopiladi (tugmadan ajralib qolmasin)
    const key = (e) => { if (e.key === 'Escape') { e.stopPropagation(); close(true) } }
    document.addEventListener('mousedown', h)
    document.addEventListener('keydown', key, true)
    window.addEventListener('scroll', off, true)
    window.addEventListener('resize', off)
    menu.current?.querySelector('.bulk-item:not(:disabled)')?.focus()
    return () => {
      document.removeEventListener('mousedown', h)
      document.removeEventListener('keydown', key, true)
      window.removeEventListener('scroll', off, true)
      window.removeEventListener('resize', off)
    }
  }, [open])
  const list = items.filter(Boolean)
  const toggle = () => {
    if (open) { close(); return }
    const r = btn.current.getBoundingClientRect()
    setPos({ top: r.bottom + 4, left: r.left, right: window.innerWidth - r.right })
  }
  // ro'yxat sahifa ustida chiziladi — jadval yoki karta ramkasi ichida qirqilmaydi
  return (
    <div className="bulk" ref={ref}>
      <button type="button" ref={btn} className={'btn' + (primary ? ' primary' : '')} onClick={toggle} disabled={!list.length} aria-haspopup="menu" aria-expanded={open}>
        {icon && <Icon name={icon} size={16} />} {label} <Icon name="chevron-down" size={14} />
      </button>
      {open && createPortal(
        <div ref={menu} className="bulk-menu fixed" role="menu"
          style={{ top: pos.top, ...(align === 'right' ? { right: pos.right, left: 'auto' } : { left: pos.left }) }}
          onKeyDown={(e) => {
            if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
            e.preventDefault()
            const bs = [...menu.current.querySelectorAll('.bulk-item:not(:disabled)')]
            const i = bs.indexOf(document.activeElement)
            bs[(i + (e.key === 'ArrowDown' ? 1 : bs.length - 1)) % bs.length]?.focus()
          }}>
          {list.map(([l, fn, dis]) => <button type="button" role="menuitem" key={l} className="bulk-item" disabled={dis} onClick={() => { close(); fn() }}>{l}</button>)}
        </div>,
        document.body,
      )}
    </div>
  )
}

/** Bir nechta qiymat tanlash (qidiruvli): value — [id], options — [[id, label, sub?, hidden?]]
 *  hidden — ro'yxatda taklif qilinmaydi, lekin oldin tanlangan bo'lsa nomi bilan ko'rinadi.
 *  Oyna tanlangandan keyin ochiq turadi — ketma-ket bir nechtasini belgilash mumkin.
 *  single — faqat bittasi tanlanadi va oyna yopiladi; warn — tanlanmagani ajralib turadi. */
export function ChipPicker({ value = [], options = [], onChange, placeholder = t("+ qo'shish"), disabled, label: name, single, warn }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const box = useRef(null)
  const btn = useRef(null)
  const input = useRef(null)
  const pop = useRef(null)
  const listId = useId()
  const sel = (Array.isArray(value) ? value : []).map(String)
  const label = (id) => options.find(([v]) => String(v) === String(id))?.[1] || '…'
  const n = norm(q.trim())
  const list = options.filter(([v, l, sub, hidden]) => (!hidden || sel.includes(String(v))) && (!n || norm(l).includes(n) || norm(sub).includes(n)))
  const cur = Math.min(active, list.length - 1)

  useEffect(() => {
    if (!open) return undefined
    const h = (e) => { if (box.current && !box.current.contains(e.target)) { setOpen(false); setQ('') } }
    document.addEventListener('mousedown', h)
    document.addEventListener('focusin', h)
    const id = setTimeout(() => { input.current?.focus({ preventScroll: true }); pop.current?.scrollIntoView({ block: 'nearest' }) }, 0)
    return () => { clearTimeout(id); document.removeEventListener('mousedown', h); document.removeEventListener('focusin', h) }
  }, [open])
  useEffect(() => {
    if (open) pop.current?.querySelector('.ss-item.active')?.scrollIntoView({ block: 'nearest' })
  }, [open, cur])

  const emit = (ids) => onChange(ids.map(Number))
  const close = () => { setOpen(false); setQ(''); btn.current?.focus() }
  const toggle = (id) => {
    const k = String(id)
    if (single) { emit([k]); close(); return }
    emit(sel.includes(k) ? sel.filter((x) => x !== k) : [...sel, k])
    if (q) { setQ(''); setActive(0) } // keyingisini darhol qidirish mumkin
    input.current?.focus({ preventScroll: true })
  }
  const onKey = (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive(Math.min(cur + 1, list.length - 1)) }
    if (e.key === 'ArrowUp') { e.preventDefault(); setActive(Math.max(cur - 1, 0)) }
    if (e.key === 'Enter') { e.preventDefault(); if (list[cur]) toggle(list[cur][0]) }
  }

  return (
    <div className={'ss mp' + (open ? ' open' : '') + (disabled ? ' disabled' : '') + (single ? ' single' : '') + (warn && !sel.length ? ' warn' : '')} ref={box}
      onKeyDown={(e) => { if (open && e.key === 'Escape') { e.stopPropagation(); e.nativeEvent.stopImmediatePropagation(); close() } }}>
      <div className="mp-box">
        <button type="button" ref={btn} className="mp-btn" disabled={disabled} aria-haspopup="listbox" aria-expanded={open}
          aria-label={[name, sel.length ? sel.map(label).join(', ') : placeholder].filter(Boolean).join(': ')}
          onClick={() => { if (open) { close() } else { setActive(0); setOpen(true) } }} />
        {sel.length ? sel.map((id) => (
          <span key={id} className="mp-chip" title={label(id)}>
            <span>{label(id)}</span>
            {!disabled && !single && <button type="button" title={t('Olib tashlash')} aria-label={`${t('Olib tashlash')}: ${label(id)}`}
              onClick={() => { emit(sel.filter((x) => x !== id)); if (!open) btn.current?.focus() }}><Icon name="close" size={13} /></button>}
          </span>
        )) : <span className="ss-ph">{placeholder}</span>}
        <span className="mp-arrow"><Icon name="chevron-down" size={16} /></span>
      </div>
      {open && (
        <div className="ss-pop" ref={pop}>
          <div className="ss-search">
            <Icon name="search" size={15} />
            <input ref={input} value={q} onChange={(e) => { setQ(e.target.value); setActive(0) }} onKeyDown={onKey} placeholder={t('Qidirish…')}
              role="combobox" aria-expanded="true" aria-controls={listId} aria-label={t('Qidirish…')}
              aria-activedescendant={list[cur] ? `${listId}-${list[cur][0]}` : undefined} />
          </div>
          <div className="ss-list" id={listId} role="listbox" aria-label={name} aria-multiselectable={!single}>
            {list.map(([v, l, sub], k) => {
              const on = sel.includes(String(v))
              return (
                <button type="button" key={v} id={`${listId}-${v}`} role="option" aria-selected={on} tabIndex={-1}
                  className={'ss-item mp-item' + (k === cur ? ' active' : '') + (on ? ' on' : '')}
                  onMouseMove={() => k !== cur && setActive(k)} onClick={() => toggle(v)}>
                  <span className="sp-mark">{on && <Icon name="check" size={12} strokeWidth={3} />}</span>
                  <span className="mp-name">{l}{sub && <small>{sub}</small>}</span>
                </button>
              )
            })}
            {!list.length && <div className="ss-empty">{q ? t('Topilmadi') : t("Ro'yxat bo'sh")}</div>}
          </div>
          {!single && <div className="mp-foot">
            <span className="small muted">{t('Tanlandi')}: <b>{sel.length}</b></span>
            <span className="grow" />
            {sel.length > 0 && <button type="button" className="btn small ghost" onClick={() => { emit([]); input.current?.focus({ preventScroll: true }) }}>{t('Tozalash')}</button>}
            <button type="button" className="btn small primary" onClick={close}><Icon name="check" size={16} />{t('Tayyor')}</button>
          </div>}
        </div>
      )}
    </div>
  )
}

/** Davr: ikki sana va tez tanlash ("Shu oy", "O'tgan oy" ...) — hamma filtrlarda bir xil.
 *  onChange({ date_from, date_to }); tanlangan tez davr tugmada ko'rinadi. */
export function PeriodField({ from = '', to = '', onChange, label = t('Davr'), clearable = false }) {
  const kind = periodKind(from, to)
  const items = PERIODS.map(([k, l]) => [`${k === kind ? '✓ ' : ''}${t(l)}`, () => onChange(periodRange(k))])
  if (clearable && (from || to)) items.push([t('Davrsiz (hammasi)'), () => onChange({ date_from: '', date_to: '' })])
  return (
    <div className="period-field" role="group" aria-label={label}>
      <DateInput value={from} onChange={(e) => onChange({ date_from: e.target.value, date_to: to })} title={t('dan')} />
      <span className="period-dash" aria-hidden="true">—</span>
      <DateInput value={to} onChange={(e) => onChange({ date_from: from, date_to: e.target.value })} title={t('gacha')} />
      <DropMenu label={kind ? t(PERIODS.find(([k]) => k === kind)[1]) : t('Tez tanlash')} icon="calendar" items={items} align="right" />
    </div>
  )
}

/** Ustun sarlavhasi (MoySklad kabi): ▲▼ saralash va ⏷ filtr.
 * ordering — '-date' / 'date' / ''; onOrder(next).
 * filter — { type: 'number' | 'select' | 'date', value, onChange, options? } ('text' — ko'rsatilmaydi):
 *   select: value — satr; number: { min, max }; date: { from, to }. */
export function ColHead({ label, sortKey, ordering = '', onOrder, filter: filter0, className = '', style, rowSpan }) {
  // matn bo'yicha qidirish sarlavhada ko'rsatilmaydi (foydalanuvchi talabi): faqat saralash va ro'yxat/oraliq/sana filtrlari
  const filter = filter0?.type === 'text' ? null : filter0
  const [open, setOpen] = useState(null) // ochiq bo'lsa — joylashuvi {left, top, right}
  const ref = useRef(null)
  const pop = useRef(null)
  useEffect(() => {
    if (!open) return undefined
    // jadval gorizontal aylanadi (overflow) — popover portalda; sana kalendari ham portalda (.dpop)
    const h = (e) => !ref.current?.contains(e.target) && !pop.current?.contains(e.target) && !e.target.closest?.('.dpop') && setOpen(null)
    const close = () => setOpen(null)
    const onScroll = (e) => !pop.current?.contains(e.target) && setOpen(null)
    window.addEventListener('resize', close)
    window.addEventListener('scroll', onScroll, true)
    const k = (e) => e.key === 'Escape' && setOpen(null)
    document.addEventListener('mousedown', h)
    document.addEventListener('keydown', k)
    return () => { document.removeEventListener('mousedown', h); document.removeEventListener('keydown', k); window.removeEventListener('resize', close); window.removeEventListener('scroll', onScroll, true) }
  }, [open])
  const toggleOpen = (e) => {
    if (open) return setOpen(null)
    const r = e.currentTarget.getBoundingClientRect()
    const left = Math.max(8, Math.min(r.left - 8, window.innerWidth - 228))
    setOpen({ left, top: r.bottom + 6 })
  }
  const dir = ordering === sortKey ? 1 : ordering === `-${sortKey}` ? -1 : 0
  const cycle = () => onOrder(dir === 0 ? sortKey : dir === 1 ? `-${sortKey}` : '')
  const v = filter?.value
  const on = filter && (filter.type === 'number' ? !!(v?.min || v?.max) : filter.type === 'date' ? !!(v?.from || v?.to) : !!v)
  const sortLabel = dir === 1 ? t("o'sish bo'yicha") : dir === -1 ? t("kamayish bo'yicha") : t('saralanmagan')
  return (
    <th className={className} style={style} rowSpan={rowSpan} aria-sort={dir === 1 ? 'ascending' : dir === -1 ? 'descending' : undefined}>
      <span className="colhead" ref={ref}>
        {sortKey ? (
          <button type="button" className="colhead-sort" onClick={cycle} title={`${label}: ${sortLabel}`}>
            {label}
            <span className={'colhead-arrows' + (dir ? ' on' : '')} aria-hidden="true"><i className={dir === 1 ? 'on' : ''}>▲</i><i className={dir === -1 ? 'on' : ''}>▼</i></span>
          </button>
        ) : <span>{label}</span>}
        {filter && (
          <button type="button" className={'colhead-filter' + (on ? ' on' : '')} onClick={toggleOpen}
            aria-label={t('{c} bo\'yicha filtr', { c: label })} aria-expanded={!!open} title={t('Filtr')}>
            <Icon name="filter" size={12} />
          </button>
        )}
        {open && filter && createPortal(
          // ixcham: jadvalning kamroq qismini to'sadi; natija darhol (yozilganda) ko'rinadi, Enter yoki tashqariga bosish — yopadi
          <div className="colhead-pop" ref={pop} style={{ left: open.left, top: open.top }} onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.key === 'Enter' && setOpen(null)}>
            {filter.type === 'text' && (
              <input autoFocus placeholder={`${label}: ${t('qidirish')}`} value={v || ''} onChange={(e) => filter.onChange(e.target.value)} />
            )}
            {filter.type === 'select' && (
              <select autoFocus value={v || ''} onChange={(e) => { filter.onChange(e.target.value); setOpen(null) }}>
                <option value="">{t('hammasi')}</option>
                {(filter.options || []).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </select>
            )}
            {filter.type === 'number' && (
              <div className="colhead-range">
                <input autoFocus inputMode="decimal" placeholder={t('dan')} value={v?.min || ''} onChange={(e) => filter.onChange({ ...v, min: e.target.value })} />
                <span>—</span>
                <input inputMode="decimal" placeholder={t('gacha')} value={v?.max || ''} onChange={(e) => filter.onChange({ ...v, max: e.target.value })} />
              </div>
            )}
            {filter.type === 'date' && (
              <div className="colhead-range">
                <DateInput value={v?.from || ''} onChange={(e) => filter.onChange({ ...v, from: e.target.value })} />
                <span>—</span>
                <DateInput value={v?.to || ''} onChange={(e) => filter.onChange({ ...v, to: e.target.value })} />
              </div>
            )}
            {on && (
              <div className="colhead-pop-actions">
                <button type="button" className="link-btn small" onClick={() => { filter.onChange(filter.type === 'number' || filter.type === 'date' ? {} : ''); setOpen(null) }}>{t('Tozalash')}</button>
              </div>
            )}
          </div>, document.body,
        )}
      </span>
    </th>
  )
}

/** Brauzerda saralanadigan/filtrlanadigan jadval (hamma qator bir yo'la keladigan ro'yxatlar uchun).
 * cols: { key: { get: (row) => qiymat, type: 'text' | 'number' | 'select' | 'date', options? } }
 * const tb = useLocalTable(rows, cols); tb.rows — natija; tb.head('qty', t('Qoldiq'), 'num') — <th> sarlavha */
export function useLocalTable(rows, cols, initialOrdering = '') {
  const [ordering, setOrdering] = useState(initialOrdering)
  const [flt, setFlt] = useState({})
  const out = useMemo(() => {
    let r = rows || []
    for (const [k, v] of Object.entries(flt)) {
      const c = cols[k]
      if (!c || v === '' || v === undefined) continue
      if (c.type === 'number') {
        const lo = v.min === '' || v.min === undefined ? null : Number(String(v.min).replace(',', '.'))
        const hi = v.max === '' || v.max === undefined ? null : Number(String(v.max).replace(',', '.'))
        if (lo === null && hi === null) continue
        r = r.filter((x) => { const n = Number(c.get(x) || 0); return (lo === null || n >= lo) && (hi === null || n <= hi) })
      } else if (c.type === 'date') {
        if (!v.from && !v.to) continue
        r = r.filter((x) => { const d = String(c.get(x) || '').slice(0, 10); return (!v.from || d >= v.from) && (!v.to || d <= v.to) })
      } else if (c.type === 'select') {
        r = r.filter((x) => String(c.get(x) ?? '') === String(v))
      } else {
        const q = String(v).toLowerCase()
        r = r.filter((x) => String(c.get(x) ?? '').toLowerCase().includes(q))
      }
    }
    const key = ordering.replace(/^-/, '')
    if (key && cols[key]) {
      const dir = ordering.startsWith('-') ? -1 : 1
      const num = cols[key].type === 'number'
      r = [...r].sort((a, b) => {
        const x = cols[key].get(a), y = cols[key].get(b)
        if (num) return (Number(x || 0) - Number(y || 0)) * dir
        return String(x ?? '').localeCompare(String(y ?? ''), undefined, { numeric: true }) * dir
      })
    }
    return r
  }, [rows, cols, flt, ordering])
  const active = Object.values(flt).some((v) => (v && typeof v === 'object' ? Object.values(v).some(Boolean) : !!v))
  const head = (key, label, className, rowSpan) => {
    const c = cols[key]
    return (
      <ColHead key={key} label={label} className={className} rowSpan={rowSpan} sortKey={c ? key : null} ordering={ordering} onOrder={setOrdering}
        filter={c && { type: c.type || 'text', options: c.options, value: flt[key], onChange: (v) => setFlt((s) => ({ ...s, [key]: v })) }} />
    )
  }
  return { rows: out, head, active, clear: () => setFlt({}) }
}
