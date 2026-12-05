/* Kompaniya tarifi (balans modeli): tarif va o'rinlarni kompaniya o'zi tanlaydi, to'lov balansga tushadi va darhol ishlaydi,
   har kuni kunlik narx yechiladi. Faqat kompaniya egasi va Direktor ko'radi; muddat tugagan kompaniya ham shu yerda to'laydi. */
import { useEffect, useMemo, useRef, useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Loading, toast, useFetch } from '../../components/ui'
import { confirmDialog } from '../../components/Confirm'
import { date, money } from '../../format'
import { t } from '../../i18n'
import Icon from '../../components/Icon'

const STATUS_KIND = { active: 'ok', trial: 'trial', blocked: 'low' }
const MONTHS = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr']
const fee = (p, extra) => p.base_price + extra * p.extra_user_price

/* ---- Tarifni tanlash: kartalar. O'rinlar soni pastdagi "Qo'shimcha foydalanuvchilar" blokida ---- */
async function applyPlan(plan, extra, onDone) {
  try {
    const { data: r } = await api.post('/billing/plan/', { plan, extra_users: extra })
    toast(r.applied === 'now' ? t('Tarif qo\'llandi')
      : r.applied === 'payment' ? t("Hisob-faktura yaratildi — to'lov tushishi bilan kuchga kiradi")
        : t('Tarif {d} dan almashadi', { d: date(r.on) }))
    onDone()
  } catch (err) { toast(errorText(err), true) }
}

function PlanPicker({ data, onDone }) {
  const cur = data.auto ? null : data.plan
  // avtomatik rejimda kompaniya amalda shu tarifda ishlaydi (foydalanuvchilar soniga mos eng arzoni)
  const autoId = data.auto ? data.plan?.id : null
  const [sel, setSel] = useState(() => cur?.id || autoId || data.best_plan)
  const [busy, setBusy] = useState(false)
  const p = data.plans.find((x) => x.id === sel)
  if (!p) return null
  const isCur = cur?.id === p.id
  const isAuto = autoId === p.id
  // boshqa tarifga o'tishda hozirgi faol foydalanuvchilar uchun kerakli o'rinlar avtomatik olinadi
  const extra = isCur ? data.extra_users : p.min_extra
  const next = fee(p, extra)
  const cheaper = data.monthly_fee != null && next < data.monthly_fee && !data.auto && data.status !== 'trial'
  // qimmatroq tarif balans yangi oylik narxni qoplasa darhol, aks holda — avval to'lov (hisob-faktura)
  // (teng narxda bo'lsa ham o'rinlar ko'paysa — to'lov kerak)
  const more = data.monthly_fee == null || next > data.monthly_fee || p.included_users + extra > (data.user_limit || Infinity)
  const needPay = more && data.balance < next
  const apply = async () => { setBusy(true); await applyPlan(p.id, extra, onDone); setBusy(false) }
  return (
    <div className="card">
      <h3 className="h-ic"><Icon name="plans" />{t('Tarifni tanlash')}</h3>
      <div className="plan-cards" role="radiogroup" aria-label={t('Tarif')}>
        {data.plans.map((x) => (
          <button key={x.id} type="button" role="radio" aria-checked={sel === x.id} disabled={!x.fits}
            className={'plan-card' + (sel === x.id ? ' on' : '')} onClick={() => x.fits && setSel(x.id)}>
            <span className="pc-head">
              <b>{x.name}</b>
              {cur?.id === x.id && <Badge kind="ok">{t('Hozirgi')}</Badge>}
              {autoId === x.id && <Badge kind="ok">{t('Hozirgi · avtomatik')}</Badge>}
              {cur?.id !== x.id && autoId !== x.id && data.best_plan === x.id && <Badge kind="new">{t('Sizga mos')}</Badge>}
            </span>
            <span className="pc-price">{money(x.base_price)} <small>/ {t('oy')}</small></span>
            <span className="pc-line"><Icon name="team" size={15} />{t('{n} foydalanuvchi narxga kiradi', { n: x.included_users })}</span>
            {x.extra_user_price > 0
              ? <span className="pc-line"><Icon name="user-plus" size={15} />{t("har bir qo'shimcha +{s}", { s: money(x.extra_user_price) })}</span>
              : <span className="pc-line muted"><Icon name="user-plus" size={15} />{t("qo'shimcha foydalanuvchi sotilmaydi")}</span>}
            <span className="pc-line muted">{x.max_users ? t('{n} tagacha', { n: x.max_users }) : t('cheksiz')}</span>
            {!x.fits && <span className="pc-why">{t("{n} foydalanuvchiga sig'maydi", { n: data.active_users })}</span>}
          </button>
        ))}
      </div>
      {!isCur && (
        <div className="plan-config">
          <div className="plan-total">
            <div>
              <div className="muted small">{isAuto ? t("Oylik to'lov") : t('Yangi oylik to\'lov')}</div>
              <div className="plan-fee">{money(next)}</div>
              {extra > 0 && <div className="muted small">{money(p.base_price)} + {extra} × {money(p.extra_user_price)} · {t('{n} ta qo\'shimcha o\'rin hozirgi foydalanuvchilar uchun', { n: extra })}</div>}
            </div>
            <button type="button" className={'btn' + (isAuto ? '' : ' primary')} disabled={busy} onClick={apply}>
              <Icon name={isAuto ? 'lock' : needPay ? 'invoice' : 'check'} size={16} />
              {isAuto ? t('{n} tarifini qotirish', { n: p.name }) : needPay ? t("To'lab {n} tarifiga o'tish", { n: p.name }) : t('{n} tarifiga o\'tish', { n: p.name })}
            </button>
          </div>
          <p className="hint" style={{ margin: 0 }}>{isAuto
            ? t("Hozir shu tarifda ishlayapsiz (avtomatik). Qotirsangiz, shu tarifda qolasiz va o'rinlarni o'zingiz boshqarasiz.")
            : cheaper
              ? t("Arzonroq tarif keyingi oyning 1-kunidan kuchga kiradi — shu oy uchun to'langan pul kuymaydi.")
              : needPay
                ? t("Balans yangi oylik to'lovni qoplamaydi: hisob-faktura yaratiladi, to'lov tushishi bilan tarif darhol kuchga kiradi.")
                : t('Darhol kuchga kiradi: ertadan boshlab balansdan yangi narx bo\'yicha yechiladi.')}</p>
        </div>
      )}
    </div>
  )
}

