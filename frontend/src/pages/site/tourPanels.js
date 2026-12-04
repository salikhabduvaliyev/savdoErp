// Tanishuv qadamlari: bitta buyurtma tizimdan qanday o'tadi — loyihadagi haqiqiy bo'limlar va nomlar bilan.
// Statik matn (foydalanuvchi kiritmaydi). Tizimda yo'q narsa yozilmaydi: texkarta, material zayavkasi, sex terminali narxi,
// smeta versiyalari yo'q — ishlab chiqarish texjarayon bosqichlari va kv bo'yicha boshqariladi.
const frame = (path, body) => `<div class="frame"><div class="frame-bar"><i></i><i></i><i></i><span>${path}</span></div>
<div class="screen">${body}</div></div>`
const explain = (terms, who, tip) => `<div class="explain">
<div class="terms"><h2>Tushunchalar</h2><dl>${terms.map(([dt, dd]) => `<div><dt>${dt}</dt><dd>${dd}</dd></div>`).join('')}</dl></div>
<div class="who"><h2>Kim ishlatadi</h2><ul>${who.map((w) => `<li><span>${w[0]}</span>${w}</li>`).join('')}</ul>
<div class="tip">${tip}</div></div>
</div>`
const head = (eyebrow, h1, p) => `<div class="head"><div class="eyebrow">${eyebrow}</div><h1>${h1}</h1><p>${p}</p></div>`
const lvl = (k) => ({ e: '<span class="lvl e">Tahrir</span>', v: '<span class="lvl v">Ko\'rish</span>', n: '<span class="lvl n">Yo\'q</span>' }[k])

