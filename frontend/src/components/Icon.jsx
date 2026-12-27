// Zamonaviy chiziqli ikonlar (lucide). Nom bo'yicha: <Icon name="edit" />
import {
  ArrowLeft, ArrowLeftRight, BadgeDollarSign, Calculator, BookOpen, Building2, CalendarDays, Check, ChevronDown, ChevronUp, ChevronLeft, ChevronRight, Copy, Download, Eye, Factory,
  Filter, Gauge, HandCoins, Info, ListPlus, KeyRound, LayoutDashboard, LockKeyhole, LogOut, MapPin, Menu, MoreHorizontal, Package, PanelLeft, Pencil,
  Plus, Printer, ReceiptText, RefreshCw, Save, Search, Server, Settings, ShieldCheck, ShoppingCart, SlidersHorizontal,
  Trash2, TriangleAlert, Truck, Upload, User, Users, UsersRound, Wallet, Warehouse, X,
  ArrowRight, Ban, CircleCheck, CircleHelp, Compass, CreditCard, ExternalLink, FileText, Gift, History, Landmark, Layers, LogIn,
  Mail, Phone, Pin, PinOff, Rocket, SendHorizontal, Smartphone, Sparkles, Square, Tags, Timer, UserPlus, Zap,
} from 'lucide-react'
import { t } from '../i18n'

const ICONS = {
  // bo'limlar
  dashboard: LayoutDashboard,
  'production-dashboard': Gauge,
  orders: ReceiptText,
  sales: ShoppingCart,
  products: Package,
  production: Factory,
  purchases: Truck,
  warehouse: Warehouse,
  finance: Wallet,
  hr: HandCoins,
  counterparties: Users,
  company: Building2,
  settings: Settings,
  platform: Server,
  // umumiy
  branch: MapPin,
  menu: Menu,
  sidebar: PanelLeft,
  logout: LogOut,
  key: KeyRound,
  lock: LockKeyhole,
  user: User,
  roles: ShieldCheck,
  sliders: SlidersHorizontal,
  currency: BadgeDollarSign,
  book: BookOpen,
  ai: Sparkles,
  pin: Pin,
  unpin: PinOff,
  send: SendHorizontal,
  stop: Square,
  chevron: ChevronLeft,
  'chevron-down': ChevronDown,
  'chevron-up': ChevronUp,
  'chevron-right': ChevronRight,
  back: ArrowLeft,
  plus: Plus,
  calendar: CalendarDays,
  check: Check,
  edit: Pencil,
  delete: Trash2,
  close: X,
  save: Save,
  copy: Copy,
  view: Eye,
  print: Printer,
  search: Search,
  filter: Filter,
  refresh: RefreshCw,
  more: MoreHorizontal,
  download: Download,
  transfer: ArrowLeftRight,
  'list-plus': ListPlus,
  calculator: Calculator,
  team: UsersRound,
  upload: Upload,
  alert: TriangleAlert,
  info: Info,
  // sayt, tarif va to'lov
  next: ArrowRight,
  external: ExternalLink,
  login: LogIn,
  tour: Compass,
  tags: Tags,
  plans: Layers,
  card: CreditCard,
  bank: Landmark,
  invoice: FileText,
  history: History,
  approve: CircleCheck,
  reject: Ban,
  help: CircleHelp,
  gift: Gift,
  timer: Timer,
  rocket: Rocket,
  sparkles: Sparkles,
  zap: Zap,
  mail: Mail,
  phone: Phone,
  smartphone: Smartphone,
  'user-plus': UserPlus,
}

export default function Icon({ name, size = 18, strokeWidth = 1.9, className }) {
  const C = ICONS[name]
  if (!C) return null
  return <C size={size} strokeWidth={strokeWidth} className={className} aria-hidden="true" />
}

/** Faqat ikonli tugma: matn tooltip (title) sifatida chiqadi. */
export function IconBtn({ icon, title, onClick, danger, disabled, type = 'button', size = 16 }) {
  return (
    <button type={type} className={'icon-act' + (danger ? ' danger' : '')} onClick={onClick} title={t(title)} aria-label={t(title)} disabled={disabled}>
      <Icon name={icon} size={size} />
    </button>
  )
}
