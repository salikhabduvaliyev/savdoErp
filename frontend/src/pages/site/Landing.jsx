import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import api from '../../api'
import Icon from '../../components/Icon'
import { AppQr, appLink, isAndroid, isPhone, useMobileApp } from '../../components/MobileApp'
import { Count, spaced, useReveal, useTitle } from './motion'
import './landing.css'

const PERIODS = [['m1', '1 oy', 0], ['m3', '3 oy', 3], ['m6', '6 oy', 6], ['m12', '12 oy', 12]]
const sum = (n) => spaced(Math.round(n).toLocaleString('ru-RU'))
const discountOf = (plan, months) => (months ? plan[`discount_${months}`] || 0 : 0)

const ICONS = {
  orders: <><path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2" /><rect x="9" y="3" width="6" height="4" rx="1" /><path d="M9 12h6M9 16h4" /></>,
  factory: <path d="M2 20h20M4 20V10l5 3V10l5 3V6l6 4v10" />,
  box: <><path d="M21 8 12 3 3 8v8l9 5 9-5z" /><path d="m3 8 9 5 9-5M12 13v8" /></>,
  card: <><rect x="2" y="6" width="20" height="13" rx="2" /><path d="M2 10h20M6 15h4" /></>,
  bag: <><path d="M6 2 3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4z" /><path d="M3 6h18M16 10a4 4 0 0 1-8 0" /></>,
  team: <><circle cx="9" cy="7" r="4" /><path d="M3 21v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2M16 3.1a4 4 0 0 1 0 7.8M21 21v-2a4 4 0 0 0-3-3.9" /></>,
}
const Svg = ({ children, w = 2 }) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={w} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{children}</svg>
const Check = () => <Svg w={2.4}><path d="m5 12 5 5L20 7" /></Svg>

const MODULES = [
  ['orders', 'Buyurtma va smeta', "Smeta, kanban va kalendar ko'rinishi.", ['Smetadan tannarx avtomatik', 'Avans va qarz nazorati']],
  ['factory', 'Ishlab chiqarish', "Texjarayon, bosqichlar va bo'lim ekrani.", ['Buyurtmaga material berish va qaytarish', 'Ishbay haq avtomatik']],
  ['box', 'Ombor', 'Qoldiq, rezerv, kirim-chiqim va inventarizatsiya.', ['Minimal qoldiq ogohlantirishi', "Omborlar orasida ko'chirish"]],
  ['card', 'Moliya', 'Kassa va bank, o\'zaro hisob-kitob, pul oqimi.', ['Foyda-zarar hisoboti', 'Hujjat sanasidagi kurs bilan']],
  ['bag', 'Savdo va xarid', 'Tovar, sotuv, qaytarish va yetkazuvchilar.', ['Buyurtmadan bir bosishda sotuv', 'Xarid narxi va tannarx']],
  ['team', 'Xodimlar va KPI', 'Tabel, ishbay, KPI va oylik vedomost.', ['Oyni yopish va qotirish', 'Sotuvchi, operator, ishlab chiqarish KPI']],
]

const FAQ = [
  ['Foydalanuvchi deganda kim hisoblanadi?', "Tizimga login bilan kiradigan har bir xodim. Faqat tabel, ishbay va oylikda turgan sex ishchilari (login'siz) to'lovga kirmaydi."],
  ['Birinchi oy bepulmi?', "Ha. Ariza tasdiqlangan kundan boshlab birinchi oy bepul — shu vaqtda integrator tizimni korxonangizga moslab sozlaydi."],
  ["To'lov kechiksa ma'lumotlarim nima bo'ladi?", "Hech narsa o'chmaydi. Balans tugasa tizim ko'rish rejimiga o'tadi; balans to'ldirilishi bilan darhol ochiladi va ish to'xtagan joyidan davom etadi."],
  ["Xodim qo'shilsa yoki ketsa to'lov o'zgaradimi?", "Tarifga kiradigan o'rinlardan ko'p xodim qo'shish uchun qo'shimcha o'rin olinadi — narx shu kundan kunlik hisoblanadi. Ketgan xodimning loginini bloklasangiz, o'rin bo'shaydi, tarixi saqlanadi."],
  ["Bir nechta filial bilan ishlasa bo'ladimi?", "Ha. Buyurtma, ombor, kassa va xodimlar filialga bog'lanadi, foydalanuvchiga faqat ruxsat etilgan filiallar ko'rinadi."],
  ["Dollar va so'mdagi qarzlar aralashib ketmaydimi?", "Yo'q. Har bir summa o'z valyutasida yuritiladi, hisobotlarda ikkalasi alohida ko'rsatiladi."],
  ["Telefondan ishlasa bo'ladimi?", 'Ha, tizim brauzerda ishlaydi va mobil ekranga moslashgan.'],
]

