import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { can, useAuth } from './auth'
import Layout, { NAV, seesItem } from './components/Layout'
import { Loading } from './components/ui'
import Login from './pages/Login'
import Register from './pages/Register'
import { t } from './i18n'
import Icon from './components/Icon'

// Sahifalar alohida bo'laklarda (code-splitting) — faqat ochilganda yuklanadi
const OrdersPage = lazy(() => import('./pages/orders/OrdersPage'))
const OrderDetail = lazy(() => import('./pages/orders/OrderDetail'))
const SalesPage = lazy(() => import('./pages/sales/SalesPage'))
const ProductsPage = lazy(() => import('./pages/products/ProductsPage'))
const ProductionPage = lazy(() => import('./pages/production/ProductionPage'))
const PurchasesPage = lazy(() => import('./pages/purchases/PurchasesPage'))
const ProductionDashboardPage = lazy(() => import('./pages/production/ProductionDashboardPage'))
const WarehousePage = lazy(() => import('./pages/warehouse/WarehousePage'))
const FinancePage = lazy(() => import('./pages/finance/FinancePage'))
const HrPage = lazy(() => import('./pages/hr/HrPage'))
const ProfilePage = lazy(() => import('./pages/settings/ProfilePage'))
const DashboardPage = lazy(() => import('./pages/dashboard/DashboardPage'))
const CounterpartiesPage = lazy(() => import('./pages/counterparties/CounterpartiesPage'))
const CounterpartyPage = lazy(() => import('./pages/counterparties/CounterpartyPage'))
const CompanyPage = lazy(() => import('./pages/company/CompanyPage'))
const SettingsPage = lazy(() => import('./pages/settings/SettingsPage'))
const PlatformPage = lazy(() => import('./pages/platform/PlatformPage'))
const Landing = lazy(() => import('./pages/site/Landing'))
const Tour = lazy(() => import('./pages/site/Tour'))
const GuidePage = lazy(() => import('./pages/guide/GuidePage'))
const AiPage = lazy(() => import('./pages/ai/AiPage'))

/** Foydalanuvchi ko'ra oladigan birinchi bo'lim */
function home(user) {
  const preferred = ['/orders', '/sales', '/purchases', '/production', '/warehouse', '/finance']
  const all = NAV.flatMap((g) => g.items)
  const first = preferred.map((p) => all.find((i) => i.to === p)).find((i) => i && seesItem(user, i))
    || all.find((i) => !i.all && seesItem(user, i))
  return first ? first.to : '/no-access'
}

function NoAccess() {
  return <div className="card empty">{t("Sizga hech bir bo'limga huquq berilmagan. Rahbarga murojaat qiling.")}</div>
}

function Expired() {
  const { user, logout } = useAuth()
  const c = user.company
  return (
    <div className="lock-screen">
      <div className="card">
        <div style={{ fontSize: 40 }}>⏳</div>
        <h1 style={{ margin: '8px 0' }}>{t('Kompaniya bloklangan')}</h1>
        <p className="muted">
          <b>{c.name}</b>
          <br />{t("Tizimdan foydalanishni davom ettirish uchun platforma administratori bilan bog'laning. Ma'lumotlaringiz saqlanib qoladi.")}
        </p>
        <button className="btn" onClick={logout}><Icon name="logout" size={16} />{t("Chiqish")}</button>
      </div>
    </div>
  )
}

export default function App() {
  const { user, loading } = useAuth()
  if (loading) return <Loading />
  if (!user) {
    return (
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/tanishuv" element={<Tour />} />
          <Route path="/register" element={<Register />} />
          <Route path="*" element={<Login />} />
        </Routes>
      </Suspense>
    )
  }
  if (user.is_platform_admin) {
    return (
      <Routes>
        <Route path="/tanishuv" element={<Suspense fallback={<Loading />}><Tour /></Suspense>} />
        <Route element={<Layout platform />}>
          <Route path="/platform" element={<PlatformPage />} />
          <Route path="*" element={<Navigate to="/platform" replace />} />
        </Route>
      </Routes>
    )
  }
  if (!user.company) return <div className="lock-screen"><div className="card">{t("Foydalanuvchi kompaniyaga biriktirilmagan.")}</div></div>
  // muddati tugagan kompaniya kiradi va ko'radi (Layout'da ogohlantirish), bloklangani — yo'q
  if (!user.company.is_accessible && !user.company.read_only) return <Expired />

  // bo'lim — menyudagi qoidaning o'zi bilan; ichidagi tablarni sahifaning o'zi huquqqa qarab ko'rsatadi
  const open = (to) => seesItem(user, NAV.flatMap((g) => g.items).find((x) => x.to === to))
  const guard = (to, el) => (open(to) ? el : <Navigate to={home(user)} replace />)
  return (
    <Routes>
      <Route path="/tanishuv" element={<Suspense fallback={<Loading />}><Tour /></Suspense>} />
      <Route element={<Layout />}>
        <Route path="/dashboard" element={guard('/dashboard', <DashboardPage />)} />
        <Route path="/orders" element={guard('/orders', can(user, 'orders') ? <OrdersPage /> : <Navigate to="/orders/profit" replace />)} />
        <Route path="/orders/profit" element={can(user, 'orders.profit') ? <OrdersPage tab="profit" /> : <Navigate to={open('/orders') ? '/orders' : home(user)} replace />} />
        <Route path="/orders/:id" element={can(user, 'orders') ? <OrderDetail /> : <Navigate to={home(user)} replace />} />
        <Route path="/sales/:tab?" element={guard('/sales', <SalesPage />)} />
        <Route path="/purchases/:tab?" element={guard('/purchases', <PurchasesPage />)} />
        <Route path="/products" element={guard('/products', <ProductsPage />)} />
        <Route path="/production-dashboard" element={guard('/production-dashboard', <ProductionDashboardPage />)} />
        <Route path="/production" element={guard('/production', <ProductionPage />)} />
        <Route path="/warehouse/:tab?" element={guard('/warehouse', <WarehousePage />)} />
        <Route path="/finance" element={guard('/finance', <FinancePage />)} />
        <Route path="/hr" element={guard('/hr', <HrPage />)} />
        <Route path="/counterparties" element={guard('/counterparties', <CounterpartiesPage />)} />
        <Route path="/counterparties/:id" element={guard('/counterparties', <CounterpartyPage />)} />
        <Route path="/company" element={guard('/company', <CompanyPage />)} />
        <Route path="/settings" element={guard('/settings', <SettingsPage />)} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/ai/:tab?" element={guard('/ai', <AiPage />)} />
        <Route path="/guide/:id?" element={<GuidePage />} />
        <Route path="/no-access" element={<NoAccess />} />
        <Route path="*" element={<Navigate to={home(user)} replace />} />
      </Route>
    </Routes>
  )
}
