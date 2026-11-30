import { useState } from 'react'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { ProductionDashboard, PurchaseRequests } from './Board'

// Ishlab chiqarish nazorati: ko'rsatkichlar va material zayavkalari
const TABS = [
  ['dash', t("Ko'rsatkichlar"), 'production.dash'],
  ['requests', t("Material zayavkalari"), 'production.requests'],
]

export default function ProductionDashboardPage() {
  const { user } = useAuth()
  const tabs = TABS.filter(([, , key]) => can(user, key))
  const [tab, setTab] = useState(() => {
    const v = sessionStorage.getItem('production-dash.tab')
    return tabs.some(([k]) => k === v) ? v : tabs[0]?.[0]
  })
  const pick = (k) => { setTab(k); sessionStorage.setItem('production-dash.tab', k) }

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t('Ishlab chiqarish dashboard')}</h1>
          <div className="page-sub">{t("Reja bajarilishi, bo'limlar yuklamasi, material sarfi va zayavkalar")}</div>
        </div>
      </div>
      <div className="tabs">
        {tabs.map(([k, l]) => <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => pick(k)}>{l}</button>)}
      </div>
      {tab === 'dash' && <ProductionDashboard title={false} />}
      {tab === 'requests' && <PurchaseRequests />}
    </>
  )
}
