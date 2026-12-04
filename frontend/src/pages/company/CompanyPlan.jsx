/* Kompaniya tarifi: joriy (yoki avtomatik) tarif, oylik to'lov hisobi, 1/3/6/12 oyga to'lov, hisob-faktura va tarix.
   Faqat kompaniya egasi va Direktor ko'radi. Muddat tugagan (faqat ko'rish) kompaniya ham shu yerda to'lay oladi. */
import { useEffect, useRef, useState } from 'react'
import api, { errorText } from '../../api'
import { Badge, Loading, toast, useFetch } from '../../components/ui'
import { confirmDialog } from '../../components/Confirm'
import { date, money } from '../../format'
import { t } from '../../i18n'
import Icon from '../../components/Icon'

const STATUS_KIND = { active: 'ok', trial: 'trial', expired: 'low', blocked: 'low' }
const INV_KIND = { pending: 'pending', paid: 'ok', cancelled: 'neutral' }

function addMonths(iso, months) {
  const [y, m, d] = iso.split('-').map(Number)
  const last = new Date(Date.UTC(y, m - 1 + months + 1, 0)).getUTCDate()
  const end = new Date(Date.UTC(y, m - 1 + months, Math.min(d, last)))
  end.setUTCDate(end.getUTCDate() - 1)
  return end.toISOString().slice(0, 10)
}

/* Oylik to'lov qanday hisoblandi: asosiy narx (N tagacha) + qo'shimcha foydalanuvchilar */
export function FeeBreakdown({ plan }) {
  if (!plan) return null
  return (
    <span className="muted" style={{ fontWeight: 400 }}>
      {t('{n} foydalanuvchigacha {s}', { n: plan.included_users, s: money(plan.base_price) })}
      {plan.extra_users > 0 && <> + {t('{n} qo\'shimcha × {p}', { n: plan.extra_users, p: money(plan.extra_user_price) })}</>}
    </span>
  )
}

function PayBox({ data, onChanged }) {
  const [months, setMonths] = useState(1)
  const [busy, setBusy] = useState(false)
  const inv = data.pending
  const q = data.quotes.find((x) => x.months === months) || data.quotes[0]
  const full = data.monthly_fee * months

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
          <dt>{t('Summa')}</dt><dd className="bold">{money(inv.amount)}</dd>
          <dt>{t('Davr')}</dt>
          <dd>{t('{n} oy', { n: inv.months })}{inv.discount_pct > 0 && <> · <Badge kind="ok">−{inv.discount_pct}%</Badge></>}
            <span className="muted"> · {inv.plan_name}, {t('{n} foydalanuvchi', { n: inv.users })}</span></dd>
        </dl>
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
          <p style={{ margin: '4px 0 0' }}>{t("To'lov maqsadiga hisob-faktura raqamini yozing: {n}. Pul tushgach, muddat avtomatik uzaytiriladi.", { n: inv.number })}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="card plan-pay">
      <h3 className="h-ic"><Icon name="card" />{t("To'lov qilish")}</h3>
      <div className="plan-periods" role="radiogroup" aria-label={t("To'lov davri")}>
        {data.quotes.map((x) => (
          <button key={x.months} type="button" role="radio" aria-checked={months === x.months}
            className={'plan-period' + (months === x.months ? ' on' : '')} onClick={() => setMonths(x.months)}>
            <span className="pp-m">{t('{n} oy', { n: x.months })}</span>
            <span className="pp-a">{money(x.amount)}</span>
            {x.discount_pct > 0 ? <span className="pp-d">−{x.discount_pct}%</span> : <span className="pp-d muted">{t('chegirmasiz')}</span>}
          </button>
        ))}
      </div>
      <dl className="kv" style={{ marginTop: 14 }}>
        <dt>{t('Yangi muddat')}</dt><dd>{date(data.next_period_start)} — {date(addMonths(data.next_period_start, months))}</dd>
        <dt>{t("To'lanadi")}</dt>
        <dd className="bold">{money(q.amount)}
          {q.discount_pct > 0 && <span className="muted" style={{ fontWeight: 400 }}> · <s>{money(full)}</s> {t('tejaladi {s}', { s: money(full - q.amount) })}</span>}</dd>
      </dl>
      {data.status === 'trial' && !data.read_only && <p className="hint">{t("Bepul oy kuymaydi: to'langan muddat bepul oy tugagan kundan boshlanadi.")}</p>}
      <div className="form-actions" style={{ justifyContent: 'flex-start' }}>
        <button type="button" className="btn primary" disabled={busy} onClick={create}><Icon name="invoice" size={16} />{busy ? t('Yaratilmoqda…') : t('Hisob-faktura yaratish')}</button>
      </div>
    </div>
  )
}

