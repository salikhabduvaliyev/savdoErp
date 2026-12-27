// Ombor va xarid hujjatlari (kirim, qabul qilish, hisobdan chiqarish, ko'chirish, inventarizatsiya, yetkazuvchiga buyurtma,
// yetkazuvchiga qaytarish, mijoz qaytarishi) — bitta qolip (saytdagi DOC_TYPES bilan bir xil).
// Asos hujjatdan yaratish: yetkazuvchiga buyurtma → qabul qilish → yetkazuvchiga qaytarish.
// Tovar qidiruv yoki skaner bilan qo'shiladi. Narx hujjat valyutasida; bo'sh qoldirilsa — tovar kartasidagi xarid narxi
// hujjat sanasidagi kurs bilan (server hisoblaydi). Chiqim va ko'chirishda ombordagi qoldiq ko'rinadi, ortig'i qizaradi.
// O'tkazilgan hujjat telefonda faqat ko'riladi (o'zgartirish — saytda): ombor qoldig'i tasodifan buzilmaydi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/packs.dart';
import '../ui/widgets.dart';
import 'counterparty.dart';
import 'inventory.dart';

/// Telefonda ishlanadigan hujjat turlari: (tur, nomi, huquq kaliti)
final docTypes = [
  ('enter', 'Kirim', 'stock_enter'),
  ('supply', 'Qabul qilish', 'supplies'),
  ('loss', 'Hisobdan chiqarish', 'stock_loss'),
  ('move', "Ko'chirish", 'stock_move'),
  ('inventory', 'Inventarizatsiya', 'stock_inventory'),
  ('purchase_order', 'Yetkazuvchiga buyurtma', 'purchase_orders'),
  ('purchase_return', 'Yetkazuvchiga qaytarish', 'purchase_returns'),
  ('sales_return', 'Mijoz qaytarishi', 'sales_returns'),
];

/// Ombor bo'limidagi turlar va Xaridlar bo'limidagi turlar
const stockTypes = ['enter', 'supply', 'loss', 'move', 'inventory'];
const purchaseTypes = ['purchase_order', 'supply', 'purchase_return'];

/// Kontragent kim: yetkazuvchi yoki mijoz (null — kontragentsiz)
String? partyRole(String type) => switch (type) {
      'supply' || 'purchase_order' || 'purchase_return' => 'supplier',
      'sales_return' => 'client',
      _ => null,
    };

/// Asos hujjatdan yaratiladigan hujjat: (tur, tugma matni)
(String, String)? deriveOf(String type) => switch (type) {
      'purchase_order' => ('supply', 'Qabul qilish yaratish'),
      'supply' => ('purchase_return', 'Qaytarish yaratish'),
      _ => null,
    };

String moduleOf(String type) => docTypes.firstWhere((d) => d.$1 == type).$3;
String typeName(String type) => t(docTypes.firstWhere((d) => d.$1 == type, orElse: () => (type, type, '')).$2);
const pricedTypes = {'enter', 'supply', 'purchase_order', 'purchase_return', 'sales_return'};

Future<List<Map<String, dynamic>>> loadWarehouses() async {
  final r = await Api.get('/warehouse/warehouses/');
  return ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).where((w) => w['is_active'] != false).toList();
}

/// Hujjatlar ro'yxati (Ombor → Hujjatlar)
class StockDocsScreen extends StatefulWidget {
  const StockDocsScreen({super.key, this.only = stockTypes, this.title, this.embedded = false});

  final List<String> only;
  final String? title;
  final bool embedded; // bo'lim ichida (o'z sarlavhasi yo'q)

  @override
  State<StockDocsScreen> createState() => _StockDocsScreenState();
}

class _StockDocsScreenState extends State<StockDocsScreen> {
  String? type;
  int stamp = 0;

  List<String> get viewable => [for (final d in docTypes) if (widget.only.contains(d.$1) && Session.I.can(d.$3)) d.$1];
  List<String> get creatable => [for (final d in docTypes) if (widget.only.contains(d.$1) && Session.I.can(d.$3, 'create')) d.$1];

