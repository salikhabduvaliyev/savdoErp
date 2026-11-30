// Xaridlar (MoySklad "Закупки"): yetkazuvchiga buyurtma → qabul qilish → qaytarish
import { useNavigate, useParams } from 'react-router-dom'
import { can, useAuth } from '../../auth'
import { t } from '../../i18n'
import { DocList } from '../warehouse/StockDocs'

const TABS = [['orders', 'purchase_order', t('Yetkazuvchiga buyurtmalar'), 'purchase_orders'], ['supplies', 'supply', t('Qabul qilish'), 'supplies'],
  ['returns', 'purchase_return', t('Yetkazuvchiga qaytarish'), 'purchase_returns']]

export default function PurchasesPage() {
  const { tab: tabParam } = useParams()
  const nav = useNavigate()
  const { user } = useAuth()
  const tabs = TABS.filter(([, , , key]) => can(user, key))
  const cur = tabs.find(([k]) => k === tabParam) || tabs.find(([k]) => k === 'supplies') || tabs[0]
  return (
    <>
      <div className="tabs section-tabs">
        {tabs.map(([k, , l]) => <button key={k} className={'btn' + (cur[0] === k ? ' active' : '')} onClick={() => nav(`/purchases/${k}`)}>{l}</button>)}
      </div>
      <DocList key={cur[1]} type={cur[1]} />
    </>
  )
}
