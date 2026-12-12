/* Qo'llanma: bo'limlar, boblar va rasmlar.
   - need: bob kimga ko'rinadi (huquq kalitlari, auth.can bilan). Bo'sh — hamma uchun. admin — faqat ega va Direktor.
   - shot: rasm (public/guide-shots/<id>.jpg). marks — rasmdagi qizil raqamlar, tartibi points bilan bir xil.
     Rasmlar va raqam joylari scripts/guide-shots.mjs bilan QA bazadan olinadi (url, actions, marks — Playwright selektorlari).
   Tizimda yo'q narsa yozilmaydi. */

export const GROUPS = ['Boshlash', 'Savdo', 'Xaridlar va ombor', 'Ishlab chiqarish', 'Moliya va xodimlar', 'Tizim']

export const CHAPTERS = [
  // ------------------------------------------------------------------ Boshlash
  {
    id: 'kirish', group: 'Boshlash', title: 'Tizimga kirish va menyu', who: 'Hamma uchun', page: '/',
    intro: "Tizim brauzerda va Android ilovada ishlaydi. Har bir xodimning o'z logini bor; menyuda faqat unga ruxsat berilgan bo'limlar ko'rinadi.",
    sections: [
      {
        h: 'Tizimga kirish',
        shot: { id: 'login', url: '/login', guest: true, clip: '.login .box', pad: 14,
          marks: ['input >> nth=0', 'input[type=password]', 'button[type=submit], button:has-text("Kirish")'] },
        caption: 'Kirish sahifasi',
        points: [
          "Login — administrator bergan foydalanuvchi nomi. Xodimlar logini odatda «ism@firma» ko'rinishida bo'ladi.",
          'Parol — kamida 8 belgi. Parolni keyin o\'zingiz o\'zgartirishingiz mumkin (pastda).',
          "Kirish — login va parol to'g'ri bo'lsa, sizga ruxsat berilgan birinchi sahifa ochiladi.",
        ],
        tip: "Parolni bir necha marta xato kiritsangiz, kirish vaqtincha to'xtatiladi — biroz kutib qayta urinib ko'ring.",
      },
      {
        h: 'Asosiy oyna',
        shot: { id: 'layout', url: '/dashboard', clip: 'full',
          marks: ['.sidebar .sb-nav', '.topbar .icon-btn >> nth=0', '.branch-select', '.user-btn'] },
        caption: 'Chap menyu va yuqori panel',
        points: [
          "Chap menyu — bo'limlar guruhlangan: Savdo, Xaridlar va ombor, Ishlab chiqarish, Moliya va xodimlar, Tizim. Siz ko'rmaydigan bo'lim menyuda chiqmaydi.",
          "Menyuni yig'ish — chap menyuni ixcham (faqat belgilar) holatga o'tkazadi, ish joyi kengayadi. Tanlov eslab qolinadi.",
          "Filial — bir nechta filial bo'lsa, qaysi filial ma'lumotini ko'rishni tanlaysiz. «Barcha filiallar» — hammasi birga.",
          'Foydalanuvchi menyusi — mavzu, til, profil, mobil ilova, parol va chiqish (keyingi rasm).',
        ],
      },
      {
        h: 'Foydalanuvchi menyusi',
        shot: { id: 'usermenu', url: '/dashboard', clip: '.dropdown', pad: 14, actions: [{ click: '.user-btn' }, { wait: 300 }],
          marks: ['.dropdown .segmented >> nth=0', '.dropdown .segmented >> nth=1', ".dropdown >> text=Mening profilim", '.dropdown >> text=Mobil ilova', ".dropdown >> text=Parolni o'zgartirish"] },
        caption: "O'ng yuqoridagi ism bosilganda",
        points: [
          "Mavzu — yorug', qorong'i yoki kompyuter sozlamasi bo'yicha.",
          "Til — o'zbekcha (lotin yoki kirill) va ruscha. Tanlov boshqa qurilmada ham saqlanadi.",
          "Mening profilim — ism, telefon va shaxsiy sozlamalar.",
          'Mobil ilova — Android ilovani yuklab olish uchun QR-kod. Login va parol saytdagi bilan bir xil.',
          "Parolni o'zgartirish — eski parol va yangisini ikki marta kiritasiz.",
        ],
      },
    ],
  },
  {
    id: 'royxat', group: 'Boshlash', title: "Ro'yxatlar bilan ishlash", who: 'Hamma uchun',
    intro: "Buyurtmalar, sotuvlar, to'lovlar va boshqa ro'yxatlar bir xil tartibda ishlaydi. Bir marta o'rgansangiz, hamma joyda qo'llaysiz.",
    sections: [
      {
        h: "Ro'yxat sahifasi",
        shot: { id: 'list', url: '/orders', clip: 'page',
          marks: ['.page-head button:has-text("Buyurtma")', 'button:has-text("Filtr")', '.page-head .segmented >> nth=0', '.report-cur', '.gear-wrap', 'thead input[type=checkbox]'] },
        caption: "Buyurtmalar ro'yxati (boshqa ro'yxatlar ham shunday)",
        points: [
          "Yangi hujjat — ko'k tugma (Buyurtma, Sotuv, Kirim...). Hujjat to'liq sahifada ochiladi, Saqlash tugmalari tepada.",
          "Filtr — sana, mijoz, holat va boshqa shartlar bo'yicha saralash. Filtr qo'yilganda tugmada belgisi chiqadi.",
          "Ko'rinish — ro'yxat, ustunlar (kanban) yoki kalendar. Ustunlarda kartochkani sudrab holatini o'zgartirasiz.",
          "Valyuta — jamilar so'mda yoki dollarda ko'rinadi. Hujjatning o'z valyutasi o'zgarmaydi.",
          "Sozlama — qaysi ustunlar ko'rinishi va tartibi. Har bir foydalanuvchi o'zi uchun sozlaydi.",
          "Belgilash — bir nechta qatorni belgilab, «O'zgartirish» orqali bir yo'la holat yoki boshqa maydonni o'zgartirasiz.",
        ],
        tip: "Qatorni bossangiz hujjat ochiladi. Pastda sahifalar: bir sahifada 25, 50 yoki 100 qator. Ko'p ro'yxatlarda Eksport (Excel) va Import tugmalari ham bor.",
      },
    ],
  },
  {
    id: 'dashboard', group: 'Boshlash', title: 'Dashboard', who: 'Rahbar', page: '/dashboard', need: ['dashboard', 'dashboard.production'],
    intro: "Rahbar uchun asosiy ko'rsatkichlar bitta ekranda: tushum, foyda, kassa, qarzlar va ishlab chiqarish holati.",
    sections: [
      {
        h: 'Direktor dashboardi',
        shot: { id: 'dashboard', url: '/dashboard', clip: 'page',
          marks: ['.section-tabs', '.page-head .segmented >> nth=0', '.page-head >> text=Shu yil'] },
        caption: 'Dashboard',
        points: [
          "Direktor va Ishlab chiqarish — ikki xil panel. Ishlab chiqarish panelida bo'limlardagi ish va kechikishlar.",
          "Valyuta — barcha raqamlar bitta tanlangan valyutada (bugungi kurs bilan).",
          "Davr — bugun, shu oy, shu yil yoki ixtiyoriy oraliq. Diagrammalar tanlangan davrga moslashadi.",
        ],
        tip: "Foyda raqamlarini faqat «foydani ko'rish» huquqi berilgan xodim ko'radi.",
      },
    ],
  },

  // ------------------------------------------------------------------ Savdo
  {
    id: 'buyurtma-yangi', group: 'Savdo', title: 'Yangi buyurtma', who: 'Menejer, operator', page: '/orders', need: ['orders'],
    intro: "Buyurtma — mijozning so'rovi. U yangi → tasdiqlandi → ishlab chiqarishda → tayyor → topshirildi holatlaridan o'tadi.",
    sections: [
      {
        h: 'Buyurtma formasi',
        shot: { id: 'order-new', url: '/orders', clip: 'page', actions: [{ click: '.page-head button:has-text("Buyurtma")' }, { wait: 900 }],
          marks: ['button:has-text("Saqlash") >> nth=0', 'label:has-text("Mijoz") >> xpath=..', 'label:has-text("Topshirish muddati") >> xpath=..', 'label:has-text("Valyuta") >> xpath=..', 'label:has-text("Jami, m²") >> xpath=..', 'label:has-text("Fayl biriktirish")', 'input[placeholder^="Pozitsiya qo\'shish"]', 'label:has-text("Rezerv")'] },
        caption: 'Buyurtmalar → «Buyurtma» tugmasi',
        points: [
          "Saqlash — hujjatni saqlaydi va ochiq qoldiradi; «Saqlash va yopish» — saqlab ro'yxatga qaytadi.",
          "Mijoz — kontragentlardan tanlanadi (yozib qidirasiz). Sotuvchi va operator — buyurtma kimniki ekani, KPI shunga hisoblanadi.",
          "Topshirish muddati — mijozga va'da qilingan kun. Muddati o'tgan buyurtma ro'yxatda qizil bo'ladi.",
          "Valyuta — so'm yoki dollar. Buyurtma summasi va qarz shu valyutada yuritiladi.",
          "Kv maydonlari — ПВХ, ТЕРМО va boshqa turlar bo'yicha m². Jami o'zi qo'shiladi. Maydonlarni Sozlamalar → Maydonlar'da o'zgartirasiz.",
          "Fayllar — chizma, PDF yoki rasm. Ishlab chiqarishda ish kartasida ochiladi.",
          "Pozitsiyalar — tovar va xizmatlar: nomi, kodi yoki shtrix-kodi bilan qidirib qo'shasiz, miqdor va narxni yozasiz.",
          "Rezerv — belgilansa, pozitsiyadagi tovar omborda shu buyurtmaga band qilinadi.",
        ],
        tip: "Buyurtma summasi va qarz «Шартнома суммаси» maydonidan olinadi. Sotilguncha summani o'zgartirish mumkin.",
      },
    ],
  },
  {
    id: 'buyurtma-karta', group: 'Savdo', title: "Buyurtma kartasi: smeta, to'lov, ishlab chiqarish", who: 'Menejer, rahbar', page: '/orders', need: ['orders'],
    intro: "Buyurtma ochilganda tepada asosiy raqamlar, pastda tablar: pozitsiyalar, smeta, ishlab chiqarish, to'lovlar, material va fayllar.",
    sections: [
      {
        h: 'Kartaning tepasi',
        shot: { id: 'order-card', url: '/orders', clip: 'page', actions: [{ click: 'table tbody tr a:text-is("3220")' }, { wait: 1000 }],
          marks: ['.page-head select, select:near(:text("Tahrirlash")) >> nth=0', 'button:has-text("Tahrirlash")', 'button:has-text("Sotuvga berish")', 'text=Qarz (shu buyurtma)', 'text=Muddatlar', '.tabs'] },
        caption: 'Buyurtma kartasi',
        points: [
          "Holat — buyurtma qaysi bosqichda. Ro'yxatdagi ustunlarda sudrab ham o'zgartirasiz.",
          "Tahrirlash — mijoz, muddat, kv va pozitsiyalarni o'zgartirish.",
          "Sotuvga berish — tayyor buyurtmani sotuvga aylantiradi: avanslar to'lov bo'lib o'tadi, buyurtma «Topshirildi» bo'ladi. Ishlab chiqarish tugamaguncha nima qolgani yoziladi.",
          "Qarz — shu buyurtma bo'yicha qolgan summa va mijozning umumiy balansi.",
          "Muddatlar — topshirish va ishlab chiqarish kuni, bajarilish foizi.",
          "Tablar — pozitsiyalar, smeta (tannarx), ishlab chiqarish bosqichlari, to'lovlar va xarajatlar, berilgan material, fayllar.",
        ],
      },
      {
        h: 'Smeta (tannarx)',
        need: ['orders.profit'],
        shot: { id: 'order-smeta', url: '/orders', clip: 'page', actions: [{ click: 'table tbody tr a:text-is("3220")' }, { wait: 900 }, { click: '.tabs button:has-text("Smeta")' }, { wait: 800 }],
          marks: ['text=A. Materiallar', 'button:has-text("Narxlarni yangilash")', 'text=B. Xizmatlar'] },
        caption: 'Buyurtma → Smeta (tannarx)',
        points: [
          "Materiallar — ombordagi tovarlardan: sarf, chiqindi foizi va narx. Ombordagi qoldiq yonida ko'rinadi.",
          "Narxlarni yangilash — materiallar narxini oxirgi xarid narxiga yangilaydi.",
          "Xizmatlar — bo'limlar bajaradigan ish: miqdor × tarif. Pastda xarajatlar va ish haqi ulushi, oxirida rejaviy tannarx.",
        ],
        tip: "Smetani faqat foydani ko'rish huquqi bor xodim ko'radi. Haqiqiy tannarx esa berilgan material, yozilgan ish haqi va xarajatlardan yig'iladi — «Buyurtmalar foydasi» tabida.",
      },
      {
        h: "To'lovlar va xarajatlar",
        shot: { id: 'order-pay', url: '/orders', clip: 'page', actions: [{ click: 'table tbody tr a:text-is("3220")' }, { wait: 900 }, { click: ".tabs button:has-text(\"To'lovlar\")" }, { wait: 800 }],
          marks: ["button:has-text(\"Mijoz to'lovi\")", 'button:has-text("Buyurtma xarajati")', 'table.t'] },
        caption: "Buyurtma → To'lovlar va xarajatlar",
        points: [
          "Mijoz to'lovi — avans yoki qarz to'lovi. Kassa yoki bank hisobini tanlaysiz; pul darhol kassaga tushadi.",
          "Buyurtma xarajati — shu buyurtmaga ketgan xarajat (transport, ustaga to'lov...). Buyurtma foydasidan ayiriladi.",
          "Ro'yxat — sana, turi, hisob va summa. Boshqa valyutadagi to'lov buyurtma valyutasiga hujjat sanasidagi kurs bilan o'giriladi.",
        ],
      },
    ],
  },
  {
    id: 'sotuv', group: 'Savdo', title: 'Sotuvlar va qaytarishlar', who: 'Kassir, sotuvchi', page: '/sales', need: ['sales', 'sales_returns', 'sales.profit'],
    intro: "Sotuv — tovar yoki tayyor buyurtmaning mijozga berilishi. Buyurtmadan «Sotuvga berish» bilan yoki to'g'ridan-to'g'ri yangi sotuv sifatida yaratiladi.",
    sections: [
      {
        h: 'Yangi sotuv',
        need: ['sales'],
        shot: { id: 'sale-new', url: '/sales', clip: 'page', actions: [{ click: '.page-head button:has-text("Sotuv")' }, { wait: 900 }],
          marks: ['button:has-text("Saqlash va yakunlash")', 'label:has-text("Mijoz") >> xpath=..', 'label:has-text("Ombor") >> xpath=..', 'input[placeholder^="Pozitsiya qo\'shish"]', "text=To'lanadi:"] },
        caption: '«Sotuv» tugmasi',
        points: [
          "Saqlash va yakunlash — sotuv o'tkaziladi: tovar ombordan chiqadi, mijozga qarz yoziladi. Shunchaki «Saqlash» — qoralama.",
          'Mijoz — kontragentlardan tanlanadi. Narx turi (chakana, ulgurji) narxlarni avtomatik qo\'yadi.',
          "Ombor — tovar qaysi ombordan chiqadi. Qoldiq pozitsiya qatorida ko'rinadi.",
          "Pozitsiyalar — nomi, kodi yoki shtrix-kodi bilan qidirib qo'shasiz.",
          "To'lanadi — chegirmadan keyingi jami. To'lov Moliya → Kirim orqali yoki sotuv ichidan qabul qilinadi.",
        ],
        tip: "«Mijoz qaytarishlari» tabida qaytgan tovar rasmiylashtiriladi; «Foydalilik» — tovarlar bo'yicha savdo foydasi.",
      },
    ],
  },
  {
    id: 'kontragent', group: 'Savdo', title: 'Kontragentlar va akt-sverka', who: 'Menejer, hisobchi', page: '/counterparties', need: ['counterparties'],
    intro: "Kontragent — mijoz ham, yetkazuvchi ham bo'lishi mumkin (bitta ro'yxat). Qarzlar va akt-sverka bitta valyutada ko'rinadi.",
    sections: [
      {
        h: "Kontragentlar ro'yxati",
        shot: { id: 'cp-list', url: '/counterparties', clip: 'page',
          marks: ['.page-head button:has-text("Kontragent")', 'button:has-text("Guruhlar va holatlar")', 'button:has-text("Import")', 'th:has-text("Bizga qarzi")'] },
        caption: 'Kontragentlar',
        points: [
          "Yangi kontragent — nomi, turi (yuridik/jismoniy), telefon, STIR va boshqa ma'lumotlar.",
          "Guruhlar va holatlar — mijozlarni guruhlash (diler, VIP...) va holat berish (yangi, faol...).",
          "Import / Eksport — Excel'dan bir yo'la yuklash yoki ro'yxatni yuklab olish.",
          "Qarz ustunlari — «Bizga qarzi» va «Bizning qarzimiz», tanlangan valyutada.",
        ],
      },
      {
        h: 'Kontragent kartasi',
        shot: { id: 'cp-card', url: '/counterparties', clip: 'page', actions: [{ click: 'table tbody tr >> nth=0' }, { wait: 900 }],
          marks: ['text=Kontragent haqida', 'button:has-text("Hodisalar")', 'button:has-text("Hujjatlar")', 'button:has-text("Akt-sverka")'] },
        caption: 'Qatorni bosganda',
        points: [
          "Asosiy ma'lumotlar — holat, guruh, telefon, manzil, mas'ul xodim.",
          "Hodisalar — qo'ng'iroq, uchrashuv, kelishuvlar haqida izohlar tarixi.",
          "Hujjatlar — shu kontragentning buyurtma, sotuv, xarid va to'lovlari.",
          "Akt-sverka — davr bo'yicha hisob-kitob: boshlang'ich qoldiq, har bir hujjat va oxirgi qoldiq. Chop etish va yuklab olish mumkin.",
        ],
      },
    ],
  },

  // ------------------------------------------------------------------ Xaridlar va ombor
  {
    id: 'xarid', group: 'Xaridlar va ombor', title: 'Xaridlar', who: "Xarid bo'yicha mas'ul", page: '/purchases', need: ['purchase_orders', 'supplies', 'purchase_returns'],
    intro: "Yetkazuvchidan tovar olish uch hujjatdan iborat: yetkazuvchiga buyurtma (ixtiyoriy), qabul qilish va kerak bo'lsa qaytarish.",
    sections: [
      {
        h: 'Qabul qilishlar',
        shot: { id: 'purchases', url: '/purchases', clip: 'page',
          marks: ['.section-tabs', '.page-head button:has-text("Qabul qilish")', 'th:has-text("O\'tkazilgan")'] },
        caption: 'Xaridlar',
        points: [
          "Tablar — yetkazuvchiga buyurtmalar, qabul qilish, yetkazuvchiga qaytarish.",
          "Qabul qilish — ombor, yetkazuvchi, valyuta va tovarlar. O'tkazilganda qoldiq oshadi, yetkazuvchiga qarzimiz yoziladi.",
          "O'tkazilgan — qoralama hujjat qoldiqqa ta'sir qilmaydi, faqat o'tkazilgani hisobga olinadi.",
        ],
        tip: "Qabul qilingan narx tovar kartasidagi xarid narxini yangilaydi; chiqim o'rtacha tannarxda yoziladi.",
      },
    ],
  },
  {
    id: 'ombor', group: 'Xaridlar va ombor', title: 'Ombor: hujjatlar va qoldiqlar', who: 'Omborchi', page: '/warehouse',
    need: ['stock_enter', 'stock_loss', 'stock_move', 'stock_inventory', 'warehouse.stock', 'warehouse.turnover', 'warehouse.moves', 'warehouse.places'],
    intro: "Har bir ombor hujjati qoldiqni o'zi yangilaydi. Har bir harakat sana va soat bilan jurnalga yoziladi.",
    sections: [
      {
        h: 'Qoldiqlar',
        shot: { id: 'stock', url: '/warehouse', clip: 'page',
          marks: ['.section-tabs', 'th:has-text("Rezerv")', 'th:has-text("Mavjud")', 'th:has-text("Minimal")'] },
        caption: 'Ombor → Qoldiqlar',
        points: [
          "Tablar — kirimlar, hisobdan chiqarish, ko'chirishlar, inventarizatsiya, qoldiqlar, aylanma, harakatlar jurnali, omborlar.",
          "Rezerv — buyurtmalarga band qilingan miqdor.",
          "Mavjud — qoldiqdan rezerv ayirilgani: hozir bemalol berish mumkin bo'lgan miqdor.",
          "Minimal — shu miqdordan kamaysa tovar «kam qoldi» bo'lib belgilanadi va ishlab chiqarish dashboardida ogohlantiriladi.",
        ],
        tip: "Inventarizatsiyada haqiqiy sanoq kiritiladi — farq avtomatik kirim yoki hisobdan chiqarish bo'ladi.",
      },
    ],
  },
  {
    id: 'tovar', group: 'Xaridlar va ombor', title: 'Tovarlar va narxlar', who: 'Omborchi, menejer', page: '/products', need: ['products', 'products.prices'],
    intro: "Tovar — ombordagi narsa (profil, oyna, furnitura). Xizmat — omborsiz ish (montaj, yetkazish). Har birining xarid va sotuv narxlari bor.",
    sections: [
      {
        h: 'Tovarlar ro\'yxati',
        shot: { id: 'products', url: '/products', clip: 'page',
          marks: ['.page-head button:has-text("Tovar")', '.page-head button:has-text("Xizmat")', '.page-head button:has-text("Guruh")', 'button:has-text("Narx turlari")'] },
        caption: 'Tovarlar',
        points: [
          "Tovar — nomi, kodi, birligi, valyutasi, xarid va sotuv narxlari, minimal qoldiq.",
          'Xizmat — ombordan chiqmaydigan ish yoki xizmat.',
          "Guruh — tovarlarni papkalarga ajratish (profil, oyna, furnitura...).",
          "Narx turlari — chakana, ulgurji va boshqalar. Mijozga qaysi narx qo'llanishi hujjatda tanlanadi.",
        ],
      },
    ],
  },

  // ------------------------------------------------------------------ Ishlab chiqarish
  {
    id: 'ich-berish', group: 'Ishlab chiqarish', title: 'Ishlab chiqarishga berish', who: 'Ishlab chiqarish menejeri', page: '/production',
    need: ['production.jobs', 'production.orders'],
    intro: "Buyurtma texjarayon bo'yicha sexga beriladi. Har bir bosqich (kesish, yig'ish, montaj...) alohida topshiriq bo'lib bo'limlar ekraniga tushadi.",
    sections: [
      {
        h: 'Ishlab chiqarish buyurtmalari',
        need: ['production.orders'],
        shot: { id: 'p-orders', url: '/production', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Ishlab chiqarish buyurtmalari")' }, { wait: 900 }],
          marks: ['.section-tabs', '.page-head button:has-text("Topshiriq")', 'th:has-text("Mijoz buyurtmasi")', 'th:has-text("Holat")'] },
        caption: 'Ishlab chiqarish → Ishlab chiqarish buyurtmalari',
        points: [
          "Tablar — topshiriqlar, ishlab chiqarish buyurtmalari, holat, bo'lim ekrani, bajarilgan ishlar, mehnatga haq, texjarayonlar, bosqichlar.",
          "Topshiriq — buyurtmasiz qo'lda ish (T-1, T-2...): kv bilan. Keyin mijoz buyurtmasiga bog'lash mumkin.",
          "Mijoz buyurtmasi — ish qaysi buyurtma uchun. Buyurtma kartasidan ham ishlab chiqarishga beriladi.",
          "Holat — jarayonda, tugatildi. Bosilganda bosqichlar va bajarilishi ochiladi.",
        ],
        tip: "Ishni boshlashda kv qismlarga bo'lib berilishi mumkin: masalan, ПВХ hozir, ТЕРМО keyin.",
      },
    ],
  },
  {
    id: 'bolim-ekrani', group: 'Ishlab chiqarish', title: "Bo'lim ekrani: bosqichni bajarish", who: "Usta, bo'lim boshlig'i", page: '/production',
    need: ['production.board'],
    intro: "Har bir bo'lim o'z ishini shu ekranda ko'radi va bajarganini bitta tugma bilan yozadi. Telefon yoki planshetda ham qulay.",
    sections: [
      {
        h: 'Ish kartasi',
        shot: { id: 'board', url: '/production', clip: 'page', actions: [{ click: ".section-tabs button:has-text(\"Bo'lim ekrani\")" }, { wait: 1000 }],
          marks: ['.dep-tabs', '.tcard-flow >> nth=1', '.tcard-nums >> nth=1', '.qty-stepper >> nth=1', '.emp-select >> nth=1', '.tcard button.success >> nth=1', ".tcard button:has-text(\"To'xtatish\") >> nth=1", '.extra-mat-btn >> nth=1'] },
        caption: "Ishlab chiqarish → Bo'lim ekrani",
        points: [
          "Bo'limlar — qaysi bo'lim ishini ko'rish. Ishchi faqat o'z bo'limi va o'zi biriktirilgan bosqichlarni ko'radi.",
          "Bosqichlar oqimi — oldingi bosqich qancha bajargani (✓), joriy bosqich (●) va keyingisi (→).",
          "Raqamlar — reja, bajarilgan, hozir bajarsa bo'ladigan (oldingi bosqichdan kelgan) miqdor va muddat.",
          "Miqdor — qancha bajarilganini − / + bilan yoki yozib kiritasiz. Hammasini birdan yopish shart emas.",
          "Kim bajardi — shu qismni bajargan xodim. Bitta buyurtmaning bir qismini bir xodim, qolganini boshqasi bajarishi mumkin: har biri o'z qismini alohida yozadi.",
          "Bajarildi — yozilgan miqdor bosqichga qo'shiladi va ishbay haq tanlangan xodimga yoziladi (miqdor × bosqich stavkasi).",
          "To'xtatish — sababi bilan (material yo'q, chizma noaniq). Menejer darhol ko'radi; «Davom ettirish» bilan qayta boshlanadi.",
          "Qo'shimcha material — texkartadan tashqari sarflangan material ombordan shu ishga yoziladi.",
        ],
        tip: "Ishchi o'z logini bilan kirsa, «Kim bajardi» o'zi bo'ladi — boshqa xodim nomidan yoza olmaydi. Kim qancha bajargani kartada «Bajarganlar» qatorida ko'rinadi.",
      },
    ],
  },
  {
    id: 'ich-sozlash', group: 'Ishlab chiqarish', title: 'Bosqichlar va texjarayonlar', who: 'Ishlab chiqarish menejeri', page: '/production',
    need: ['production.stages', 'production.processes'],
    intro: "Bosqich — bitta ish turi: bo'limga, ishbay stavkaga va xodimlarga bog'langan. Texjarayon — bosqichlar ketma-ketligi.",
    sections: [
      {
        h: 'Texjarayonlar',
        need: ['production.processes'],
        shot: { id: 'processes', url: '/production', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Texjarayonlar")' }, { wait: 900 }],
          marks: ['button:has-text("Texjarayon") >> nth=-1', 'table.t tbody tr >> nth=0'] },
        caption: 'Ishlab chiqarish → Texjarayonlar',
        points: [
          "Yangi texjarayon — nomi va bosqichlar tartibi (masalan Kesish → Yig'ish → Qadoqlash).",
          "Har bir mahsulot turi o'z yo'lidan o'tadi: PVX va alyumin uchun alohida texjarayon qilish mumkin.",
        ],
      },
      {
        h: 'Bosqichlar',
        need: ['production.stages'],
        shot: { id: 'stages', url: '/production', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Bosqichlar") >> nth=-1' }, { wait: 900 }],
          marks: ['table.t'] },
        caption: 'Ishlab chiqarish → Bosqichlar',
        points: [
          "Har bir bosqichda: bo'lim, o'lchov birligi (m², dona...), ishbay stavka va shu ishni qiladigan xodimlar. Shu xodimlar bo'lim ekranida ishni ko'radi.",
        ],
      },
    ],
  },
  {
    id: 'ich-dashboard', group: 'Ishlab chiqarish', title: 'Ishlab chiqarish dashboard', who: 'Ishlab chiqarish menejeri, rahbar', page: '/production-dashboard',
    need: ['production.dash', 'production.requests'],
    intro: "Qaysi bo'limda qancha ish turgani, kechikayotgan buyurtmalar va material zayavkalari bitta sahifada.",
    sections: [
      {
        h: 'Dashboard',
        shot: { id: 'pdash', url: '/production-dashboard', clip: 'page', marks: ['table.t'] },
        caption: 'Ishlab chiqarish dashboard',
        points: [
          "Faol ishlar jadvali — ish, bosqich, bo'lim, xodim, bajarilgan/reja, muddat va holat. Kechikkani qizil.",
        ],
        tip: "Bajarilgan ishlar va ishbay haq «Bosqichlarni bajarish» va «Mehnatga haq» tablarida, davr va xodim bo'yicha.",
      },
    ],
  },

  // ------------------------------------------------------------------ Moliya va xodimlar
  {
    id: 'tolov', group: 'Moliya va xodimlar', title: "To'lovlar: kirim, chiqim, ko'chirish", who: 'Kassir, hisobchi', page: '/finance', need: ['finance.payments'],
    intro: "Kassa va bankdagi har bir pul harakati — to'lov hujjati. Har bir hisob (kassa, bank, karta) o'z valyutasida yuritiladi.",
    sections: [
      {
        h: "To'lovlar",
        shot: { id: 'payments', url: '/finance', clip: 'page', actions: [{ click: '.page-head button:has-text("Kirim")' }, { wait: 400 }],
          marks: ['.page-head button:has-text("Kirim")', '.page-head button:has-text("Chiqim")', ".page-head button:has-text(\"Ko'chirish\")", '.stats', 'th:has-text("Asos")'] },
        caption: "Moliya → To'lovlar",
        points: [
          "Kirim — kirim orderi (kassa) yoki kiruvchi to'lov (bank). Mijozdan pul, kimdandir qarz va boshqalar.",
          "Chiqim — xarajat, yetkazuvchiga to'lov, ish haqi. Xarajat moddasini tanlaysiz — Foyda va zararga shunday tushadi.",
          "Ko'chirish — bir hisobdan boshqasiga (kassadan bankka, so'mdan dollarga — kurs bilan).",
          "Hisoblar qoldig'i — har bir kassa va bankda hozir qancha pul bor.",
          "Asos — to'lov qaysi buyurtma yoki sotuvga tegishli. Asos tanlansa, qarz o'sha hujjatdan yopiladi.",
        ],
      },
    ],
  },
  {
    id: 'hisobot', group: 'Moliya va xodimlar', title: "Foyda va zarar, pul oqimi", who: 'Rahbar, bosh hisobchi', page: '/finance',
    need: ['finance.pnl', 'finance.cashflow', 'finance.settlements'],
    intro: "Foyda va zarar — davr bo'yicha tushum, tannarx, xarajatlar va sof foyda. Pul oqimi — kassaga real kirgan va chiqqan pul.",
    sections: [
      {
        h: 'Foyda va zarar',
        need: ['finance.pnl'],
        shot: { id: 'pnl', url: '/finance', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Foyda va zarar")' }, { wait: 1000 }],
          marks: ['text=Davr >> nth=0', 'text=Hisobot valyutasi', 'button:has-text("Yuklab olish")', 'text=Operatsion xarajatlar'] },
        caption: 'Moliya → Foyda va zarar',
        points: [
          "Davr — sana oralig'i yoki tayyor tanlov (shu oy, o'tgan oy...).",
          "Hisobot valyutasi — barcha summalar shu valyutada.",
          "Yuklab olish — hisobotni Excel faylga.",
          "Moddalar — savdo, tannarx, yalpi foyda, xarajat moddalari, soliqlar va sof foyda. Modda bosilsa ichi ochiladi.",
        ],
        tip: "Tushum va foyda sotilgan kunda hisoblanadi. «O'zaro hisob-kitoblar» — kim kimga qancha qarzdor; «Pul oqimi» — real pul harakati.",
      },
    ],
  },
  {
    id: 'oylik', group: 'Moliya va xodimlar', title: 'KPI va oylik', who: 'Hisobchi, rahbar', page: '/hr', need: ['hr.kpi', 'hr.give', 'hr.payroll', 'hr.timesheet', 'hr.close'],
    intro: "Oylik o'zi yig'iladi: oklad (ish kunlari bo'yicha) + bajarilgan ish (ishbay, montaj) + KPI bonusi − avans va ushlanmalar.",
    sections: [
      {
        h: 'Oylik vedomost',
        need: ['hr.payroll'],
        shot: { id: 'payroll', url: '/hr', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Oylik vedomost")' }, { wait: 1000 }],
          marks: ['select >> nth=0', '.stats', 'th:has-text("Kun")', 'th:has-text("Bajarilgan ish")', 'th:has-text("To\'lanadi")'] },
        caption: 'KPI va oylik → Oylik vedomost',
        points: [
          "Oy — qaysi oy hisoblanadi. Xodim, bo'lim va tizim (oklad, ishbay...) bo'yicha filtr.",
          "Jamilar — hisoblangan, KPI bonus, olingan avans va ushlanmalar, to'lanadigan summa.",
          "Kun — xodim ishlagan kunlar / oydagi ish kunlari. Shu yerda o'zgartirsangiz oklad qayta hisoblanadi.",
          "Bajarilgan ish — bosqichlar ishbayi va montaj haqi, ishlab chiqarishdan avtomatik.",
          "To'lanadi — xodimga beriladigan qoldiq. Ish haqi Moliya → Chiqim orqali to'lanadi.",
        ],
      },
      {
        h: 'KPI berish va oyni yopish',
        need: ['hr.give', 'hr.close'],
        shot: { id: 'kpi', url: '/hr', clip: 'page', actions: [{ click: '.section-tabs button:has-text("KPI berish")' }, { wait: 1000 }],
          marks: ['button:has-text("KPI berish") >> nth=-1', 'th:has-text("Bajarilish")', 'th:has-text("Bonus")', '.section-tabs button:has-text("Oyni yopish")'] },
        caption: 'KPI va oylik → KPI berish',
        points: [
          "KPI berish — sotuvchi (savdo hajmidan %), operator (koeffitsiyent) yoki ishlab chiqarish (kv rejasi bo'yicha koeffitsiyent).",
          "Bajarilish — fakt / reja. Fakt avtomatik hisoblanadi.",
          "Bonus — bajarilishga qarab foiz yoki koeffitsiyent; oylik vedomostga o'zi qo'shiladi.",
          "Oyni yopish — tugagan oy qotiriladi: keyin o'sha oyga ish va tabel yozilmaydi. Qayta ochishni faqat ega yoki Direktor sababi bilan qiladi.",
        ],
      },
    ],
  },

  // ------------------------------------------------------------------ Tizim
  {
    id: 'kompaniya', group: 'Tizim', title: 'Kompaniya: filiallar, xodimlar, kassalar', who: 'Rahbar', page: '/company',
    need: ['company.info', 'company.branches', 'company.employees', 'company.departments', 'company.schedule', 'company.warehouses', 'company.accounts', 'company.history'],
    intro: "Kompaniya rekvizitlari, filiallar, xodimlar, bo'limlar, ish kunlari, omborlar va kassalar shu bo'limda sozlanadi.",
    sections: [
      {
        h: 'Xodimlar',
        need: ['company.employees'],
        shot: { id: 'employees', url: '/company', clip: 'page', actions: [{ click: '.section-tabs button:has-text("Xodimlar")' }, { wait: 900 }],
          marks: ['.section-tabs', 'button:has-text("Xodim") >> nth=0', 'th:has-text("Tizim")', 'th:has-text("Tizimga kirish")'] },
        caption: 'Kompaniya → Xodimlar',
        points: [
          "Tablar — kompaniya ma'lumotlari, filiallar, xodimlar, bo'limlar, ish kunlari, omborlar, kassa va bank, o'zgarishlar tarixi.",
          "Yangi xodim — F.I.Sh., lavozim, bo'lim, filial, telefon, oylik tizimi va oklad.",
          "Tizim — oklad, ishbay yoki oklad+plan: oylik shunga qarab hisoblanadi.",
          "Tizimga kirish — xodimga login va rol berish. Login'siz xodim ham tabel, ishbay va oylikda bor.",
        ],
        tip: "Foydalanuvchilar soni cheklanmagan — barcha xodimlarga login berishingiz mumkin.",
      },
    ],
  },
  {
    id: 'rollar', group: 'Tizim', title: 'Foydalanuvchilar va rollar', who: 'Kompaniya egasi, Direktor', page: '/settings', admin: true,
    intro: "Har bir xodim faqat o'z ishini ko'radi: rol — huquqlar to'plami. Bitta xodimga bir nechta rol berish mumkin.",
    sections: [
      {
        h: 'Foydalanuvchilar',
        shot: { id: 'users', url: '/settings', clip: 'page',
          marks: ['.settings-nav', '.page-head button:has-text("Foydalanuvchi"), button:has-text("Foydalanuvchi") >> nth=-1', 'th:has-text("Rol")', 'th:has-text("Filiallar")', 'th:has-text("Holat")'] },
        caption: 'Sozlamalar → Foydalanuvchilar',
        points: [
          "Sozlamalar menyusi — foydalanuvchilar, rollar va huquqlar, umumiy sozlamalar, maydonlar, tariflar (ish stavkalari), valyutalar, ma'lumotnomalar.",
          "Yangi foydalanuvchi — xodimga login, parol va rol beriladi.",
          "Rol — qaysi bo'limlarni ko'radi va nima qila oladi: ko'rish, yaratish, tahrirlash, o'chirish; «hammasini» yoki «faqat o'zinikini».",
          "Filiallar — foydalanuvchi qaysi filial ma'lumotini ko'radi.",
          "Holat — faol yoki bloklangan. Foydalanuvchi o'chirilmaydi, tarixi saqlanishi uchun bloklanadi.",
        ],
        tip: "Foydani ko'rish (buyurtma, savdo, P&L, dashboard) alohida huquqlar — faqat rahbarga bering.",
      },
    ],
  },
]