  Future<void> open(Widget screen) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => screen));
    if (ok == true) setState(() => stamp++);
  }

  void create() {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
            child: Align(alignment: Alignment.centerLeft, child: Text(t('Yangi hujjat'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700))),
          ),
          for (final tp in creatable)
            ListTile(
              leading: Icon(_icon(tp), color: C.primary),
              title: Text(typeName(tp)),
              onTap: () {
                Navigator.pop(ctx);
                open(tp == 'inventory' ? const InventoryScreen() : StockDocScreen(type: tp));
              },
            ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final types = viewable;
    return Scaffold(
      appBar: widget.embedded ? null : AppBar(title: Text(widget.title ?? t('Ombor hujjatlari'))),
      floatingActionButton: creatable.isEmpty || Session.I.readOnly
          ? null
          : FloatingActionButton.extended(onPressed: create, icon: const Icon(Icons.add), label: Text(t('Yangi hujjat'))),
      body: Column(children: [
        SizedBox(
          height: 44,
          child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 16), children: [
            Padding(padding: const EdgeInsets.only(right: 6), child: ChoiceChip(label: Text(t('Hammasi')), selected: type == null, onSelected: (_) => setState(() => type = null))),
            for (final tp in types)
              Padding(padding: const EdgeInsets.only(right: 6), child: ChoiceChip(label: Text(typeName(tp)), selected: type == tp, onSelected: (_) => setState(() => type = tp))),
          ]),
        ),
        Expanded(
          child: Loader<List<dynamic>>(
            key: ValueKey('$stamp-$type'),
            load: () async {
              final from = isoDate(DateTime.now().subtract(const Duration(days: 60)));
              final r = await Api.get('/warehouse/docs/', query: {'type': type ?? types.join(','), 'date_from': from});
              return (r as Map)['results'] as List;
            },
            isEmpty: (l) => l.isEmpty,
            empty: EmptyView(text: t("Oxirgi 60 kunda hujjat yo'q")),
            builder: (context, list, reload) => ListView.separated(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 96),
              itemCount: list.length,
              separatorBuilder: (_, __) => const SizedBox(height: 6),
              itemBuilder: (context, i) {
                final d = (list[i] as Map).cast<String, dynamic>();
                final tp = d['type'] as String;
                final where = tp == 'move' ? '${d['warehouse_name']} → ${d['to_warehouse_name']}' : '${d['warehouse_name'] ?? ''}';
                final postedLabel = tp == 'purchase_order' ? t('Tasdiqlangan') : t("O'tkazilgan");
                return Card(
                  child: ListTile(
                    onTap: () => open(tp == 'inventory' ? InventoryScreen(id: d['id'] as int) : StockDocScreen(id: d['id'] as int, type: tp)),
                    title: Row(children: [
                      Expanded(child: Text('${typeName(tp)} №${d['number']}', style: const TextStyle(fontWeight: FontWeight.w700))),
                      d['posted'] == true ? Pill(postedLabel, color: C.green) : Pill(t('Qoralama'), color: C.amber),
                    ]),
                    subtitle: Text([
                      shortDate(d['date']),
                      where,
                      if (d['counterparty_name'] != null) d['counterparty_name'],
                      t('{n} ta tovar', {'n': d['items_count']}),
                      if (pricedTypes.contains(tp) && toNum(d['total']) != 0) money(d['total'], d['currency'] as String?),
                    ].where((x) => '$x'.isNotEmpty).join(' · ')),
                  ),
                );
              },
            ),
          ),
        ),
      ]),
    );
  }
}

IconData _icon(String tp) => switch (tp) {
      'enter' => Icons.add_box_outlined,
      'supply' => Icons.local_shipping_outlined,
      'loss' => Icons.remove_circle_outline,
      'move' => Icons.swap_horiz_rounded,
      'purchase_order' => Icons.shopping_cart_outlined,
      'purchase_return' => Icons.assignment_return_outlined,
      'sales_return' => Icons.keyboard_return_rounded,
      _ => Icons.fact_check_outlined,
    };

/// Hujjat qatori: tovar, miqdor, narx (kirim/qabul qilishda), ombordagi qoldiq (chiqim/ko'chirishda)
class _Line with PackLine {
  _Line(this.material, this.name, this.unit, {double qty = 1, double? price, this.code})
      : qtyC = TextEditingController(text: _fmtQty(qty)),
        priceC = TextEditingController(text: price == null ? '' : priceText(price));

  final int material;
  final String name;
  final String unit;
  final String? code;
  final TextEditingController qtyC;
  final TextEditingController priceC;
  double? have; // ombordagi bo'sh qoldiq