/* ---- Qo'shimcha foydalanuvchilar: tarifni almashtirmasdan o'rin sotib olish (yoki kamaytirish) ---- */
function Seats({ data, onDone }) {
  const p = data.plan
  const [extra, setExtra] = useState(data.extra_users || 0)
  const [busy, setBusy] = useState(false)
  if (!p) return null
  const sells = p.extra_user_price > 0
  const min = Math.max(0, data.active_users - p.included_users)
  const max = p.max_users ? Math.max(0, p.max_users - p.included_users) : 999
  const bought = data.extra_users || 0
  const delta = extra - bought
  const next = fee(p, extra)
  const trial = data.status === 'trial'
  const freeSeats = p.included_users + bought - data.active_users // sotib olingan, lekin bo'sh turgan o'rinlar
  const sc = data.scheduled && data.scheduled.plan === p.id ? data.scheduled : null
  const needPay = delta > 0 && data.balance < next // o'rin to'lovsiz qo'shilmaydi
  const apply = async () => { setBusy(true); await applyPlan(p.id, extra, onDone); setBusy(false) }
  const cancelScheduled = async () => {
    try { await api.delete('/billing/plan/'); toast(t('Rejalashtirilgan almashtirish bekor qilindi')); onDone() } catch (err) { toast(errorText(err), true) }
  }
  return (
    <div className="card">
      <h3 className="h-ic"><Icon name="user-plus" />{t("Qo'shimcha foydalanuvchilar")}</h3>
      {!sells ? (
        <p className="muted" style={{ margin: 0 }}>{t("{p} tarifida qo'shimcha foydalanuvchi sotilmaydi — {n} tagacha ishlaydi. Ko'proq kerak bo'lsa, yuqoridan boshqa tarifni tanlang.", { p: p.name, n: p.included_users })}</p>
      ) : (
        <div className="plan-config" style={{ marginTop: 0, paddingTop: 0, borderTop: 0 }}>
          <div className="seat-row">
            <div>
              <div>{t('{p} tarifida {n} foydalanuvchi narxga kiradi, har bir qo\'shimcha +{s} / oy', { p: p.name, n: p.included_users, s: money(p.extra_user_price) })}</div>
              <div className="muted small">{t('Jami o\'rin: {n} · hozir faol: {a}', { n: p.included_users + extra, a: data.active_users })}{p.max_users ? ` · ${t('{n} tagacha', { n: p.max_users })}` : ''}</div>
            </div>
            <div className="stepper" role="group" aria-label={t("Qo'shimcha foydalanuvchilar")}>
              <button type="button" className="icon-act" aria-label={t('Kamaytirish')} disabled={extra <= min} onClick={() => setExtra(extra - 1)}>−</button>
              <output aria-live="polite">{extra}</output>
              <button type="button" className="icon-act" aria-label={t('Ko\'paytirish')} disabled={extra >= max} onClick={() => setExtra(extra + 1)}><Icon name="plus" size={15} /></button>
            </div>
          </div>
          {sc && (
            <div className="plan-note">
              <Icon name="calendar" size={16} />
              <span>{t("{d} dan qo'shimcha o'rinlar: {n} ta — {s} / oy", { d: date(sc.on), n: sc.extra_users || 0, s: money(sc.fee) })}</span>
              <button type="button" className="link-btn" onClick={cancelScheduled}>{t('Bekor qilish')}</button>
            </div>
          )}
          {sc && <p className="hint" style={{ margin: 0 }}>{t("O'tish kunigacha ham yangi login {n} tagacha ochiladi. Rejani bekor qilsangiz, hozirgi o'rinlar qaytadi.", { n: data.user_limit })}</p>}
          {delta === 0 && bought > 0 && freeSeats > 0 && <p className="hint" style={{ margin: 0 }}>{t("{n} ta sotib olingan o'rin bo'sh turibdi. Kerak bo'lmasa, − bilan kamaytiring — pul tejaladi.", { n: Math.min(freeSeats, bought) })}</p>}
          {extra <= min && min > 0 && <p className="hint" style={{ margin: 0 }}>{t("Hamma o'rin band. O'rinni bekor qilish uchun avval ortiqcha loginni bloklang: Sozlamalar → Foydalanuvchilar.")}</p>}
          {extra >= max && p.max_users > 0 && <p className="hint" style={{ margin: 0 }}>{t("{p} tarifi {n} foydalanuvchigacha. Ko'proq kerak bo'lsa, yuqoridan kattaroq tarifni tanlang.", { p: p.name, n: p.max_users })}</p>}
          {delta !== 0 && (
            <>
              <div className="plan-total">
                <div>
                  <div className="muted small">{t('Yangi oylik to\'lov')}</div>
                  <div className="plan-fee">{money(next)}</div>
                  <div className="muted small">{money(p.base_price)} + {extra} × {money(p.extra_user_price)}</div>
                </div>
                <button type="button" className="btn primary" disabled={busy} onClick={apply}>
                  <Icon name={needPay ? 'invoice' : delta > 0 ? 'user-plus' : 'check'} size={16} />
                  {needPay ? t("{n} ta o'rin uchun to'lash", { n: delta }) : delta > 0 ? t("{n} ta o'rin sotib olish", { n: delta }) : t("{n} ta o'rinni kamaytirish", { n: -delta })}
                </button>
              </div>
              <p className="hint" style={{ margin: 0 }}>{needPay
                ? t("Balans yangi oylik to'lovni qoplamaydi: hisob-faktura yaratiladi, to'lov tushishi bilan o'rinlar qo'shiladi va yangi login ochish mumkin bo'ladi.")
                : delta > 0
                ? t("O'rinlar darhol qo'shiladi va yangi login yaratish mumkin bo'ladi; ertadan boshlab balansdan yangi narx bo'yicha yechiladi.")
                : trial
                  ? t('Sinov muddatida kamaytirish darhol kuchga kiradi.')
                  : t("Kamaytirish keyingi oyning 1-kunidan kuchga kiradi — shu oy uchun to'langan pul kuymaydi.")}</p>
            </>
          )}
        </div>
      )}
    </div>
  )
}

