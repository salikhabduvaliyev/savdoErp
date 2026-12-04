import { useEffect, useRef, useState } from 'react'

/** ru-RU raqam ajratgichi (bo'linmas probel) → oddiy probel */
const NBSP = new RegExp('[' + String.fromCharCode(160, 8239) + ']', 'g')
export const spaced = (s) => s.replace(NBSP, ' ')

const reduced = () => typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

/** Ichidagi .rv elementlar ekranga chiqqanda .in oladi (bir marta). Yangi qo'shilganlarni ham kuzatadi. */
export function useReveal(ref, deps = []) {
  useEffect(() => {
    const root = ref.current
    if (!root) return undefined
    const items = [...root.querySelectorAll('.rv:not(.in)')]
    if (reduced() || !('IntersectionObserver' in window)) {
      items.forEach((el) => el.classList.add('in'))
      return undefined
    }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) }
      })
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 })
    items.forEach((el) => io.observe(el))
    return () => io.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
}

/** Raqam ekranga chiqqanda 0 dan sanab boradi: <Count to={482} suffix=" mln" /> */
export function Count({ to, decimals = 0, prefix = '', suffix = '', ms = 1200 }) {
  const ref = useRef(null)
  const [v, setV] = useState(reduced() ? to : 0)
  useEffect(() => {
    if (reduced()) return undefined
    const el = ref.current
    let raf = 0
    const run = () => {
      const t0 = performance.now()
      const tick = (now) => {
        const p = Math.min(1, (now - t0) / ms)
        setV(to * (1 - Math.pow(1 - p, 3)))
        if (p < 1) raf = requestAnimationFrame(tick)
      }
      raf = requestAnimationFrame(tick)
    }
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { run(); io.disconnect() } })
    io.observe(el)
    return () => { io.disconnect(); cancelAnimationFrame(raf) }
  }, [to, ms])
  const txt = spaced(v.toLocaleString('ru-RU', { minimumFractionDigits: decimals, maximumFractionDigits: decimals }))
  return <span ref={ref}>{prefix}{txt}{suffix}</span>
}

/** Sahifa sarlavhasi (brauzer tabi) */
export function useTitle(title) {
  useEffect(() => {
    const old = document.title
    document.title = title
    return () => { document.title = old }
  }, [title])
}
