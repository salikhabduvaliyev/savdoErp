// Buyurtma kartasi (saytdagi OrderDetail bilan bir xil): holat, rezerv, tahrirlash, ishlab chiqarishga yuborish, sotuvga berish,
// o'chirish (menyuda — tasodifan bosilmasin). Ichki yorliqlar rolga qarab (orders.items / estimate / tasks / payments / materials / files):
//  · Pozitsiyalar · Smeta (materiallarni qo'shish, miqdor, o'chirish; xizmatlar ko'rinadi; tannarx va foyda — huquq bo'lsa)
//  · Ishlab chiqarish (bosqich, bajarilish) · To'lovlar (kirim va buyurtma xarajati) · Material (berish va qaytarish) · Fayllar.
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/models.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';
import 'order_form.dart';
import 'sales.dart';
import 'tx_row.dart';

class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({super.key, required this.id});

  final int id;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

const _tabKeys = ['main', 'items', 'estimate', 'payments', 'materials', 'files'];

class _OrderDetailScreenState extends State<OrderDetailScreen> {
  Map<String, dynamic>? o;
  ApiError? error;
  int stamp = 0;
  bool changed = false;
  String tab = 'main';

  List<String> get tabs => [
        'main',
        for (final k in _tabKeys.skip(1))
          if (Session.I.can('orders.$k') && (k != 'items' || Session.I.can('orders.amount'))) k,
      ];

  @override
  void initState() {
    super.initState();
    load();
  }

  Future<void> load() async {
    try {
      final d = (await Api.get('/orders/${widget.id}/') as Map).cast<String, dynamic>();
      if (mounted) setState(() { o = d; error = null; stamp++; });
    } on ApiError catch (e) {
      if (mounted) setState(() => error = e);
    }
  }

  void refresh() {
    changed = true;
    load();
  }

