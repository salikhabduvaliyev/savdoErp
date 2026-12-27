// Tovar kartasini yaratish va tahrirlash (saytdagi Tovarlar formasi): nomi, turi, kod, shtrix-kod (skaner), guruh, birlik,
// xarid narxi va valyutasi, har narx turidagi sotuv narxi, minimal qoldiq, yetkazuvchi, izoh, faollik.
// Ombor: aylanma (davr boshidagi qoldiq, kirim, chiqim, oxirgi qoldiq) va harakatlar jurnali.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/crud.dart';
import '../ui/forms.dart';
import '../ui/packs.dart' show Rates, priceText;
import '../ui/period.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'catalogs.dart';
import 'counterparty.dart';
import 'stock_docs.dart' show loadWarehouses;

class ProductFormScreen extends StatefulWidget {
  const ProductFormScreen({super.key, this.id});

  final int? id;

  @override
  State<ProductFormScreen> createState() => _ProductFormScreenState();
}

class _ProductFormScreenState extends State<ProductFormScreen> {
  final v = <String, dynamic>{'type': 'goods', 'unit': 'pcs', 'currency': 'UZS', 'is_active': true};
  final name = TextEditingController(), code = TextEditingController(), sku = TextEditingController(), barcode = TextEditingController();
  final purchase = TextEditingController(), minQty = TextEditingController(), desc = TextEditingController();
  final prices = <int, TextEditingController>{};
  List<Map<String, dynamic>> pts = [], groups = [];
  List<(String, String)> unitList = units; // Sozlamalar → Ma'lumotnomalar → O'lchov birliklari
  final packs = <_PackRow>[]; // upakovkalar: quti = 12 dona ...
  Map<String, dynamic>? supplier;
  // xarid narxining asl qiymati: valyuta almashsa shundan o'giriladi, asl valyutaga qaytilsa aynan tiklanadi
  (double, String)? _purchaseSrc;
  Rates? _rates;
  bool ready = false, busy = false, dirty = false, showErrors = false;

