import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { can, canCreate, canEdit, useAuth } from '../../auth'
import { CustomFieldsManager, useCustomFields } from '../../components/CustomFields'
import PageSettings, { usePageSettings } from '../../components/PageSettings'
import { Modal, Stat, useFetch } from '../../components/ui'
import { ReportCurrencySwitch, useReportCurrency } from '../../currency'
import { t } from '../../i18n'
import OrderCalendar from './OrderCalendar'
import OrderForm from './OrderForm'
import OrderKanban from './OrderKanban'
import OrdersProfit from './OrdersProfit'
import OrderList, { MONEY_COLUMNS, ORDER_COLUMNS, ORDER_FILTERS } from './OrderList'
import { OrderStatesManager } from './OrderStates'
import Icon from '../../components/Icon'

const VIEWS = [
  ['list', t("Ro'yxat")],
  ['kanban', t("Ustunlar")],
  ['calendar', t("Kalendar")],
]
const SECTIONS = [
  // standart holatda yopiq: kartalar butun kompaniya bo'yicha (Moliyada bor), filtr — "Filtr" tugmasi bilan ochiladi
  { key: 'stats', label: t("Moliya kartochkalari (qarz, kassa)"), hidden: true },
  { key: 'filters', label: t("Filtrlar paneli"), hidden: true },
]

// eslint-disable-next-line react-refresh/only-export-components
export function useRefs() {
  const clients = useFetch('/crm/counterparties/', { is_active: true })
  const users = useFetch('/auth/users-lookup/')
  return { clients: clients.data || [], users: users.data || [], reloadClients: clients.reload }
}

export default function OrdersPage({ tab = 'list' }) {
  const nav = useNavigate()
  const { user } = useAuth()
  if (!can(user, 'orders.profit')) return <OrdersMain />
  if (!can(user, 'orders')) return <OrdersProfit />
  return (
    <>
      <div className="tabs section-tabs">
        {[['list', t('Buyurtmalar'), '/orders'], ['profit', t('Buyurtmalar foydasi'), '/orders/profit']].map(([k, l, to]) => (
          <button key={k} className={'btn' + (tab === k ? ' active' : '')} onClick={() => nav(to)}>{l}</button>
        ))}
      </div>
      {tab === 'profit' ? <OrdersProfit /> : <OrdersMain />}
    </>
  )
}

function OrdersMain() {
  const nav = useNavigate()
  const [mode, setMode] = useState(() => localStorage.getItem('orders.view') || 'list')
  const [showForm, setShowForm] = useState(false)
  const [fieldsMgr, setFieldsMgr] = useState(false)
  const [statesMgr, setStatesMgr] = useState(false)
  const [stamp, setStamp] = useState(0)
  const { user } = useAuth()
  const showMoney = can(user, 'finance.summary')
  const fields = useCustomFields('order', stamp)
  const view = usePageSettings('orders', {
    columns: [...ORDER_COLUMNS.filter((c) => can(user, 'orders.amount') || !MONEY_COLUMNS.includes(c.key)), ...fields.filter((x) => x.show_in_list).map((x) => ({ key: `x_${x.key}`, label: x.name }))],
    sections: SECTIONS,
    filters: [...ORDER_FILTERS.filter((x) => (x.key !== 'has_debt' || can(user, 'orders.amount')) && (x.key !== 'negative_profit' || can(user, 'orders.profit'))),
      ...fields.filter((x) => x.filterable).map((x) => ({ key: `x_${x.key}`, label: x.name, hidden: true }))],
  })
  // qarzlar — MoySklad kabi bitta saldo, hisobot valyutasida (bugungi kurs)
  const display = useReportCurrency()
  const summary = useFetch(showMoney && view.show('stats') ? '/finance/summary/' : null, { stamp, display })
  const refs = useRefs()

  const switchView = (v) => {
    setMode(v)
    localStorage.setItem('orders.view', v)
  }
  const refresh = () => setStamp((s) => s + 1)

  return (
    <>
      <div className="page-head">
        <h1>{t('Buyurtmalar')}</h1>
        {canCreate(user, 'orders') && <button className="btn primary" onClick={() => setShowForm(true)}><Icon name="plus" size={16} /> {t('Buyurtma')}</button>}
        <button className={'btn' + (view.show('filters') ? ' active' : '')} onClick={() => view.toggle('filters')}><Icon name="filter" size={15} /> {t('Filtr')}</button>
        <div className="segmented">
          {VIEWS.map(([k, l]) => (
            <button key={k} className={mode === k ? 'active' : ''} onClick={() => switchView(k)}>{t(l)}</button>
          ))}
        </div>
        <span className="grow" />
        {showMoney && <ReportCurrencySwitch compact />}
        <PageSettings view={view} extra={<>
          {canEdit(user, 'orders.states') && <button className="link-btn small" onClick={() => setStatesMgr(true)}>{t('Statuslarni boshqarish…')}</button>}
          {canEdit(user, 'settings.fields') && <button className="link-btn small" onClick={() => setFieldsMgr(true)}>{t("Qo'shimcha maydonlar…")}</button>}
        </>} />
      </div>

      {mode === 'list' && showMoney && view.show('stats') && summary.data && (
        <div className="stats">
          <Stat label={t('Mijozlar qarzi (debitor)')} bag={summary.data.client_debts} />
          <Stat label={t('Yetkazuvchilarga qarz (kreditor)')} bag={summary.data.supplier_debts} />
          <Stat label={t("Kassa/bank qoldig'i")} bag={summary.data.balances.total} to={display} />
        </div>
      )}

      {mode === 'list' && <OrderList refs={refs} stamp={stamp} view={view} fields={fields} onChanged={refresh} />}
      {mode === 'kanban' && <OrderKanban stamp={stamp} />}
      {mode === 'calendar' && <OrderCalendar stamp={stamp} />}

      {showForm && (
        <OrderForm
          refs={refs}
          fields={fields}
          onClose={() => setShowForm(false)}
          onSaved={() => { setShowForm(false); refresh() }}
          onCreated={(d) => { setShowForm(false); nav(`/orders/${d.id}`) }}
        />
      )}
      {statesMgr && <OrderStatesManager onClose={() => { setStatesMgr(false); refresh() }} />}
      {fieldsMgr && (
        <Modal noGuard title={t("Buyurtma: qo'shimcha maydonlar")} onClose={() => { setFieldsMgr(false); refresh() }} wide>
          <CustomFieldsManager entity="order" />
          <p className="hint">{t("Masalan: Shartnoma summasi, Sotuv operatori, Ishlab chiqarish bo'limi (PVX/TERMO), Montaj komandasi, Chempion…")}</p>
        </Modal>
      )}
    </>
  )
}
