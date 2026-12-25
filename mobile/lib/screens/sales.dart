// Savdo: sotuvlar ro'yxati va sotuv hujjati. Saytdagi tartib: qoralama → yakunlash (ombordan chiqim, tannarx yoziladi) → to'lov.
// Tovar qidiruv yoki skaner bilan qo'shiladi; narx — tanlangan narx turidan (valyuta boshqa bo'lsa bugungi kurs bilan).
// Qoldiqdan ko'p yozilsa — qator qizaradi va sababi chiqadi. Yakunlangan sotuv telefonda faqat ko'riladi va to'lov qabul qilinadi.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/models.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/packs.dart';
import '../ui/widgets.dart';
import 'cash_form.dart' show confirmDelete;
import 'counterparty.dart';
import 'tx_row.dart';
import 'stock_docs.dart' show loadWarehouses, StockDocScreen;

Color _statusColor(String? s) => switch (s) { 'completed' => C.green, 'cancelled' => C.muted, _ => C.amber };

class SalesScreen extends StatefulWidget {
  const SalesScreen({super.key});

  @override
  State<SalesScreen> createState() => _SalesScreenState();
}

class _SalesScreenState extends State<SalesScreen> {
  String search = '';
  String status = '';
  Timer? _debounce;
  int stamp = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  Future<void> open(Widget screen) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => screen));
    if (ok == true) setState(() => stamp++);
  }

  @override
  Widget build(BuildContext context) {
    final canCreate = Session.I.can('sales', 'create') && !Session.I.readOnly;
    return Scaffold(
      floatingActionButton: canCreate
          ? FloatingActionButton.extended(onPressed: () => open(const SaleScreen()), icon: const Icon(Icons.add), label: Text(t('Yangi sotuv')))
          : null,
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
          child: TextField(
            decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Mijoz yoki №'), isDense: true),
            onChanged: (v) {
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 400), () => setState(() { search = v.trim(); stamp++; }));
            },
          ),
        ),
        SizedBox(
          height: 42,
          child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 16), children: [
            for (final (k, l) in [('', t('Hammasi')), ('draft', t('Qoralama')), ('completed', t('Yakunlangan')), ('cancelled', t('Bekor qilingan'))])
              Padding(
                padding: const EdgeInsets.only(right: 6),
                child: ChoiceChip(label: Text(l), selected: status == k, showCheckmark: false, onSelected: (_) => setState(() { status = k; stamp++; })),
              ),
          ]),
        ),
        Expanded(
          child: Loader<List<dynamic>>(
            key: ValueKey(stamp),
            load: () async {
              final r = await Api.get('/sales/', query: {
                'search': search,
                if (status.isNotEmpty) 'status': status,
                'page': 1,
                'page_size': 50,
              });
              return (r as Map)['results'] as List;
            },
            isEmpty: (l) => l.isEmpty,
            empty: EmptyView(text: search.isEmpty ? t("Sotuvlar yo'q") : t('Hech narsa topilmadi')),
            builder: (context, list, reload) => ListView.separated(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 96),
              itemCount: list.length,
              separatorBuilder: (_, __) => const SizedBox(height: 6),
              itemBuilder: (context, i) {
                final s = (list[i] as Map).cast<String, dynamic>();
                final cur = s['currency'] as String?;
                return Card(
                  child: ListTile(
                    onTap: () => open(SaleScreen(id: s['id'] as int)),
                    title: Row(children: [
                      Expanded(child: Text('${t('Sotuv №{n}', {'n': s['number']})} · ${s['client_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700), overflow: TextOverflow.ellipsis)),
                      Pill(t('${s['status_display']}'), color: _statusColor(s['status'] as String?)),
                    ]),
                    subtitle: Row(children: [
                      Expanded(child: Text('${shortDate(s['date'])}${s['warehouse_name'] != null ? ' · ${s['warehouse_name']}' : ''}')),
                      Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                        Text(money(s['total'], cur), style: TextStyle(fontWeight: FontWeight.w700, color: C.text, fontFeatures: tabular)),
                        if (s['status'] == 'completed' && toNum(s['debt']) > 0)
                          Text(t('qarz {s}', {'s': money(s['debt'], cur)}), style: TextStyle(color: C.red, fontSize: 12, fontWeight: FontWeight.w600)),
                      ]),
                    ]),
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

class _Item with PackLine {
  _Item(this.product, this.name, this.unit, {double qty = 1, double? price, this.prices = const {}})
      : qtyC = TextEditingController(text: _n(qty)),
        priceC = TextEditingController(text: price == null ? '' : _n(price));

  final int product;
  final String name;
  final String unit;
  final Map prices; // tovar kartasidagi narxlar: {narx turi id: narx}
  final TextEditingController qtyC;
  final TextEditingController priceC;
  double? have; // ombordagi bo'sh qoldiq; null — omborga bog'liq emas (xizmat) yoki noma'lum

  double get qty => parseAmount(qtyC.text);
  double get price => parseAmount(priceC.text);
}

String _n(double v) => v.toStringAsFixed(4).replaceAll(RegExp(r'\.?0+$'), '');

class SaleScreen extends StatefulWidget {
  const SaleScreen({super.key, this.id});

  final int? id;

  @override
  State<SaleScreen> createState() => _SaleScreenState();
}

class _SaleScreenState extends State<SaleScreen> {
  Map<String, dynamic>? sale;
  Map<String, dynamic>? client;
  int? warehouse;
  int? priceType;
  String currency = 'UZS';
  final discount = TextEditingController(text: '0');
  final items = <_Item>[];
  List<Map<String, dynamic>> warehouses = [];
  List<Map<String, dynamic>> priceTypes = [];
  double rate = 0; // 1 USD = ? so'm (bugungi)
  bool busy = false;
  late Future<void> ready = _init();

  bool get draft => sale == null || sale!['status'] == 'draft';
  bool get locked => !draft || Session.I.readOnly || !Session.I.can('sales', sale == null ? 'create' : 'edit');

  Future<void> _init() async {
    final res = await Future.wait([
      loadWarehouses(),
      Api.get('/warehouse/price-types/'),
      Api.get('/core/meta/'),
      if (widget.id != null) Api.get('/sales/${widget.id}/'),
    ]);
    warehouses = res[0] as List<Map<String, dynamic>>;
    priceTypes = ((res[1] is Map ? (res[1] as Map)['results'] : res[1]) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
    rate = toNum((res[2] as Map)['usd_rate']);
    if (widget.id != null) {
      final s = (res[3] as Map).cast<String, dynamic>();
      sale = s;
      client = {'id': s['client'], 'name': s['client_name']};
      warehouse = s['warehouse'] as int?;
      priceType = s['price_type'] as int?;
      currency = s['currency'] as String? ?? 'UZS';
      discount.text = _n(toNum(s['discount']));
      for (final it in (s['items'] as List)) {
        final pk = it['pack'] != null; // upakovkada: miqdor/narx upakovkada ko'rsatiladi
        items.add(_Item((it['product'] ?? 0) as int, '${it['product_name'] ?? it['name']}', '${it['unit'] ?? ''}',
            qty: toNum(pk ? it['pack_qty'] : it['qty']), price: toNum(pk ? it['pack_price'] : it['price']))
          ..packFromItem(it as Map));
      }
    } else {
      final def = priceTypes.where((p) => p['is_default'] == true).firstOrNull ?? priceTypes.firstOrNull;
      if (def != null) {
        priceType = def['id'] as int;
        currency = def['currency'] as String? ?? 'UZS';
      }
      if (warehouses.length == 1) warehouse = warehouses.first['id'] as int;
    }
    await _refreshHave();
    if (mounted) setState(() {});
  }

  /// Narx turidagi narx sotuv valyutasida; valyuta boshqa bo'lsa — bugungi kurs (faqat so'm ↔ $)
  double? _priceFor(Map prices) {
    final pt = priceTypes.where((p) => p['id'] == priceType).firstOrNull;
    if (pt == null) return null;
    final v = prices['${pt['id']}'];
    if (v == null) return null;
    final p = toNum(v);
    final from = pt['currency'] as String? ?? 'UZS';
    if (from == currency) return p;
    if (rate <= 0) return null;
    if (from == 'USD' && currency == 'UZS') return (p * rate).roundToDouble();
    if (from == 'UZS' && currency == 'USD') return double.parse((p / rate).toStringAsFixed(2));
    return null;
  }

  Future<void> _refreshHave() async {
    if (warehouse == null || items.isEmpty) return;
    try {
      final r = await Api.get('/warehouse/stock/', query: {'warehouse': warehouse, 'material': items.map((i) => i.product).toSet().join(',')});
      final map = {for (final x in ((r as Map)['results'] as List)) x['material'] as int: toNum(x['available'])};
      for (final i in items) {
        i.have = map[i.product] ?? 0;
      }
      if (mounted) setState(() {});
    } on ApiError {
      // qoldiqni ko'rsatib bo'lmadi — yakunlashda server baribir tekshiradi
    }
  }

  Future<void> _add(Map<String, dynamic>? p) async {
    if (p == null) return;
    final id = p['id'] as int;
    final same = items.where((i) => i.product == id && i.pack == p['_pack']).firstOrNull;
    setState(() {
      if (same != null) {
        same.qtyC.text = _n(same.qty + 1);
      } else {
        final prices = (p['prices'] as Map?) ?? {};
        final it = _Item(id, '${p['name']}', t('${p['unit_display'] ?? ''}'), prices: prices)..packsFrom(p);
        final base = _priceFor(prices);
        if (base != null) it.priceC.text = _n(base * it.factor); // narx turidagi narx — asosiy birlik uchun
        items.add(it);
      }
    });
    if (same == null) await _refreshHave();
  }

  Future<void> _scan() async {
    final code = await scanCode(context, title: t("Tovar qo'shish"));
    if (code == null || !mounted) return;
    final p = await findProduct(context, code);
    if (p != null) {
      await _add(p);
      if (mounted) toast(context, t("{n} qo'shildi", {'n': p['name']}));
    }
  }

  /// Narx turi almashsa — narxlari ma'lum qatorlar yangi narx turiga o'tadi
  void _repriceAll() {
    for (final i in items) {
      final p = _priceFor(i.prices);
      if (p != null) i.priceC.text = _n(p * i.factor);
    }
  }

  double get subtotal => items.fold(0.0, (s, i) => s + i.qty * i.price);
  double get total => subtotal - parseAmount(discount.text);

  String? _problem() {
    if (client == null) return t('Mijozni tanlang');
    if (items.isEmpty) return t("Tovar qo'shing");
    if (items.any((i) => i.qty <= 0)) return t("Miqdor noldan katta bo'lishi kerak");
    if (items.any((i) => i.priceC.text.trim().isEmpty)) return t('Har bir tovarga narx yozing');
    if (total < 0) return t("Chegirma summadan katta bo'lishi mumkin emas");
    return null;
  }

  Future<void> save({required bool complete}) async {
    final err = _problem();
    if (err != null) {
      toast(context, err, error: true);
      return;
    }
    setState(() => busy = true);
    final body = {
      'client': client!['id'],
      'warehouse': warehouse,
      'price_type': priceType,
      'currency': currency,
      'discount': amountOut(parseAmount(discount.text), currency),
      'items': [for (final i in items) {'product': i.product, 'qty': i.qty, 'price': i.price, ...i.packJson(i.qty, i.price)}],
      if (sale == null) 'date': isoDate(DateTime.now()),
    };
    try {
      var s = (sale == null ? await Api.post('/sales/', body) : await Api.patch('/sales/${sale!['id']}/', body)) as Map;
      // qoralama yaratildi: yakunlash xato bersa, keyingi bosishda shu qoralama yangilanadi (ikkinchi sotuv yaratilmaydi)
      if (mounted) setState(() => sale = s.cast<String, dynamic>());
      if (complete) s = await Api.post('/sales/${s['id']}/complete/') as Map;
      if (!mounted) return;
      toast(context, complete ? t('Sotuv №{n} yakunlandi', {'n': s['number']}) : t('Sotuv №{n} qoralama sifatida saqlandi', {'n': s['number']}));
      if (complete) {
        // yakunlangan sotuv: shu ekranda to'lov qabul qilish mumkin
        Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => SaleScreen(id: s['id'] as int)));
      } else {
        Navigator.pop(context, true);
      }
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = sale == null ? t('Yangi sotuv') : t('Sotuv №{n}', {'n': sale!['number']});
    return Scaffold(
      appBar: AppBar(title: Text(title), actions: [
        if (!locked) IconButton(tooltip: t('Skaner'), onPressed: _scan, icon: const Icon(Icons.qr_code_scanner)),
        if (sale != null && !Session.I.readOnly) _menu(),
      ]),
      body: FutureBuilder<void>(
        future: ready,
        builder: (context, snap) {
          if (snap.hasError) {
            return ErrorView(error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'), onRetry: () => setState(() => ready = _init()));
          }
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            if (sale != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Row(children: [
                  Pill(t('${sale!['status_display']}'), color: _statusColor(sale!['status'] as String?)),
                  const SizedBox(width: 8),
                  Expanded(child: Text('${date(sale!['date'])}${sale!['seller_name'] != null ? ' · ${sale!['seller_name']}' : ''}', style: TextStyle(color: C.muted))),
                ]),
              ),
            if (!draft) _summary(),
            Card(
              child: ListTile(
                leading: const Icon(Icons.person_outline),
                title: Text(client?['name'] as String? ?? t('Mijozni tanlang'),
                    style: TextStyle(fontWeight: FontWeight.w600, color: client == null ? C.muted : C.text)),
                trailing: locked ? null : const Icon(Icons.chevron_right),
                onTap: locked
                    ? null
                    : () async {
                        final c = await pickCounterparty(context, role: 'client');
                        if (c == null) return;
                        setState(() {
                          client = c;
                          // mijozning narx turi bo'lsa — o'sha (saytdagi kabi)
                          final pt = c['price_type'];
                          if (pt != null && priceTypes.any((p) => p['id'] == pt)) {
                            priceType = pt as int;
                            _repriceAll();
                          }
                        });
                      },
              ),
            ),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(
                child: DropdownButtonFormField<int>(
                  key: ValueKey('pt-$priceType'),
                  initialValue: priceType,
                  isExpanded: true,
                  decoration: InputDecoration(labelText: t('Narx turi')),
                  items: [for (final p in priceTypes) DropdownMenuItem(value: p['id'] as int, child: Text('${p['name']}', overflow: TextOverflow.ellipsis))],
                  onChanged: locked ? null : (v) => setState(() { priceType = v; _repriceAll(); }),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: DropdownButtonFormField<int>(
                  key: ValueKey('wh-$warehouse'),
                  initialValue: warehouse,
                  isExpanded: true,
                  decoration: InputDecoration(labelText: t('Ombor')),
                  items: [for (final w in warehouses) DropdownMenuItem(value: w['id'] as int, child: Text('${w['name']}', overflow: TextOverflow.ellipsis))],
                  onChanged: locked ? null : (v) { setState(() => warehouse = v); _refreshHave(); },
                ),
              ),
            ]),
            const SizedBox(height: 12),
            SegmentedButton<String>(
              segments: [ButtonSegment(value: 'UZS', label: SegText(curLabel('UZS'))), const ButtonSegment(value: 'USD', label: SegText('USD'))],
              selected: {currency},
              showSelectedIcon: false,
              onSelectionChanged: locked || rate <= 0
                  ? null
                  : (x) => setState(() {
                        // valyuta almashsa — narxlar bugungi kurs bilan qayta hisoblanadi
                        final to = x.first;
                        for (final i in items) {
                          final p = i.price;
                          if (p > 0) i.priceC.text = _n(to == 'UZS' ? (p * rate).roundToDouble() : double.parse((p / rate).toStringAsFixed(2)));
                        }
                        currency = to;
                      }),
            ),
            SectionTitle(t('Tovarlar · {n}', {'n': items.length})),
            if (items.isEmpty) EmptyView(text: t("Tovar qo'shing: qidiruv yoki skaner bilan")),
            for (final (i, it) in items.indexed) _itemCard(i, it),
            if (!locked)
              Row(children: [
                Expanded(child: OutlinedButton.icon(onPressed: () async => _add(await pickProduct(context)), icon: const Icon(Icons.add), label: Text(t("Tovar qo'shish")))),
                const SizedBox(width: 8),
                OutlinedButton(style: OutlinedButton.styleFrom(minimumSize: const Size(56, 48)), onPressed: _scan, child: const Icon(Icons.qr_code_scanner)),
              ]),
            const SizedBox(height: 14),
            if (draft)
              TextField(
                controller: discount,
                enabled: !locked,
                keyboardType: TextInputType.numberWithOptions(decimal: currency != 'UZS'),
                decoration: InputDecoration(labelText: t('Chegirma'), suffixText: curLabel(currency)),
                onChanged: (_) => setState(() {}),
              ),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(child: Text(t('Jami · {n} pozitsiya', {'n': items.length}), style: TextStyle(color: C.muted))),
              Text(money(draft ? total : toNum(sale!['total']), currency), style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800, fontFeatures: tabular)),
            ]),
            if (sale != null && !draft && Session.I.can('sales.payments')) _payments(),
          ]);
        },
      ),
      bottomNavigationBar: _bottom(),
    );
  }

  /// Sotuv amallari: mijoz qaytarishi, yakunlashni bekor qilish, o'chirish (huquqqa qarab; xavflilari menyuda)
  Widget _menu() {
    final s = Session.I;
    final done = sale!['status'] == 'completed';
    final items = <PopupMenuEntry<String>>[
      if (done && s.can('sales_returns', 'create')) PopupMenuItem(value: 'return', child: Text(t('Mijoz qaytarishi'))),
      if (done && s.can('sales', 'post')) PopupMenuItem(value: 'unpost', child: Text(t('Yakunlashni bekor qilish'))),
      if (s.can('sales', 'delete')) PopupMenuItem(value: 'delete', child: Text(t("Sotuvni o'chirish"), style: TextStyle(color: C.red))),
    ];
    if (items.isEmpty) return const SizedBox.shrink();
    return PopupMenuButton<String>(itemBuilder: (_) => items, onSelected: _action);
  }

  Future<void> _action(String a) async {
    final id = sale!['id'];
    try {
      if (a == 'return') {
        final d = await Api.post('/warehouse/docs/from_sale/?type=sales_return', {'sale': id}) as Map;
        if (!mounted) return;
        toast(context, t('Mijoz qaytarishi yaratildi — tekshirib saqlang'));
        await Navigator.push(context, MaterialPageRoute(builder: (_) => StockDocScreen(type: 'sales_return', id: d['id'] as int)));
        return;
      }
      final ok = await confirmDelete(
          context,
          a == 'unpost' ? t('Sotuv qoralamaga qaytarilsinmi?') : t("Sotuv №{n} o'chirilsinmi?", {'n': sale!['number']}),
          a == 'unpost' ? t("Tovarlar omborga qaytadi, sotuvni o'zgartirib qayta yakunlash mumkin.") : null);
      if (!ok) return;
      if (a == 'unpost') {
        await Api.post('/sales/$id/unpost/');
        if (!mounted) return;
        toast(context, t('Qoralamaga qaytarildi'));
        Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => SaleScreen(id: id as int)));
      } else {
        await Api.delete('/sales/$id/');
        if (!mounted) return;
        toast(context, t("O'chirildi"));
        Navigator.pop(context, true);
      }
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  Widget _payments() => FutureBuilder<dynamic>(
        future: Api.get('/sales/${sale!['id']}/payments/'),
        builder: (context, snap) {
          final rows = snap.data is List ? (snap.data as List).map((e) => Tx((e as Map).cast())).toList() : <Tx>[];
          if (rows.isEmpty) return const SizedBox.shrink();
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            SectionTitle(t("To'lovlar · {n}", {'n': rows.length})),
            for (final x in rows) TxRow(x: x),
          ]);
        },
      );

  Widget _summary() {
    final s = sale!;
    final debt = toNum(s['debt']);
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Row(children: [
        Expanded(child: Tile(label: t("To'langan"), lines: [money(s['paid'], currency)], color: C.green)),
        const SizedBox(width: 8),
        Expanded(child: Tile(label: t('Qarz'), lines: [money(debt, currency)], color: debt > 0 ? C.red : null)),
      ]),
    );
  }

  Widget? _bottom() {
    final s = Session.I;
    if (s.readOnly) return null;
    if (!draft) {
      if (sale!['status'] != 'completed' || toNum(sale!['debt']) <= 0 || !s.can('sales.payments', 'create')) return null;
      return SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: FilledButton.icon(
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54)),
            onPressed: () async {
              final ok = await paySale(context, sale!);
              if (ok == true && mounted) Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => SaleScreen(id: sale!['id'] as int)));
            },
            icon: const Icon(Icons.payments_outlined),
            label: Text(t("To'lov qabul qilish")),
          ),
        ),
      );
    }
    if (locked) return null;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: Row(children: [
          Expanded(
            child: OutlinedButton(
              style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(52)),
              onPressed: busy ? null : () => save(complete: false),
              child: Text(t('Saqlash')),
            ),
          ),
          if (s.can('sales', 'post')) ...[
            const SizedBox(width: 10),
            Expanded(
              flex: 2,
              child: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                onPressed: busy ? null : () => save(complete: true),
                child: busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : Text(t('Yakunlash')),
              ),
            ),
          ],
        ]),
      ),
    );
  }

  Widget _itemCard(int i, _Item it) {
    final over = it.have != null && it.qty * it.factor > it.have! + 1e-9;
    final have = it.have == null ? null : it.have! / it.factor; // upakovkada
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: over && draft ? C.red : C.border, width: over && draft ? 1.5 : 1)),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 6, 10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(it.name, style: const TextStyle(fontWeight: FontWeight.w700))),
              if (!locked)
                IconButton(
                  tooltip: t("O'chirish"),
                  visualDensity: VisualDensity.compact,
                  onPressed: () => setState(() => items.removeAt(i)),
                  icon: Icon(Icons.close, size: 20, color: C.muted),
                ),
            ]),
            const SizedBox(height: 6),
            Row(children: [
              SizedBox(
                width: 116,
                child: TextField(
                  controller: it.qtyC,
                  enabled: !locked,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Miqdor'), suffixText: it.unitOf(it.unit), isDense: true),
                  onChanged: (_) => setState(() {}),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: TextField(
                  controller: it.priceC,
                  enabled: !locked,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  style: const TextStyle(fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Narx, {c}', {'c': curLabel(currency)}), isDense: true),
                  onChanged: (_) => setState(() {}),
                ),
              ),
              const SizedBox(width: 8),
            ]),
            PackButton(line: it, baseUnit: it.unit, priceC: it.priceC, enabled: !locked, onChanged: () => setState(() {})),
            const SizedBox(height: 6),
            Row(children: [
              Expanded(
                child: Text(
                  draft && have != null
                      ? (over ? t('Qoldiq {n} {u} — yetmaydi', {'n': qty(have), 'u': it.unitOf(it.unit)}) : t('qoldiq {n}', {'n': qty(have)}))
                      : '',
                  style: TextStyle(color: over ? C.red : C.muted, fontSize: 12, fontWeight: over ? FontWeight.w600 : FontWeight.w400),
                ),
              ),
              if (it.price > 0 && it.qty > 0)
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: Text(money(it.qty * it.price, currency), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
                ),
            ]),
          ]),
        ),
      ),
    );
  }
}