  bool get isNew => widget.id == null;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final res = await Future.wait([
        Refs.priceTypes(),
        refRows('/warehouse/groups/', fresh: true),
        Api.get('/warehouse/units/').catchError((_) => null),
        if (!isNew) Api.get('/warehouse/products/${widget.id}/'),
      ]);
      pts = res[0] as List<Map<String, dynamic>>;
      groups = res[1] as List<Map<String, dynamic>>;
      if (res[2] is List && (res[2] as List).isNotEmpty) unitList = [for (final u in res[2] as List) ('${u['code']}', '${u['name']}')];
      if (!isNew) {
        final p = (res[3] as Map).cast<String, dynamic>();
        for (final x in (p['packs'] as List? ?? [])) {
          packs.add(_PackRow(x['id'] as int?, '${x['name'] ?? ''}', toNum(x['factor']), '${x['barcode'] ?? ''}'));
        }
        v.addAll(p);
        name.text = '${p['name'] ?? ''}';
        code.text = '${p['code'] ?? ''}';
        sku.text = '${p['sku'] ?? ''}';
        barcode.text = '${p['barcode'] ?? ''}';
        purchase.text = toNum(p['purchase_price']) == 0 ? '' : '${p['purchase_price']}'.replaceAll(RegExp(r'\.?0+$'), '');
        minQty.text = toNum(p['min_qty']) == 0 ? '' : qty(p['min_qty']).replaceAll(' ', '');
        desc.text = '${p['description'] ?? ''}';
        if (p['supplier'] != null) supplier = {'id': p['supplier'], 'name': p['supplier_name']};
      }
      final pr = (v['prices'] as Map?) ?? {};
      for (final pt in pts) {
        final x = pr['${pt['id']}'];
        prices[pt['id'] as int] = TextEditingController(text: x == null ? '' : '$x'.replaceAll(RegExp(r'\.?0+$'), ''));
      }
      if (mounted) setState(() => ready = true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  Future<void> save() async {
    setState(() => busy = true);
    final body = {
      'name': name.text.trim(),
      'type': v['type'],
      'code': code.text.trim(),
      'sku': sku.text.trim(),
      'barcode': barcode.text.trim(),
      'group': v['group'],
      'unit': v['unit'],
      'currency': v['currency'],
      'purchase_price': parseAmount(purchase.text).toString(),
      'min_qty': parseAmount(minQty.text).toString(),
      'description': desc.text.trim(),
      'supplier': supplier?['id'],
      'is_active': v['is_active'] == true,
      'prices': {for (final e in prices.entries) if (e.value.text.trim().isNotEmpty) '${e.key}': parseAmount(e.value.text).toString()},
      if (v['type'] != 'service')
        'packs': [
          for (final r in packs)
            if (r.name.text.trim().isNotEmpty) {'id': r.id, 'name': r.name.text.trim(), 'factor': parseAmount(r.factor.text).toString(), 'barcode': r.barcode.text.trim()},
        ],
    };
    try {
      final r = isNew ? await Api.post('/warehouse/products/', body) : await Api.patch('/warehouse/products/${widget.id}/', body);
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      dirty = false;
      Navigator.pop(context, (r as Map)['id']);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _set(String k, dynamic x) => setState(() { v[k] = x; dirty = true; });

  /// Valyuta almashdi: xarid narxi bugungi kurs bo'yicha o'giriladi (kurs yo'q bo'lsa — faqat valyuta)
  Future<void> _setCurrency(String to) async {
    final from = '${v['currency'] ?? 'UZS'}';
    if (to == from) return;
    if (purchase.text.trim().isNotEmpty) {
      _rates ??= await Rates.load();
      final src = _purchaseSrc ?? (parseAmount(purchase.text), from);
      final p = src.$2 == to ? src.$1 : _rates!.conv(src.$1, src.$2, to);
      if (p == null) {
        if (mounted) toast(context, t("{c} kursi kiritilmagan — narx o'girilmadi", {'c': curLabel(to)}), error: true);
      } else {
        _purchaseSrc = src;
        purchase.text = priceText(p);
      }
    }
    _set('currency', to);
  }

  String get _unitName => unitList.where((u) => u.$1 == v['unit']).firstOrNull?.$2 ?? '${v['unit_display'] ?? v['unit']}';

  /// Upakovkalar: nomi, nechta asosiy birlik, shtrix-kod (skaner bilan)
  List<Widget> _packsSection() => [
        SectionTitle(t('Upakovkalar'), trailing: TextButton.icon(
          onPressed: () => setState(() { packs.add(_PackRow(null, '', 0, '')); dirty = true; }),
          icon: const Icon(Icons.add, size: 18),
          label: Text(t("Qo'shish")),
        )),
        if (packs.isEmpty)
          Text(t("Masalan: quti = 12 dona, hivich = 6 m. Hujjatda qatorga upakovka tanlansa miqdor va narx shu upakovkada kiritiladi."),
              style: TextStyle(color: C.muted, fontSize: 12)),
        for (final (i, r) in packs.indexed)
          Padding(
            key: ObjectKey(r),
            padding: const EdgeInsets.only(bottom: 10),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(flex: 3, child: TextField(controller: r.name, decoration: InputDecoration(labelText: t('Upakovka'), hintText: t('quti'), isDense: true), onChanged: (_) => dirty = true)),
              const SizedBox(width: 8),
              Expanded(
                flex: 2,
                child: TextField(
                  controller: r.factor,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                  decoration: InputDecoration(labelText: t('Nechta'), suffixText: t(_unitName), isDense: true),
                  onChanged: (_) => dirty = true,
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                flex: 3,
                child: TextField(
                  controller: r.barcode,
                  decoration: InputDecoration(
                    labelText: t('Shtrix-kod'),
                    isDense: true,
                    suffixIcon: IconButton(
                      tooltip: t('Skaner'),
                      icon: const Icon(Icons.qr_code_scanner, size: 20),
                      onPressed: () async {
                        final c = await scanCode(context, title: t('Shtrix-kod'));
                        if (c != null) setState(() { r.barcode.text = c; dirty = true; });
                      },
                    ),
                  ),
                  onChanged: (_) => dirty = true,
                ),
              ),
              IconButton(
                tooltip: t("O'chirish"),
                visualDensity: VisualDensity.compact,
                onPressed: () => setState(() { packs.removeAt(i); dirty = true; }),
                icon: Icon(Icons.close, size: 20, color: C.muted),
              ),
            ]),
          ),
      ];

  @override
  Widget build(BuildContext context) {
    final err = showErrors;
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(isNew ? t('Yangi tovar') : name.text)),
        body: !ready
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                TextField(controller: name, decoration: InputDecoration(labelText: '${t('Nomi')} *', errorText: err && name.text.trim().isEmpty ? t('Kerak') : null), onChanged: (_) => setState(() => dirty = true)),
                const SizedBox(height: 14),
                Row(children: [
                  Expanded(child: _select(t('Turi'), 'type', productTypes)),
                  const SizedBox(width: 10),
                  Expanded(child: _select(t('Birlik'), 'unit', unitList.any((u) => u.$1 == v['unit']) ? unitList : [...unitList, ('${v['unit']}', '${v['unit_display'] ?? v['unit']}')])),
                ]),
                const SizedBox(height: 14),
                PickerField(
                  label: t('Guruh'),
                  value: groups.where((g) => g['id'] == v['group']).firstOrNull?['name'] as String?,
                  onTap: () async {
                    final x = await pickOne<int>(context, title: t('Guruh'), selected: v['group'] as int?, items: [for (final g in groups) PickItem(g['id'] as int, '${g['name']}')]);
                    if (x != null) _set('group', x);
                  },
                  onClear: v['group'] == null ? null : () => _set('group', null),
                ),
                const SizedBox(height: 14),
                Row(children: [
                  Expanded(child: TextField(controller: code, decoration: InputDecoration(labelText: t('Kod'), hintText: t('avtomatik')), onChanged: (_) => dirty = true)),
                  const SizedBox(width: 10),
                  Expanded(child: TextField(controller: sku, decoration: InputDecoration(labelText: t('Artikul')), onChanged: (_) => dirty = true)),
                ]),
                const SizedBox(height: 14),
                TextField(
                  controller: barcode,
                  decoration: InputDecoration(
                    labelText: t('Shtrix-kod'),
                    suffixIcon: IconButton(
                      tooltip: t('Skaner'),
                      icon: const Icon(Icons.qr_code_scanner),
                      onPressed: () async {
                        final c = await scanCode(context, title: t('Shtrix-kod'));
                        if (c != null) setState(() { barcode.text = c; dirty = true; });
                      },
                    ),
                  ),
                  onChanged: (_) => dirty = true,
                ),
                if (v['type'] != 'service') ...[
                  const SizedBox(height: 14),
                  TextField(controller: minQty, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                      decoration: InputDecoration(labelText: t('Minimal qoldiq'), helperText: t("Qoldiq shundan kam bo'lsa — ogohlantiriladi")), onChanged: (_) => dirty = true),
                ],
                if (v['type'] != 'service') ..._packsSection(),
                SectionTitle(t('Narxlar')),
                Row(children: [
                  Expanded(
                    flex: 3,
                    child: AmountField(controller: purchase, currency: v['currency'] as String?, big: false, label: t('Xarid narxi'), onChanged: (_) { dirty = true; _purchaseSrc = null; }),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    flex: 2,
                    child: FutureBuilder<List<(String, String)>>(
                      future: Refs.currencies(),
                      builder: (context, snap) => PickerField(
                        label: t('Valyuta'),
                        value: '${v['currency']}',
                        onTap: snap.hasData
                            ? () async {
                                final x = await pickOne<String>(context, title: t('Valyuta'), selected: v['currency'] as String?, items: [for (final (c, l) in snap.data!) PickItem(c, '$l ($c)')]);
                                if (x != null) await _setCurrency(x);
                              }
                            : null,
                      ),
                    ),
                  ),
                ]),
                for (final pt in pts) ...[
                  const SizedBox(height: 12),
                  AmountField(controller: prices[pt['id']]!, currency: '${pt['currency']}', big: false, label: '${pt['name']}${pt['is_default'] == true ? ' · ${t('standart')}' : ''}', onChanged: (_) => dirty = true),
                ],
                const SizedBox(height: 14),
                PickerField(
                  label: t('Yetkazuvchi'),
                  value: supplier?['name'] as String?,
                  icon: Icons.local_shipping_outlined,
                  onTap: () async {
                    final c = await pickCounterparty(context, role: 'supplier');
                    if (c != null) setState(() { supplier = c; dirty = true; });
                  },
                  onClear: supplier == null ? null : () => setState(() { supplier = null; dirty = true; }),
                ),
                const SizedBox(height: 14),
                TextField(controller: desc, minLines: 2, maxLines: 5, decoration: InputDecoration(labelText: t('Izoh')), onChanged: (_) => dirty = true),
                SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(t('Faol')), value: v['is_active'] == true, onChanged: (x) => _set('is_active', x)),
              ]),
        bottomNavigationBar: !ready
            ? null
            : SubmitBar(
                label: isNew ? t("Tovar qo'shish") : t('Saqlash'),
                busy: busy,
                missing: name.text.trim().isEmpty ? t('Nomini kiriting') : null,
                onMissing: () => setState(() => showErrors = true),
                onSubmit: save,
              ),
      ),
    );
  }

  Widget _select(String label, String key, List<(String, String)> opts) => PickerField(
        label: label,
        value: t(opts.where((o) => o.$1 == v[key]).firstOrNull?.$2 ?? '${v[key]}'),
        onTap: () async {
          final x = await pickOne<String>(context, title: label, selected: v[key] as String?, items: [for (final o in opts) PickItem(o.$1, t(o.$2))]);
          if (x != null) _set(key, x);
        },
      );
}

