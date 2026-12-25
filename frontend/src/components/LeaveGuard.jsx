// Saqlanmagan o'zgarishlar himoyasi (MoySklad: "Сохранить изменения?").
// Har bir to'liq sahifa / modal forma ro'yxatga yoziladi. Foydalanuvchi birinchi marta tegganda
// formadagi qiymatlar (input, textarea, select, tanlov maydonlari) eslab qolinadi; chiqishda
// (Yopish/Bekor/Orqaga, Esc, brauzer orqaga, menyu havolasi, sahifani yopish) farq bo'lsa so'raladi:
// Saqlash · Saqlamasdan chiqish · Qolish.
import { createElement, useCallback, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { t } from '../i18n'

const stack = [] // ochiq formalar, oxirgisi — eng ustidagi

/** Formadagi qiymatlar "rasmi" — ikki holatni solishtirish uchun */
function snapshot(el) {
  const parts = []
  el.querySelectorAll('input, textarea, select, .ss').forEach((n) => {
    if (n.closest('[data-nodirty], .psearch')) return
    if (n.classList.contains('ss')) { parts.push(n.classList.contains('open') ? '' : (n.querySelector('.ss-btn, .mp-chips')?.textContent ?? n.textContent)); return }
    if (n.closest('.ss')) return // tanlov maydonidagi qidiruv
    if (n.tagName === 'INPUT') {
      if (['search', 'button', 'submit', 'file', 'hidden'].includes(n.type)) return
      parts.push(n.type === 'checkbox' || n.type === 'radio' ? (n.checked ? '1' : '0') : n.value)
    } else parts.push(n.value)
  })
  return parts.length + '\u0001' + parts.join('\u0001')
}

const dirtyOf = (g) => (g.dirtyFn
  ? !!g.el?.isConnected && g.dirtyFn()          // aniq holatli qoralama (useDraftGuard)
  : g.base !== null && g.el.isConnected && snapshot(g.el) !== g.base)

/** Formaning "Saqlash" tugmasi (asboblar paneli yoki forma oxiri) */
const SAVE_RE = () => new RegExp('^\\s*(' + [t('Saqlash'), 'Saqlash', 'Сохранить'].join('|') + ')\\s*$', 'i')
function saveButton(el) {
  const named = [...el.querySelectorAll('button')].filter((b) => SAVE_RE().test(b.textContent || ''))
  return named.find((b) => !b.disabled) || named[0]
    || el.querySelector('.doc-toolbar .btn.primary, .doc-bar .btn.primary, .form-actions .btn.primary, .form-actions button[type=submit], button[type=submit]')
}

/** To'ldirilmagan majburiy maydonlar nomi (yulduzchali DocField / Field) */
function missingFields(el) {
  const out = []
  el.querySelectorAll('.doc-field').forEach((f) => {
    const lab = f.querySelector(':scope > label')
    if (!lab?.querySelector('.req')) return
    const box = f.querySelector('.doc-field-input')
    const ph = box?.querySelector('.ss-btn .ss-ph')
    const inp = box?.querySelector('input:not([type=checkbox]):not([type=radio]), select, textarea')
    if (ph || (!box?.querySelector('.ss-btn') && inp && !String(inp.value).trim()) || (inp && inp.inputMode === 'decimal' && !(Number(String(inp.value).replace(/\s/g, '')) > 0))) out.push(lab.textContent.replace('*', '').trim())
  })
  return out
}

/* ---------- so'rov oynasi */
function Ask({ canSave, missing = [], done }) {
  const saveRef = useRef(null)
  const stayRef = useRef(null)
  useEffect(() => {
    (canSave ? saveRef : stayRef).current?.focus()
    const h = (e) => { if (e.key === 'Escape') { e.stopPropagation(); e.preventDefault(); done('stay') } }
    window.addEventListener('keydown', h, true)
    return () => window.removeEventListener('keydown', h, true)
  }, [canSave, done])
  return (
    <div className="modal-back confirm-back" onMouseDown={(e) => e.target === e.currentTarget && done('stay')}>
      <div className="modal confirm-box leave-box" role="alertdialog" aria-modal="true" aria-labelledby="leave-title" aria-describedby="leave-text">
        <h3 id="leave-title">{t("O'zgarishlar saqlanmagan")}</h3>
        <p id="leave-text" className="muted">{t("Kiritgan ma'lumotlaringiz hali saqlanmagan. Ular bilan nima qilamiz?")}</p>
        {!canSave && <p className="small warn-text">{missing.length
          ? t("Hozir saqlab bo'lmaydi — to'ldirilmagan: {f}. Qolib to'ldiring yoki saqlamasdan chiqing.", { f: missing.join(', ') })
          : t("Hozir saqlab bo'lmaydi — majburiy maydonlar to'ldirilmagan. Qolib to'ldiring yoki saqlamasdan chiqing.")}</p>}
        <div className="form-actions">
          <button type="button" ref={stayRef} className="btn" onClick={() => done('stay')}>{t('Qolish')}</button>
          <button type="button" className="btn danger-ghost" onClick={() => done('discard')}>{t('Saqlamasdan chiqish')}</button>
          <button type="button" ref={saveRef} className="btn primary" disabled={!canSave} onClick={() => done('save')}>{t('Saqlash')}</button>
        </div>
      </div>
    </div>
  )
}

let asking = null
function ask(canSave, missing) {
  if (asking) return asking
  asking = new Promise((resolve) => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const root = createRoot(host)
    const done = (v) => { root.unmount(); host.remove(); asking = null; resolve(v) }
    root.render(<Ask canSave={canSave} missing={missing} done={done} />)
  })
  return asking
}