/* To'lov davri: 1/3/6/12 oy, chegirma bonus bo'lib balansga tushadi */
function Periods({ list, value, onPick, disabled }) {
  return (
    <div className="plan-periods" role="radiogroup" aria-label={t("To'lov davri")}>
      {list.map((x) => (
        <button key={x.months} type="button" role="radio" aria-checked={value === x.months} disabled={disabled}
          className={'plan-period' + (value === x.months ? ' on' : '')} onClick={() => onPick(x.months)}>
          <span className="pp-m">{t('{n} oy', { n: x.months })}</span>
          <span className="pp-a">{money(x.amount)}</span>
          {x.discount_pct > 0
            ? <span className="pp-d">{t('+{s} bonus', { s: money(x.credit - x.amount) })}</span>
            : <span className="pp-d muted">{t('bonussiz')}</span>}
        </button>
      ))}
    </div>
  )
}

/* ---- Balansni to'ldirish: faqat tarif paketi (1/3/6/12 oy, chegirma bonus bo'lib tushadi) ---- */
function TopUp({ data, onChanged }) {
  const [months, setMonths] = useState(1)
  const [busy, setBusy] = useState(false)
  const inv = data.pending
  const create = async () => {
    setBusy(true)
    try {
      await api.post('/billing/invoices/', { months })
      toast(t('Hisob-faktura yaratildi — to\'lov usulini tanlang'))
      onChanged()
    } catch (err) { toast(errorText(err), true) } finally { setBusy(false) }
  }
  const checkout = async (method) => {
    setBusy(true)
    try {
      const { data: r } = await api.post(`/billing/invoices/${inv.id}/checkout/`, { method })
      window.location.href = r.url
    } catch (err) { toast(errorText(err), true); setBusy(false) }
  }
  // tarifni oshirish to'lovi: davrni almashtirish (maqsad tarif va o'rinlar saqlanadi)
  const repick = async (m) => {
    if (m === inv.months) return
    setBusy(true)
    try { await api.post('/billing/invoices/', { months: m, keep_target: true }); onChanged() } catch (err) { toast(errorText(err), true) } finally { setBusy(false) }
  }
  const cancel = async () => {
    if (!await confirmDialog(t('{n} hisob-faktura bekor qilinsinmi?', { n: inv.number }), { danger: true, okText: t('Hisob-fakturani bekor qilish'), cancelText: t('Qoldirish') })) return
    try { await api.post(`/billing/invoices/${inv.id}/cancel/`); onChanged() } catch (err) { toast(errorText(err), true) }
  }

  if (inv) {
    return (
      <div className="card plan-pay" aria-live="polite">
        <div className="card-head">
          <h3 className="h-ic" style={{ margin: 0 }}><Icon name="invoice" />{t("To'lov kutilmoqda")} · {inv.number}</h3>
          <button type="button" className="btn small ghost" onClick={cancel}><Icon name="close" size={15} />{t('Hisob-fakturani bekor qilish')}</button>
        </div>
        <dl className="kv">
          <dt>{t("To'lanadi")}</dt><dd className="bold">{money(inv.amount)}</dd>
          <dt>{t('Balansga tushadi')}</dt>
          <dd>{money(inv.credit)}{Number(inv.credit) > Number(inv.amount) && <> · <Badge kind="ok">{t('bonus {s}', { s: money(inv.credit - inv.amount) })}</Badge></>}</dd>
          {inv.target_plan && <><dt>{t("To'langach")}</dt><dd>{t("{p} tarifi · {n} ta qo'shimcha o'rin kuchga kiradi", { p: inv.target_plan_name, n: inv.target_extra || 0 })}</dd></>}
        </dl>
        {inv.target_plan && data.pending_packages?.length > 0 && (
          <>
            <h4 className="plan-sub">{t("To'lov davri")}</h4>
            <Periods list={data.pending_packages} value={inv.months} disabled={busy} onPick={repick} />
          </>
        )}
        <h4 className="plan-sub">{t("To'lov usuli")}</h4>
        <div className="plan-methods">
          {data.providers.map((p) => (
            <button key={p.code} type="button" className="btn" disabled={busy || !p.enabled} onClick={() => checkout(p.code)}
              aria-describedby={p.enabled ? undefined : `pv-${p.code}`}>
              <Icon name="card" size={16} />{t('{n} orqali to\'lash', { n: p.name })}
              {!p.enabled && <span id={`pv-${p.code}`} className="muted small"> · {t('tez kunda')}</span>}
            </button>
          ))}
        </div>
        <div className="plan-bank">
          <b className="link-ic"><Icon name="bank" size={16} />{t("Bank o'tkazmasi")}</b>
          {data.bank_details
            ? <pre>{data.bank_details}</pre>
            : <p className="muted" style={{ margin: '4px 0' }}>{t("Rekvizitlarni integratordan oling.")}</p>}
          <p style={{ margin: '4px 0 0' }}>{t("To'lov maqsadiga hisob-faktura raqamini yozing: {n}. Pul tushishi bilan balansga qo'shiladi va tizim darhol ishlaydi.", { n: inv.number })}</p>
        </div>
      </div>
    )
  }

  const q = data.packages.find((x) => x.months === months) || data.packages[0]
  const sum = q?.credit || 0
  return (
    <div className="card plan-pay">
      <h3 className="h-ic"><Icon name="card" />{t("Balansni to'ldirish")}</h3>
      {data.packages.length > 0 && <Periods list={data.packages} value={months} onPick={setMonths} />}
      <dl className="kv" style={{ marginTop: 14 }}>
        <dt>{t("To'lanadi")}</dt><dd className="bold">{money(q?.amount)}</dd>
        <dt>{t('Balansga tushadi')}</dt><dd>{money(sum)}</dd>
        {data.daily_fee > 0 && <><dt>{t('Yetadi')}</dt><dd>{t('~{n} kun', { n: Math.floor(sum / data.daily_fee) })}</dd></>}
      </dl>
      <div className="form-actions" style={{ justifyContent: 'flex-start' }}>
        <button type="button" className="btn primary" disabled={busy || !sum} onClick={create}>
          <Icon name="invoice" size={16} />{busy ? t('Yaratilmoqda…') : t('Hisob-faktura yaratish')}
        </button>
      </div>
    </div>
  )
}