function Plans({ data }) {
  return (
    <div className="card">
      <h3 className="h-ic"><Icon name="plans" />{t('Tariflar')}</h3>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Tarif')}</th><th>{t('Narx')}</th><th>{t('Chegara')}</th><th className="num">{t('Sizga oyiga')}</th><th /></tr></thead>
          <tbody>
            {data.plans.map((p) => (
              <tr key={p.id} className={p.fits ? '' : 'muted'}>
                <td className="bold">{p.name}</td>
                <td>{t('{n} foydalanuvchigacha {s}', { n: p.included_users, s: money(p.base_price) })}
                  {p.extra_user_price > 0 && <div className="muted small">{t("har bir qo'shimcha +{s}", { s: money(p.extra_user_price) })}</div>}</td>
                <td>{p.max_users ? t('{n} tagacha', { n: p.max_users }) : t('cheksiz')}</td>
                <td className="num bold">{p.fits ? money(p.fee) : '—'}</td>
                <td>
                  {data.plan?.id === p.id && <Badge kind="ok">{t('Hozirgi')}</Badge>}
                  {data.plan?.id !== p.id && data.best_plan === p.id && <Badge kind="new">{t('Sizga mos')}</Badge>}
                  {!p.fits && <span className="muted small">{t("{n} foydalanuvchiga sig'maydi", { n: data.active_users })}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="hint">{data.auto
        ? t("Avtomatik rejim: har oy faol foydalanuvchilar soniga mos eng arzon tarif olinadi. Foydalanuvchi qo'shilsa yoki bloklansa — narx o'zi o'zgaradi.")
        : t('Tarifni almashtirish uchun integratorga murojaat qiling.')}</p>
    </div>
  )
}

function Invoices({ stamp }) {
  const { data } = useFetch('/billing/invoices/', { stamp })
  if (!data?.length) return null
  return (
    <div className="card">
      <h3 className="h-ic"><Icon name="history" />{t("To'lovlar tarixi")}</h3>
      <div className="table-wrap">
        <table className="t">
          <thead><tr><th>{t('Raqam')}</th><th>{t('Sana')}</th><th>{t('Tarif')}</th><th>{t('Davr')}</th><th className="num">{t('Summa')}</th><th>{t('Holat')}</th></tr></thead>
          <tbody>
            {data.map((i) => (
              <tr key={i.id}>
                <td className="bold">{i.number}</td>
                <td>{date(i.created_at)}</td>
                <td>{i.plan_name} <span className="muted small">· {t('{n} foyd.', { n: i.users })}</span></td>
                <td>{i.period_start ? `${date(i.period_start)} — ${date(i.period_end)}` : t('{n} oy', { n: i.months })}</td>
                <td className="num">{money(i.amount)}</td>
                <td><Badge kind={INV_KIND[i.status]}>{i.status_display}</Badge>{i.status === 'paid' && <span className="muted small"> {i.method_display}</span>}</td>
              </tr>
            ))}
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
  useEffect(() => {
    if (data && window.location.hash === '#tarif') ref.current?.scrollIntoView({ block: 'start' })
  }, [data])
  if (!data) return <div id="tarif"><Loading error={error} /></div>
  const p = data.plan
  const pct = data.max_users ? Math.min(100, Math.round((data.active_users / data.max_users) * 100)) : 0
  return (
    <section id="tarif" ref={ref} className="company-plan" aria-labelledby="tarif-h">
      <div className="card">
        <div className="card-head" style={{ flexWrap: 'wrap' }}>
          <div>
            <div className="muted small">{t('Kompaniya tarifi')}</div>
            <h2 id="tarif-h" style={{ margin: '2px 0 0', display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              {p ? p.name : t('Tarif topilmadi')}
              {data.auto && p && <Badge kind="new">{t('Avtomatik')}</Badge>}
              <Badge kind={data.read_only ? 'low' : STATUS_KIND[data.status] || 'neutral'}>{data.read_only ? t('Muddat tugagan') : data.status_display}</Badge>
            </h2>
          </div>
          {data.monthly_fee != null && (
            <div style={{ textAlign: 'right' }}>
              <div className="muted small">{t("Oylik to'lov")}</div>
              <div className="plan-fee">{money(data.monthly_fee)}</div>
            </div>
          )}
        </div>
        <dl className="kv">
          <dt>{data.status === 'trial' ? t('Bepul muddat') : t("To'langan muddat")}</dt>
          <dd>{data.access_until
            ? (data.read_only ? t('{d} da tugagan — hozir faqat ko\'rish mumkin', { d: date(data.access_until) }) : t('{d} gacha · {n} kun qoldi', { d: date(data.access_until), n: Math.max(0, data.days_left) }))
            : '—'}</dd>
          <dt>{t("Faol foydalanuvchilar")}</dt>
          <dd>
            <b>{data.active_users}</b>{data.max_users ? <span className="muted"> / {data.max_users}</span> : null}
            {data.max_users > 0 && <div className="progress-line" style={{ maxWidth: 240, marginTop: 6 }} role="progressbar" aria-label={t('Foydalanuvchilar chegarasi')} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%`, background: pct >= 100 ? 'var(--red)' : pct >= 85 ? 'var(--amber)' : undefined }} /></div>}
          </dd>
          {p && <><dt>{t('Hisob')}</dt><dd><FeeBreakdown plan={p} /></dd></>}
        </dl>
        <p className="hint">{t("To'lov faqat tizimga kiradigan (faol) foydalanuvchilar soniga qarab hisoblanadi. Ishdan ketgan xodimning loginini bloklasangiz, u to'lovga kirmaydi. Login'siz xodimlar (tabel, ishbay) bepul.")}</p>
      </div>
      {p ? <PayBox data={data} onChanged={() => setStamp((s) => s + 1)} />
        : <div className="card"><p style={{ margin: 0 }}>{t("Foydalanuvchilar soniga mos tarif yo'q. Integrator bilan bog'laning.")}</p></div>}
      <Plans data={data} />
      <Invoices stamp={stamp} />
    </section>
  )
}