/** Saqlash tugmasini bosib natijani kutadi: true — saqlandi */
function saveAndWait(g) {
  const btn = saveButton(g.el)
  if (!btn || btn.disabled) return Promise.resolve(false)
  return new Promise((resolve) => {
    let started = false
    const fin = (ok) => {
      clearTimeout(idle); clearTimeout(limit)
      window.removeEventListener('erp:saving', onStart); window.removeEventListener('erp:saved', onOk); window.removeEventListener('erp:save-failed', onBad)
      resolve(ok)
    }
    const onStart = () => { started = true }
    const onOk = () => fin(true)
    const onBad = () => fin(false)
    window.addEventListener('erp:saving', onStart)
    window.addEventListener('erp:saved', onOk)
    window.addEventListener('erp:save-failed', onBad)
    const idle = setTimeout(() => { if (!started) fin(false) }, 1500) // tekshiruvdan o'tmadi — so'rov ketmadi
    const limit = setTimeout(() => fin(false), 30000)
    btn.click()
  })
}

/** Chiqish mumkinmi? (kerak bo'lsa so'raydi va saqlaydi) */
async function mayLeave(g) {
  if (!dirtyOf(g)) return true
  if (g.saveFn) { // qoralama: saqlash funksiyasi bevosita chaqiriladi (bo'lim yopiq bo'lsa ham)
    const ans = await ask(true, [])
    if (ans === 'discard') { g.discardFn?.(); return true }
    if (ans === 'save') { try { await g.saveFn(); return true } catch { return false } }
    return false
  }
  const btn = saveButton(g.el)
  const canSave = !!btn && !btn.disabled
  const ans = await ask(canSave, canSave ? [] : missingFields(g.el))
  if (ans === 'discard') { g.base = null; return true }
  if (ans === 'save') {
    const ok = await saveAndWait(g)
    if (ok) g.base = null
    return ok
  }
  return false
}

