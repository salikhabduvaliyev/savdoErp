// Ma'lumotnomalar — umumiy qolip (ui/crud.dart) bilan: maydonlar saytdagi formalar bilan bir xil, huquq kalitlari — rol daraxtidan.
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/crud.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

const units = [('pcs', 'dona'), ('m', 'metr'), ('m2', 'm²'), ('kg', 'kg'), ('set', "to'plam")];
const productTypes = [('goods', 'Tovar'), ('raw', 'Xomashyo'), ('product', 'Tayyor mahsulot'), ('service', 'Xizmat')];
const paySystems = [('piece', 'Ishbay'), ('salary', 'Oklad'), ('salary_plan', 'Oklad + reja')];
const orderKinds = [('new', 'Yangi'), ('confirmed', 'Tasdiqlandi'), ('in_production', 'Ishlab chiqarishda'), ('ready', 'Tayyor'), ('delivered', 'Topshirildi'), ('cancelled', 'Bekor qilingan')];

Widget _dot(Map<String, dynamic> r) => Icon(Icons.circle, color: Pill.hex(r['color'] as String?, C.muted), size: 16);

String _join(List<Object?> parts) => parts.where((x) => x != null && '$x'.isNotEmpty && '$x' != 'null').join(' · ');

// ---------------------------------------------------------------- Ombor va tovarlar
final productGroups = CrudSpec(
  title: 'Tovar guruhlari',
  endpoint: '/warehouse/groups/',
  perm: 'products.groups',
  fields: const [Fld('name', 'Nomi', required: true), Fld('parent', 'Yuqori guruh', type: 'ref', ref: '/warehouse/groups/')],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => t('{n} ta tovar', {'n': r['products_count'] ?? 0}),
);

final priceTypes = CrudSpec(
  title: 'Narx turlari',
  endpoint: '/warehouse/price-types/',
  perm: 'products.prices',
  fields: const [Fld('name', 'Nomi', required: true), Fld('currency', 'Valyuta', type: 'cur', required: true), Fld('is_default', 'Standart narx turi', type: 'bool')],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([r['currency'], if (r['is_default'] == true) t('standart')]),
  defaults: const {'currency': 'UZS'},
);

final warehousesSpec = CrudSpec(
  title: 'Omborlar',
  endpoint: '/warehouse/warehouses/',
  perm: 'warehouse.places',
  fields: const [Fld('name', 'Nomi', required: true), Fld('branch', 'Filial', type: 'ref', ref: '/core/branches/'), Fld('is_active', 'Faol', type: 'bool')],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([r['branch_name'], if (r['is_active'] == false) t('faol emas')]),
  defaults: const {'is_active': true},
);

// ---------------------------------------------------------------- Kontragentlar
final cpGroups = CrudSpec(
  title: 'Kontragent guruhlari',
  endpoint: '/crm/groups/',
  perm: 'counterparties.groups',
  fields: const [Fld('name', 'Nomi', required: true), Fld('color', 'Rang', type: 'color', hint: '#2563eb ko\'rinishida')],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => t('{n} ta kontragent', {'n': r['count'] ?? 0}),
  trailingOf: _dot,
);

final cpStatuses = CrudSpec(
  title: 'Kontragent holatlari',
  endpoint: '/crm/statuses/',
  perm: 'counterparties.groups',
  fields: const [Fld('name', 'Nomi', required: true), Fld('color', 'Rang', type: 'color', hint: '#2563eb ko\'rinishida'), Fld('position', 'Tartib', type: 'int')],
  titleOf: (r) => '${r['name']}',
  trailingOf: _dot,
);