// ================================================================ Aylanma
class TurnoverScreen extends StatefulWidget {
  const TurnoverScreen({super.key});

  @override
  State<TurnoverScreen> createState() => _TurnoverScreenState();
}

class _TurnoverScreenState extends State<TurnoverScreen> {
  Period period = Period.of('month');
  Map<String, dynamic>? wh;
  String q = '';
  bool moved = true;

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['week', 'month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: Row(children: [
          Expanded(
            child: TextField(
              decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Tovar nomi yoki kodi'), isDense: true),
              onChanged: (x) => setState(() => q = x.trim().toLowerCase()),
            ),
          ),
          const SizedBox(width: 8),
          ActionChip(
            avatar: const Icon(Icons.warehouse_outlined, size: 18),
            label: Text(wh?['name'] as String? ?? t('Hamma omborlar')),
            onPressed: () async {
              final list = await loadWarehouses();
              if (!context.mounted) return;
              final x = await pickOne<int>(context, title: t('Ombor'), selected: wh?['id'] as int? ?? 0, items: [
                PickItem(0, t('Hamma omborlar')),
                for (final w in list) PickItem(w['id'] as int, '${w['name']}'),
              ]);
              if (x != null) setState(() => wh = x == 0 ? null : list.firstWhere((w) => w['id'] == x));
            },
          ),
        ]),
      ),
      CheckboxListTile(dense: true, controlAffinity: ListTileControlAffinity.leading, value: moved, title: Text(t('Faqat harakati borlar')), onChanged: (x) => setState(() => moved = x ?? true)),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('${period.from}-${period.to}-${wh?['id']}'),
          load: () async => ((await Api.get('/warehouse/turnover/', query: {...period.query, if (wh != null) 'warehouse': wh!['id']})) as Map).cast(),
          builder: (context, d, reload) {
            final rows = ((d['rows'] as List?) ?? []).cast<Map>().where((r) {
              if (moved && toNum(r['income']) == 0 && toNum(r['outcome']) == 0) return false;
              return q.isEmpty || '${r['name']} ${r['code']}'.toLowerCase().contains(q);
            }).toList();
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                        const SizedBox(height: 6),
                        Row(children: [
                          _cell(t('Boshida'), r['opening'], r['unit']),
                          _cell(t('Kirim'), r['income'], r['unit'], color: C.green, sign: '+'),
                          _cell(t('Chiqim'), r['outcome'], r['unit'], sign: '−'),
                          _cell(t('Oxirida'), r['closing'], r['unit'], bold: true),
                        ]),
                        if (Session.I.can('warehouse.stock', 'view') && toNum(r['closing_sum']) != 0)
                          Padding(
                            padding: const EdgeInsets.only(top: 4),
                            child: Text(t('qiymati {s}', {'s': money(r['closing_sum'], '${r['currency']}')}), style: TextStyle(color: C.muted, fontSize: 12)),
                          ),
                      ]),
                    ),
                  ),
                ),
              if (rows.isEmpty) EmptyView(text: t("Davrda harakat yo'q")),
            ]);
          },
        ),
      ),
    ]);
  }

  Widget _cell(String l, dynamic v, dynamic unit, {Color? color, String sign = '', bool bold = false}) => Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(l, style: TextStyle(color: C.muted, fontSize: 11)),
          Text(toNum(v) == 0 && sign.isNotEmpty ? '—' : '$sign${qty(v)}',
              style: TextStyle(fontWeight: bold ? FontWeight.w800 : FontWeight.w600, color: toNum(v) == 0 && sign.isNotEmpty ? C.muted : color, fontFeatures: tabular)),
        ]),
      );
}