  double get qty => parseAmount(qtyC.text);
  double? get price => priceC.text.trim().isEmpty ? null : parseAmount(priceC.text);
}

String _fmtQty(double v) => v.toStringAsFixed(4).replaceAll(RegExp(r'\.?0+$'), '');

class StockDocScreen extends StatefulWidget {
  const StockDocScreen({super.key, required this.type, this.id});

  final String type;
  final int? id;

  @override
  State<StockDocScreen> createState() => _StockDocScreenState();
}

class _StockDocScreenState extends State<StockDocScreen> {
  Map<String, dynamic>? doc; // saqlangan hujjat (ochilganda)
  int? warehouse;
  int? toWarehouse;
  Map<String, dynamic>? supplier; // kontragent: yetkazuvchi yoki mijoz (partyRole)
  String? planDate; // yetkazuvchiga buyurtma: kutilgan sana
  String currency = 'UZS';
  final note = TextEditingController();
  final lines = <_Line>[];
  bool busy = false;
  late Future<void> ready = _init();
  List<Map<String, dynamic>> warehouses = [];
  List<String> currencies = ['UZS'];
  Rates rates = Rates(); // hujjat sanasidagi kurslar — valyuta almashsa narx o'giriladi

  String get type => widget.type;
  bool get priced => pricedTypes.contains(type);
  bool get outgoing => type == 'loss' || type == 'move' || type == 'purchase_return';
  String? get role => partyRole(type);
  bool get needsWarehouse => type != 'purchase_order';
  bool get locked => doc?['posted'] == true || Session.I.readOnly || !Session.I.can(moduleOf(type), widget.id == null ? 'create' : 'edit');

  Future<void> _init() async {
    final res = await Future.wait([loadWarehouses(), Api.get('/core/meta/'), if (widget.id != null) Api.get('/warehouse/docs/${widget.id}/')]);
    warehouses = res[0] as List<Map<String, dynamic>>;
    currencies = [for (final c in ((res[1] as Map)['currencies'] as List)) '${c['value']}'];
    if (widget.id != null) {
      final d = (res[2] as Map).cast<String, dynamic>();
      doc = d;
      rates = await Rates.load('${d['date'] ?? ''}'.length >= 10 ? '${d['date']}'.substring(0, 10) : null);
      warehouse = d['warehouse'] as int?;
      toWarehouse = d['to_warehouse'] as int?;
      if (d['counterparty'] != null) supplier = {'id': d['counterparty'], 'name': d['counterparty_name']};
      currency = d['currency'] as String? ?? 'UZS';
      planDate = d['plan_date'] as String?;
      note.text = d['note'] as String? ?? '';
      for (final it in (d['items'] as List)) {
        final pk = it['pack'] != null; // upakovkada: miqdor/narx upakovkada ko'rsatiladi
        lines.add(_Line(it['material'] as int, '${it['material_name']}', '${it['unit'] ?? ''}',
            qty: toNum(pk ? it['pack_qty'] : it['qty']), price: priced ? toNum(pk ? it['pack_price'] : it['price']) : null, code: it['material_code'] as String?)
          ..packFromItem(it as Map));
      }
    } else {
      rates = await Rates.load();
    }
    if (doc == null && warehouses.length == 1) {
      warehouse = warehouses.first['id'] as int;
    }
    await _refreshHave();
    if (mounted) setState(() {}); // sarlavha (hujjat raqami) yuklangan ma'lumot bilan qayta chiziladi
  }

  /// Ombordagi bo'sh qoldiq (chiqim va ko'chirish uchun) — tanlangan tovarlar bo'yicha
  Future<void> _refreshHave() async {
    if (!outgoing || warehouse == null || lines.isEmpty) return;
    try {
      final r = await Api.get('/warehouse/stock/', query: {'warehouse': warehouse, 'material': lines.map((l) => l.material).toSet().join(',')});
      final map = {for (final x in ((r as Map)['results'] as List)) x['material'] as int: toNum(x['available'])};
      for (final l in lines) {
        l.have = map[l.material] ?? 0;
      }
      if (mounted) setState(() {});
    } on ApiError {
      // qoldiqni ko'rsatib bo'lmadi — hujjat baribir saqlanadi, server tekshiradi
    }
  }

