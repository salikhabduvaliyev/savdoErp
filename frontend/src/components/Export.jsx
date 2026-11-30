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
    <Modal dialog title={title} onClose={onClose}>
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

/** Ma'lumotnoma uchun "Import" menyusi: fayl avval tekshiriladi, natija ko'rsatiladi, tasdiqlansa saqlanadi */
export function ImportMenu({ url, name, canUpdate, onDone }) {
  const input = useRef(null)
  const [file, setFile] = useState(null)
  const [res, setRes] = useState(null)
  const [update, setUpdate] = useState(true)
  const [busy, setBusy] = useState(false)
  const send = async (f, opts = {}) => {
    const fd = new FormData()
    fd.append('file', f)
    fd.append('update', (opts.update ?? update) ? '1' : '0')
    if (opts.commit) fd.append('commit', '1')
    setBusy(true)
    try {
      const { data } = await api.post(`${url}import_file/`, fd)
      setRes(data)
      if (opts.commit) { toast(t('Import qilindi')); onDone() }
      return true
    } catch (e) { toast(errorText(e), true); return false } finally { setBusy(false) }
  }
  const pick = async (f) => {
    if (input.current) input.current.value = '' // shu faylni tuzatib qayta tanlash mumkin bo'lsin
    if (!f) return
    setFile(f)
    setRes(null)
    setUpdate(true)
    if (!await send(f, { update: true })) setFile(null)
  }
  const toggleUpdate = async (on) => { setUpdate(on); if (!await send(file, { update: on })) setUpdate(!on) }
  const close = () => { if (!busy) { setFile(null); setRes(null) } }
  const changes = res ? res.create + res.update : 0
  return (
    <>
      <DropMenu align="right" label={t('Import')} icon="upload" items={[
        [t("Excel'dan import (.xlsx, .csv)"), () => input.current?.click()],
        [t('Shablonni yuklab olish'), () => downloadFile(`${url}import_template/`, null, `shablon-${name}.xlsx`)],
      ]} />
      <input ref={input} type="file" accept=".xlsx,.xlsm,.csv" hidden onChange={(e) => pick(e.target.files[0])} />
      {file && (
        <Modal dialog wide title={res?.saved ? t('Import natijasi') : t('Import: tekshirish')} onClose={close}>
          <p style={{ marginTop: 0 }}><b>{file.name}</b></p>
          {!res ? <p className="muted" role="status">{t('Fayl tekshirilmoqda…')}</p> : (
            <div aria-live="polite">
              <div className="imp-sum">
                <span className="imp-n green"><b>{res.create}</b> {res.saved ? t("qo'shildi") : t("qo'shiladi")}</span>
                <span className="imp-n"><b>{res.update}</b> {res.saved ? t('yangilandi') : t('yangilanadi')}</span>
                <span className="imp-n muted"><b>{res.same + res.skip}</b> {t("o'zgarmaydi")}</span>
                {res.errors_count > 0 && <span className="imp-n red"><b>{res.errors_count}</b> {t('xato qator')}</span>}
              </div>
              {!res.saved && canUpdate && (
                <label className="check"><input type="checkbox" checked={update} disabled={busy}
                  onChange={(e) => toggleUpdate(e.target.checked)} /> {t('Mavjud yozuvlarni fayldagi qiymatlar bilan yangilash')}</label>
              )}
              {res.unknown.length > 0 && <p className="small amber">{t("Tanilmagan ustunlar o'qilmaydi")}: {res.unknown.join(', ')}</p>}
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
            {res?.saved ? <button type="button" className="btn primary" onClick={close}>{t('Yopish')}</button> : <>
              <button type="button" className="btn" disabled={busy} onClick={close}>{t('Bekor qilish')}</button>
              <button type="button" className="btn primary" disabled={busy || !changes} onClick={() => send(file, { commit: true })}>
                {busy ? t('Bajarilmoqda…') : t('Import qilish ({n})', { n: changes })}</button>
            </>}
          </div>
        </Modal>
      )}
    </>
  )
}