// ================================================================ Harakatlar jurnali
class MovesScreen extends StatefulWidget {
  const MovesScreen({super.key});

  @override
  State<MovesScreen> createState() => _MovesScreenState();
}

class _MovesScreenState extends State<MovesScreen> {
  Period period = Period.of('week');
  String type = '';

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<String>(
            segments: [
              ButtonSegment(value: '', label: SegText(t('Hammasi'))),
              ButtonSegment(value: 'in', label: SegText(t('Kirim'))),
              ButtonSegment(value: 'out', label: SegText(t('Chiqim'))),
              ButtonSegment(value: 'transfer', label: SegText(t("Ko'chirish"))),
            ],
            selected: {type},
            showSelectedIcon: false,
            onSelectionChanged: (x) => setState(() => type = x.first),
          ),
        ),
      ),
      Expanded(
        child: Loader<dynamic>(
          key: ValueKey('${period.from}-${period.to}-$type'),
          load: () => Api.get('/warehouse/moves/', query: {...period.query, if (type.isNotEmpty) 'type': type, 'page': 1, 'page_size': 200}),
          builder: (context, d, reload) {
            final rows = asRows(d);
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              for (final m in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      dense: true,
                      title: Text('${m['material_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text([
                        shortDate(m['date']),
                        t('${m['type_display'] ?? ''}'),
                        m['type'] == 'transfer' ? '${m['warehouse_name']} → ${m['to_warehouse_name']}' : '${m['warehouse_name'] ?? ''}',
                        if (m['order_number'] != null) '№${m['order_number']}',
                        if ('${m['note'] ?? ''}'.isNotEmpty) '${m['note']}',
                      ].where((x) => x.isNotEmpty).join(' · ')),
                      trailing: Text('${m['type'] == 'out' ? '−' : (m['type'] == 'in' ? '+' : '')}${qty(m['qty'])} ${m['unit'] ?? ''}',
                          style: TextStyle(fontWeight: FontWeight.w700, color: m['type'] == 'in' ? C.green : C.text, fontFeatures: tabular)),
                    ),
                  ),
                ),
              if (rows.isEmpty) EmptyView(text: t("Davrda harakat yo'q")),
            ]);
          },
        ),
      ),
    ]);
  }
}

class _PackRow {
  _PackRow(this.id, String n, double f, String b)
      : name = TextEditingController(text: n),
        factor = TextEditingController(text: f == 0 ? '' : f.toStringAsFixed(4).replaceAll(RegExp(r'\.?0+$'), '')),
        barcode = TextEditingController(text: b);

  final int? id;
  final TextEditingController name, factor, barcode;
}