  Future<void> _add(Map<String, dynamic>? p) async {
    if (p == null) return;
    final id = p['id'] as int;
    final same = lines.where((l) => l.material == id && l.pack == p['_pack']).firstOrNull;
    setState(() {
      if (same != null) {
        same.qtyC.text = _fmtQty(same.qty + 1); // skanerda yana o'qilsa — miqdor +1
      } else {
        lines.add(_Line(id, '${p['name']}', t('${p['unit_display'] ?? ''}'), code: p['code'] as String?)..packsFrom(p));
      }
    });
    if (same == null) await _refreshHave();
  }

  Future<void> _scan() async {
    final code = await scanCode(context, title: t('Tovar qo\'shish'));
    if (code == null || !mounted) return;
    final p = await findProduct(context, code);
    if (p != null) {
      await _add(p);
      if (mounted) toast(context, t("{n} qo'shildi", {'n': p['name']}));
    }
  }

  String? _problem() {
    if (role != null && supplier == null) return role == 'client' ? t('Mijozni tanlang') : t('Yetkazuvchini tanlang');
    if (needsWarehouse && warehouse == null) return t('Omborni tanlang');
    if (type == 'move' && toWarehouse == null) return t('Qaysi omborga ko\'chirilishini tanlang');
    if (lines.isEmpty) return t("Tovar qo'shing");
    if (lines.any((l) => l.qty <= 0)) return t("Miqdor noldan katta bo'lishi kerak");
    return null;
  }