  Future<void> _run(Future<dynamic> Function() f, String ok) async {
    try {
      await f();
      if (!mounted) return;
      toast(context, ok);
      refresh();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  Future<void> pickState() => runOnce('order_detail.dart:pickState', () async {
    final states = await Refs.orderStates();
    if (!mounted) return;
    final id = await pickOne<int>(context, title: t('Holat'), selected: o!['state'] as int?, items: [
      for (final s in states) PickItem(s['id'] as int, t('${s['name']}'), icon: Icons.circle, sub: null),
    ]);
    if (id != null && id != o!['state']) await _run(() => Api.post('/orders/${widget.id}/set_status/', {'state': id}), t('Holat yangilandi'));
  });

  Future<void> edit() async {
    final r = await Navigator.push<int>(context, MaterialPageRoute(builder: (_) => OrderFormScreen(id: widget.id)));
    if (r != null) refresh();
  }

  Future<void> toProduction() => runOnce('order_detail.dart:toProduction', () async {
    try {
      final d = await Api.post('/orders/${widget.id}/send_to_production/') as Map;
      if (!mounted) return;
      toast(context, t('Ishlab chiqarish buyurtmasi №{n} — ishni boshlang', {'n': d['production_order_number']}));
      refresh();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  Future<void> toSale() => runOnce('order_detail.dart:toSale', () async {
    try {
      final r = await Api.get('/sales/', query: {'order': widget.id});
      final list = ((r is Map ? r['results'] : r) as List).cast<Map>();
      final ex = list.where((s) => s['status'] != 'cancelled').firstOrNull;
      if (ex == null) {
        if (!mounted) return;
        final ok = await showDialog<bool>(
          context: context,
          builder: (ctx) => AlertDialog(
            title: Text(t('Sotuvga berish')),
            content: Text(t("Buyurtma bo'yicha sotuv yaratiladi: materiallar va xizmat shartnoma summasiga tenglanadi. Keyin tekshirib yakunlaysiz.")),
            actions: [
              TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Bekor qilish'))),
              FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('Sotuv yaratish'))),
            ],
          ),
        );
        if (ok != true) return;
      }
      final id = ex?['id'] ?? (await Api.post('/sales/from_order/', {'order': widget.id}) as Map)['id'];
      if (!mounted) return;
      await Navigator.push(context, MaterialPageRoute(builder: (_) => SaleScreen(id: id as int)));
      refresh();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  Future<void> remove() async {
    if (!await confirmDelete(context, t("Buyurtma №{n} o'chirilsinmi?", {'n': o!['number']}), t("Boshlanmagan zayavka, rezerv va fayllari ham o'chadi."))) return;
    try {
      await Api.delete('/orders/${widget.id}/');
      if (!mounted) return;
      toast(context, t("O'chirildi"));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final d = o;
    final ro = s.readOnly;
    final open = d != null && !['delivered', 'cancelled'].contains(d['status']);
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (did, _) {
        if (!did) Navigator.pop(context, changed);
      },
      child: Scaffold(
        appBar: AppBar(title: Text(d == null ? t('Buyurtma') : '№${d['number']}'), actions: [
          if (d != null && s.can('orders', 'edit') && !ro) IconButton(tooltip: t('Tahrirlash'), onPressed: edit, icon: const Icon(Icons.edit_outlined)),
          if (d != null && s.can('orders', 'delete') && !ro)
            PopupMenuButton<String>(
              onSelected: (v) => v == 'delete' ? remove() : null,
              itemBuilder: (_) => [PopupMenuItem(value: 'delete', child: Text(t("Buyurtmani o'chirish"), style: TextStyle(color: C.red)))],
            ),
        ]),
        body: error != null && d == null
            ? ErrorView(error: error!, onRetry: load)
            : d == null
                ? const Center(child: CircularProgressIndicator())
                : Column(children: [
                    SizedBox(
                      height: 44,
                      child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 16), children: [
                        for (final k in tabs)
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ChoiceChip(label: Text(_tabName(k)), selected: tab == k, showCheckmark: false, onSelected: (_) => setState(() => tab = k)),
                          ),
                      ]),
                    ),
                    Expanded(
                      child: KeyedSubtree(
                        key: ValueKey('$tab-$stamp'),
                        child: switch (tab) {
                          'items' => _Items(o: d),
                          'estimate' => _Estimate(o: d, onChanged: refresh),
                          'payments' => _Payments(o: d, onChanged: refresh),
                          'materials' => _Materials(o: d, onChanged: refresh),
                          'files' => _Files(o: d),
                          _ => _Main(o: d, onRefresh: load),
                        },
                      ),
                    ),
                  ]),
        bottomNavigationBar: d == null || ro || tab != 'main'
            ? null
            : SafeArea(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(0, 8, 0, 12),
                  // amallar bir qatorda, sig'masa yon tomonga suriladi
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    child: Row(children: [
                    if (s.can('orders.status', 'edit')) _act(Icons.flag_outlined, t('Holat'), pickState),
                    if (s.can('orders.reserve', 'edit') && open)
                      _act(d['reserve'] == true ? Icons.lock_open_outlined : Icons.lock_outline, d['reserve'] == true ? t('Rezervni olish') : t('Rezerv'),
                          () => _run(() => Api.post('/orders/${widget.id}/reserve/', {'reserve': d['reserve'] != true}),
                              d['reserve'] == true ? t('Rezerv olib tashlandi') : t("Rezerv qo'yildi — tovarlar shu buyurtma uchun band"))),
                    if (open && s.can('orders.tasks', 'edit') && d['can_produce'] == true && ((d['production_orders'] as List?) ?? []).isEmpty)
                      _act(Icons.precision_manufacturing_outlined, t('Ishlab chiqarishga'), toProduction),
                    if (d['status'] != 'cancelled' && s.can('sales', 'create'))
                      ((d['production_pending'] as List?) ?? []).isNotEmpty
                          ? _act(Icons.point_of_sale_outlined, t('Sotuvga berish'), () => toast(context, '${t('Ishlab chiqarishda — tugagach sotiladi')}: ${(d['production_pending'] as List).join(', ')}', error: true))
                          : _act(Icons.point_of_sale_outlined, d['is_sold'] == true ? t('Sotuvni ochish') : t('Sotuvga berish'), toSale, primary: true),
                    if (s.can('orders.payments', 'create') && s.can('orders.amount') && toNum(d['debt']) > 0)
                      _act(Icons.payments_outlined, t("To'lov qabul qilish"), () async {
                        final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => MoneyFormScreen(direction: 'in', order: d)));
                        if (ok == true) refresh();
                      }, primary: true),
                  ].expand((w) => [w, const SizedBox(width: 8)]).toList()),
                  ),
                ),
              ),
      ),
    );
  }

  Widget _act(IconData ic, String l, VoidCallback f, {bool primary = false}) => primary
      ? FilledButton.icon(style: FilledButton.styleFrom(minimumSize: const Size(0, 44)), onPressed: f, icon: Icon(ic, size: 18), label: Text(l))
      : OutlinedButton.icon(style: OutlinedButton.styleFrom(minimumSize: const Size(0, 44)), onPressed: f, icon: Icon(ic, size: 18), label: Text(l));

  String _tabName(String k) => switch (k) {
        'items' => t('Pozitsiyalar'),
        'estimate' => t('Smeta'),
        'payments' => t("To'lovlar"),
        'materials' => t('Material'),
        'files' => t('Fayllar'),
        _ => t('Asosiy'),
      };
}

