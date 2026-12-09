// Mahsulot belgisi (Akfa ERP by Finora Systems): kvadrat "A" belgi va to'liq logo — sayt, kirish oynasi va menyuda bir xil.
import logo from '../assets/brand/logo-900.png'
import mark from '../assets/brand/mark-256.png'

export function BrandMark({ size = 32, className = '' }) {
  return <img src={mark} alt="" width={size} height={size} className={'brand-mark ' + className} draggable={false} />
}

export function BrandLogo({ height = 34, className = '' }) {
  return <img src={logo} alt="Akfa ERP by Finora Systems" height={height} className={'brand-logo ' + className} draggable={false} />
}
