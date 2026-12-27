// Inventarizatsiya: skaner bilan sanash. Kod o'qilgach tovar kartasi chiqadi — hisobdagi qoldiq va haqiqiy miqdor, farq darhol.
// Saqlanganda server hisobdagi qoldiqni qayd etadi (qoldiq o'zgarmaydi). Farqlar — "Hisobdan chiqarish" (kamomad) va
// "Kirim" (ortiqcha) hujjatlari bilan yoziladi: shu ekrandan bir bosishda.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/scanner.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'stock_docs.dart';

class _Count {
  _Count(this.material, this.name, this.unit, this.book, this.actual);

  final int material;
  final String name;
  final String unit;
  final double book; // hisobdagi qoldiq
  double actual; // sanalgan

  double get diff => actual - book;
}

String _diffText(double d, String unit) => d == 0 ? t('farq yo\'q') : '${d > 0 ? '+' : '−'}${qty(d.abs())} $unit';
Color _diffColor(double d) => d == 0 ? C.green : (d < 0 ? C.red : C.amber);

class InventoryScreen extends StatefulWidget {
  const InventoryScreen({super.key, this.id});

  final int? id; // saqlangan inventarizatsiya — natija va farq hujjatlari

  @override
  State<InventoryScreen> createState() => _InventoryScreenState();
}

class _InventoryScreenState extends State<InventoryScreen> {
  List<Map<String, dynamic>> warehouses = [];
  int? warehouse;
  final counts = <_Count>[];
  bool busy = false;
  late Future<void> ready = _init();

  Future<void> _init() async {
    warehouses = await loadWarehouses();
    if (warehouses.length == 1) warehouse = warehouses.first['id'] as int;
  }

  /// Tovar qo'shish: hisobdagi qoldiq olinadi, keyin sanalgan miqdor so'raladi
  Future<void> _count(Map<String, dynamic>? p) async {
    if (p == null || warehouse == null) return;
    final id = p['id'] as int;
    var c = counts.where((x) => x.material == id).firstOrNull;
    if (c == null) {
      double book = 0;
      try {
        final r = await Api.get('/warehouse/stock/', query: {'warehouse': warehouse, 'material': id});
        final rows = (r as Map)['results'] as List;
        if (rows.isNotEmpty) book = toNum(rows.first['qty']);
      } on ApiError catch (e) {
        if (mounted) toast(context, e.message, error: true);
        return;
      }
      c = _Count(id, '${p['name']}', t('${p['unit_display'] ?? ''}'), book, book);
    }
    if (!mounted) return;
    final res = await _askQty(c);
    if (res == null) return;
    if (!mounted) return;
    setState(() {
      c!.actual = res.$1;
      if (!counts.contains(c)) counts.insert(0, c);
    });
    if (res.$2) _scan(); // "Keyingisi" — skaner yana ochiladi
  }

  Future<void> _scan() async {
    final code = await scanCode(context, title: t('Inventarizatsiya'));
    if (code == null || !mounted) return;
    await _count(await findProduct(context, code));
  }