// ---------------------------------------------------------------- Asosiy
class _Main extends StatelessWidget {
  const _Main({required this.o, required this.onRefresh});

  final Map<String, dynamic> o;
  final Future<void> Function() onRefresh;

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final cur = o['currency'] as String?;
    final pending = (o['production_pending'] as List?) ?? [];
    final kv = (o['kv'] as Map?) ?? {};
    return RefreshIndicator(
      onRefresh: onRefresh,
      child: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
        Row(children: [
          Expanded(child: Text('${o['client_name'] ?? ''}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800))),
          if (s.can('counterparties'))
            FutureBuilder<dynamic>(
              future: Api.get('/crm/counterparties/${o['client']}/').catchError((_) => null),
              builder: (context, snap) {
                final phone = (snap.data as Map?)?['phone'] as String?;
                if (phone == null || phone.trim().isEmpty) return const SizedBox.shrink();
                return IconButton.filledTonal(
                  tooltip: t("Qo'ng'iroq qilish"),
                  onPressed: () => launchUrl(Uri(scheme: 'tel', path: phone.replaceAll(RegExp(r'[^\d+]'), ''))),
                  icon: const Icon(Icons.call),
                );
              },
            ),
        ]),
        const SizedBox(height: 6),
        Wrap(spacing: 6, runSpacing: 6, children: [
          Pill(t('${o['status_display']}'), color: Pill.hex(o['state_color'] as String?)),
          if (o['plan_date'] != null) Pill(t('{d} gacha', {'d': date(o['plan_date'])}), color: o['is_overdue'] == true ? C.red : C.muted),
          if (o['is_overdue'] == true) Pill(t('{n} kun kechikdi', {'n': o['overdue_days']}), color: C.red),
          if (o['reserve'] == true) Pill(t('Rezerv'), color: C.green),
          if (o['is_sold'] == true) Pill(t('Sotilgan'), color: C.green),
        ]),
        if (s.can('orders.amount')) ...[
          const SizedBox(height: 14),
          Row(children: [
            Expanded(child: Tile(label: t('Summa'), lines: [short(o['amount'], cur)])),
            const SizedBox(width: 8),
            Expanded(child: Tile(label: t("To'langan"), lines: [short(o['paid'], cur)], color: C.green)),
            const SizedBox(width: 8),
            Expanded(child: Tile(label: t('Qarz'), lines: [short(o['sale_debt'] ?? o['debt'], cur)], color: toNum(o['sale_debt'] ?? o['debt']) > 0 ? C.red : null)),
          ]),
        ],
        const SizedBox(height: 10),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(children: [
              _kv(t('Sana'), [date(o['date']), if ('${o['time'] ?? ''}'.length >= 5) '${o['time']}'.substring(0, 5)].join(' · ')),
              _kv(t('Topshirish muddati'), date(o['plan_date'])),
              _kv(t('Ishlab chiqarish kuni'), date(o['production_date'])),
              _kv(t('Sotuvchi'), '${o['manager_name'] ?? '—'}'),
              if (toNum(kv['total']) > 0) _kv(t('Hajm'), '${qty(kv['total'])} m²'),
              if (o['branch_name'] != null) _kv(t('Filial'), '${o['branch_name']}'),
            ]),
          ),
        ),
        SectionTitle(t('Ishlab chiqarish')),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Expanded(child: Text(o['stage'] != null ? t('Bosqich: {s}', {'s': o['stage']}) : t("Hali sexga berilmagan"), style: const TextStyle(fontWeight: FontWeight.w600))),
                Text('${(toNum(o['progress']) * 100).round()}%', style: const TextStyle(fontWeight: FontWeight.w700)),
              ]),
              const SizedBox(height: 8),
              LinearProgressIndicator(value: toNum(o['progress']).clamp(0, 1).toDouble(), minHeight: 6, borderRadius: BorderRadius.circular(3), backgroundColor: C.track),
              if (pending.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(t('Jarayonda: {x}', {'x': pending.join(', ')}), style: TextStyle(color: C.muted))),
              for (final po in (o['production_orders'] as List? ?? []))
                Padding(padding: const EdgeInsets.only(top: 6), child: Text(t('Ishlab chiqarish buyurtmasi №{n}', {'n': po['number']}), style: TextStyle(color: C.muted))),
            ]),
          ),
        ),
        if ('${o['note'] ?? ''}'.isNotEmpty) ...[SectionTitle(t('Izoh')), Text('${o['note']}')],
      ]),
    );
  }

  Widget _kv(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(children: [Expanded(child: Text(k, style: TextStyle(color: C.muted))), Text(v, style: const TextStyle(fontWeight: FontWeight.w600))]),
      );
}