// ---------------------------------------------------------------- Kompaniya
final branchesSpec = CrudSpec(
  title: 'Filiallar',
  endpoint: '/core/branches/',
  perm: 'company.branches',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('address', 'Manzil'),
    Fld('phone', 'Telefon'),
    Fld('is_main', 'Asosiy filial', type: 'bool'),
    Fld('is_active', 'Faol', type: 'bool'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([if (r['is_main'] == true) t('asosiy'), r['address'], r['phone'], if (r['is_active'] == false) t('faol emas')]),
  defaults: const {'is_active': true},
);

final departmentsSpec = CrudSpec(
  title: "Bo'limlar",
  endpoint: '/production/departments/',
  perm: 'company.departments',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('sequence', 'Tartib raqami', type: 'int', hint: "Ishlab chiqarish ketma-ketligida o'rni"),
    Fld('is_production', 'Ishlab chiqarish bo\'limi', type: 'bool'),
    Fld('daily_capacity', "Kunlik sig'im", type: 'dec', show: _isProd),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([if (r['is_production'] == true) t('ishlab chiqarish'), if (toNum(r['daily_capacity']) > 0) t("sig'im {n}", {'n': qty(r['daily_capacity'])})]),
);

bool _isProd(Map<String, dynamic> v) => v['is_production'] == true;

final accountsSpec = CrudSpec(
  title: 'Kassa va bank hisoblari',
  endpoint: '/finance/accounts/',
  perm: 'company.accounts',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('kind', 'Turi', type: 'select', options: [('cash', 'Kassa'), ('bank', 'Bank hisobi')], required: true),
    Fld('currency', 'Valyuta', type: 'cur', required: true, createOnly: true),
    Fld('branch', 'Filial', type: 'ref', ref: '/core/branches/'),
    Fld('opening_balance', "Boshlang'ich qoldiq", type: 'money'),
    Fld('is_active', 'Faol', type: 'bool'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([r['kind'] == 'bank' ? t('Bank') : t('Kassa'), r['currency'], r['branch_name'], if (r['balance'] != null) money(r['balance'], '${r['currency']}')]),
  defaults: const {'kind': 'cash', 'currency': 'UZS', 'is_active': true},
);

final categoriesSpec = CrudSpec(
  title: 'Xarajat moddalari',
  endpoint: '/finance/categories/',
  perm: 'settings.refs',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('affects_profit', "Foydaga ta'sir qiladi", type: 'bool', hint: "Foyda va zararda operatsion xarajat bo'lib chiqadi"),
    Fld('is_tax', "Soliqlar va yig'imlar", type: 'bool'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([if (r['affects_profit'] == false) t("foydaga ta'sir qilmaydi"), if (r['is_tax'] == true) t('soliq')]),
  defaults: const {'affects_profit': true},
);

final unitsSpec = CrudSpec(
  title: "O'lchov birliklari",
  endpoint: '/warehouse/units/',
  perm: 'settings.refs',
  fields: const [Fld('name', 'Nomi', required: true, hint: "Nomi o'zgarsa — shu birlikdagi barcha tovarlarda yangi nom")],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => toNum(r['used']) > 0 ? t('{n} ta tovarda', {'n': toNum(r['used']).round()}) : t('ishlatilmagan'),
);

final currenciesSpec = CrudSpec(
  title: 'Valyutalar',
  endpoint: '/core/currencies/',
  perm: 'settings.rates',
  fields: const [
    Fld('code', 'Kod (USD, EUR, RUB)', required: true, createOnly: true),
    Fld('name', 'Nomi', required: true),
    Fld('symbol', 'Belgi'),
    Fld('auto_update', "Kursni MB dan avtomatik olish", type: 'bool'),
    Fld('is_active', 'Faol', type: 'bool'),
    Fld('position', 'Tartib', type: 'int'),
  ],
  titleOf: (r) => '${r['code']} · ${r['name']}',
  subOf: (r) => _join([if (r['is_base'] == true) t('asosiy valyuta'), if (r['rate'] != null) t('kurs {r} ({d})', {'r': r['rate'], 'd': date(r['rate_date'])}), if (r['is_active'] == false) t('faol emas')]),
  defaults: const {'is_active': true, 'auto_update': true},
);

final ratesSpec = CrudSpec(
  title: 'Valyuta kurslari',
  endpoint: '/core/rates/',
  perm: 'settings.rates',
  fields: const [
    Fld('currency', 'Valyuta', type: 'cur', required: true),
    Fld('date', 'Sana', type: 'date', required: true),
    Fld('rate', "Kurs (1 birlik = ? so'm)", type: 'dec', required: true),
  ],
  titleOf: (r) => '${r['currency']} · ${date(r['date'])}',
  subOf: (r) => _join([t("1 = {r} so'm", {'r': r['rate'] ?? r['usd_uzs']}), r['source']]),
  defaults: {'currency': 'USD', 'date': isoDate(DateTime.now())},
);

final orderStatesSpec = CrudSpec(
  title: 'Buyurtma holatlari',
  endpoint: '/orders/states/',
  perm: 'orders.states',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('kind', 'Asosiy holat', type: 'select', options: orderKinds, required: true, hint: "Hisob-kitob uchun: qaysi bosqichga to'g'ri keladi"),
    Fld('color', 'Rang', type: 'color'),
    Fld('department', "Ishlab chiqarish bo'limi", type: 'ref', ref: '/production/departments/', hint: "Buyurtma shu bo'limga yetganda holat o'zi o'zgaradi"),
    Fld('position', 'Tartib', type: 'int'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([t('${r['kind_display'] ?? ''}'), r['department_name'], t('{n} ta buyurtma', {'n': r['orders_count'] ?? 0})]),
  trailingOf: _dot,
  defaults: const {'kind': 'confirmed'},
);

final customFieldsSpec = CrudSpec(
  title: "Qo'shimcha maydonlar",
  endpoint: '/core/custom-fields/',
  perm: 'settings.fields',
  fields: const [
    Fld('entity', 'Qayerda', type: 'select', options: [('order', 'Buyurtma'), ('counterparty', 'Kontragent'), ('sale', 'Sotuv')], required: true, createOnly: true),
    Fld('name', 'Nomi', required: true),
    Fld('key', 'Kalit (lotin, bo\'sh joysiz)', required: true, createOnly: true, hint: 'masalan: pvx, termo'),
    Fld('type', 'Turi', type: 'select', required: true, options: [
      ('text', 'Matn'), ('number', 'Son'), ('date', 'Sana'), ('bool', "Ha/Yo'q"), ('select', "Ro'yxatdan tanlash"), ('user', 'Xodim'), ('employees', 'Xodimlar (bir yoki bir nechta)'),
    ]),
    Fld('options', 'Variantlar (vergul bilan)', type: 'list', show: _isSelect),
    Fld('required', 'Majburiy', type: 'bool'),
    Fld('main', 'Asosiy blokda', type: 'bool'),
    Fld('production', 'Ishlab chiqarish hajmi (kv)', type: 'bool', hint: "Qiymati zayavkaga tushadi (ПВХ, ТЕРМО …)"),
    Fld('in_total', "Jami kv va montaj haqiga qo'shiladi", type: 'bool', show: _isProdField,
        hint: "Oyna kabi deraza ichidagi qism uchun o'chiring: ishlab chiqarishga alohida tushadi, lekin jami kv'ga qo'shilmaydi"),
    Fld('process', 'Texjarayon', type: 'ref', ref: '/production/processes/', show: _isProdField),
    Fld('show_in_list', "Ro'yxatda ko'rinadi", type: 'bool'),
    Fld('position', 'Tartib', type: 'int'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([t('${r['entity_display'] ?? ''}'), t('${r['type_display'] ?? ''}'), if (r['production'] == true) 'kv', if (r['production'] == true && r['in_total'] == false) t("jami kv'ga qo'shilmaydi"),
    if (r['required'] == true) t('majburiy')]),
  defaults: const {'entity': 'order', 'type': 'text', 'show_in_list': true, 'in_total': true},
);

bool _isSelect(Map<String, dynamic> v) => v['type'] == 'select';
bool _isProdField(Map<String, dynamic> v) => v['production'] == true;

final usersSpec = CrudSpec(
  title: 'Foydalanuvchilar',
  endpoint: '/auth/users/',
  perm: 'company.employees',
  adminOnly: true,
  creatable: false,
  canDelete: false,
  searchable: true,
  note: "Yangi foydalanuvchi va parol — saytda (Kompaniya → Xodimlar). Bu yerda rol, filial va kassalar o'zgartiriladi.",
  fields: const [
    Fld('first_name', 'Ism'),
    Fld('last_name', 'Familiya'),
    Fld('phone', 'Telefon'),
    Fld('role', 'Asosiy rol', type: 'ref', ref: '/auth/roles/'),
    Fld('extra_roles', "Qo'shimcha rollar", type: 'refs', ref: '/auth/roles/'),
    Fld('department', "Bo'lim", type: 'ref', ref: '/production/departments/'),
    Fld('branches', 'Filiallar (bo\'sh — hammasi)', type: 'refs', ref: '/core/branches/'),
    Fld('accounts', "Kassalar (bo'sh — hammasi)", type: 'refs', ref: '/finance/accounts/'),
    Fld('is_active', 'Faol (kira oladi)', type: 'bool'),
  ],
  titleOf: (r) => '${r['full_name'] ?? r['username']}',
  subOf: (r) => _join([r['username'], r['role_name'], r['department_name'], if (r['is_active'] == false) t('bloklangan')]),
);

// ---------------------------------------------------------------- Ishlab chiqarish
final operationsSpec = CrudSpec(
  title: 'Bosqichlar',
  endpoint: '/production/operations/',
  perm: 'production.stages',
  searchable: true,
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('department', "Bo'lim", type: 'ref', ref: '/production/departments/', required: true),
    Fld('unit', "O'lchov birligi", type: 'select', options: units, required: true),
    Fld('employees', 'Bajaradigan xodimlar', type: 'refs', ref: '/hr/employees-lookup/', refLabel: 'full_name', hint: "Bir nechta bo'lsa — ish hammasiga ko'rinadi, kim boshlasa o'shaniki"),
    Fld('piece_rate', "Ishbay haq (so'm / birlik)", type: 'money'),
    Fld('default_rate', 'Xizmat narxi (smeta)', type: 'money'),
    Fld('rate_currency', 'Xizmat narxi valyutasi', type: 'cur'),
    Fld('description', 'Izoh', type: 'area'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([r['department_name'], '${r['employees_names'] is List ? (r['employees_names'] as List).join(', ') : (r['employees_names'] ?? '')}', if (toNum(r['piece_rate']) > 0) money(r['piece_rate'], 'UZS')]),
  defaults: const {'unit': 'm2', 'rate_currency': 'UZS'},
);

final techcardGroupsSpec = CrudSpec(
  title: 'Texkarta guruhlari',
  endpoint: '/production/techcard-groups/',
  perm: 'production.processes',
  fields: const [Fld('name', 'Nomi', required: true), Fld('parent', 'Yuqori guruh', type: 'ref', ref: '/production/techcard-groups/')],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => t('{n} ta texkarta', {'n': r['techcards_count'] ?? 0}),
);

// ---------------------------------------------------------------- Xodimlar
final employeesSpec = CrudSpec(
  title: 'Xodimlar',
  endpoint: '/hr/employees/',
  perm: 'company.employees',
  searchable: true,
  fields: const [
    Fld('full_name', 'F.I.Sh.', required: true),
    Fld('position', 'Lavozim'),
    Fld('department', "Bo'lim", type: 'ref', ref: '/production/departments/'),
    Fld('branch', 'Filial', type: 'ref', ref: '/core/branches/'),
    Fld('phone', 'Telefon'),
    Fld('hired_at', 'Ishga kirgan sana', type: 'date'),
    Fld('pay_system', "Haq to'lash tizimi", type: 'select', options: paySystems, required: true),
    Fld('base_salary', "Oklad (so'm)", type: 'money', show: _hasSalary),
    Fld('kpi_bonus_base', "KPI bonus bazasi (so'm)", type: 'money'),
    Fld('note', 'Izoh', type: 'area'),
    Fld('is_active', 'Ishlayapti', type: 'bool'),
  ],
  titleOf: (r) => '${r['full_name']}',
  subOf: (r) => _join([r['position'], r['department_name'], t('${r['pay_system_display'] ?? ''}'), if (r['is_active'] == false) t('ishdan ketgan')]),
  defaults: const {'pay_system': 'piece', 'is_active': true},
);

bool _hasSalary(Map<String, dynamic> v) => v['pay_system'] != 'piece';

final hrAdjustmentsSpec = CrudSpec(
  title: 'Avans, ushlanma va bonus',
  endpoint: '/hr/adjustments/',
  perm: 'hr.payroll',
  fields: [
    const Fld('employee', 'Xodim', type: 'ref', ref: '/hr/employees-lookup/', refLabel: 'full_name', required: true),
    const Fld('kind', 'Turi', type: 'select', options: [('advance', 'Avans'), ('deduction', 'Ushlanma'), ('bonus', 'Bonus')], required: true),
    const Fld('month', 'Oy (shu oyning istalgan kuni)', type: 'date', required: true),
    const Fld('amount', "Summa (so'm)", type: 'money', required: true),
    const Fld('note', 'Izoh'),
  ],
  titleOf: (r) => '${r['employee_name']} · ${t('${r['kind_display'] ?? ''}')}',
  subOf: (r) => _join([money(r['amount'], 'UZS'), date(r['month']).substring(3), r['note']]),
  defaults: {'kind': 'advance', 'month': isoDate(DateTime(DateTime.now().year, DateTime.now().month))},
);

final kpiTemplatesSpec = CrudSpec(
  title: 'KPI shablonlari',
  endpoint: '/hr/kpi-templates/',
  perm: 'hr.give',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('unit', "O'lchov birligi", hint: "masalan: mln so'm, dona, %"),
    Fld('direction', "Qaysi yo'nalish yaxshi", type: 'select', options: [('higher', "Ko'p bo'lsa yaxshi"), ('lower', "Kam bo'lsa yaxshi")], required: true),
    Fld('cap_pct', 'Bajarilish chegarasi, %', type: 'dec'),
  ],
  titleOf: (r) => '${r['name']}',
  subOf: (r) => _join([r['unit'], t('${r['direction_display'] ?? ''}')]),
  defaults: const {'direction': 'higher'},
);