const PANELS = [
  {
    title: 'Buyurtma',
    sub: 'Menejer, operator',
    html: head('1-qadam · Savdo', 'Buyurtma qabul qilinadi',
      "Menejer mijozni tanlaydi, shartnoma summasi va avansni yozadi. Mahsulot turlari bo'yicha kv (masalan, PVX va alyumin) alohida maydonlarga kiritiladi — ishlab chiqarish va ish haqi shundan hisoblanadi.")
      + frame('Buyurtmalar / №1048', `
<div class="scr-h"><h3>Buyurtma №1048</h3><span class="tag b">Yangi</span><span class="muted">Jasur Karimov · Bosh ofis</span>
<div class="r"><span class="mini">Rezerv</span><span class="mini p">Ishlab chiqarishga berish</span></div></div>
<div class="grid2">
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Maydon</th><th class="num">Qiymat</th></tr></thead>
<tbody>
<tr><td>PVX deraza va eshiklar</td><td class="num">10,5 m²</td></tr>
<tr><td>Alyumin eshik</td><td class="num">4,6 m²</td></tr>
<tr><td>Montaj komandasi</td><td class="num">Aziz M., Rustam Q.</td></tr>
<tr><td>Ishlab chiqarish kuni</td><td class="num">16.12.2026</td></tr>
</tbody>
<tfoot><tr><td>Jami</td><td class="num">15,1 m²</td></tr></tfoot>
</table></div>
<div class="box"><h4>Summa</h4><div class="kv"><span>Shartnoma summasi</span><span>18 400 000</span><span>Avans (naqd)</span><span>10 000 000</span><span>Qarz</span><span style="color:var(--red)">8 400 000</span><span>Topshirish</span><span>19.12.2026</span></div></div>
</div>`)
      + explain([
        ['Buyurtma', "Mijozning so'rovi. Holati: yangi → tasdiqlandi → ishlab chiqarishda → tayyor → topshirildi."],
        ['Maydonlar', "Buyurtma kartasidagi ustunlar: kv, muddat, komanda, izoh. Sozlamalar → Maydonlar'da o'zingiz qo'shasiz."],
        ['Avans', "Oldindan olingan pul. Sotuvga o'tganda to'lov bo'lib hisoblanadi, qarz ikki marta yozilmaydi."],
        ['Rezerv', "Buyurtmaga kerakli tovar omborda band qilinadi — boshqa buyurtmaga ketib qolmaydi."],
      ], ['Menejer', 'Operator'], "Buyurtmalarni ro'yxat, kanban yoki kalendar ko'rinishida ko'rish mumkin; kalendarda sudrab rejalashtiriladi."),
  },
  {
    title: 'Smeta (tannarx)',
    sub: 'Menejer, rahbar',
    html: head('2-qadam · Smeta', 'Smetada buyurtmaning rejaviy tannarxi yig\'iladi',
      "Smeta to'rt blokdan iborat: ombordan ketadigan material, bajariladigan xizmatlar (bosqichlar), buyurtmaga biriktirilgan xarajatlar va ish haqi ulushi. Material narxi tannarxda yoki sotuv narxida olinadi — sozlamada tanlanadi.")
      + frame('Buyurtmalar / №1048 / Smeta (tannarx)', `
<div class="scr-h"><h3>Smeta · №1048</h3><span class="tag v">Faqat rahbar ko'radi</span><div class="r"><span class="mini">Narxlarni yangilash</span><span class="mini p">Saqlash</span></div></div>
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Blok</th><th>Tarkibi</th><th class="num">Summa</th></tr></thead>
<tbody>
<tr><td><b>A.</b> Materiallar</td><td>Profil, oyna paket, furnitura · sarf va chiqindi %</td><td class="num">10 900 000</td></tr>
<tr><td><b>B.</b> Xizmatlar</td><td>Kesish, yig'ish, oyna o'rnatish · bo'lim, xodim, tarif</td><td class="num">1 860 000</td></tr>
<tr><td><b>C.</b> Xarajatlar</td><td>Yetkazib berish (Moliyadan)</td><td class="num">300 000</td></tr>
<tr><td><b>D.</b> Ish haqi ulushi</td><td>Bajarilgan ish va montaj haqi</td><td class="num">1 060 000</td></tr>
</tbody>
<tfoot><tr><td>Tannarx</td><td></td><td class="num">14 120 000</td></tr></tfoot>
</table></div>`)
      + explain([
        ['A. Materiallar', "Ombordagi tovarlardan tanlanadi: sarf, chiqindi foizi va narx. Ombordagi qoldiq yonida ko'rinadi."],
        ['B. Xizmatlar', "Bo'limlar bajaradigan ish: miqdor × tarif. Xodim tanlansa, ishbay haq unga yoziladi."],
        ['C. Xarajatlar', "Moliyada chiqim kiritilayotganda shu buyurtma tanlanadi — sana va summa bitta joydan."],
        ['D. Ish haqi ulushi', "Bosqichlar va montaj uchun xodimlarga yozilgan haq. Oylik vedomostga ham tushadi."],
      ], ['Menejer', 'Rahbar'], "Foyda va tannarx raqamlari huquqi yo'q xodimga umuman yuborilmaydi — ekranda yashirilmaydi, serverdan kelmaydi."),
  },
  {
    title: 'Ishlab chiqarishga',
    sub: "Ishlab chiqarish menejeri",
    html: head('3-qadam · Ishlab chiqarish', 'Buyurtma texjarayon bo\'yicha ishga tushiriladi',
      "\"Ishlab chiqarishga berish\" bosilganda ishlab chiqarish buyurtmasi yaratiladi. Menejer \"Ishni boshlash\"da texjarayonni va har bosqich hajmini (kv) belgilaydi — tizim topshiriq va bosqichlarni o'zi tuzadi, har bosqichga ijrochi biriktiriladi.")
      + frame('Ishlab chiqarish / Ishlab chiqarish buyurtmalari / №1048', `
<div class="scr-h"><h3>Ishni boshlash — №1048</h3><span class="tag a">Ishlab chiqarishda</span></div>
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Topshiriq</th><th>Texjarayon</th><th>Bosqichlar</th><th>Bajarildi</th></tr></thead>
<tbody>
<tr><td>T-2231</td><td>PVX · 10,5 kv</td><td><div class="pipe"><span class="st d">Kesish</span><span class="ar">→</span><span class="st d">Payvandlash</span><span class="ar">→</span><span class="st w">Yig'ish</span><span class="ar">→</span><span class="st">Oyna</span></div></td><td><div class="bar"><i style="width:60%"></i></div></td></tr>
<tr><td>T-2232</td><td>Alyumin · 4,6 kv</td><td><div class="pipe"><span class="st d">Kesish</span><span class="ar">→</span><span class="st w">Yig'ish</span><span class="ar">→</span><span class="st">Oyna</span></div></td><td><div class="bar"><i style="width:30%"></i></div></td></tr>
<tr><td>T-2233</td><td>Montaj · 15,1 kv</td><td><div class="pipe"><span class="st">Montaj</span></div></td><td><div class="bar"><i style="width:0%"></i></div></td></tr>
</tbody></table></div>`)
      + explain([
        ['Bosqich', "Bitta ish turi (kesish, yig'ish, oyna, montaj). Bo'limga, ishbay stavkaga va xodimlarga bog'langan."],
        ['Texjarayon', "Bosqichlar ketma-ketligi. PVX va alyumin turli yo'ldan o'tadi — har biri o'z texjarayoni."],
        ['Ishlab chiqarish buyurtmasi', "Buyurtmadan sexga berilgan ish. Kv va muddat bilan; tarixi saqlanadi."],
        ['Topshiriq', "Aniq ish: texjarayon × kv. Bosqichma-bosqich bajariladi, foizi buyurtmada ko'rinadi."],
      ], ["Ishlab chiqarish menejeri", "Bo'lim boshlig'i"], "Ishlab chiqarish dashboardida qaysi bo'limda qancha kv ish turgani va kechikayotgan buyurtmalar ko'rinadi."),
  },
  {
    title: "Bo'lim ekrani",
    sub: 'Usta, ishchi',
    html: head("4-qadam · Bosqichlarni bajarish", 'Usta o\'z ishini bitta tugma bilan yopadi',
      "Bo'lim ekranida ishchi faqat o'ziga biriktirilgan bosqichlarni ko'radi: \"Boshlash\", \"Bajarildi\" yoki sababi bilan \"To'xtatish\". Bajarilganda ishbay haq ijrochiga o'zi yoziladi, buyurtma foizi oshadi.")
      + frame("Ishlab chiqarish / Bo'lim ekrani · Yig'ish", `
<div class="scr-h"><h3>Mening ishlarim · bugun</h3><span class="muted">Ijrochi: Bekzod R.</span></div>
<div class="term">
<div class="tcard on"><span class="tag a">Jarayonda</span><div class="big">№1048 · Yig'ish</div><div class="muted">PVX · 10,5 kv · muddat 16.12</div><div class="tcard tbtn">Bajarildi</div></div>
<div class="tcard"><span class="tag x">Navbatda</span><div class="big">№1046 · Yig'ish</div><div class="muted">PVX · 4,2 kv · muddat 17.12</div><div class="tcard tbtn o">Boshlash</div></div>
<div class="tcard"><span class="tag g">Bajarildi</span><div class="big">№1044 · Yig'ish</div><div class="muted">Alyumin · 8,4 kv</div><div class="muted">Ishbay: 672 000 so'm</div></div>
</div>`)
      + explain([
        ['Ishbay haq', "Bajarilgan ish uchun haq: kv × bosqich stavkasi. Oylik vedomostga o'zi tushadi."],
        ['Ijrochi', "Ish boshlanganda bosqich xodimlaridan biri tanlanadi — haq faqat shunga yoziladi."],
        ["To'xtatish", "Ish sababi bilan to'xtatiladi (material yo'q, chizma noaniq) — menejer darhol ko'radi."],
        ['Chizma', "Buyurtmaga biriktirilgan fayl yoki rasm ish kartasida ochiladi."],
      ], ['Usta', "Bo'lim boshlig'i"], "Telefon yoki planshetda ishlaydi. Login'i yo'q ishchilar uchun bo'lim boshlig'i bosqichni ular nomidan yopadi."),
  },
  {
    title: 'Material va ombor',
    sub: 'Omborchi',
    html: head('5-qadam · Ombor', 'Material buyurtmaga beriladi va qaytariladi',
      "Buyurtmaning \"Material\" bo'limida smeta rejasi, berilgani va ombordagi qoldiq yonma-yon turadi. Omborchi materialni buyurtmaga beradi yoki ortganini omborga qaytaradi — qoldiq va tannarx darhol yangilanadi.")
      + frame('Buyurtmalar / №1048 / Material', `
<div class="scr-h"><h3>№1048 · material</h3><span class="tag a">Qisman berildi</span><div class="r"><span class="mini">Qaytarish</span><span class="mini p">Berish</span></div></div>
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Material</th><th class="num">Smeta</th><th class="num">Berildi</th><th class="num">Omborda</th><th>Holat</th></tr></thead>
<tbody>
<tr><td>Profil 60 mm, rama</td><td class="num">54 m</td><td class="num">54 m</td><td class="num">266 m</td><td><span class="tag g">Berildi</span></td></tr>
<tr><td>Profil 60 mm, tavaqa</td><td class="num">38 m</td><td class="num">40 m</td><td class="num">56 m</td><td><span class="tag a">+2 m smetadan tashqari</span></td></tr>
<tr><td>Oyna paket 4-16-4</td><td class="num">13,3 m²</td><td class="num">8,0 m²</td><td class="num">0</td><td><span class="tag r">5,3 m² yetmaydi</span></td></tr>
<tr><td>Furnitura to'plami</td><td class="num">9 kompl</td><td class="num">0</td><td class="num">40 kompl</td><td><span class="tag b">Berilmagan</span></td></tr>
</tbody></table></div>`)
      + explain([
        ['Ombor hujjatlari', "Kirim, hisobdan chiqarish, ko'chirish va inventarizatsiya — har biri qoldiqni o'zi yangilaydi."],
        ["O'rtacha tannarx", "Material turli narxda kirim qilinsa, chiqim o'rtacha narxda yoziladi."],
        ['Smetadan tashqari', "Rejadan ortiq berilgan material alohida belgilanadi — tannarxdagi farq qayerdan chiqqani ko'rinadi."],
        ['Xaridlar', "Yetkazuvchiga buyurtma, qabul qilish va qaytarish. Xarid narxi tovar kartasida yangilanadi."],
      ], ['Omborchi', "Xarid bo'yicha mas'ul"], "Qoldiqlar, aylanma va harakatlar jurnali Ombor bo'limida; har bir harakat sana va soat bilan."),
  },
  {
    title: "Sotuv va to'lov",
    sub: 'Kassir, hisobchi',
    html: head('6-qadam · Savdo va kassa', 'Tayyor buyurtma sotuvga aylanadi',
      "Ishlab chiqarish tugagach \"Sotuvga berish\" bosiladi: avans sotuv to'loviga o'tadi, qolgan qarz kassaga qabul qilinadi. Mijoz qarzi so'm va dollarda alohida yuritiladi. Shu paytda montaj komandasiga haq ham yoziladi.")
      + frame('Sotuvlar / S-0931', `
<div class="scr-h"><h3>Sotuv S-0931 · buyurtma №1048 dan</h3><span class="tag g">To'langan</span></div>
<div class="grid2">
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Sana</th><th>To'lov</th><th>Kassa</th><th class="num">Summa</th></tr></thead>
<tbody>
<tr><td>05.12.2026 10:24</td><td>Avans (buyurtmadan)</td><td>Naqd kassa</td><td class="num">10 000 000</td></tr>
<tr><td>19.12.2026 16:05</td><td>Yakuniy to'lov</td><td>Bank</td><td class="num">8 400 000</td></tr>
</tbody>
<tfoot><tr><td colspan="3">Jami to'landi</td><td class="num">18 400 000</td></tr></tfoot>
</table></div>
<div class="box"><h4>Jasur Karimov · hisob-kitob</h4><div class="kv"><span>Qarz, so'm</span><span>0</span><span>Qarz, USD</span><span>$0</span><span>Buyurtmalar</span><span>3 ta</span><span>Jami xarid</span><span>41 200 000</span></div></div>
</div>`)
      + explain([
        ['Buyurtmadan sotuv', "Buyurtma \"Topshirildi\" bo'ladi, avanslar sotuv to'loviga o'tadi."],
        ['Qarz (so\'m / USD)', "Har valyuta o'z hisobida. To'lov hujjat sanasidagi kurs bilan yoziladi."],
        ['Kassa va bank', "Naqd, bank yoki karta hisobi. Har filialning o'z kassasi bo'lishi mumkin."],
        ['Montaj haqi', "Jami kv × tarif komandadagi xodimlarga teng bo'linadi va oylikka yoziladi."],
      ], ['Kassir', 'Hisobchi'], "Ishlab chiqarish tugamaguncha \"Sotuvga berish\" o'chiq turadi va qaysi topshiriq qolgani yoziladi."),
  },
  {
    title: 'Tannarx va foyda',
    sub: 'Rahbar',
    html: head('7-qadam · Moliya tahlili', 'Buyurtma qancha foyda berganini ko\'rasiz',
      "Rejaviy tannarx smetadan, haqiqiy tannarx esa ombordan berilgan material, yozilgan ish haqi va biriktirilgan xarajatlardan yig'iladi. Farq qayerdan chiqqani darhol ko'rinadi.")
      + frame('Buyurtmalar foydasi / №1048', `
<div class="scr-h"><h3>№1048 · reja va fakt</h3><span class="tag v">Faqat rahbar ko'radi</span></div>
<div class="wrap-x"><table class="tbl cmp">
<thead><tr><th></th><th class="num">Reja</th><th class="num">Fakt</th><th class="num">Farq</th></tr></thead>
<tbody>
<tr><td>Sotuv summasi</td><td class="num">18 400 000</td><td class="num">18 400 000</td><td class="num">—</td></tr>
<tr><td>Material</td><td class="num">10 900 000</td><td class="num">11 260 000</td><td class="num up">+360 000</td></tr>
<tr><td>Ish haqi</td><td class="num">2 920 000</td><td class="num">2 920 000</td><td class="num">—</td></tr>
<tr><td>Xarajatlar</td><td class="num">300 000</td><td class="num">300 000</td><td class="num">—</td></tr>
<tr><td>Tannarx</td><td class="num">14 120 000</td><td class="num">14 480 000</td><td class="num up">+360 000</td></tr>
</tbody></table></div>
<div class="big-profit"><span>Sof foyda</span><b>3 920 000 so'm</b><span>· 21,3% · rejadan 360 000 kam: 2 m profil smetadan tashqari</span></div>`)
      + explain([
        ['Rejaviy tannarx', "Smeta bo'yicha qancha ketishi kerak edi."],
        ['Haqiqiy tannarx', "Aslida qancha material berildi, qancha ish haqi yozildi va qanday xarajat bo'ldi."],
        ['Foyda va zarar', "Davr bo'yicha tushum, tannarx, xarajat moddalari va sof foyda — hisobot valyutasida."],
        ['Pul oqimi', "Kassa va bankka qancha pul kirdi va chiqdi — foydadan farqli, real pul."],
      ], ['Rahbar', 'Bosh hisobchi'], "Savdo bo'limida tovar va xizmatlar bo'yicha foydalilik hisoboti ham bor."),
  },
  {
    title: 'KPI va oylik',
    sub: 'Hisobchi',
    html: head('8-qadam · Xodimlar', "Oy oxirida oylik o'zi yig'iladi",
      "Oklad (ish kunlari bo'yicha), bajarilgan bosqichlar uchun ishbay, montaj haqi va KPI bonusi bitta vedomostga tushadi. Hisobchi tekshiradi, berilganini yozadi va oyni yopadi — Excel'da qo'lda hisoblash yo'q.")
      + frame('KPI va oylik / Oylik vedomost · dekabr', `
<div class="scr-h"><h3>Oylik vedomost · dekabr 2026</h3><span class="tag a">Ochiq oy</span><div class="r"><span class="mini">Tabel</span><span class="mini p">Oyni yopish</span></div></div>
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Xodim</th><th>Bo'lim</th><th class="num">Oklad</th><th class="num">Bajarilgan ish</th><th class="num">KPI</th><th class="num">Berildi</th><th class="num">Qoldi</th></tr></thead>
<tbody>
<tr><td>Bekzod R.</td><td>Yig'ish</td><td class="num">2 000 000</td><td class="num">4 860 000</td><td class="num">300 000</td><td class="num">3 000 000</td><td class="num"><b>4 160 000</b></td></tr>
<tr><td>Sherzod T.</td><td>Kesish</td><td class="num">1 800 000</td><td class="num">2 420 000</td><td class="num">—</td><td class="num">2 000 000</td><td class="num"><b>2 220 000</b></td></tr>
<tr><td>Aziz M.</td><td>Montaj</td><td class="num">—</td><td class="num">5 310 000</td><td class="num">—</td><td class="num">5 310 000</td><td class="num"><b>0</b></td></tr>
<tr><td>Malika S.</td><td>Savdo</td><td class="num">3 500 000</td><td class="num">—</td><td class="num">850 000</td><td class="num">—</td><td class="num"><b>4 350 000</b></td></tr>
</tbody></table></div>`)
      + explain([
        ['Oklad', "Belgilangan oylik. Xodimning ish kunlari va tabeli bo'yicha hisoblanadi."],
        ['Bajarilgan ish', "Bosqichlar ishbayi va montaj haqi — buyurtmadan avtomatik yoziladi."],
        ['KPI', "Reja bajarilishi bo'yicha: sotuvchiga hajmdan %, operatorga koeffitsiyent, ishlab chiqarishga kv bo'yicha koeffitsiyent."],
        ['Oyni yopish', "Oy yopilganda hisob-kitob qotiriladi — keyin o'zgarmaydi."],
      ], ['Hisobchi', 'Rahbar — tasdiqlaydi'], "Login'i yo'q xodim ham tabel, ishbay va oylikda bor — tarif faqat tizimga kiradigan foydalanuvchiga hisoblanadi."),
  },
  {
    title: 'Rollar va filiallar',
    sub: 'Kompaniya egasi',
    html: head('9-qadam · Boshqaruv', "Har kim faqat o'z ishini ko'radi",
      "Rol menyudagi har bir sahifa va uning qismlari uchun ko'rish, yaratish, tahrirlash va o'chirish huquqini belgilaydi. Filial xodimi faqat o'z filialining buyurtma, kassa va omborini ko'radi.")
      + frame('Sozlamalar / Rollar va huquqlar', `
<div class="scr-h"><h3>Rollar</h3><div class="r"><span class="mini">Bosh ofis ▾</span><span class="mini p">Rol qo'shish</span></div></div>
<div class="wrap-x"><table class="tbl matrix">
<thead><tr><th>Sahifa</th><th>Menejer</th><th>Omborchi</th><th>Kassir</th><th>Usta</th></tr></thead>
<tbody>
<tr><td>Buyurtmalar</td><td>${lvl('e')}</td><td>${lvl('v')}</td><td>${lvl('v')}</td><td>${lvl('n')}</td></tr>
<tr><td>Buyurtma summasi va qarzi</td><td>${lvl('v')}</td><td>${lvl('n')}</td><td>${lvl('v')}</td><td>${lvl('n')}</td></tr>
<tr><td>Ombor</td><td>${lvl('v')}</td><td>${lvl('e')}</td><td>${lvl('n')}</td><td>${lvl('n')}</td></tr>
<tr><td>Kassa va to'lovlar</td><td>${lvl('n')}</td><td>${lvl('n')}</td><td>${lvl('e')}</td><td>${lvl('n')}</td></tr>
<tr><td>Bo'lim ekrani</td><td>${lvl('n')}</td><td>${lvl('n')}</td><td>${lvl('n')}</td><td>${lvl('e')}</td></tr>
<tr><td>Foyda va tannarx</td><td>${lvl('n')}</td><td>${lvl('n')}</td><td>${lvl('n')}</td><td>${lvl('n')}</td></tr>
</tbody></table></div>`)
      + explain([
        ['Rol', "Huquqlar to'plami. Bir xodimga bir nechta rol berish mumkin."],
        ['Filial', "Alohida bo'linma: o'z buyurtmalari, kassasi, ombori va xodimlari bilan."],
        ['Doira', "Rol hammasini yoki faqat o'z bo'limi ma'lumotini ko'rishga cheklanadi."],
        ["Ko'rish rejimi", "Balans tugasa, ma'lumot ko'rinadi, lekin yangi hujjat yaratilmaydi. Balans to'ldirilishi bilan darhol ochiladi, hech narsa o'chmaydi."],
      ], ['Kompaniya egasi', 'Direktor'], "Foydani ko'radigan rolni faqat foydani o'zi ko'ra oladigan rahbar bera oladi."),
  },
  {
    title: 'Direktor paneli',
    sub: 'Natija',
    html: head('Natija', 'Rahbar hammasini bitta ekranda ko\'radi',
      "Buyurtmalar holati summalari bilan, sexdagi yuklama, qarzlar va kassalar — har kuni yangilanadi. Endi qaysi buyurtma, qaysi bo'lim va qaysi xodim qancha natija berayotgani aniq.")
      + frame('Dashboard', `
<div class="kpis">
<div class="kpi"><small>Sotuv · dekabr</small><div>482 mln</div><em>▲ 12%</em></div>
<div class="kpi"><small>Sof foyda</small><div>96,4 mln</div><em>▲ 8%</em></div>
<div class="kpi"><small>Mijozlar qarzi</small><div>38,2 mln</div><small>+ $14 250</small></div>
<div class="kpi"><small>Ishlab chiqarishda</small><div>37</div><small>buyurtma</small></div>
</div>
<div class="wrap-x"><table class="tbl">
<thead><tr><th>Bo'lim</th><th>Navbatda</th><th>Yuklama</th></tr></thead>
<tbody>
<tr><td>Kesish</td><td>6 ta · 22,4 kv</td><td><div class="bar"><i style="width:45%"></i></div></td></tr>
<tr><td>Yig'ish</td><td>14 ta · 51,0 kv</td><td><div class="bar"><i style="width:88%;background:#d79b00"></i></div></td></tr>
<tr><td>Montaj</td><td>9 ta · 33,7 kv</td><td><div class="bar"><i style="width:62%"></i></div></td></tr>
</tbody></table></div>`)
      + `<div class="final">
<div><h2>Tanishuv tugadi</h2><p>Bo'limlar, bosqichlar va rollarni korxonangizga moslab birga sozlaymiz. Birinchi oy bepul.</p></div>
<div style="display:flex;gap:10px;flex-wrap:wrap"><a class="btn ghost" href="/" data-back>← Saytga qaytish</a><a class="btn ghost" href="/#narxlar">Narxlar</a><a class="btn" href="/register">Kompaniya ochish</a></div>
</div>`,
  },
]

export default PANELS