/* ---- Balans tarixi: to'ldirishlar alohida, kunlik yechishlar oylar bo'yicha ---- */
function History({ stamp }) {
  const { data } = useFetch('/billing/history/', { stamp })
  if (!data?.length) return null
  return (
    <div className="card">
      <h3 className="h-ic"><Icon name="history" />{t('Balans tarixi')}</h3>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Sana')}</th><th>{t('Turi')}</th><th>{t('Izoh')}</th><th className="num">{t('Summa')}</th><th className="num">{t('Qoldiq')}</th></tr></thead>
          <tbody>
            {data.map((r) => {
              const isCharge = r.kind === 'charge'
              const [y, m] = (r.month || '').split('-')
              return (
                <tr key={r.id}>
                  <td className="nowrap">{isCharge ? `${t(MONTHS[Number(m) - 1])} ${y}` : date(r.date)}</td>
                  <td><Badge kind={isCharge ? 'neutral' : r.kind === 'topup' ? 'ok' : 'new'}>{r.kind_display}</Badge></td>
                  <td className="small">{isCharge ? `${date(r.date_from)} — ${date(r.date_to)} · ${t('{n} kun', { n: r.days })} · ${r.plans.join(', ')}` : r.note}</td>
                  <td className={'num bold ' + (r.amount < 0 ? '' : 'green')}>{r.amount > 0 ? '+' : ''}{money(r.amount)}</td>
                  <td className="num muted">{money(r.balance_after)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function CompanyPlan() {
  const [stamp, setStamp] = useState(0)
  const { data, error } = useFetch('/billing/', { stamp })
  const ref = useRef(null)
  const reload = () => setStamp((s) => s + 1)
  useEffect(() => {
    if (data && window.location.hash === '#tarif') ref.current?.scrollIntoView({ block: 'start' })
  }, [data])
  const pct = useMemo(() => (data?.user_limit ? Math.min(100, Math.round((data.active_users / data.user_limit) * 100)) : 0), [data])
  if (!data) return <div id="tarif"><Loading error={error} /></div>
  const p = data.plan
  const sc = data.scheduled
  const cancelScheduled = async () => {
    try { await api.delete('/billing/plan/'); toast(t('Rejalashtirilgan almashtirish bekor qilindi')); reload() } catch (err) { toast(errorText(err), true) }
  }
  const low = data.covered_days != null && data.covered_days <= 5 && data.status !== 'trial'
  return (
    <section id="tarif" ref={ref} className="company-plan" aria-labelledby="tarif-h">
      <div className="card">
        <div className="card-head" style={{ flexWrap: 'wrap', alignItems: 'flex-start' }}>
          <div>
            <div className="muted small">{t('Kompaniya tarifi')}</div>
            <h2 id="tarif-h" style={{ margin: '2px 0 0', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              {p ? p.name : t('Tarif topilmadi')}
              {data.auto && p && <Badge kind="new">{t('Avtomatik')}</Badge>}
              <Badge kind={data.read_only ? 'low' : STATUS_KIND[data.status] || 'neutral'}>{data.read_only ? t("To'lov kerak") : data.status_display}</Badge>
            </h2>
          </div>
          <div className="plan-balance">
            <div className="muted small">{t('Balans')}</div>
            <div className={'plan-fee' + (data.read_only || low ? ' red' : '')}>{money(data.balance)}</div>
          </div>
        </div>
        <dl className="kv">
          {data.status === 'trial' && data.trial_ends && <><dt>{t('Bepul muddat')}</dt>
            <dd>{data.read_only ? t('{d} da tugagan', { d: date(data.trial_ends) }) : t('{d} gacha', { d: date(data.trial_ends) })}</dd></>}
          <dt>{t('Balans yetadi')}</dt>
          <dd className={low || data.read_only ? 'red bold' : ''}>
            {data.read_only ? t("Balans tugagan — hozir faqat ko'rish mumkin")
              : data.covered_until ? t('{d} gacha · ~{n} kun', { d: date(data.covered_until), n: Math.max(0, data.covered_days) }) : '—'}
          </dd>
          <dt>{t('Foydalanuvchilar')}</dt>
          <dd>
            <b>{data.active_users}</b>{data.user_limit ? <span className="muted"> / {t('{n} o\'rin', { n: data.user_limit })}</span> : null}
            {data.user_limit > 0 && <div className="progress-line" style={{ maxWidth: 240, marginTop: 6 }} role="progressbar" aria-label={t('Foydalanuvchilar chegarasi')} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%`, background: pct >= 100 ? 'var(--amber)' : undefined }} /></div>}
          </dd>
          {p && <><dt>{t("Oylik to'lov")}</dt><dd><b>{money(data.monthly_fee)}</b>
            <span className="muted"> · {t('{n} foydalanuvchigacha {s}', { n: p.included_users, s: money(p.base_price) })}
              {data.billable_extra > 0 && <> + {data.billable_extra} × {money(p.extra_user_price)}</>}</span></dd></>}
          {data.daily_fee > 0 && <><dt>{t('Kunlik yechiladi')}</dt><dd>{money(data.daily_fee)}</dd></>}
        </dl>
        {sc && (
          <div className="plan-note">
            <Icon name="calendar" size={16} />
            <span>{t('{d} dan: {p}{e} — {s} / oy', { d: date(sc.on), p: sc.plan_name, e: sc.extra_users ? ` + ${sc.extra_users}` : '', s: money(sc.fee) })}</span>
            <button type="button" className="link-btn" onClick={cancelScheduled}>{t('Bekor qilish')}</button>
          </div>
        )}
        <p className="hint">{data.auto
          ? t("Hozir avtomatik rejim: {n} ta o'ringacha ishlaysiz. Ko'proq foydalanuvchi kerak bo'lsa, pastda qo'shimcha o'rin yoki kattaroq tarif sotib oling.", { n: data.user_limit })
          : t("To'lov balansga tushadi va darhol ishlaydi. Har kuni oylik narxning bir kunlik ulushi yechiladi; balans tugasa, tizim faqat ko'rish rejimiga o'tadi, ma'lumotlar saqlanadi.")}</p>
      </div>
      <PlanPicker key={`p-${data.plan?.id}-${data.extra_users}-${stamp}`} data={data} onDone={reload} />
      <Seats key={`s-${data.plan?.id}-${data.extra_users}-${stamp}`} data={data} onDone={reload} />
      <TopUp data={data} onChanged={reload} />
      <History stamp={stamp} />
    </section>
  )
}