function Pricing() {
  const [plans, setPlans] = useState(null)
  const [period, setPeriod] = useState('m1')
  const [users, setUsers] = useState(7)
  const [swap, setSwap] = useState(false)
  const box = useRef(null)
  useEffect(() => {
    let live = true
    api.get('/core/public/plans/').then((r) => live && setPlans(r.data), () => live && setPlans([]))
    return () => { live = false }
  }, [])
  useReveal(box, [plans])
  const months = PERIODS.find((p) => p[0] === period)[2]
  // chegirma yorlig'i — hamma tarifda bir xil bo'lsa ko'rsatiladi
  const label = (m) => {
    if (!m || !plans?.length) return null
    const ds = new Set(plans.map((p) => discountOf(p, m)))
    return ds.size === 1 && [...ds][0] > 0 ? `−${[...ds][0]}%` : null
  }
  const pick = (k) => { setSwap(true); setTimeout(() => { setPeriod(k); setSwap(false) }, 150) }
  const k = (p) => 1 - discountOf(p, months) / 100
  // oylik: asosiy narx (N tagacha) + har bir qo'shimcha foydalanuvchi; serverdagi Plan.monthly_fee bilan bir xil
  const fee = (p, n) => Number(p.base_price) + Math.max(0, n - p.included_users) * Number(p.extra_user_price)
  const rows = useMemo(() => {
    const list = (plans || []).map((p) => ({ p, over: p.max_users > 0 && users > p.max_users, total: fee(p, users) * k(p) }))
    const best = list.filter((r) => !r.over).sort((a, b) => a.total - b.total)[0]
    return list.map((r) => ({ ...r, best: r === best }))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plans, users, months])
  const best = rows.find((r) => r.best)

  if (plans === null) return <div className="plans-empty">Narxlar yuklanmoqda…</div>
  if (!plans.length) {
    return (
      <div className="plans-empty rv">
        <b>Narxlar korxona hajmiga qarab kelishiladi.</b>
        <p className="muted" style={{ marginTop: 6 }}>Ariza qoldiring — integratorimiz bog&apos;lanib, sizga mos tarifni aytadi.</p>
        <Link className="btn primary" to="/register"><Icon name="user-plus" />Ariza qoldirish <span className="arr"><Icon name="next" size={17} /></span></Link>
      </div>
    )
  }
  return (
    <div ref={box}>
      <div className="billing" role="group" aria-label="To'lov davri">
        {PERIODS.map(([k, l, m]) => (
          <button key={k} type="button" className={period === k ? 'on' : ''} aria-pressed={period === k} onClick={() => pick(k)}>
            {l}{label(m) && <span>{label(m)}</span>}
          </button>
        ))}
      </div>
      <div className="plans auto">
        {plans.map((p, i) => {
          const d = discountOf(p, months)
          return (
            <div key={p.id} className={'plan rv' + (p.featured ? ' best' : '')} style={{ '--d': `${i * 0.08}s` }}>
              {p.featured && <div className="badge">Ko&apos;p tanlanadi</div>}
              <h3>{p.name}</h3>
              <p className="who">{p.tagline}</p>
              <div className="price">
                <b className={swap ? 'swap' : ''}>{sum(Number(p.base_price) * k(p))}</b> so&apos;m{d > 0 && <s>{sum(p.base_price)}</s>}
                <small>oyiga, {p.included_users} foydalanuvchigacha{d > 0 ? ` · ${months} oyga to'lansa −${d}%` : ''}</small>
              </div>
              <ul className="limits">
                <li><b>{p.included_users}</b> foydalanuvchi narxga kiradi</li>
                {Number(p.extra_user_price) > 0 && (!p.max_users || p.max_users > p.included_users) && (
                  <li>Har bir qo&apos;shimcha: <b>+{sum(Number(p.extra_user_price) * k(p))}</b> so&apos;m / oy</li>
                )}
                <li className="muted">{p.max_users ? `${p.max_users} foydalanuvchigacha` : 'Foydalanuvchilar soni cheklanmagan'}</li>
              </ul>
              <ul className="inc">{(p.features || []).map((f) => <li key={f}>{f}</li>)}</ul>
              <Link className={'btn ' + (p.featured ? 'primary' : 'ghost')} to={`/register?plan=${p.id}`}><Icon name="user-plus" />Ariza qoldirish</Link>
            </div>
          )
        })}
      </div>
      <div className="calc rv">
        <label>
          Tizimda nechta xodim ishlaydi?
          <input type="range" min="1" max="60" value={users} onChange={(e) => setUsers(Number(e.target.value))} aria-label="Foydalanuvchilar soni" />
          <output>{users}</output>
        </label>
        <div className="calc-rows">
          {rows.map(({ p, over, total, best: on }) => (
            <div key={p.id} className={'calc-row' + (over ? ' over' : '') + (on ? ' fit' : '')}>
              <span>{p.name}{over && ` — ${p.max_users} tagacha`}{on && <i className="fit-tag">Sizga mos</i>}</span>
              <b>{over ? '—' : `${sum(total)} so'm / oy`}</b>
            </div>
          ))}
        </div>
        <p className="sr-only" aria-live="polite">{best ? `${users} foydalanuvchi: ${best.p.name}, ${sum(best.total)} so'm oyiga` : ''}</p>
      </div>
      <p className="muted small-note">
        Tarif avtomatik: xodim qo&apos;shilsa yoki ketsa, foydalanuvchilar soniga mos eng arzon tarif o&apos;zi olinadi.
        To&apos;lov faqat tizimga kiradigan foydalanuvchilar soniga qarab. Login&apos;siz xodimlar (tabel, ishbay) bepul.
        O&apos;rnatish va o&apos;qitish integrator bilan alohida kelishiladi.
      </p>
    </div>
  )
}

