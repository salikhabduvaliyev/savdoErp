import { useState } from 'react'
import { Link } from 'react-router-dom'
import api, { errorText } from '../../api'
import { cleanNum, DocField, DocFooter, DocPage, DocTitle } from '../../components/DocEditor'
import Icon from '../../components/Icon'
import { DateInput, NumInput } from '../../components/Inputs'
import { Loading, useFetch } from '../../components/ui'
import { qty, todayISO } from '../../format'
import { t as tr } from '../../i18n'

/* Qo'lda topshiriq (T-1, T-2 …): buyurtmasiz, faqat ishlab chiqarish maydonlari (ПВХ, ТЕРМО …) */
export default function ManualTaskForm({ item, onClose, onSaved }) {
  const cf = useFetch('/core/custom-fields/', { entity: 'order' })
  const [v, setV] = useState({ date: item?.date || todayISO(), time: item?.time || undefined, plan_date: item?.plan_date || '', note: item?.note || '' })
  const [vals, setVals] = useState(() => Object.fromEntries((item?.items || []).filter((i) => i.field_key).map((i) => [i.field_key, cleanNum(i.qty)])))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  if (!cf.data) return <DocPage onClose={onClose} toolbar={<button className="btn" onClick={onClose}>{tr('Yopish')}</button>}><Loading error={cf.error} /></DocPage>
  const fields = (cf.data.results || cf.data).filter((f) => f.production)
  const total = fields.reduce((a, f) => a + Number(vals[f.key] || 0), 0)
  const save = async () => {
    setBusy(true)
    setError(null)
    const body = { ...v, plan_date: v.plan_date || null, fields: Object.fromEntries(fields.map((f) => [f.key, vals[f.key] || 0])) }
    try {
      const { data } = item ? await api.patch(`/production/orders/${item.id}/manual/`, body) : await api.post('/production/orders/manual/', body)
      onSaved(data)
    } catch (e) { setError(errorText(e)); setBusy(false) }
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
        <div /><div />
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
      <p className="hint">{tr("Buyurtmasiz topshiriq: raqami T- bilan boshlanadi. Saqlangach texjarayon va bosqichlar tanlanadi; ishbay haq odatdagidek hisoblanadi.")}</p>
      <DocFooter comment={v.note} onComment={(note) => setV({ ...v, note })} rows={[['Jami, m²', qty(total), true]]} />
    </DocPage>
  )
}
