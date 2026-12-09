// Akt-sverka (MoySklad "Акт сверки взаиморасчетов"): kontragent bilan davr bo'yicha o'zaro hisob-kitob.
// MoySklad kabi bitta akt — hisobot valyutasida (standart holatda kompaniyaning asosiy valyutasi): boshqa valyutadagi
// hujjatlar (masalan $ to'lov) bugungi kurs bo'yicha shu valyutaga o'giriladi, asl summasi qatorda ko'rinadi. Debet — kontragent qarzi oshadi (bizning sotuvimiz, bizning to'lovimiz),
// kredit — kamayadi (uning to'lovi, u yetkazgan tovar). Boshlang'ich va oxirgi saldo, davr oborotlari, xulosa.
// Chop etishda — MoySklad kabi ikki qismli jadval: bizning ma'lumotlar va kontragent to'ldiradigan bo'sh ustunlar, imzolar.
import { useMemo, useState } from 'react'
import { PeriodField } from './Controls'
import { ExportButton } from './Export'
import Icon from './Icon'
import { esc, openPrint } from './Print'
import { Loading, useFetch } from './ui'
import { ReportCurrencySwitch, curLabel, rateNote, useReportCurrency } from '../currency'
import { date, dateTime, money, periodRange } from '../format'
import { t } from '../i18n'

const D = (v) => Number(v || 0)

/** Kontragent nuqtai nazaridan saldo: manfiy — u bizga qarzdor (debet saldo), musbat — biz unga (kredit saldo) */
function saldo(v) {
  const n = D(v)
  return { debit: n < 0 ? -n : 0, credit: n > 0 ? n : 0 }
}

