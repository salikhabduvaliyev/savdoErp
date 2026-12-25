// Yuklab olish (hisobotlar) va Excel import/eksport (kontragent, tovar)
import { useRef, useState } from 'react'
import api, { errorText } from '../api'
import { date, dateTime, num, qty } from '../format'
import { t } from '../i18n'
import { DropMenu } from './Controls'
import { downloadFile } from './Download'
import Icon from './Icon'
import { esc, openPrint } from './Print'
import { Modal, toast } from './ui'

const FORMATS = [
  ['browser', 'Brauzerda ochish', 'view'],
  ['xlsx', 'Excel (.xlsx) formatida yuklab olish', 'download'],
  ['pdf', 'PDF formatida (chop etish → PDF sifatida saqlash)', 'print'],
  ['csv', 'CSV formatida yuklab olish', 'download'],
]

/** Format tanlash oynasi: onGo(format) — "browser" | "xlsx" | "pdf" | "csv" */
export function FormatDialog({ title, sub, disabled, onGo, onClose }) {
  const [fmt, setFmt] = useState('xlsx')
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { await onGo(fmt) } finally { setBusy(false) }
    onClose()
  }
  return (
    <Modal noGuard dialog title={title} onClose={onClose}>
      <p className="muted" style={{ marginTop: 0 }}>{sub}</p>
      <div className="export-opts">
        {FORMATS.map(([k, l, ic]) => (
          <label key={k} className={'export-opt' + (fmt === k ? ' on' : '')}>
            <input type="radio" name="fmt" checked={fmt === k} onChange={() => setFmt(k)} /><Icon name={ic} size={16} /> {t(l)}
          </label>
        ))}
      </div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={onClose}>{t('Bekor qilish')}</button>
        <button type="button" className="btn primary" disabled={busy || disabled} onClick={go}>{busy ? t('Tayyorlanmoqda…') : t('Yuklab olish')}</button>
      </div>
    </Modal>
  )
}

const NUMERIC = ['money', 'qty', 'pct', 'int']
function cell(v, kind) {
  if (v === null || v === undefined || v === '') return ''
  if (kind === 'money') return num(v, Number.isInteger(Number(v)) ? 0 : 2)
  if (kind === 'qty') return qty(v)
  if (kind === 'pct') return `${v}%`
  if (kind === 'date') return String(v).length > 10 ? dateTime(v.slice(0, 10), v.slice(11)) : date(v)
  return String(v)
}

/** Sahifadagi jadvalni yuklab olish tugmasi. build() → { title, name, info: [], columns: [[nom, tur]], rows, total }
 *  tur: text | money | qty | pct | int | date; qator — massiv yoki { cells, bold, indent }.
 *  Ekrandagi filtr, tartib va til bilan bir xil chiqishi uchun qatorlarni sahifaning o'zi beradi. */
export function ExportButton({ build, disabled }) {
  const [report, setReport] = useState(null)
  const go = async (fmt) => {
    const { title, name, info = [], columns, rows, total } = report
    if (fmt === 'xlsx' || fmt === 'csv') {
      await downloadFile('/core/export/', null, `${name}.${fmt}`, {
        fmt, name, title, info, rows, total, columns: columns.map(([label, kind]) => ({ label, kind: kind || 'text' })),
      })
      return
    }
    const tr = (r, cls = '') => {
      const cells = Array.isArray(r) ? r : r.cells
      return `<tr${cls || r.bold ? ' class="tot"' : ''}>${columns.map(([, k], i) => `<td${NUMERIC.includes(k) ? ' class="num"' : ''}${i === 0 && r.indent ? ' style="padding-left:28px"' : ''}>${esc(cell(cells[i], k))}</td>`).join('')}</tr>`
    }
    openPrint(title, `<h1>${esc(title)}</h1>${info.map((x) => `<div class="muted">${esc(x)}</div>`).join('')}
      <table><thead><tr>${columns.map(([l, k]) => `<th${NUMERIC.includes(k) ? ' class="num"' : ''}>${esc(l)}</th>`).join('')}</tr></thead>
      <tbody>${rows.map((r) => tr(r)).join('')}</tbody>${total ? `<tfoot>${tr(total, 'tot')}</tfoot>` : ''}</table>`, undefined, fmt === 'pdf')
  }
  return (
    <>
      <button type="button" className="btn" disabled={disabled} onClick={() => setReport(build())}><Icon name="download" size={16} /> {t('Yuklab olish')}</button>
      {report && <FormatDialog title={t('Yuklab olish')} sub={`${report.title} · ${t('{n} ta qator', { n: report.rows.length })}`}
        disabled={!report.rows.length} onGo={go} onClose={() => setReport(null)} />}
    </>
  )
}

