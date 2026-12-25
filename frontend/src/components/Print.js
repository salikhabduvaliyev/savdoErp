// Chop etish shakllari (MoySklad "Печать"): yuk xati (nakladnoy), tovar cheki — alohida oynada, brauzer orqali chop etiladi
import api from '../api'
import { money, price, qty, dateTime } from '../format'
import { t } from '../i18n'
import { toast } from './ui'
import { packShown } from './Units'

export const esc = (v) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))

const BASE_CSS = `
  * { box-sizing: border-box; } body { font-family: Arial, sans-serif; color: #111; margin: 24px; font-size: 13px; }
  h1 { font-size: 18px; margin: 0 0 4px; } .muted { color: #555; } .row { display: flex; justify-content: space-between; gap: 24px; margin: 12px 0; }
  table { width: 100%; border-collapse: collapse; margin-top: 12px; } th, td { border: 1px solid #333; padding: 5px 7px; }
  th { background: #f1f1f1; } .num { text-align: right; white-space: nowrap; } .tot td { font-weight: bold; }
  .sign { display: flex; justify-content: space-between; margin-top: 40px; } .sign div { width: 45%; border-top: 1px solid #333; padding-top: 4px; }
  @media print { body { margin: 10mm; } .noprint { display: none; } }
`

export function openPrint(title, body, css = BASE_CSS, autoPrint = true) {
  const w = window.open('', '_blank', 'width=900,height=1000')
  if (!w) { toast(t("Brauzer yangi oynani blokladi — manzil satridagi belgidan bu sayt uchun qalqib chiquvchi oynalarga ruxsat bering"), true); return }
  w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>${css}</style></head><body>
    <div class="noprint" style="margin-bottom:12px"><button onclick="window.print()">🖨 ${esc(t('Chop etish'))}</button></div>${body}</body></html>`)
  w.document.close()
  if (autoPrint) setTimeout(() => w.print(), 300)
}

async function company() {
  try { return (await api.get('/core/company/')).data } catch { return {} }
}

/** Yuk xati (nakladnoy) — sotuv uchun */
export async function printWaybill(s) {
  const c = await company()
  const rows = s.items.map(packShown).map((i, n) => `<tr><td>${n + 1}</td><td>${esc(i.name)}</td><td class="num">${qty(i.qty)}</td><td>${esc(t(i.unit || ''))}</td>
    <td class="num">${price(i.price, s.currency)}</td><td class="num">${Number(i.discount_pct) ? qty(i.discount_pct) + '%' : '—'}</td><td class="num">${money(i.amount, s.currency)}</td></tr>`).join('')
  openPrint(`${t('Yuk xati')} №${s.number}`, `
    <h1>${esc(t('Yuk xati (nakladnoy)'))} №${s.number} ${esc(t('dan'))} ${dateTime(s.date, s.time)}</h1>
    <div class="row">
      <div><b>${esc(t('Yetkazib beruvchi'))}:</b> ${esc(c.legal_name || c.name || '')}<br>${c.inn ? `${esc(t('STIR'))}: ${esc(c.inn)}<br>` : ''}${esc(c.address || '')}<br>${esc(c.phone || '')}</div>
      <div><b>${esc(t('Qabul qiluvchi'))}:</b> ${esc(s.client_name)}<br>${s.warehouse_name ? `${esc(t('Ombor'))}: ${esc(s.warehouse_name)}` : ''}</div>
    </div>
    <table><thead><tr><th>№</th><th>${esc(t('Nomi'))}</th><th>${esc(t('Miqdor'))}</th><th>${esc(t('Birlik'))}</th><th>${esc(t('Narx'))}</th><th>${esc(t('Chegirma'))}</th><th>${esc(t('Summa'))}</th></tr></thead>
    <tbody>${rows}</tbody>
    <tfoot>${Number(s.discount) ? `<tr><td colspan="6">${esc(t('Chegirma'))}</td><td class="num">− ${money(s.discount, s.currency)}</td></tr>` : ''}
      <tr class="tot"><td colspan="6">${esc(t('Jami'))}</td><td class="num">${money(s.total, s.currency)}</td></tr></tfoot></table>
    <p>${esc(t('Jami pozitsiyalar'))}: ${s.items.length}</p>
    <div class="sign"><div>${esc(t('Topshirdi'))}</div><div>${esc(t('Qabul qildi'))}</div></div>`)
}

/** Tovar cheki — tor (80 mm) chek */
export async function printReceipt(s) {
  const c = await company()
  const rows = s.items.map(packShown).map((i) => `<div class="it"><div>${esc(i.name)}</div><div class="r"><span>${qty(i.qty)} × ${price(i.price, s.currency)}</span><b>${money(i.amount, s.currency)}</b></div></div>`).join('')
  openPrint(`${t('Tovar cheki')} №${s.number}`, `
    <div class="c"><b>${esc(c.name || '')}</b><br>${esc(c.address || '')}<br>${esc(c.phone || '')}</div><hr>
    <div>${esc(t('Chek'))} №${s.number} · ${dateTime(s.date, s.time)}<br>${esc(t('Mijoz'))}: ${esc(s.client_name)}</div><hr>${rows}<hr>
    ${Number(s.discount) ? `<div class="r"><span>${esc(t('Chegirma'))}</span><b>− ${money(s.discount, s.currency)}</b></div>` : ''}
    <div class="r big"><span>${esc(t('Jami'))}</span><b>${money(s.total, s.currency)}</b></div>
    <div class="r"><span>${esc(t("To'langan"))}</span><span>${money(s.paid, s.currency)}</span></div><hr><div class="c">${esc(t('Xaridingiz uchun rahmat!'))}</div>`,
  `body{font-family:monospace;width:72mm;margin:4mm;font-size:12px} .c{text-align:center} .r{display:flex;justify-content:space-between;gap:8px}
   .it{margin:4px 0} .big{font-size:15px;margin-top:4px} hr{border:0;border-top:1px dashed #000} @media print{.noprint{display:none}}`)
}

/** Ombor hujjatlari (MoySklad "Печать"): inventarizatsiya dalolatnomasi, sanash varag'i, farqlar; boshqa hujjatlar — narx bilan / narxsiz */
export async function printStockDoc(doc, cfg, variant = 'full') {
  const c = await company()
  const num = String(doc.number ?? '').padStart(5, '0')
  const title = `${t(cfg.one)} №${num}`
  const when = dateTime(doc.date, doc.time || doc.created_at)
  const head = `<h1>${esc(title)} ${esc(t('dan'))} ${esc(when)}</h1>
    <div class="row"><div><b>${esc(c.legal_name || c.name || '')}</b>${c.inn ? `<br>${esc(t('STIR'))}: ${esc(c.inn)}` : ''}</div>
    <div>${doc.warehouse_name ? `<b>${esc(t('Ombor'))}:</b> ${esc(doc.warehouse_name)}` : ''}${doc.to_warehouse_name ? ` → ${esc(doc.to_warehouse_name)}` : ''}
    ${doc.counterparty_name ? `<br><b>${esc(t('Kontragent'))}:</b> ${esc(doc.counterparty_name)}` : ''}</div></div>`
  const items = doc.items || []
  let table = ''
  if (cfg.inventory) {
    const rows = items.map((i, n) => {
      const book = Number(i.book ?? i.stock ?? 0)
      const fact = Number(i.qty || 0)
      return { n: n + 1, name: i.name, unit: i.unit, book, fact, diff: fact - book, reserved: Number(i.reserved || 0) }
    }).filter((r) => variant !== 'diff' || r.diff !== 0)
    if (variant === 'count') {
      table = `<table><thead><tr><th>№</th><th>${esc(t('Nomi'))}</th><th>${esc(t('Birlik'))}</th><th>${esc(t('Hisobda'))}</th><th style="width:22%">${esc(t('Haqiqiy (sanalgan)'))}</th></tr></thead>
        <tbody>${rows.map((r) => `<tr><td>${r.n}</td><td>${esc(r.name)}</td><td>${esc(t(r.unit || ''))}</td><td class="num">${qty(r.book)}</td><td></td></tr>`).join('')}</tbody></table>`
    } else {
      table = `<table><thead><tr><th>№</th><th>${esc(t('Nomi'))}</th><th>${esc(t('Birlik'))}</th><th>${esc(t('Hisobda'))}</th><th>${esc(t('Rezervda'))}</th><th>${esc(t('Haqiqiy'))}</th><th>${esc(t('Farq'))}</th></tr></thead>
        <tbody>${rows.map((r) => `<tr><td>${r.n}</td><td>${esc(r.name)}</td><td>${esc(t(r.unit || ''))}</td><td class="num">${qty(r.book)}</td><td class="num">${r.reserved ? qty(r.reserved) : '—'}</td><td class="num">${qty(r.fact)}</td>
          <td class="num"><b>${r.diff > 0 ? '+' : ''}${qty(r.diff)}</b></td></tr>`).join('')}</tbody>
        <tfoot><tr class="tot"><td colspan="6">${esc(t('Kamomad / ortiqcha pozitsiyalar'))}</td>
          <td class="num">${rows.filter((r) => r.diff < 0).length} / ${rows.filter((r) => r.diff > 0).length}</td></tr></tfoot></table>`
    }
  } else {
    const withPrice = variant === 'full' && cfg.price
    let sum = 0
    table = `<table><thead><tr><th>№</th><th>${esc(t('Nomi'))}</th><th>${esc(t('Miqdor'))}</th><th>${esc(t('Birlik'))}</th>${withPrice ? `<th>${esc(t('Narx'))}</th><th>${esc(t('Summa'))}</th>` : ''}</tr></thead>
      <tbody>${items.map((i, n) => {
        const amount = Number(i.qty || 0) * Number(i.price || 0) * (1 - Number(i.discount_pct || 0) / 100)
        sum += amount
        return `<tr><td>${n + 1}</td><td>${esc(i.name)}</td><td class="num">${qty(i.qty)}</td><td>${esc(t(i.unit || ''))}</td>${withPrice ? `<td class="num">${price(i.price, doc.currency)}</td><td class="num">${money(amount, doc.currency)}</td>` : ''}</tr>`
      }).join('')}</tbody>
      ${withPrice ? `<tfoot><tr class="tot"><td colspan="5">${esc(t('Jami'))}</td><td class="num">${money(sum, doc.currency)}</td></tr></tfoot>` : ''}</table>`
  }
  const comment = doc.note ? `<p><b>${esc(t('Izoh'))}:</b> ${esc(doc.note)}</p>` : ''
  const sign = cfg.inventory
    ? `<div class="sign"><div>${esc(t('Komissiya raisi'))}</div><div>${esc(t("Moddiy javobgar shaxs"))}</div></div>`
    : `<div class="sign"><div>${esc(t('Topshirdi'))}</div><div>${esc(t('Qabul qildi'))}</div></div>`
  openPrint(title, `${head}${table}<p>${esc(t('Jami pozitsiyalar'))}: ${items.length}</p>${comment}${sign}`)
}