// ---------------------------------------------------------------- Pozitsiyalar
class _Items extends StatelessWidget {
  const _Items({required this.o});

  final Map<String, dynamic> o;

  @override
  Widget build(BuildContext context) {
    final items = ((o['items'] as List?) ?? []).cast<Map>();
    final cur = o['currency'] as String?;
    return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
      for (final it in items)
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Card(
            child: ListTile(
              title: Text('${it['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
              subtitle: Text([
                it['pack'] != null // upakovkada
                    ? '${qty(it['pack_qty'])} ${it['pack_name'] ?? ''} × ${money(it['pack_price'], cur)}'
                    : '${qty(it['qty'])} ${it['unit'] ?? ''} × ${money(it['price'], cur)}',
                if (toNum(it['discount_pct']) > 0) '−${qty(it['discount_pct'])}%',
              ].join(' · ')),
              trailing: Text(money(it['amount'], cur), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
            ),
          ),
        ),
      if (items.isEmpty) EmptyView(text: t("Pozitsiyalar yo'q — buyurtmani tahrirlab qo'shing")),
      if (items.isNotEmpty)
        Padding(
          padding: const EdgeInsets.all(8),
          child: Row(children: [
            Expanded(child: Text(t('Jami'), style: const TextStyle(fontWeight: FontWeight.w700))),
            Text(money(items.fold<double>(0, (a, i) => a + toNum(i['amount'])), cur), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
          ]),
        ),
    ]);
  }
}

// ---------------------------------------------------------------- Smeta
class _Estimate extends StatefulWidget {
  const _Estimate({required this.o, required this.onChanged});

  final Map<String, dynamic> o;
  final VoidCallback onChanged;

  @override
  State<_Estimate> createState() => _EstimateState();
}

class _EstimateState extends State<_Estimate> {
  int stamp = 0;

  bool get canEdit => Session.I.can('orders.estimate', 'edit') && !Session.I.readOnly;