/** Ma'lumotnoma uchun "Eksport" menyusi: url — "/crm/counterparties/", params — ro'yxat filtrlari */
export function ExportMenu({ url, params, name }) {
  const get = (fmt) => downloadFile(`${url}export_file/`, { ...params, fmt }, `${name}.${fmt}`)
  return <DropMenu align="right" label={t('Eksport')} icon="download" items={[
    [t('Excel (.xlsx)'), () => get('xlsx')],
    [t('CSV'), () => get('csv')],
  ]} />
}

/**
 * Ma'lumotnoma uchun "Import" (MoySklad "Импорт из Excel" kabi):
 * 1) fayl to'liq ochiladi — varaq, sarlavha qatori, hamma ustunlar namunaviy qatorlari bilan; har bir ustun ustida
 *    "qaysi maydonga" tanlovi (nomi tanilganlari avtomatik qo'yiladi, xohlagancha o'zgartiriladi);
 *    qidirish kaliti, "yangilarini qo'shish" / "mavjudlarini yangilash";
 * 2) tekshirish — nima qo'shiladi va nima o'zgaradi; 3) tasdiqlansa saqlanadi.
 */
export function ImportMenu({ url, name, canUpdate, canCreate = true, onDone }) {
  const input = useRef(null)
  const [file, setFile] = useState(null)
  const [insp, setInsp] = useState(null) // fayl ko'rinishi (import_inspect)
  const [o, setO] = useState(null) // { sheet, header_row, mapping: {maydon: ustun}, match, create, update }
  const [res, setRes] = useState(null) // tekshirish / saqlash natijasi
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)

  const form = (f, opts, extra = {}) => {
    const fd = new FormData()
    fd.append('file', f)
    fd.append('sheet', String(opts.sheet ?? 0))
    if (opts.header_row) fd.append('header_row', String(opts.header_row))
    fd.append('match', opts.match || 'auto')
    fd.append('create', opts.create === false ? '0' : '1')
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v))
    return fd
  }
  const inspect = async (f, opts) => {
    setBusy(true); setErr(null)
    try {
      const { data } = await api.post(`${url}import_inspect/`, form(f, opts))
      const mapping = Object.fromEntries(data.columns.filter((c) => c.field).map((c) => [c.field, c.index]))
      setInsp(data)
      setO({ match: 'auto', create: canCreate, update: !!canUpdate, ...opts, sheet: data.sheet, header_row: data.header_row, mapping })
      return true
    } catch (e) { setErr(errorText(e)); return false } finally { setBusy(false) }
  }
  const run = async (commit) => {
    setBusy(true); setErr(null)
    try {
      const { data } = await api.post(`${url}import_file/`, form(file, o, {
        mapping: JSON.stringify(o.mapping), update: o.update ? '1' : '0', ...(commit ? { commit: '1' } : {}),
      }))
      setRes(data)
      if (commit) { toast(t('Import qilindi')); onDone() }
    } catch (e) { setErr(errorText(e)) } finally { setBusy(false) }
  }
  const pick = async (f) => {
    if (input.current) input.current.value = '' // shu faylni tuzatib qayta tanlash mumkin bo'lsin
    if (!f) return
    setFile(f); setRes(null); setInsp(null); setO(null)
    if (!await inspect(f, { sheet: 0 })) { setFile(null); toast(t("Faylni o'qib bo'lmadi"), true) }
  }
  const close = () => { if (!busy) { setFile(null); setInsp(null); setO(null); setRes(null); setErr(null) } }

  // moslash: bitta maydon — bitta ustun
  const fieldOf = (idx) => Object.keys(o?.mapping || {}).find((k) => o.mapping[k] === idx) || ''
  const assign = (idx, key) => setO((s) => {
    const m = Object.fromEntries(Object.entries(s.mapping).filter(([k, v]) => v !== idx && k !== key))
    if (key) m[key] = idx
    return { ...s, mapping: m }
  })
  const fields = insp?.fields || []
  const used = new Set(Object.keys(o?.mapping || {}))
  const missing = o?.create === false ? [] : fields.filter((f) => f.required && !used.has(f.key))
  const matchLabel = (insp?.match_keys || []).find(([k]) => k === o?.match)?.[1]
  const matchMissing = o && o.match !== 'auto' && !used.has(o.match)
  const canCheck = insp && used.size > 0 && !missing.length && !matchMissing && (o.create || o.update)
  const changes = res ? res.create + res.update : 0
  const step = res ? 'check' : 'map'

  return (
    <>
      <DropMenu align="right" label={t('Import')} icon="upload" items={[
        [t("Excel'dan import (.xlsx, .csv)"), () => input.current?.click()],
        [t('Shablonni yuklab olish'), () => downloadFile(`${url}import_template/`, null, `shablon-${name}.xlsx`)],
      ]} />
      <input ref={input} type="file" accept=".xlsx,.xlsm,.csv" hidden onChange={(e) => pick(e.target.files[0])} />
      {file && insp && o && (
        <Modal noGuard dialog wide title={res?.saved ? t('Import natijasi') : step === 'map' ? t('Import: ustunlarni moslash') : t('Import: tekshirish')} onClose={close}>
          <div className="imp-wrap" data-nodirty>
            <div className="imp-file"><Icon name="upload" size={16} /> <b>{file.name}</b>
              <span className="muted"> · {t('{n} ta qator', { n: insp.total })}</span>
              {step === 'map' && <span className="imp-steps muted small">{t('1. Moslash')} → <span className="muted">{t('2. Tekshirish')}</span></span>}
            </div>
            {err && <div className="error" role="alert">{err}</div>}

            {step === 'map' && <>
              <div className="imp-opts">
                {insp.sheets.length > 1 && (
                  <label>{t('Varaq')}
                    <select value={o.sheet} disabled={busy} onChange={(e) => inspect(file, { ...o, sheet: Number(e.target.value), header_row: null })}>
                      {insp.sheets.map((n, i) => <option key={i} value={i}>{n}</option>)}
                    </select>
                  </label>
                )}
                <label>{t('Sarlavha qatori')}
                  <input type="number" min="1" value={o.header_row} disabled={busy} style={{ width: 80 }}
                    onChange={(e) => setO((s) => ({ ...s, header_row: e.target.value }))}
                    onBlur={(e) => Number(e.target.value) !== insp.header_row && Number(e.target.value) > 0 && inspect(file, { ...o, header_row: Number(e.target.value) })} />
                </label>
                <label>{t('Qidirish')}
                  <select value={o.match} onChange={(e) => setO((s) => ({ ...s, match: e.target.value }))}>
                    {insp.match_keys.map(([k, l]) => <option key={k} value={k}>{t(l)}</option>)}
                  </select>
                </label>
                <span className="imp-checks">
                  {canCreate && <label className="check"><input type="checkbox" checked={o.create} onChange={(e) => setO((s) => ({ ...s, create: e.target.checked }))} /> {t("Yangilarini qo'shish")}</label>}
                  {canUpdate && <label className="check"><input type="checkbox" checked={o.update} onChange={(e) => setO((s) => ({ ...s, update: e.target.checked }))} /> {t('Mavjudlarini yangilash')}</label>}
                </span>
              </div>
              <p className="small muted" style={{ margin: '0 0 8px' }}>{t("Har bir ustun ustida u qaysi maydonga yozilishini tanlang. Tanlanmagan ustunlar o'qilmaydi. Bo'sh katak mavjud qiymatni o'chirmaydi.")}</p>
              <div className="table-wrap imp-grid">
                <table className="t compact">
                  <thead>
                    <tr className="imp-map-row">
                      <th className="imp-rn" />
                      {insp.columns.map((c) => {
                        const k = fieldOf(c.index)
                        const f = fields.find((x) => x.key === k)
                        return (
                          <th key={c.index} className={k ? 'on' : ''}>
                            <select value={k} aria-label={t('{c}-ustun maydoni', { c: c.header || c.index + 1 })} title={f?.hint || ''}
                              onChange={(e) => assign(c.index, e.target.value)}>
                              <option value="">{t("— o'tkazib yuborish —")}</option>
                              {fields.map((x) => <option key={x.key} value={x.key}>{t(x.header)}{x.required ? ' *' : ''}{used.has(x.key) && x.key !== k ? ' ✓' : ''}</option>)}
                            </select>
                          </th>
                        )
                      })}
                    </tr>
                    <tr className="imp-head-row">
                      <th className="imp-rn">{insp.header_row}</th>
                      {insp.columns.map((c) => <th key={c.index} className={fieldOf(c.index) ? 'on' : ''}>{c.header || <span className="muted">{t('{n}-ustun', { n: c.index + 1 })}</span>}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {insp.preview.map((r) => (
                      <tr key={r.row}>
                        <td className="imp-rn muted">{r.row}</td>
                        {r.cells.map((v, i) => <td key={i} className={fieldOf(i) ? 'on' : 'off'}>{v}</td>)}
                      </tr>
                    ))}
                    {!insp.preview.length && <tr><td colSpan={insp.columns.length + 1} className="empty">{t("Sarlavhadan keyin qator yo'q")}</td></tr>}
                  </tbody>
                </table>
              </div>
              {insp.total > insp.preview.length && <p className="small muted" style={{ margin: '6px 0 0' }}>{t('Birinchi {n} ta qator ko\'rsatildi, jami {m} ta', { n: insp.preview.length, m: insp.total })}</p>}
              <div className="imp-status small" aria-live="polite">
                <span>{t('Moslangan ustunlar')}: <b>{used.size}</b> / {insp.columns.length}</span>
                {missing.length > 0 && <span className="red">{t('Majburiy maydon uchun ustun tanlang')}: {missing.map((f) => t(f.header)).join(', ')}</span>}
                {matchMissing && <span className="red">{t('Qidirish «{f}» bo\'yicha — shu maydon uchun ustun tanlang', { f: t(matchLabel || '') })}</span>}
                {!o.create && !o.update && <span className="red">{t("«Yangilarini qo'shish» yoki «Mavjudlarini yangilash»dan kamida bittasini belgilang")}</span>}
              </div>
            </>}

            {step === 'check' && (
              <div aria-live="polite">
                <div className="imp-sum">
                  <span className="imp-n green"><b>{res.create}</b> {res.saved ? t("qo'shildi") : t("qo'shiladi")}</span>
                  <span className="imp-n"><b>{res.update}</b> {res.saved ? t('yangilandi') : t('yangilanadi')}</span>
                  <span className="imp-n muted"><b>{res.same + res.skip}</b> {t("o'zgarmaydi")}</span>
                  {res.new_skip > 0 && <span className="imp-n muted"><b>{res.new_skip}</b> {t("yangi — qo'shilmaydi")}</span>}
                  {res.errors_count > 0 && <span className="imp-n red"><b>{res.errors_count}</b> {t('xato qator')}</span>}
                </div>
                {res.mapped?.length > 0 && <p className="small muted" style={{ marginTop: 0 }}>{t("O'qilgan maydonlar")}: {res.mapped.map((h) => t(h)).join(', ')}</p>}
                {res.errors_count > 0 && <>
                  <p className="red" style={{ margin: '10px 0 0' }}>{res.saved ? t('Bu qatorlar saqlanmadi:') : t("Bu qatorlar saqlanmaydi — faylda tuzatib, qayta yuklash mumkin:")}</p>
                  <ul className="doc-import-err">{res.errors.map((e) => <li key={e}>{e}</li>)}
                    {res.errors_count > res.errors.length && <li>{t('… yana {n} ta', { n: res.errors_count - res.errors.length })}</li>}</ul>
                </>}
                {res.rows.length > 0 && (
                  <div className="table-wrap imp-rows">
                    <table className="t compact">
                      <thead><tr><th>{t('Qator')}</th><th>{t('Nomi')}</th><th>{t("Nima o'zgaradi")}</th></tr></thead>
                      <tbody>
                        {res.rows.map((r) => (
                          <tr key={r.row}>
                            <td className="muted">{r.row}</td><td className="bold">{r.name}</td>
                            <td className="small">{r.action === 'create' ? <span className="green">{t('yangi')}</span>
                              : r.changes.map(([h, a, b]) => <div key={h}>{t(h)}: <span className="muted">{a || '—'}</span> → <b>{b || '—'}</b></div>)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {changes > res.rows.length && <p className="small muted" style={{ padding: '0 12px' }}>{t('… yana {n} ta', { n: changes - res.rows.length })}</p>}
                  </div>
                )}
                {!res.saved && !changes && <p className="muted">{t("Saqlanadigan o'zgarish yo'q")}</p>}
              </div>
            )}

            <div className="form-actions">
              {res?.saved ? <button type="button" className="btn primary" onClick={close}>{t('Yopish')}</button>
                : step === 'map' ? <>
                  <button type="button" className="btn" disabled={busy} onClick={close}>{t('Bekor qilish')}</button>
                  <button type="button" className="btn primary" disabled={busy || !canCheck} onClick={() => run(false)}>
                    {busy ? t('Tekshirilmoqda…') : <>{t('Tekshirish')} <Icon name="chevron-right" size={15} /></>}</button>
                </> : <>
                  <button type="button" className="btn" disabled={busy} onClick={() => { setRes(null); setErr(null) }}><Icon name="back" size={15} /> {t('Moslashga qaytish')}</button>
                  <button type="button" className="btn primary" disabled={busy || !changes} onClick={() => run(true)}>
                    {busy ? t('Bajarilmoqda…') : t('Import qilish ({n})', { n: changes })}</button>
                </>}
            </div>
          </div>
        </Modal>
      )}
    </>
  )
}
