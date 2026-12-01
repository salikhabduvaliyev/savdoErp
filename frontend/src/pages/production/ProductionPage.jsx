import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { DeptBoard } from './Board'
import { CompletionsTab, JobsTab, LaborTab, StatusTab } from './Jobs'
import { ProdOrdersTab } from './ProdOrders'
import { ProcessesTab, StagesTab } from './TechCards'

// MoySklad "Производство" tuzilmasi
const TABS = [
  ['jobs', t("Topshiriqlar")],
  ['orders', t("Ishlab chiqarish buyurtmalari")],
  ['completions', t("Bosqichlarni bajarish")],
  ['labor', t("Mehnatga haq")],
  ['processes', t("Texjarayonlar")],
  ['stages', t("Bosqichlar")],
  ['status', t("Ishlab chiqarish holati")],
  ['board', t("Bo'lim ekrani")],
]

export default function ProductionPage() {
  const { user } = useAuth()
  const [sp, setSp] = useSearchParams()
  const tabs = TABS.filter(([k]) => can(user, `production.${k}`))
  const [tab, setTab] = useState(() => {
    const v = sp.get('tab') || sessionStorage.getItem('production.tab')
    if (tabs.some(([k]) => k === v)) return v
    // ishchi (topshiriq va buyurtmalarni ko'rmaydi) — avval o'z ishlari ekrani ochiladi
    const manages = tabs.some(([k]) => k === 'jobs' || k === 'orders')
    return !manages && tabs.some(([k]) => k === 'board') ? 'board' : tabs[0]?.[0]
  })
  const pick = (k) => { setTab(k); sessionStorage.setItem('production.tab', k) }

  // faqat Bo'lim ekrani ochiq (ishchi) — tablarsiz, to'g'ridan-to'g'ri o'sha ekran
  if (tabs.length === 1 && tab === 'board') return <DeptBoard />

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Ishlab chiqarish')}</h1>
          <div className="page-sub">{t("Buyurtmalar, topshiriqlar, bosqichlar va mehnatga haq")}</div>
        </div>
      </div>
      <div className="tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => pick(k)}>{t(l)}</button>)}
      </div>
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