  Future<void> addMaterial(int estimate) => runOnce('order_detail.dart:addMaterial', () async {
    final p = await pickProduct(context);
    if (p == null || !mounted) return;
    final res = await _askQty(context, '${p['name']}', 1, '${p['unit_display'] ?? ''}', packs: p['packs'] as List?, pack: p['_pack'] as int?);
    if (res == null) return;
    final (q, pk) = res;
    try {
      await Api.post('/orders/estimate-materials/', {'estimate': estimate, 'material': p['id'], 'waste_pct': 0, ...(pk != null ? {'pack': pk, 'pack_qty': q} : {'qty': q})});
      if (mounted) setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  Future<void> editRow(Map r) async {
    final res = await _askQty(context, '${r['material_name']}', toNum(r['pack'] != null ? r['pack_qty'] : r['qty']), '${r['unit'] ?? ''}',
        canDelete: true, packs: r['packs'] as List?, pack: r['pack'] as int?);
    if (res == null) return;
    final (q, pk) = res;
    try {
      if (q < 0) {
        await Api.delete('/orders/estimate-materials/${r['id']}/');
      } else {
        await Api.patch('/orders/estimate-materials/${r['id']}/', pk != null ? {'pack': pk, 'pack_qty': q} : {'pack': null, 'qty': q});
      }
      setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Loader<Map<String, dynamic>>(
      key: ValueKey(stamp),
      load: () async => ((await Api.get('/orders/${widget.o['id']}/costing/')) as Map).cast(),
      builder: (context, d, reload) {
        final cur = '${d['currency'] ?? widget.o['currency']}';
        final blocks = (d['blocks'] as Map?) ?? {};
        final a = ((blocks['A'] as Map?)?['rows'] as List? ?? []).cast<Map>();
        final b = ((blocks['B'] as Map?)?['rows'] as List? ?? []).cast<Map>();
        final est = d['estimate'] as Map?;
        final restricted = d['restricted'] == true;
        final sum = (d['summary'] as Map?) ?? {};
        return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          for (final w in ((d['warnings'] as List?) ?? []))
            Card(color: C.amberBg, child: Padding(padding: const EdgeInsets.all(10), child: Text('$w', style: TextStyle(color: C.amber, fontSize: 13)))),
          if (!restricted)
            Row(children: [
              Expanded(child: Tile(label: t('Tannarx'), lines: [short(d['cost'], cur)])),
              const SizedBox(width: 8),
              Expanded(child: Tile(label: t('Foyda'), lines: [short(d['profit'], cur)], color: toNum(d['profit']) < 0 ? C.red : C.green, sub: '${d['margin_pct'] ?? '—'}%')),
            ]),
          SectionTitle(t('Materiallar · {n}', {'n': a.length}),
              trailing: canEdit && est != null
                  ? TextButton.icon(onPressed: () => addMaterial(est['id'] as int), icon: const Icon(Icons.add, size: 18), label: Text(t("Qo'shish")))
                  : null),
          for (final r in a)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                child: ListTile(
                  onTap: canEdit ? () => editRow(r) : null,
                  title: Text('${r['material_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text([
                    r['pack'] != null ? '${qty(r['pack_qty'])} ${r['pack_name'] ?? ''} (${qty(r['qty'])} ${r['unit'] ?? ''})' : '${qty(r['qty'])} ${r['unit'] ?? ''}',
                    if (toNum(r['waste_pct']) > 0) t('chiqindi {p}%', {'p': qty(r['waste_pct'])}),
                    t('omborda {n}', {'n': qty(r['stock'])}),
                  ].join(' · ')),
                  trailing: Text(money(r['amount'], '${r['currency'] ?? cur}'), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
                ),
              ),
            ),
          if (a.isEmpty) Padding(padding: const EdgeInsets.all(8), child: Text(t("Smetada material yo'q"), style: TextStyle(color: C.muted))),
          SectionTitle(t('Xizmatlar · {n}', {'n': b.length})),
          for (final r in b)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                child: ListTile(
                  title: Text('${r['operation_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text([
                    '${r['department'] ?? ''}',
                    '${qty(r['qty'])} ${r['unit'] ?? ''} × ${money(r['rate'], '${r['currency']}')}',
                    if (r['employee_name'] != null) '${r['employee_name']}',
                  ].where((x) => x.isNotEmpty).join(' · ')),
                  trailing: Text(money(r['amount'], '${r['currency']}'), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
                ),
              ),
            ),
          if (b.isEmpty) Padding(padding: const EdgeInsets.all(8), child: Text(t("Xizmat yo'q"), style: TextStyle(color: C.muted))),
          if (!restricted) ...[
            const SizedBox(height: 8),
            Card(
              color: C.surface2,
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(children: [
                  _kv(t('Materiallar'), money(sum['materials'], cur)),
                  _kv(t('Xizmatlar'), money(sum['service_total'], cur)),
                  _kv(t('Xarajatlar'), money(sum['expenses'], cur)),
                  const Divider(height: 14),
                  _kv(t('Tannarx'), money(d['cost'], cur), bold: true),
                  _kv(t('Summa'), money(d['sold_total'] ?? d['amount'], cur)),
                  _kv(t('Foyda'), money(d['profit'], cur), bold: true),
                ]),
              ),
            ),
          ],
          const SizedBox(height: 8),
          Text(t("Xizmat va ish haqi qatorlarini o'zgartirish — saytda (Buyurtma → Smeta)."), style: TextStyle(color: C.muted, fontSize: 12)),
        ]);
      },
    );
  }

  Widget _kv(String k, String v, {bool bold = false}) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 2),
        child: Row(children: [
          Expanded(child: Text(k, style: TextStyle(color: bold ? C.text : C.muted, fontWeight: bold ? FontWeight.w700 : FontWeight.w400))),
          Text(v, style: TextStyle(fontWeight: bold ? FontWeight.w800 : FontWeight.w600, fontFeatures: tabular)),
        ]),
      );
}