export default function ReconciliationAct({ counterparty, name, initialPeriod }) {
  const [period, setPeriod] = useState(() => initialPeriod || periodRange('year'))
  const display = useReportCurrency()
  const { data, error } = useFetch('/finance/settlements/statement/', { counterparty, display, ...period })
  const currency = data?.display || display
  const company = useFetch('/core/company/')

  const view = useMemo(() => {
    if (!data) return null
    const open = D(data.opening?.[currency])
    const close = D(data.closing?.[currency] ?? open)
    const rows = data.rows.map((r) => ({ ...r, debit: D(r.outcome), credit: D(r.income) }))
    return {
      open: saldo(open), close: saldo(close), closeRaw: close, rows,
      debit: rows.reduce((a, r) => a + r.debit, 0), credit: rows.reduce((a, r) => a + r.credit, 0),
    }
  }, [data, currency])

  const us = company.data?.legal_name || company.data?.name || t('Kompaniya')
  const label = (l) => `${t(l.split(' №')[0])}${l.includes(' №') ? ` №${l.split(' №')[1]}` : ''}`
  // boshqa valyutadagi hujjat: asl summasi ("$ 1,00")
  const orig = (r) => (r.orig ? money(D(r.orig.outcome) || D(r.orig.income), r.orig.currency) : '')
  const docText = (r) => label(r.label) + (r.orig ? ` (${orig(r)})` : '')
  const rates = rateNote()
  const verdict = !view ? '' : view.closeRaw < 0
    ? t("{d} holatiga {who} foydasiga qarz: {s}", { d: date(period.date_to), who: us, s: money(-view.closeRaw, currency) })
    : view.closeRaw > 0
      ? t("{d} holatiga {who} foydasiga qarz: {s}", { d: date(period.date_to), who: name, s: money(view.closeRaw, currency) })
      : t("{d} holatiga qarz yo'q", { d: date(period.date_to) })
  const amt = (n) => (n ? money(n, currency) : '')

  const print = () => {
    if (!view) return
    const row = (cells) => `<tr>${cells.map(([v, cls]) => `<td${cls ? ` class="${cls}"` : ''}>${esc(v)}</td>`).join('')}<td></td><td></td><td></td><td></td></tr>`
    const body = `
      <h1>${esc(t('Akt-sverka (o\'zaro hisob-kitoblarni solishtirish dalolatnomasi)'))}</h1>
      <div class="muted">${esc(t('Davr'))}: ${date(period.date_from)} — ${date(period.date_to)} · ${esc(t('Valyuta'))}: ${esc(curLabel(currency))}${rates ? ` · ${esc(t('kurs'))}: ${esc(rates)}` : ''}</div>
      <p>${esc(t('Biz, quyida imzo chekuvchilar, {a} va {b}, o\'zaro hisob-kitoblar holatini solishtirdik:', { a: us, b: name }))}</p>
      <table>
        <thead>
          <tr><th colspan="4">${esc(t("{x} ma'lumotlari bo'yicha", { x: us }))}</th><th colspan="4">${esc(t("{x} ma'lumotlari bo'yicha", { x: name }))}</th></tr>
          <tr><th>${esc(t('Sana'))}</th><th>${esc(t('Hujjat'))}</th><th class="num">${esc(t('Debet'))}</th><th class="num">${esc(t('Kredit'))}</th>
              <th>${esc(t('Sana'))}</th><th>${esc(t('Hujjat'))}</th><th class="num">${esc(t('Debet'))}</th><th class="num">${esc(t('Kredit'))}</th></tr>
        </thead>
        <tbody>
          <tr class="tot">${[[''], [t("Boshlang'ich saldo")], [amt(view.open.debit), 'num'], [amt(view.open.credit), 'num']].map(([v, c]) => `<td${c ? ` class="${c}"` : ''}>${esc(v)}</td>`).join('')}<td></td><td></td><td></td><td></td></tr>
          ${view.rows.map((r) => row([[date(r.date)], [docText(r)], [amt(r.debit), 'num'], [amt(r.credit), 'num']])).join('')}
          <tr class="tot">${[[''], [t('Davr oborotlari')], [amt(view.debit), 'num'], [amt(view.credit), 'num']].map(([v, c]) => `<td${c ? ` class="${c}"` : ''}>${esc(v)}</td>`).join('')}<td></td><td></td><td></td><td></td></tr>
          <tr class="tot">${[[''], [t('Oxirgi saldo')], [amt(view.close.debit), 'num'], [amt(view.close.credit), 'num']].map(([v, c]) => `<td${c ? ` class="${c}"` : ''}>${esc(v)}</td>`).join('')}<td></td><td></td><td></td><td></td></tr>
        </tbody>
      </table>
      <p><b>${esc(verdict)}</b></p>
      <div class="sign"><div>${esc(us)}<br><br>${esc(t('Direktor'))}: ${esc(company.data?.director || '')}<br>${esc(t('Bosh hisobchi'))}: ${esc(company.data?.accountant || '')}<br><br>${esc(t('M.O.'))}</div>
        <div>${esc(name)}<br><br>${esc(t('Direktor'))}: ____________<br>${esc(t('Bosh hisobchi'))}: ____________<br><br>${esc(t('M.O.'))}</div></div>`
    openPrint(`${t('Akt-sverka')} — ${name}`, body)
  }

  const exportReport = () => ({
    title: `${t('Akt-sverka')} — ${name}`, name: `akt-sverka-${period.date_from}-${period.date_to}`,
    info: [`${t('Davr')}: ${date(period.date_from)} — ${date(period.date_to)}`, `${t('Valyuta')}: ${curLabel(currency)}${rates ? ` · ${t('kurs')}: ${rates}` : ''}`, verdict],
    columns: [[t('Sana'), 'date'], [t('Hujjat')], [t('Debet'), 'money'], [t('Kredit'), 'money']],
    rows: [
      { cells: ['', t("Boshlang'ich saldo"), view.open.debit, view.open.credit], bold: true },
      ...view.rows.map((r) => [r.date, docText(r), r.debit || '', r.credit || '']),
      { cells: ['', t('Davr oborotlari'), view.debit, view.credit], bold: true },
    ],
    total: { cells: ['', t('Oxirgi saldo'), view.close.debit, view.close.credit] },
  })

  return (
    <div className="act">
      <div className="act-filter">
        <label>{t('Davr')}<PeriodField from={period.date_from} to={period.date_to} onChange={setPeriod} /></label>
        <label>{t('Valyuta')}<ReportCurrencySwitch /></label>
        <span className="grow" />
        <button type="button" className="btn" disabled={!view} onClick={print}><Icon name="print" size={16} /> {t('Chop etish')}</button>
        <ExportButton build={exportReport} disabled={!view} />
      </div>
      {!view ? <Loading error={error} /> : (
        <div className="table-wrap">
          <table className="t act-t">
            <thead><tr><th>{t('Sana')}</th><th>{t('Hujjat')}</th><th className="num">{t('Debet')}</th><th className="num">{t('Kredit')}</th><th className="num">{t('Saldo')}</th></tr></thead>
            <tbody>
              <tr className="act-sum"><td>{date(period.date_from)}</td><td>{t("Boshlang'ich saldo")}</td><td className="num">{amt(view.open.debit)}</td><td className="num">{amt(view.open.credit)}</td><td /></tr>
              {view.rows.map((r, i) => (
                <tr key={i}>
                  <td className="dt-cell">{dateTime(r.date, r.time)}</td>
                  <td>{label(r.label)}{r.orig && <div className="small muted">{orig(r)} → {money(D(r.outcome) || D(r.income), currency)}</div>}</td>
                  <td className="num">{amt(r.debit)}</td>
                  <td className="num green">{amt(r.credit)}</td>
                  <td className={'num ' + (D(r.balance) < 0 ? 'red' : '')}>{money(r.balance, currency)}</td>
                </tr>
              ))}
              {!view.rows.length && <tr><td colSpan={5} className="empty">{t("Davrda hujjat yo'q")}</td></tr>}
            </tbody>
            <tfoot>
              <tr><td /><td>{t('Davr oborotlari')}</td><td className="num">{amt(view.debit)}</td><td className="num">{amt(view.credit)}</td><td /></tr>
              <tr><td>{date(period.date_to)}</td><td>{t('Oxirgi saldo')}</td><td className="num">{amt(view.close.debit)}</td><td className="num">{amt(view.close.credit)}</td><td /></tr>
            </tfoot>
          </table>
          <p className="act-verdict"><b>{verdict}</b></p>
          <p className="hint">{t("Bitta akt — barcha valyutadagi hujjatlar {c}da, bugungi kurs bo'yicha", { c: curLabel(currency) })}{rates ? ` (${rates})` : ''}. {t("Debet — kontragent qarzi oshadi (bizning sotuvimiz, bizning to'lovimiz); kredit — kamayadi (uning to'lovi, u yetkazgan tovar). Chop etilgan aktda kontragent o'z ma'lumotlarini yozadi va imzolaydi.")}</p>
        </div>
      )}
    </div>
  )
}
