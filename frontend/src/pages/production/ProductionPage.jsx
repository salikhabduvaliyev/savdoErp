import { Fragment, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { DeptBoard, ProductionDashboard } from './Board'
import { CompletionsTab, JobsTab, LaborTab, StatusTab } from './Jobs'
import { ProdOrdersTab } from './ProdOrders'
import { ProcessesTab, StagesTab } from './TechCards'

// MoySklad "Производство" tuzilmasi
// Kundalik ish tablari oldinda; ma'lumotnomalar (REF) oxirida, ajratuvchi bilan
const TABS = [
  ['dash', t("Dashboard")],
  ['jobs', t("Topshiriqlar")],
  ['orders', t("Ishlab chiqarish buyurtmalari")],
  ['status', t("Ishlab chiqarish holati")],
  ['board', t("Bo'lim ekrani")],
  ['completions', t("Bosqichlarni bajarish")],
  ['labor', t("Mehnatga haq")],
  ['processes', t("Texjarayonlar")],
  ['stages', t("Bosqichlar")],
]
const REF = new Set(['processes', 'stages'])

export default function ProductionPage() {
  const { user } = useAuth()
  const [sp, setSp] = useSearchParams()
  const tabs = TABS.filter(([k]) => can(user, `production.${k}`))
  const [tab, setTab] = useState(() => {
    const v = sp.get('tab') || sessionStorage.getItem('production.tab')
    if (tabs.some(([k]) => k === v)) return v
    // ishchi (topshiriq va buyurtmalarni ko'rmaydi) — avval o'z ishlari ekrani ochiladi
    const manages = tabs.some(([k]) => k === 'dash' || k === 'jobs' || k === 'orders')
    return !manages && tabs.some(([k]) => k === 'board') ? 'board' : tabs[0]?.[0]
  })
  const pick = (k) => { setTab(k); sessionStorage.setItem('production.tab', k) }

  // faqat Bo'lim ekrani ochiq (ishchi) — tablarsiz, to'g'ridan-to'g'ri o'sha ekran
  if (tabs.length === 1 && tab === 'board') return <DeptBoard />

  return (
    <>
      {/* bir xil tartib (Buyurtmalar, Sotuvlar, Ombor, Moliya kabi): tepada tablar, ostida tanlangan tab sarlavhasi.
          O'z sarlavhasi bor tablar (buyurtmalar — amallar bilan, bo'lim ekrani) ikki marta sarlavha chiqarmaydi */}
      <div className="tabs section-tabs">
        {tabs.map(([k, l], i) => (
          <Fragment key={k}>
            {REF.has(k) && !REF.has(tabs[i - 1]?.[0]) && i > 0 && <span className="tab-sep" aria-hidden="true" />}
            <button className={'btn' + (tab === k ? ' active' : '')} onClick={() => pick(k)}>{t(l)}</button>
          </Fragment>
        ))}
      </div>
      {tab !== 'orders' && tab !== 'board' && <div className="page-head"><h1>{t(tabs.find(([k]) => k === tab)?.[1] || '')}</h1></div>}
      {tab === 'dash' && <ProductionDashboard title={false} />}
      {tab === 'jobs' && <JobsTab onManual={(po) => { pick('orders'); setSp({ po: String(po.id), start: '1' }) }} />}
      {tab === 'orders' && <ProdOrdersTab />}
      {tab === 'completions' && <CompletionsTab />}
      {tab === 'labor' && <LaborTab />}
      {tab === 'processes' && <ProcessesTab />}
      {tab === 'stages' && <StagesTab />}
      {tab === 'status' && <StatusTab />}
      {tab === 'board' && <DeptBoard />}
    </>
  )
}