/// Miqdor so'rash: null — bekor; manfiy (-1) — o'chirish
/// Miqdor so'rash; upakovkalar bo'lsa birlikni almashtirish (asosiy birlik yoki upakovka).
/// Qaytaradi: (miqdor tanlangan birlikda, upakovka id yoki null); o'chirish — miqdor -1.
Future<(double, int?)?> _askQty(BuildContext context, String title, double initial, String unit,
    {bool canDelete = false, String? hint, List? packs, int? pack}) {
  final c = TextEditingController(text: qty(initial).replaceAll(' ', ''));
  final ps = (packs ?? const []).cast<Map>();
  int? sel = ps.any((p) => p['id'] == pack) ? pack : null;
  String unitOf(int? id) => id == null ? unit : '${ps.firstWhere((p) => p['id'] == id)['name']}';
  return showModalBottomSheet<(double, int?)>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (ctx) => StatefulBuilder(builder: (ctx, setSt) => Padding(
      padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        if (hint != null) Text(hint, style: TextStyle(color: C.muted)),
        const SizedBox(height: 12),
        TextField(
          controller: c,
          autofocus: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
          style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800, fontFeatures: tabular),
          decoration: InputDecoration(labelText: t('Miqdor'), suffixText: unitOf(sel)),
        ),
        if (ps.isNotEmpty) ...[
          const SizedBox(height: 10),
          Wrap(spacing: 8, runSpacing: 6, children: [
            ChoiceChip(label: Text(t(unit)), selected: sel == null, onSelected: (_) => setSt(() => sel = null)),
            for (final p in ps)
              ChoiceChip(
                label: Text('${p['name']} (${qty(toNum(p['factor']))} ${t(unit)})'),
                selected: sel == p['id'],
                onSelected: (_) => setSt(() => sel = p['id'] as int),
              ),
          ]),
        ],
        const SizedBox(height: 12),
        Row(children: [
          if (canDelete) ...[
            Expanded(
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(foregroundColor: C.red),
                onPressed: () => Navigator.pop(ctx, (-1.0, null)),
                child: Text(t("O'chirish")),
              ),
            ),
            const SizedBox(width: 10),
          ],
          Expanded(
            flex: 2,
            child: FilledButton(
              onPressed: () {
                final v = parseAmount(c.text);
                if (v > 0) Navigator.pop(ctx, (v, sel));
              },
              child: Text(t('Saqlash')),
            ),
          ),
        ]),
      ]),
    )),
  );
}

// ---------------------------------------------------------------- To'lovlar
class _Payments extends StatefulWidget {
  const _Payments({required this.o, required this.onChanged});

  final Map<String, dynamic> o;
  final VoidCallback onChanged;

  @override
  State<_Payments> createState() => _PaymentsState();
}

class _PaymentsState extends State<_Payments> {
  int stamp = 0;

  Future<void> open(String dir) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => MoneyFormScreen(direction: dir, order: widget.o)));
    if (ok == true) widget.onChanged();
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final canAdd = s.can('orders.payments', 'create') && !s.readOnly;
    return Loader<dynamic>(
      key: ValueKey(stamp),
      load: () => Api.get('/finance/transactions/', query: {'order': widget.o['id'], 'page_size': 200}),
      builder: (context, d, reload) {
        final rows = ((d is Map ? d['results'] : d) as List).map((e) => Tx((e as Map).cast())).toList();
        final cur = widget.o['currency'] as String?;
        return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          if (canAdd)
            Row(children: [
              if (s.can('orders.amount'))
                Expanded(child: FilledButton.icon(onPressed: () => open('in'), icon: const Icon(Icons.south_west_rounded), label: Text(t("To'lov")))),
              if (s.can('orders.amount')) const SizedBox(width: 8),
              Expanded(child: OutlinedButton.icon(onPressed: () => open('out'), icon: const Icon(Icons.north_east_rounded), label: Text(t('Xarajat')))),
            ]),
          if (s.can('orders.amount')) ...[
            const SizedBox(height: 10),
            Row(children: [
              Expanded(child: Tile(label: t("To'langan"), lines: [short(widget.o['paid'], cur)], color: C.green)),
              const SizedBox(width: 8),
              Expanded(child: Tile(label: t('Qarz'), lines: [short(widget.o['sale_debt'] ?? widget.o['debt'], cur)], color: toNum(widget.o['debt']) > 0 ? C.red : null)),
            ]),
          ],
          const SizedBox(height: 10),
          for (final x in rows) TxRow(x: x, onChanged: widget.onChanged),
          if (rows.isEmpty) EmptyView(text: t("To'lov va xarajat yo'q")),
        ]);
      },
    );
  }
}