/// Sotuvga to'lov: kassa (sotuv valyutasida, xodimga ruxsat etilgani), summa sukut bo'yicha qarz. true — qabul qilindi.
Future<bool?> paySale(BuildContext context, Map<String, dynamic> sale) {
  final cur = sale['currency'] as String? ?? 'UZS';
  final amount = TextEditingController(text: cur == 'UZS' ? toNum(sale['debt']).round().toString() : toNum(sale['debt']).toStringAsFixed(2));
  int? account;
  var busy = false;
  return showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (ctx) => Padding(
      padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
      child: FutureBuilder<List<Map<String, dynamic>>>(
        future: Api.get('/finance/accounts/').then((r) => ((r is Map ? r['results'] : r) as List)
            .map((e) => (e as Map).cast<String, dynamic>())
            .where((a) => a['currency'] == cur && a['is_active'] != false)
            .toList()),
        builder: (ctx, snap) {
          if (!snap.hasData) {
            return Padding(
              padding: const EdgeInsets.all(24),
              child: snap.hasError ? Text('${snap.error}', style: TextStyle(color: C.red)) : const Center(child: CircularProgressIndicator()),
            );
          }
          final accounts = snap.data!;
          if (accounts.isEmpty) {
            return Padding(padding: const EdgeInsets.all(16), child: Text(t("{c} valyutasidagi sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting.", {'c': curLabel(cur)})));
          }
          account ??= accounts.length == 1 ? accounts.first['id'] as int : null;
          return StatefulBuilder(
            builder: (ctx, set) {
              final v = parseAmount(amount.text);
              return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text(t("To'lov · Sotuv №{n}", {'n': sale['number']}), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                Text(t('Qarz: {s}', {'s': money(sale['debt'], cur)}), style: TextStyle(color: C.red, fontWeight: FontWeight.w600)),
                const SizedBox(height: 14),
                TextField(
                  controller: amount,
                  keyboardType: TextInputType.numberWithOptions(decimal: cur != 'UZS'),
                  style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800, fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Summa'), suffixText: curLabel(cur)),
                  onChanged: (_) => set(() {}),
                ),
                const SizedBox(height: 12),
                DropdownButtonFormField<int>(
                  initialValue: account,
                  decoration: InputDecoration(labelText: t('Kassa')),
                  items: [for (final a in accounts) DropdownMenuItem(value: a['id'] as int, child: Text('${a['name']}'))],
                  onChanged: (x) => set(() => account = x),
                ),
                const SizedBox(height: 14),
                FilledButton(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                  onPressed: busy || account == null || v <= 0
                      ? null
                      : () async {
                          set(() => busy = true);
                          try {
                            await Api.post('/sales/${sale['id']}/pay/', {'account': account, 'amount': amountOut(v, cur), 'date': isoDate(DateTime.now())});
                            if (ctx.mounted) {
                              toast(ctx, t("To'lov qabul qilindi: {s}", {'s': money(v, cur)}));
                              Navigator.pop(ctx, true);
                            }
                          } on ApiError catch (e) {
                            if (ctx.mounted) toast(ctx, e.message, error: true);
                            set(() => busy = false);
                          }
                        },
                  child: Text(v > 0 ? t('{s} qabul qilish', {'s': money(v, cur)}) : t("To'lov qabul qilish")),
                ),
              ]);
            },
          );
        },
      ),
    ),
  );
}