  /// Sanalgan miqdor: (miqdor, keyingisini skanerlashmi)
  Future<(double, bool)?> _askQty(_Count c) {
    final ctl = TextEditingController(text: qty(c.actual).replaceAll(' ', '').replaceAll(',', '.'));
    return showModalBottomSheet<(double, bool)>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(builder: (ctx, set) {
        final v = parseAmount(ctl.text);
        void step(double d) => set(() => ctl.text = (v + d < 0 ? 0 : v + d).toStringAsFixed(3).replaceAll(RegExp(r'\.?0+$'), ''));
        return Padding(
          padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text(c.name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            Text(t('Hisobda {n} {u}', {'n': qty(c.book), 'u': c.unit}), style: TextStyle(color: C.muted)),
            const SizedBox(height: 14),
            Row(children: [
              IconButton.filledTonal(onPressed: () => step(-1), icon: const Icon(Icons.remove)),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  controller: ctl,
                  autofocus: true,
                  textAlign: TextAlign.center,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                  style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w800, fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Haqiqiy miqdor'), suffixText: c.unit),
                  onChanged: (_) => set(() {}),
                ),
              ),
              const SizedBox(width: 10),
              IconButton.filledTonal(onPressed: () => step(1), icon: const Icon(Icons.add)),
            ]),
            const SizedBox(height: 10),
            Text(t('Farq: {d}', {'d': _diffText(v - c.book, c.unit)}), textAlign: TextAlign.center,
                style: TextStyle(color: _diffColor(v - c.book), fontWeight: FontWeight.w700, fontSize: 16)),
            const SizedBox(height: 14),
            Row(children: [
              Expanded(child: OutlinedButton(onPressed: () => Navigator.pop(ctx, (parseAmount(ctl.text), false)), child: Text(t('Tayyor')))),
              const SizedBox(width: 10),
              Expanded(
                child: FilledButton.icon(
                  onPressed: () => Navigator.pop(ctx, (parseAmount(ctl.text), true)),
                  icon: const Icon(Icons.qr_code_scanner),
                  label: Text(t('Keyingisi')),
                ),
              ),
            ]),
          ]),
        );
      }),
    );
  }

  Future<void> save() async {
    if (warehouse == null || counts.isEmpty || busy) return;
    setState(() => busy = true);
    try {
      final r = await Api.post('/warehouse/docs/', {
        'type': 'inventory',
        'warehouse': warehouse,
        'date': isoDate(DateTime.now()),
        'items': [for (final c in counts.reversed) {'material': c.material, 'qty': c.actual}],
      });
      if (!mounted) return;
      toast(context, t('Inventarizatsiya №{n} saqlandi', {'n': (r as Map)['number']}));
      Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => InventoryScreen(id: r['id'] as int)));
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (widget.id != null) return _InventoryResult(id: widget.id!);
    return PopScope(
      canPop: counts.isEmpty,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) return;
        final ok = await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text(t('Sanalganlar saqlanmagan')),
            content: Text(t('{n} ta tovar sanaldi. Chiqsangiz, ular yo\'qoladi.', {'n': counts.length})),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Qolish'))),
              TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('Saqlamasdan chiqish'), style: TextStyle(color: C.red))),
            ],
          ),
        );
        if (ok == true && context.mounted) Navigator.of(context).pop();
      },
      child: Scaffold(
        appBar: AppBar(title: Text(t('Inventarizatsiya'))),
        body: FutureBuilder<void>(
          future: ready,
          builder: (context, snap) {
            if (snap.hasError) {
              return ErrorView(error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'), onRetry: () => setState(() => ready = _init()));
            }
            if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
            final short = counts.where((c) => c.diff < 0).length;
            final extra = counts.where((c) => c.diff > 0).length;
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              DropdownButtonFormField<int>(
                initialValue: warehouse,
                decoration: InputDecoration(labelText: t('Ombor'), helperText: counts.isNotEmpty ? t('Sanash boshlangan — ombor almashmaydi') : null),
                items: [for (final w in warehouses) DropdownMenuItem(value: w['id'] as int, child: Text('${w['name']}'))],
                onChanged: counts.isNotEmpty ? null : (v) => setState(() => warehouse = v),
              ),
              const SizedBox(height: 14),
              Row(children: [
                Expanded(
                  child: FilledButton.icon(
                    style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
                    onPressed: warehouse == null ? null : _scan,
                    icon: const Icon(Icons.qr_code_scanner),
                    label: Text(t('Skanerlash')),
                  ),
                ),
                const SizedBox(width: 10),
                OutlinedButton(
                  style: OutlinedButton.styleFrom(minimumSize: const Size(64, 56)),
                  onPressed: warehouse == null ? null : () async => _count(await pickProduct(context)),
                  child: const Icon(Icons.search),
                ),
              ]),
              if (counts.isNotEmpty) ...[
                SectionTitle(t('Sanalgan · {n}', {'n': counts.length}),
                    trailing: Text([if (short > 0) t('kam {n}', {'n': short}), if (extra > 0) t('ortiq {n}', {'n': extra})].join(' · '),
                        style: TextStyle(color: C.muted, fontSize: 12))),
                for (final c in counts)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: () async {
                          final res = await _askQty(c);
                          if (res != null) {
                            if (mounted) setState(() => c.actual = res.$1);
                            if (res.$2) _scan();
                          }
                        },
                        title: Text(c.name, style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text(t('hisobda {b} · sanaldi {a}', {'b': qty(c.book), 'a': qty(c.actual)})),
                        trailing: Text(_diffText(c.diff, c.unit), style: TextStyle(color: _diffColor(c.diff), fontWeight: FontWeight.w700)),
                      ),
                    ),
                  ),
              ] else
                EmptyView(text: t("Tovarni skanerlang yoki qidiring. Har biriga haqiqiy miqdorni kiriting — farq darhol ko'rinadi.")),
            ]);
          },
        ),
        bottomNavigationBar: counts.isEmpty
            ? null
            : SafeArea(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                  child: FilledButton(
                    style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54)),
                    onPressed: busy ? null : save,
                    child: busy
                        ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                        : Text(t('Inventarizatsiyani saqlash ({n})', {'n': counts.length})),
                  ),
                ),
              ),
      ),
    );
  }
}