// ---------------------------------------------------------------- Material
class _Materials extends StatefulWidget {
  const _Materials({required this.o, required this.onChanged});

  final Map<String, dynamic> o;
  final VoidCallback onChanged;

  @override
  State<_Materials> createState() => _MaterialsState();
}

class _MaterialsState extends State<_Materials> {
  int stamp = 0;

  bool get canEdit => Session.I.can('orders.materials', 'edit') && !Session.I.readOnly;

  Future<void> adjust({Map? row, required bool give}) => runOnce('order_detail.dart:adjust', () async {
    var mat = row == null ? null : {'id': row['material'], 'name': row['name'], 'unit_display': row['unit']};
    mat ??= await pickProduct(context);
    if (mat == null || !mounted) return;
    final left = row == null ? 1.0 : (give ? toNum(row['left']) : toNum(row['issued']));
    final packs = (mat['packs'] as List?) ?? const [];
    final res = await _askQty(context, '${mat['name']}', left > 0 ? left : 1, '${mat['unit_display'] ?? ''}',
        hint: give ? t("Ombordan buyurtmaga beriladi") : t('Omborga qaytariladi'), packs: packs, pack: mat['_pack'] as int?);
    if (res == null || res.$1 <= 0) return;
    // tanlangan birlikdagi miqdor — serverga asosiy birlikda
    final f = res.$2 == null ? 1.0 : toNum(packs.firstWhere((x) => x['id'] == res.$2, orElse: () => {'factor': 1})['factor']);
    final q = double.parse((res.$1 * f).toStringAsFixed(3));
    try {
      await Api.post('/orders/${widget.o['id']}/material_adjust/', {'material': mat['id'], 'qty': give ? q : -q});
      if (!mounted) return;
      toast(context, give ? t('Material berildi') : t('Omborga qaytarildi'));
      setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  @override
  Widget build(BuildContext context) {
    return Loader<Map<String, dynamic>>(
      key: ValueKey(stamp),
      load: () async => ((await Api.get('/orders/${widget.o['id']}/material_plan/')) as Map).cast(),
      builder: (context, d, reload) {
        final rows = ((d['rows'] as List?) ?? []).cast<Map>();
        return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          if (canEdit)
            Row(children: [
              Expanded(child: OutlinedButton.icon(onPressed: () => adjust(give: true), icon: const Icon(Icons.outbox_outlined), label: Text(t('Material berish')))),
              const SizedBox(width: 8),
              Expanded(child: OutlinedButton.icon(onPressed: () => adjust(give: false), icon: const Icon(Icons.move_to_inbox_outlined), label: Text(t('Qaytarish')))),
            ]),
          if (d['est_out_of_sync'] == true && canEdit) ...[
            const SizedBox(height: 8),
            Card(
              color: C.amberBg,
              child: ListTile(
                title: Text(t("Berilgan material smetadan farq qiladi"), style: TextStyle(color: C.amber, fontWeight: FontWeight.w600)),
                trailing: TextButton(
                  onPressed: () async {
                    try {
                      await Api.post('/orders/${widget.o['id']}/sync_materials/');
                      if (!mounted) return;
                      toast(this.context, t('Materiallar smetaga tenglandi'));
                      setState(() => stamp++);
                    } on ApiError catch (e) {
                      if (mounted) toast(this.context, e.message, error: true);
                    }
                  },
                  child: Text(t('Tenglash')),
                ),
              ),
            ),
          ],
          const SizedBox(height: 8),
          for (final r in rows)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14), side: BorderSide(color: toNum(r['shortage']) > 0 ? C.red : C.border, width: toNum(r['shortage']) > 0 ? 1.5 : 1)),
                child: InkWell(
                  onTap: canEdit ? () => _rowMenu(r) : null,
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                      const SizedBox(height: 4),
                      Text(
                        [
                          t('kerak {n}', {'n': qty(r['need'])}),
                          t('berilgan {n}', {'n': qty(r['issued'])}),
                          t('qoldi {n}', {'n': qty(r['left'])}),
                          if (toNum(r['reserved']) > 0) t('rezervda {n}', {'n': qty(r['reserved'])}),
                        ].join(' · ') + (r['unit'] == null ? '' : ' ${r['unit']}'),
                        style: TextStyle(color: C.muted, fontSize: 13),
                      ),
                      Text(
                        toNum(r['shortage']) > 0
                            ? t('Yetishmaydi: {n} {u}', {'n': qty(r['shortage']), 'u': r['unit'] ?? ''})
                            : t('omborda bo\'sh {n}', {'n': qty(r['available'])}),
                        style: TextStyle(color: toNum(r['shortage']) > 0 ? C.red : C.muted, fontSize: 12, fontWeight: toNum(r['shortage']) > 0 ? FontWeight.w600 : FontWeight.w400),
                      ),
                    ]),
                  ),
                ),
              ),
            ),
          if (rows.isEmpty) EmptyView(text: t("Material ehtiyoji yo'q — smeta yoki texkartali pozitsiya qo'shing")),
        ]);
      },
    );
  }

  Future<void> _rowMenu(Map r) async {
    final v = await pickOne<String>(context, title: '${r['name']}', items: [
      PickItem('give', t('Material berish'), icon: Icons.outbox_outlined, sub: t('qoldi {n}', {'n': qty(r['left'])})),
      if (toNum(r['issued']) > 0) PickItem('ret', t('Omborga qaytarish'), icon: Icons.move_to_inbox_outlined, sub: t('berilgan {n}', {'n': qty(r['issued'])})),
    ]);
    if (v != null) await adjust(row: r, give: v == 'give');
  }
}