/* Mobil ilova: faqat APK serverda bo'lsa ko'rinadi. Kompyuterda — QR, Android'da — yuklash tugmasi */
function MobileApp() {
  const info = useMobileApp()
  const ref = useRef(null)
  useReveal(ref, [info]) // blok API javobidan keyin paydo bo'ladi — animatsiya kuzatuvi shunda yoqiladi
  if (!info) return null
  return (
    <section className="block" id="ilova" ref={ref}>
      <div className="wrap split">
        <div className="rv">
          <div className="eyebrow">Mobil ilova</div>
          <h2 style={{ fontSize: 38, fontWeight: 800, marginTop: 10 }}>Sex va montajdagi xodimlar — telefonda</h2>
          <p style={{ fontSize: 17, color: 'var(--text-2)', marginTop: 14 }}>Usta topshirig&apos;ini telefondan bajarilgan deb belgilaydi, menejer mijozdan to&apos;lovni joyida qabul qiladi. Login va parol saytdagi bilan bir xil.</p>
          <ul className="checks">
            {["Topshiriqlar: boshlash, to'xtatish, bajarildi", "Buyurtmalar, qarz va to'lov qabul qilish", "Ombor qoldig'i va ishbay haqi"].map((x) => <li key={x}><Check />{x}</li>)}
          </ul>
          {isAndroid() && <a className="btn primary" href={info.url} style={{ marginTop: 22 }}><Icon name="download" />Ilovani yuklab olish</a>}
          <p className="muted" style={{ marginTop: 12, fontSize: 14 }}>Android · versiya {info.version} · {String(info.size_mb).replace('.', ',')} MB{isPhone() && !isAndroid() ? " · iPhone uchun hozircha yo'q" : ''}</p>
        </div>
        {!isPhone() && (
          <div className="app-qr-box rv" style={{ '--d': '.12s' }}>
            <AppQr text={appLink(info)} size={176} />
            <b>Telefon kamerasi bilan skanerlang</b>
            <span>yoki telefonda oching:<br /><b className="app-qr-link">{appLink(info).replace(/^https?:\/\//, '')}</b></span>
          </div>
        )}
      </div>
    </section>
  )
}

export default function Landing() {
  useTitle('FinoraSystems Akfa ERP — buyurtmadan tannarxgacha, bitta tizimda')
  const root = useRef(null)
  const [scrolled, setScrolled] = useState(false)
  const [menu, setMenu] = useState(false)
  useReveal(root)
  useEffect(() => {
    if (!menu) return undefined
    const esc = (e) => { if (e.key === 'Escape') setMenu(false) }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [menu])
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 8)
    on()
    window.addEventListener('scroll', on, { passive: true })
    return () => window.removeEventListener('scroll', on)
  }, [])
  // /#narxlar kabi havola bilan kelinsa — o'sha bo'limga
  useEffect(() => {
    if (window.location.hash) setTimeout(() => document.querySelector(window.location.hash)?.scrollIntoView(), 50)
  }, [])

  return (
    <div className="lp" ref={root}>
      <header className={scrolled ? 'scrolled' : ''}>
        <div className="wrap">
          <Link className="logo" to="/"><b>F</b><span className="logo-t"><i>FinoraSystems </i>Akfa ERP</span></Link>
          <nav id="lp-nav" className={'lp-nav' + (menu ? ' open' : '')} aria-label="Asosiy" onClick={(e) => e.target.closest('a') && setMenu(false)}>
            <a href="#imkoniyatlar"><span className="mi"><Icon name="sparkles" /></span>Imkoniyatlar</a>
            <a href="#tannarx"><span className="mi"><Icon name="calculator" /></span>Tannarx</a>
            <a href="#ulanish"><span className="mi"><Icon name="rocket" /></span>Ulanish</a>
            <a href="#narxlar"><span className="mi"><Icon name="tags" /></span>Narxlar</a>
            <a href="#savollar"><span className="mi"><Icon name="help" /></span>Savollar</a>
            <Link className="nav-login" to="/login"><span className="mi"><Icon name="login" /></span>Tizimga kirish</Link>
          </nav>
          <div className="actions">
            <Link className="btn ghost sm" to="/login"><Icon name="login" size={17} />Kirish</Link>
            <Link className="btn primary sm" to="/tanishuv"><Icon name="tour" size={17} /><span className="long">Tizim bilan tanishish</span><span className="short">Tanishuv</span></Link>
            <button type="button" className="menu-btn" aria-expanded={menu} aria-controls="lp-nav" aria-label={menu ? 'Menyuni yopish' : 'Menyu'} onClick={() => setMenu(!menu)}>
              <Svg>{menu ? <path d="M6 6l12 12M18 6 6 18" /> : <path d="M4 7h16M4 12h16M4 17h16" />}</Svg>
            </button>
          </div>
        </div>
      </header>

      <main>
        <section className="hero">
          <div className="wrap hero-grid">
            <div>
              <div className="eyebrow">Rom-eshik va alyumin ishlab chiqarish uchun ERP</div>
              <h1>Buyurtmadan <span>tannarxgacha</span> — bitta tizimda</h1>
              <p className="lead">Smeta, ishlab chiqarish, ombor, kassa va xodimlar oyligi bir joyda. Har bir buyurtma qancha foyda keltirganini taxmin emas, aniq raqamda ko&apos;rasiz.</p>
              <div className="cta">
                <Link className="btn primary" to="/tanishuv"><Icon name="tour" />Tizim bilan tanishish <span className="arr"><Icon name="next" size={17} /></span></Link>
                <a className="btn ghost" href="#narxlar"><Icon name="tags" />Narxlarni ko&apos;rish</a>
              </div>
              <p className="note muted">O&apos;rnatish, ma&apos;lumot ko&apos;chirish va xodimlarni o&apos;qitishni o&apos;zimiz qilamiz · <span className="free">Birinchi oy bepul</span></p>
            </div>

            <div className="preview" role="img" aria-label="Tizim ko'rinishi namunasi: direktor paneli — tushum, foyda, qarz va buyurtmalar">
              <div className="pv-bar"><i /><i /><i /><span>Direktor paneli</span></div>
              <div className="pv">
                <div className="pv-side">
                  <div className="logo"><b>F</b>Akfa ERP</div>
                  {['Dashboard', 'Buyurtmalar', 'Sotuvlar', 'Ishlab chiqarish', 'Ombor', 'Moliya', 'Xodimlar'].map((x, i) => <span key={x} className={i ? '' : 'on'}>{x}</span>)}
                </div>
                <div className="pv-main">
                  <div className="pv-head"><h4>Dekabr, 2026</h4><span className="tag b">Bosh ofis</span></div>
                  <div className="pv-kpis">
                    <div className="kpi"><small>Tushum</small><div><Count to={482} suffix=" mln" /></div><em>▲ 12%</em></div>
                    <div className="kpi"><small>Sof foyda</small><div><Count to={96.4} decimals={1} suffix=" mln" /></div><em>▲ 8%</em></div>
                    <div className="kpi"><small>Debitor qarz</small><div><Count to={14250} prefix="$" /></div><small>23 mijoz</small></div>
                    <div className="kpi"><small>Ishlab chiqarishda</small><div><Count to={37} /></div><small>buyurtma</small></div>
                  </div>
                  <div className="pv-table">
                    <table>
                      <thead><tr><th>№</th><th>Mijoz</th><th className="hide-sm">Bosqich</th><th>Holat</th><th className="num">Summa</th><th className="num hide-sm">Foyda</th></tr></thead>
                      <tbody>
                        <tr><td>1048</td><td>Jasur Karimov</td><td className="hide-sm">Yig&apos;ish</td><td><span className="tag a">Ishlab chiqarishda</span></td><td className="num">18 400 000</td><td className="num hide-sm">3 920 000</td></tr>
                        <tr><td>1047</td><td>&quot;Nur Qurilish&quot; MChJ</td><td className="hide-sm">Montaj</td><td><span className="tag g">Tayyor</span></td><td className="num">$6 800</td><td className="num hide-sm">$1 310</td></tr>
                        <tr><td>1046</td><td>Dilnoza Rahimova</td><td className="hide-sm">Kesish</td><td><span className="tag a">Ishlab chiqarishda</span></td><td className="num">9 750 000</td><td className="num hide-sm">2 140 000</td></tr>
                        <tr><td>1045</td><td>&quot;Sharq Invest&quot;</td><td className="hide-sm">Smeta</td><td><span className="tag b">Yangi</span></td><td className="num">$12 300</td><td className="num hide-sm">—</td></tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <div className="facts">
          <div className="wrap">
            {[["So'm va USD alohida", 'Qarz ham, foyda ham ikki valyutada'], ['Filiallar', "Har filial o'z kassasi va ombori bilan"],
              ['Rollar va huquqlar', "Har xodim faqat o'z bo'limini ko'radi"], ["O'rnatib beramiz", 'Integrator korxonangizga moslab sozlaydi']].map(([b, s], i) => (
              <div key={b} className="fact rv" style={{ '--d': `${i * 0.08}s` }}><b>{b}</b><span>{s}</span></div>
            ))}
          </div>
        </div>

        <section className="block" id="imkoniyatlar">
          <div className="wrap">
            <div className="sec-head rv">
              <div className="eyebrow">Imkoniyatlar</div>
              <h2>Korxonaning har bir bo&apos;limi bitta oqimda</h2>
              <p>Buyurtma kiritilgandan to pul kassaga tushguncha — ma&apos;lumot qayta yozilmaydi, bo&apos;limdan bo&apos;limga o&apos;zi o&apos;tadi.</p>
            </div>
            <div className="modules">
              {MODULES.map(([ic, h, p, li], i) => (
                <div key={h} className="mod rv" style={{ '--d': `${(i % 3) * 0.08}s` }}>
                  <div className="ic"><Svg>{ICONS[ic]}</Svg></div>
                  <h3>{h}</h3>
                  <p>{p}</p>
                  <ul>{li.map((x) => <li key={x}>{x}</li>)}</ul>
                </div>
              ))}
            </div>
          </div>
        </section>

        <section className="block alt" id="tannarx">
          <div className="wrap split">
            <div className="rv">
              <div className="eyebrow">Tannarx</div>
              <h2 style={{ fontSize: 38, fontWeight: 800, marginTop: 10 }}>Har bir buyurtma qancha foyda berganini biling</h2>
              <p style={{ fontSize: 17, color: 'var(--text-2)', marginTop: 14 }}>Rejaviy tannarx smetadan, haqiqiy tannarx esa ombordan chiqqan material va yozilgan ishbay haqdan yig&apos;iladi.</p>
              <ul className="checks">
                {['Reja va fakt yonma-yon', "Brak va ortiqcha sarf darhol ko'rinadi", 'Qarz ikki marta hisoblanmaydi'].map((x) => <li key={x}><Check />{x}</li>)}
              </ul>
            </div>
            <div className="flow" aria-label="Buyurtma tannarxi namunasi">
              <div className="flow-step rv" style={{ '--d': '0s' }}><span className="n">1</span><div><b>Smeta</b><span>Profil, oyna, furnitura</span></div><div className="sum">18 400 000<small>sotuv narxi</small></div></div>
              <div className="flow-step rv" style={{ '--d': '.12s' }}><span className="n">2</span><div><b>Material chiqimi</b><span>Ombordan, o&apos;rtacha narxda</span></div><div className="sum">11 260 000<small>material</small></div></div>
              <div className="flow-step rv" style={{ '--d': '.24s' }}><span className="n">3</span><div><b>Ishbay haq</b><span>Kesish, yig&apos;ish, montaj</span></div><div className="sum">3 220 000<small>mehnat</small></div></div>
              <div className="flow-step rv profit" style={{ '--d': '.36s', borderColor: 'var(--green)', background: 'var(--green-soft)' }}>
                <span className="n" style={{ background: 'var(--green)' }}>✓</span><div><b>Sof foyda</b><span>Buyurtma №1048</span></div>
                <div className="sum" style={{ color: 'var(--green)' }}><Count to={3920000} /><small>21,3%</small></div>
              </div>
            </div>
          </div>
        </section>

        <section className="block" id="ulanish">
          <div className="wrap">
            <div className="sec-head rv">
              <div className="eyebrow">Ulanish</div>
              <h2>Tizimni o&apos;zingiz sozlamaysiz — integratorimiz o&apos;rnatib beradi</h2>
              <p>Odatda kelishilgandan ishga tushguncha 1–2 hafta o&apos;tadi. Shu vaqtda korxonangiz jarayoni tizimga ko&apos;chiriladi.</p>
            </div>
            <div className="steps four">
              {[['Ariza va tanishuv', "Ariza qoldirasiz, korxonangizga kelamiz yoki onlayn ko'rsatamiz."],
                ['Sozlash', 'Filiallar, omborlar, rollar, texjarayon bosqichlari va hisob-kitob qoidalari.'],
                ["Ma'lumot ko'chirish", "Ombor qoldiqlari, mijozlar va qarzlar Excel'dan yuklanadi."],
                ["O'qitish va qo'llab-quvvatlash", "Har bir bo'lim xodimi o'z ekranida o'qitiladi, keyin yonida turamiz."]].map(([h, p], i) => (
                <div key={h} className="step rv" style={{ '--d': `${i * 0.08}s` }}><h3>{h}</h3><p>{p}</p></div>
              ))}
            </div>
          </div>
        </section>

        <MobileApp />

        <section className="block alt" id="narxlar">
          <div className="wrap">
            <div className="sec-head rv">
              <div className="eyebrow">Narxlar</div>
              <h2>Jamoangiz hajmiga mos tarif</h2>
              <p>Har tarifga ma&apos;lum sondagi foydalanuvchi kiradi, undan keyingi har biri alohida. Tarifni o&apos;zingiz tanlaysiz yoki tizim xodimlar soniga qarab eng arzonini tanlaydi. To&apos;lov balansga tushadi va darhol ishlaydi, har kuni kunlik narx yechiladi — oldindan bir necha oyga to&apos;lansa bonus.</p>
            </div>
            <Pricing />
          </div>
        </section>

        <section className="block alt" id="savollar" style={{ paddingTop: 0 }}>
          <div className="wrap">
            <div className="sec-head rv"><div className="eyebrow">Savollar</div><h2>Ko&apos;p so&apos;raladigan savollar</h2></div>
            <div className="faq">
              {FAQ.map(([q, a], i) => (
                <details key={q} className="rv" style={{ '--d': `${i * 0.05}s` }}><summary>{q}</summary><p>{a}</p></details>
              ))}
            </div>
          </div>
        </section>

        <section className="block" style={{ paddingBottom: 0 }}>
          <div className="wrap">
            <div className="cta-band rv">
              <div>
                <h2>Korxonangizni bitta tizimga o&apos;tkazing</h2>
                <p>Ariza qoldiring — o&apos;rnatish, sozlash va o&apos;qitishni o&apos;zimiz qilamiz. Birinchi oy bepul.</p>
              </div>
              <div className="cta">
                <Link className="btn on-dark" to="/register"><Icon name="user-plus" />Kompaniya ochish</Link>
                <Link className="btn on-dark-ghost" to="/tanishuv"><Icon name="tour" />Tizim bilan tanishish</Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer>
        <div className="wrap">
          <div>© 2026 FinoraSystems Akfa ERP</div>
          <nav aria-label="Pastki">
            <a href="#imkoniyatlar"><Icon name="sparkles" size={16} />Imkoniyatlar</a>
            <a href="#narxlar"><Icon name="tags" size={16} />Narxlar</a>
            <Link to="/tanishuv"><Icon name="tour" size={16} />Tanishuv</Link>
            <Link to="/login"><Icon name="login" size={16} />Kirish</Link>
          </nav>
        </div>
      </footer>
    </div>
  )
}