  Future<void> save({required bool post}) async {
    final err = _problem();
    if (err != null) {
      toast(context, err, error: true);
      return;
    }
    setState(() => busy = true);
    final body = {
      'type': type,
      'warehouse': warehouse,
      if (type == 'move') 'to_warehouse': toWarehouse,
      if (role != null) 'counterparty': supplier!['id'],
      if (type == 'purchase_order') 'plan_date': planDate,
      'currency': priced ? currency : 'UZS',
      'note': note.text.trim(),
      'posted': post,
      'items': [
        for (final l in lines) {'material': l.material, 'qty': l.qty, if (priced && l.price != null) 'price': l.price, ...l.packJson(l.qty, priced ? l.price : null)},
      ],
    };
    if (doc == null) body['date'] = isoDate(DateTime.now());
    try {
      final r = doc == null ? await Api.post('/warehouse/docs/', body) : await Api.patch('/warehouse/docs/${doc!['id']}/', body);
      if (!mounted) return;
      final posted = (r as Map)['posted'] == true;
      toast(context, posted
          ? (type == 'purchase_order' ? t('{t} №{n} tasdiqlandi', {'t': typeName(type), 'n': r['number']}) : t("{t} №{n} o'tkazildi", {'t': typeName(type), 'n': r['number']}))
          : t('{t} №{n} qoralama sifatida saqlandi', {'t': typeName(type), 'n': r['number']}));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  /// Asos hujjatdan yangi hujjat (qoralama) — ochiladi, tekshirib saqlanadi
  Future<void> derive((String, String) d) async {
    try {
      final r = (await Api.post('/warehouse/docs/${doc!['id']}/derive/', {'type': d.$1}) as Map).cast<String, dynamic>();
      if (!mounted) return;
      toast(context, t('{d} yaratildi — tekshirib saqlang', {'d': typeName(d.$1)}));
      await Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => StockDocScreen(type: d.$1, id: r['id'] as int)));
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = doc == null ? typeName(type) : '${typeName(type)} №${doc!['number']}';
    final der = deriveOf(type);
    final canDerive = doc?['posted'] == true && der != null && Session.I.can(moduleOf(der.$1), 'create') && !Session.I.readOnly;
    return Scaffold(
      appBar: AppBar(title: Text(title), actions: [
        if (!locked) IconButton(tooltip: t('Skaner'), onPressed: _scan, icon: const Icon(Icons.qr_code_scanner)),
      ]),
      body: FutureBuilder<void>(
        future: ready,
        builder: (context, snap) {
          if (snap.hasError) {
            return ErrorView(error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'), onRetry: () => setState(() => ready = _init()));
          }
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          final total = lines.fold<double>(0, (s, l) => s + (l.price ?? 0) * l.qty);
          final unknownPrice = priced && lines.any((l) => l.price == null);
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            if (doc != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Row(children: [
                  doc!['posted'] == true ? Pill(type == 'purchase_order' ? t('Tasdiqlangan') : t("O'tkazilgan"), color: C.green) : Pill(t('Qoralama'), color: C.amber),
                  const SizedBox(width: 8),
                  Text('${date(doc!['date'])}${doc!['created_by_name'] != null ? ' · ${doc!['created_by_name']}' : ''}', style: TextStyle(color: C.muted)),
                ]),
              ),
            if (doc?['posted'] == true)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Text(t("O'tkazilgan hujjatni o'zgartirish — saytda (qoldiq qayta hisoblanadi)."), style: TextStyle(color: C.muted, fontSize: 13)),
              ),
            if (canDerive)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: OutlinedButton.icon(onPressed: () => derive(der), icon: Icon(_icon(der.$1)), label: Text(t(der.$2))),
              ),
            if (role != null) ...[
              Card(
                child: ListTile(
                  leading: Icon(role == 'client' ? Icons.person_outline : Icons.local_shipping_outlined),
                  title: Text(supplier?['name'] as String? ?? (role == 'client' ? t('Mijozni tanlang') : t('Yetkazuvchini tanlang')),
                      style: TextStyle(fontWeight: FontWeight.w600, color: supplier == null ? C.muted : C.text)),
                  trailing: locked ? null : const Icon(Icons.chevron_right),
                  onTap: locked
                      ? null
                      : () async {
                          final c = await pickCounterparty(context, role: role);
                          if (c != null) setState(() => supplier = c);
                        },
                ),
              ),
              const SizedBox(height: 12),
            ],
            _whField(
                type == 'move' || type == 'purchase_return'
                    ? t('Qaysi ombordan')
                    : (type == 'sales_return' ? t('Qaysi omborga') : (type == 'purchase_order' ? t('Ombor (ixtiyoriy)') : t('Ombor'))),
                warehouse, (v) {
              setState(() => warehouse = v);
              _refreshHave();
            }),
            if (type == 'purchase_order') ...[
              const SizedBox(height: 12),
              DateTimeField(
                label: t('Kutilgan sana'),
                date: planDate,
                time: null,
                withTime: false,
                clearable: true,
                enabled: !locked,
                onChanged: (d, _) => setState(() => planDate = d),
              ),
            ],
            if (type == 'move') ...[
              const SizedBox(height: 12),
              _whField(t('Qaysi omborga'), toWarehouse, (v) => setState(() => toWarehouse = v), exclude: warehouse),
            ],
            if (priced && currencies.length > 1) ...[
              const SizedBox(height: 12),
              SegmentedButton<String>(
                segments: [for (final c in currencies) ButtonSegment(value: c, label: SegText(curLabel(c)))],
                selected: {currency},
                showSelectedIcon: false,
                onSelectionChanged: locked
                    ? null
                    : (x) {
                        // narxlar asl narxdan yangi valyutaga o'giriladi (qaytilsa asl narx aynan tiklanadi)
                        final to = x.first;
                        if (lines.any((l) => !l.canMove(l.priceC, currency, to, rates))) {
                          toast(context, t("{c} kursi kiritilmagan — narx o'girilmadi", {'c': curLabel(to)}), error: true);
                          return;
                        }
                        setState(() {
                          for (final l in lines) {
                            l.moveCurrency(l.priceC, currency, to, rates);
                          }
                          currency = to;
                        });
                      },
              ),
            ],
            SectionTitle(t('Tovarlar · {n}', {'n': lines.length})),
            if (lines.isEmpty) EmptyView(text: t("Tovar qo'shing: qidiruv yoki skaner bilan")),
            for (final (i, l) in lines.indexed) _lineCard(i, l),
            if (!locked)
              Row(children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: () async => _add(await pickProduct(context)),
                    icon: const Icon(Icons.add),
                    label: Text(t("Tovar qo'shish")),
                  ),
                ),
                const SizedBox(width: 8),
                OutlinedButton(
                  style: OutlinedButton.styleFrom(minimumSize: const Size(56, 48)),
                  onPressed: _scan,
                  child: const Icon(Icons.qr_code_scanner),
                ),
              ]),
            if (priced && lines.isNotEmpty) ...[
              const SizedBox(height: 12),
              Row(children: [
                Expanded(child: Text(t('Jami · {n} pozitsiya', {'n': lines.length}), style: TextStyle(color: C.muted))),
                Text(unknownPrice ? t('narx avtomatik') : money(total, currency), style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800, fontFeatures: tabular)),
              ]),
              if (unknownPrice)
                Text(t("Narxi bo'sh tovarlar — tovar kartasidagi xarid narxi bilan, hujjat sanasidagi kurs bo'yicha"),
                    style: TextStyle(color: C.muted, fontSize: 12)),
            ],
            const SizedBox(height: 12),
            TextField(controller: note, enabled: !locked, decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)'))),
          ]);
        },
      ),
      bottomNavigationBar: locked
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: Row(children: [
                  Expanded(
                    child: OutlinedButton(
                      style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                      onPressed: busy ? null : () => save(post: false),
                      child: Text(t('Saqlash')),
                    ),
                  ),
                  if (Session.I.can(moduleOf(type), 'post')) ...[
                    const SizedBox(width: 10),
                    Expanded(
                      flex: 2,
                      child: FilledButton(
                        style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                        onPressed: busy ? null : () => save(post: true),
                        child: busy
                            ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                            : Text(switch (type) {
                                'move' => t("Ko'chirish"),
                                'purchase_order' => t('Tasdiqlash'),
                                'purchase_return' => t('Qaytarish'),
                                'sales_return' => t('Omborga qaytarish'),
                                _ => outgoing ? t('Hisobdan chiqarish') : t('Omborga kiritish'),
                              }),
                      ),
                    ),
                  ],
                ]),
              ),
            ),
    );
  }

  Widget _whField(String label, int? value, ValueChanged<int?> onChanged, {int? exclude}) => DropdownButtonFormField<int>(
        key: ValueKey('$label-$exclude-$value'),
        initialValue: value,
        decoration: InputDecoration(labelText: label),
        items: [
          for (final w in warehouses.where((w) => w['id'] != exclude))
            DropdownMenuItem(value: w['id'] as int, child: Text('${w['name']}${w['branch_name'] != null ? ' · ${w['branch_name']}' : ''}', overflow: TextOverflow.ellipsis)),
        ],
        onChanged: locked ? null : onChanged,
      );

  Widget _lineCard(int i, _Line l) {
    final over = outgoing && l.have != null && l.qty * l.factor > l.have! + 1e-9;
    final have = l.have == null ? null : l.have! / l.factor; // upakovkada
    return Padding(
      key: ObjectKey(l),
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: over ? C.red : C.border, width: over ? 1.5 : 1)),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 6, 10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(l.name, style: const TextStyle(fontWeight: FontWeight.w700))),
              if (!locked)
                IconButton(
                  tooltip: t("O'chirish"),
                  visualDensity: VisualDensity.compact,
                  onPressed: () => setState(() => lines.removeAt(i)),
                  icon: Icon(Icons.close, size: 20, color: C.muted),
                ),
            ]),
            const SizedBox(height: 6),
            Row(children: [
              SizedBox(
                width: 120,
                child: TextField(
                  controller: l.qtyC,
                  enabled: !locked,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                  style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Miqdor'), suffixText: l.unitOf(l.unit), isDense: true),
                  onChanged: (_) => setState(() {}),
                ),
              ),
              if (priced) ...[
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: l.priceC,
                    enabled: !locked,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                    style: const TextStyle(fontFeatures: tabular),
                    decoration: InputDecoration(labelText: t('Narx, {c}', {'c': curLabel(currency)}), hintText: t('avtomatik'), isDense: true),
                    onChanged: (_) => setState(l.manualPrice),
                  ),
                ),
              ] else
                const Spacer(),
              const SizedBox(width: 8),
            ]),
            PackButton(line: l, baseUnit: l.unit, priceC: priced ? l.priceC : null, enabled: !locked, onChanged: () => setState(() {})),
            if (over || (outgoing && l.have != null))
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  over ? t("Omborda faqat {n} {u} bor — ortig'ini chiqarib bo'lmaydi", {'n': qty(have), 'u': l.unitOf(l.unit)}) : t('omborda {n} {u}', {'n': qty(have), 'u': l.unitOf(l.unit)}),
                  style: TextStyle(color: over ? C.red : C.muted, fontSize: 12, fontWeight: over ? FontWeight.w600 : FontWeight.w400),
                ),
              ),
            if (priced && l.price != null && l.qty > 0)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(money(l.price! * l.qty, currency), style: TextStyle(color: C.muted, fontSize: 12, fontFeatures: tabular)),
              ),
          ]),
        ),
      ),
    );
  }
}