/* ---------- global: menyu havolalari, sahifani yopish */
const CLOSE_WORDS = () => new Set(['Yopish', 'Bekor', 'Bekor qilish', 'Orqaga'].map((w) => t(w)))
let bypass = false
if (typeof document !== 'undefined') {
  document.addEventListener('click', async (e) => {
    if (bypass || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    // havola yoki sahifadagi bo'lim/yorliq almashtirish (forma tashqarisida)
    const a = e.target.closest?.('a[href], .tabs button, .settings-nav button, [role=tab]')
    if (!a || a.target === '_blank' || a.hasAttribute('download')) return
    const g = [...stack].reverse().find((x) => dirtyOf(x) && !x.el.contains(a))
    if (!g) return
    e.preventDefault(); e.stopPropagation()
    if (await mayLeave(g)) { bypass = true; try { a.click() } finally { bypass = false } }
  }, true)
  window.addEventListener('beforeunload', (e) => {
    if (stack.some(dirtyOf)) { e.preventDefault(); e.returnValue = '' }
  })
}

/**
 * Forma konteyneriga ulanadi. Qaytaradi: [ref, guardedClose].
 * guardedClose() — o'zgarish bo'lsa so'rab, keyin onClose'ni chaqiradi.
 * Konteyner ichidagi Yopish/Bekor/Orqaga tugmalari ham avtomatik himoyalanadi.
 */
export function useLeaveGuard(onClose, off = false) {
  const ref = useRef(null)
  const closeRef = useRef(onClose)
  useEffect(() => { closeRef.current = onClose }, [onClose])
  const [g] = useState(() => ({ el: null, base: null, saving: false }))

  useEffect(() => {
    const el = ref.current
    if (!el || off) return undefined // noGuard: ro'yxat, tanlash, xabar oynalari — so'ralmaydi
    g.el = el
    stack.push(g)
    const start = () => { if (g.base === null) g.base = snapshot(el) }
    // saqlash tugmasi bosildi — muvaffaqiyatli bo'lsa yangi holat asos bo'ladi
    const onClick = async (e) => {
      const b = e.target.closest?.('button')
      if (!b || !el.contains(b) || bypass) return
      const words = CLOSE_WORDS()
      const label = (b.textContent || '').trim()
      const aria = b.getAttribute('aria-label') || ''
      const isClose = words.has(label) || (!label && words.has(aria))
      if (!isClose) {
        // saqlash: nomi "Saqlash…/O'tkazish" yoki formadagi submit tugma
        const submit = (b.getAttribute('type') || (b.form ? 'submit' : 'button')) === 'submit'
        if (b === saveButton(el) || submit || /saqla|сохран|o'tkaz|провест/i.test(label)) g.saving = true
        return
      }
      if (!closeRef.current) return // sahifa ichidagi forma: "Bekor" — qoralamani tashlash, chiqish emas
      if (!dirtyOf(g)) return
      e.preventDefault(); e.stopPropagation()
      if (await mayLeave(g)) closeRef.current?.()
    }
    const onSaved = () => { if (g.saving) { g.saving = false; setTimeout(() => { if (g.base !== null) g.base = snapshot(el) }, 400) } }
    const onFailed = () => { g.saving = false }
    el.addEventListener('pointerdown', start, true)
    el.addEventListener('keydown', start, true)
    el.addEventListener('click', onClick, true)
    window.addEventListener('erp:saved', onSaved)
    window.addEventListener('erp:save-failed', onFailed)
    return () => {
      const i = stack.indexOf(g)
      if (i >= 0) stack.splice(i, 1)
      el.removeEventListener('pointerdown', start, true)
      el.removeEventListener('keydown', start, true)
      el.removeEventListener('click', onClick, true)
      window.removeEventListener('erp:saved', onSaved)
      window.removeEventListener('erp:save-failed', onFailed)
    }
  }, [g, off])

  const guardedClose = async () => { if (off || await mayLeave(g)) closeRef.current?.() }
  const isDirty = () => !off && dirtyOf(g)
  return [ref, guardedClose, isDirty]
}

/** Sahifa ichidagi forma uchun himoya qobig'i (to'liq sahifa/modal bo'lmagan joylar).
 *  as — teg (div, form); onClose berilsa Yopish/Bekor tugmalari ham so'raydi. */
export function GuardBox({ as = 'div', onClose, children, ...rest }) {
  const [ref] = useLeaveGuard(onClose)
  return createElement(as, { ref, ...rest }, children)
}

/** Holatda saqlanadigan qoralama uchun himoya (masalan buyurtma smetasi): konteyner ichidagi
 *  yorliqlar o'rtasida o'tish erkin, qoralama saqlanib turadi; sahifadan chiqishda so'raladi.
 *  dirty — boolean, save — async (xato bo'lsa throw), discard — qoralamani tashlash. */
export function useDraftGuard(dirty, save, discard) {
  const [g] = useState(() => ({ el: null, base: null, saving: false }))
  useEffect(() => { g.dirtyFn = () => dirty; g.saveFn = save; g.discardFn = discard })
  // callback ref: konteyner keyinroq (yuklangandan so'ng) paydo bo'lsa ham ulanadi
  return useCallback((el) => {
    const i = stack.indexOf(g)
    if (i >= 0) stack.splice(i, 1)
    g.el = el
    if (el) stack.push(g)
  }, [g])
}