/// Saqlangan inventarizatsiya: hisobda / sanaldi / farq va farqlarni hujjatlash (kamomad — hisobdan chiqarish, ortiqcha — kirim)
class _InventoryResult extends StatefulWidget {
  const _InventoryResult({required this.id});

  final int id;

  @override
  State<_InventoryResult> createState() => _InventoryResultState();
}

class _InventoryResultState extends State<_InventoryResult> {
  int stamp = 0;
  bool busy = false;

  Future<void> derive(String target) async {
    setState(() => busy = true);
    try {
      final form = (await Api.post('/warehouse/docs/${widget.id}/derive/', {'type': target}) as Map).cast<String, dynamic>();
      final post = Session.I.can(moduleOf(target), 'post');
      final r = await Api.post('/warehouse/docs/', {
        'type': target,
        'warehouse': form['warehouse'],
        'currency': form['currency'],
        'source': form['source'],
        'note': form['note'],
        'date': isoDate(DateTime.now()),
        'posted': post,
        'items': [for (final it in (form['items'] as List)) {'material': it['material'], 'qty': it['qty'], 'price': it['price']}],
      });
      if (!mounted) return;
      toast(context, post
          ? t("{t} №{n} o'tkazildi — qoldiq to'g'rilandi", {'t': typeName(target), 'n': (r as Map)['number']})
          : t('{t} №{n} qoralama sifatida saqlandi', {'t': typeName(target), 'n': (r as Map)['number']}));
      setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t('Inventarizatsiya'))),
      body: Loader<Map<String, dynamic>>(
        key: ValueKey(stamp),
        load: () async => ((await Api.get('/warehouse/docs/${widget.id}/')) as Map).cast<String, dynamic>(),
        builder: (context, d, reload) {
          final items = (d['items'] as List).cast<Map>();
          double diffOf(Map it) => toNum(it['qty']) - toNum(it['book_qty']);
          final short = items.where((it) => diffOf(it) < 0).toList();
          final extra = items.where((it) => diffOf(it) > 0).toList();
          final done = {for (final r in ((d['related'] as List?) ?? []).cast<Map>()) if (r['role'] == 'derived') r['type']: r};
          final s = Session.I;
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Text('№${d['number']} · ${d['warehouse_name']} · ${date(d['date'])}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
            const SizedBox(height: 10),
            Row(children: [
              Expanded(child: Tile(label: t('Sanaldi'), lines: ['${items.length}'], sub: t('tovar'))),
              const SizedBox(width: 8),
              Expanded(child: Tile(label: t('Kamomad'), lines: ['${short.length}'], color: short.isEmpty ? null : C.red, sub: t('tovar'))),
              const SizedBox(width: 8),
              Expanded(child: Tile(label: t('Ortiqcha'), lines: ['${extra.length}'], color: extra.isEmpty ? null : C.amber, sub: t('tovar'))),
            ]),
            if (!s.readOnly) ...[
              for (final (target, list, label) in [
                ('loss', short, t('Kamomadni hisobdan chiqarish')),
                ('enter', extra, t('Ortiqchani kirim qilish')),
              ])
                if (list.isNotEmpty)
                  Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: done[target] != null
                        ? Text(t('{t} №{n} yaratilgan', {'t': typeName(target), 'n': done[target]!['number']}), style: TextStyle(color: C.green, fontWeight: FontWeight.w600))
                        : s.can(moduleOf(target), 'create')
                            ? OutlinedButton(onPressed: busy ? null : () => derive(target), child: Text(label))
                            : const SizedBox.shrink(),
                  ),
            ],
            SectionTitle(t('Tovarlar')),
            for (final it in items)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Card(
                  child: ListTile(
                    title: Text('${it['material_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(t('hisobda {b} · sanaldi {a}', {'b': qty(it['book_qty']), 'a': qty(it['qty'])})),
                    trailing: Text(_diffText(diffOf(it), t('${it['unit'] ?? ''}')), style: TextStyle(color: _diffColor(diffOf(it)), fontWeight: FontWeight.w700)),
                  ),
                ),
              ),
          ]);
        },
      ),
    );
  }
}