// ---------------------------------------------------------------- Fayllar
class _Files extends StatefulWidget {
  const _Files({required this.o});

  final Map<String, dynamic> o;

  @override
  State<_Files> createState() => _FilesState();
}

class _FilesState extends State<_Files> {
  int stamp = 0;
  bool busy = false;

  Future<void> add() async {
    final files = await pickFiles(context);
    if (files.isEmpty) return;
    setState(() => busy = true);
    var failed = 0;
    for (final f in files) {
      try {
        await Api.upload('/orders/${widget.o['id']}/files/', f.bytes, f.name);
      } on ApiError catch (e) {
        failed++;
        if (mounted) toast(context, e.message, error: true);
      }
    }
    if (!mounted) return;
    setState(() { busy = false; stamp++; });
    if (failed == 0) toast(context, t('{n} ta fayl yuklandi', {'n': files.length}));
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Loader<dynamic>(
      key: ValueKey(stamp),
      load: () => Api.get('/orders/${widget.o['id']}/files/'),
      builder: (context, d, reload) {
        final rows = (d as List).cast<Map>();
        return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          if (s.can('orders.files', 'create') && !s.readOnly)
            FilledButton.icon(
              onPressed: busy ? null : add,
              icon: busy ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.attach_file),
              label: Text(t('Fayl biriktirish (kamera, galereya, fayl)')),
            ),
          const SizedBox(height: 10),
          for (final f in rows)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                child: ListTile(
                  leading: Icon(_isImage('${f['name']}') ? Icons.image_outlined : Icons.insert_drive_file_outlined, color: C.primary),
                  title: Text('${f['name']}', maxLines: 1, overflow: TextOverflow.ellipsis),
                  subtitle: Text([
                    '${(toNum(f['size']) / 1024).round()} KB',
                    if (f['uploaded_by'] != null) '${f['uploaded_by']}',
                    shortDate(f['created_at']),
                  ].join(' · ')),
                  onTap: () => launchUrl(Uri.parse('${f['url']}'), mode: LaunchMode.externalApplication),
                  trailing: s.can('orders.files', 'delete') && !s.readOnly
                      ? IconButton(
                          icon: Icon(Icons.delete_outline, color: C.red),
                          tooltip: t("O'chirish"),
                          onPressed: () async {
                            if (!await confirmDelete(context, t('«{n}» o\'chirilsinmi?', {'n': f['name']}))) return;
                            try {
                              await Api.delete('/orders/${widget.o['id']}/files/${f['id']}/');
                              if (mounted) setState(() => stamp++);
                            } on ApiError catch (e) {
                              if (context.mounted) toast(context, e.message, error: true);
                            }
                          },
                        )
                      : null,
                ),
              ),
            ),
          if (rows.isEmpty) EmptyView(text: t("Fayl yo'q")),
        ]);
      },
    );
  }

  bool _isImage(String n) => RegExp(r'\.(png|jpe?g|webp|heic)$', caseSensitive: false).hasMatch(n);
}
