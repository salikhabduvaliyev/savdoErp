import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { can, useAuth } from '../../auth'
import { SearchSelect } from '../../components/Controls'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle } from '../../components/DocEditor'
import Icon, { IconBtn } from '../../components/Icon'
import { DateInput, NumInput } from '../../components/Inputs'
import { Loading, toast, useFetch } from '../../components/ui'
import { qty, todayISO } from '../../format'
import { t as tr } from '../../i18n'

/* Qo'lda topshiriq (T-1, T-2 …): buyurtmasiz, faqat ishlab chiqarish maydonlari (ПВХ, ТЕРМО …) */
export default function ManualTaskForm({ item, onClose, onSaved }) {
  const { user } = useAuth()
  const showClient = can(user, 'counterparties')
  const clients = useFetch(showClient ? '/crm/counterparties/' : null, { is_active: true })
  const [files, setFiles] = useState([])   // yangi topshiriqda — saqlangach yuklanadi
  const input = useRef(null)
  const cf = useFetch('/core/custom-fields/', { entity: 'order' })
  const [v, setV] = useState({ date: item?.date || todayISO(), time: item?.time || undefined, plan_date: item?.plan_date || '', note: item?.note || '', client: item?.client || '' })
  const [vals, setVals] = useState(() => Object.fromEntries((item?.items || []).filter((i) => i.field_key).map((i) => [i.field_key, cleanNum(i.qty)])))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (!cf.data) return <DocPage onClose={onClose} toolbar={<button className="btn" onClick={onClose}>{tr('Yopish')}</button>}><Loading error={cf.error} /></DocPage>
  const fields = (cf.data.results || cf.data).filter((f) => f.production)
  const total = fields.reduce((a, f) => a + Number(vals[f.key] || 0), 0)
  const save = async () => {
    setBusy(true)
    setError(null)
    const body = { ...v, plan_date: v.plan_date || null, client: v.client || null, fields: Object.fromEntries(fields.map((f) => [f.key, vals[f.key] || 0])) }
    let data
    try {
      ({ data } = item ? await api.patch(`/production/orders/${item.id}/manual/`, body) : await api.post('/production/orders/manual/', body))
    } catch (e) { setError(errorText(e)); setBusy(false); return }
    for (const f of files) {   // topshiriq saqlandi — fayl xatosi uni qayta yaratmasin
      const fd = new FormData()
      fd.append('file', f)
      await api.post(`/production/orders/${data.id}/files/`, fd).catch((e) => toast(`${f.name}: ${errorText(e)}`, true))
    }
    onSaved(data)
  }
  return (
    <DocPage onClose={onClose} toolbar={<>
      <button className="btn primary" disabled={busy || !(total > 0)} onClick={save}><Icon name="save" size={16} /> {busy ? tr('Saqlanmoqda…') : tr('Saqlash')}</button>
      <button className="btn" onClick={onClose}>{tr('Yopish')}</button>
    </>}>
      <DocTitle label="Topshiriq" number={item?.code} date={v.date} time={v.time} onDate={(d, tm) => setV({ ...v, date: d, time: tm })} />
      {error && <div className="error">{error}</div>}
      <div className="doc-grid">
        <div><DocField label="Tayyor bo'lish sanasi"><DateInput value={v.plan_date} onChange={(e) => setV({ ...v, plan_date: e.target.value })} /></DocField></div>
        <div>{showClient && (
          <DocField label="Mijoz (ixtiyoriy)">
            <SearchSelect value={v.client} onChange={(c) => setV({ ...v, client: c })} placeholder={tr('— tanlanmagan —')} empty={tr('— tanlanmagan —')}
              options={(clients.data?.results || clients.data || []).map((c) => ({ value: c.id, label: c.name, sub: c.phone }))} />
          </DocField>
        )}</div>
        <div />
        {fields.length > 0 && (
          <div className="kv-row">
            {fields.map((f) => (
              <DocField key={f.id} label={`${f.name}, m²`}>
                <NumInput step="any" min="0" placeholder="0" value={vals[f.key] ?? ''} onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
              </DocField>
            ))}
            <DocField label={tr('Jami, m²')}><input readOnly className="muted-input" value={qty(total)} /></DocField>
          </div>
        )}
      </div>
      {!fields.length && (
        <div className="warn-box">{tr("Ishlab chiqarish maydonlari yo'q.")} <Link to="/settings">{tr("Sozlamalar → Maydonlar'da «Ishlab chiqarishga» belgisini yoqing")}</Link></div>
      )}
      {!item && (
        <div className="card" style={{ marginTop: 12 }}>
          <input ref={input} type="file" multiple hidden accept=".pdf,.doc,.docx,.xls,.xlsx,.png,.jpg,.jpeg,.dwg,.dxf,.zip"
            onChange={(e) => { setFiles([...files, ...e.target.files]); e.target.value = '' }} />
          <button type="button" className="btn" disabled={busy} onClick={() => input.current?.click()}><Icon name="plus" size={15} /> {tr('Fayl biriktirish')}</button>
          {files.map((f, i) => (
            <div key={i} className="mt-file"><span>{f.name}</span>
              <IconBtn icon="close" title="O'chirish" disabled={busy} onClick={() => setFiles(files.filter((_, j) => j !== i))} /></div>
          ))}
          <div className="small muted" style={{ marginTop: 6 }}>{tr("Chizma yoki PDF — ishchilarga ham ko'rinadi (20 MB gacha)")}</div>
        </div>
      )}
      <p className="hint">{tr("Buyurtmasiz topshiriq: raqami T- bilan boshlanadi. Saqlangach texjarayon va bosqichlar tanlanadi; ishbay haq odatdagidek hisoblanadi.")}</p>
      <DocFooter comment={v.note} onComment={(note) => setV({ ...v, note })} rows={[['Jami, m²', qty(total), true]]} />
    </DocPage>
  )
}
