// Ishlab chiqarish (saytdagi Ishlab chiqarish bo'limi): dashboard (muddat kartalari bilan), ishlab chiqarish buyurtmalari (hajm bo'yicha yoki
// texkarta bo'yicha yaratish, "Ishni boshlash"), topshiriqlar, bosqichlarni bajarish jurnali, mehnatga haq, texkartalar va
// texjarayonlar. Bo'lim ekrani — "Ishlarim" (tasks.dart). Ijrochi ishni boshlashda tanlanmaydi: kim boshlasa — o'shaniki.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/crud.dart';
import '../ui/deadlines.dart';
import '../ui/forms.dart';
import '../ui/period.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart' show confirmDelete;
import 'order_detail.dart' show OrderDetailScreen;
import 'stock_docs.dart' show loadWarehouses;

Color _stColor(String? s) => switch (s) {
      'done' => C.green,
      'in_progress' => C.primary,
      'cancelled' => C.muted,
      'blocked' => C.red,
      _ => C.amber,
    };

// ================================================================ Dashboard (saytdagi Ishlab chiqarish → Dashboard)
class ProdDashScreen extends StatelessWidget {
  const ProdDashScreen({super.key});

  String _pct(dynamic v) => v == null ? '—' : '${toNum(v).toStringAsFixed(1).replaceAll('.', ',')}%';

  @override
  Widget build(BuildContext context) => Loader<Map<String, dynamic>>(
        cacheKey: 'prod-dash',
        load: () async => ((await Api.get('/dashboard/production/')) as Map).cast(),
        builder: (context, d, reload) {
          final s = (d['tasks_by_status'] as Map?) ?? {};
          final queue = ((d['queue'] as List?) ?? []).cast<Map>();
          final deps = ((d['departments'] as List?) ?? []).cast<Map>();
          final stalled = ((d['stalled'] as List?) ?? []).cast<Map>();
          final cons = ((d['consumption'] as List?) ?? []).cast<Map>();
          final defectBad = d['defect_pct'] != null && toNum(d['defect_pct']) > toNum(d['defect_norm_pct']);
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              DeadlineCards(data: d['deadlines'] as Map?),
              SectionTitle(t('Ishlar holati')),
              TileGrid(
                columns: 3,
                children: [
                  Tile(label: t('Kutilmoqda'), lines: ['${s['waiting'] ?? 0}']),
                  Tile(label: t('Jarayonda'), lines: ['${s['in_progress'] ?? 0}'], color: C.primary),
                  Tile(label: t("To'xtatilgan"), lines: ['${s['paused'] ?? 0}'], color: C.amber),
                  Tile(label: t("Material yo'q"), lines: ['${s['blocked'] ?? 0}'], color: toNum(s['blocked']) > 0 ? C.red : null),
                  Tile(label: t('Bugun tugatildi'), lines: ['${s['done_today'] ?? 0}'], color: C.green),
                ],
              ),
              const SizedBox(height: 8),
              TileGrid(
                columns: 3,
                children: [
                  Tile(label: t('Reja bajarilishi'), lines: [_pct(d['plan_completion_pct'])], sub: t('bugungi reja / fakt')),
                  Tile(label: t('Muddatida topshirish'), lines: [_pct(d['on_time_pct'])], sub: t('oxirgi 30 kun')),
                  Tile(
                      label: t('Brak'),
                      lines: [_pct(d['defect_pct'])],
                      color: defectBad ? C.red : null,
                      sub: t("me'yor: {n}%", {'n': qty(d['defect_norm_pct'])})),
                ],
              ),
              if (deps.isNotEmpty) ...[
                SectionTitle(t("Bo'limlar yuklamasi / bajarilish")),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(14, 12, 14, 6),
                    child: Column(children: [
                      for (final dep in deps)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 10),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Row(children: [
                              Expanded(child: Text('${dep['name']}', style: const TextStyle(fontWeight: FontWeight.w600))),
                              Text('${_pct(dep['progress_pct'])} · ${t('navbatda {n} ta', {'n': dep['queue']})}', style: TextStyle(color: C.muted, fontSize: 12)),
                            ]),
                            const SizedBox(height: 5),
                            LinearProgressIndicator(
                              value: (toNum(dep['progress_pct']) / 100).clamp(0, 1).toDouble(),
                              minHeight: 6,
                              borderRadius: BorderRadius.circular(3),
                              color: toNum(dep['progress_pct']) >= 100 ? C.green : C.amber,
                              backgroundColor: C.track,
                            ),
                          ]),
                        ),
                    ]),
                  ),
                ),
              ],
              SectionTitle(t("To'xtab qolgan buyurtmalar")),
              Card(
                child: Column(children: [
                  for (final st in stalled)
                    ListTile(
                      dense: true,
                      leading: Icon(Icons.block, color: C.red),
                      title: Text('№${st['number']} · ${st['client']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text(t('${st['reason']}'), style: TextStyle(color: C.red)),
                      onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: st['order'] as int))),
                    ),
                  if (stalled.isEmpty) ListTile(dense: true, title: Text(t("Yo'q"), style: TextStyle(color: C.muted))),
                ]),
              ),
              if (cons.isNotEmpty) ...[
                SectionTitle(t("Material sarfi: me'yor va haqiqat")),
                Card(
                  child: Column(children: [
                    for (final c in cons)
                      ListTile(
                        dense: true,
                        title: Text('${c['material']}'),
                        subtitle: Text('${qty(c['fact'])} / ${qty(c['norm'])}'),
                        trailing: Text('${toNum(c['deviation_pct']) > 0 ? '+' : ''}${_pct(c['deviation_pct'])}',
                            style: TextStyle(fontWeight: FontWeight.w700, color: toNum(c['deviation_pct']) > 0 ? C.red : C.green)),
                      ),
                  ]),
                ),
              ],
              SectionTitle(t('Navbatdagi ishlar · {n}', {'n': queue.length})),
              for (final q in queue)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      dense: true,
                      title: Text('${q['title']}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 1, overflow: TextOverflow.ellipsis),
                      subtitle: Text([
                        '${q['department']} · ${q['operation']}',
                        if (q['employee'] != null) '${q['employee']}',
                        '${qty(q['done_qty'])} / ${qty(q['plan_qty'])} ${t('${q['unit'] ?? ''}')}',
                        if (q['deadline'] != null) t('muddat {d}', {'d': shortDate(q['deadline'])}),
                      ].join(' · ')),
                      trailing: Pill(t('${q['status_display']}'), color: q['is_overdue'] == true ? C.red : _stColor(q['status'] as String?)),
                    ),
                  ),
                ),
              if (queue.isEmpty) EmptyView(text: t("Navbatda ish yo'q")),
            ]);
        },
      );
}

// ================================================================ Ishlab chiqarish buyurtmalari
class ProdOrdersScreen extends StatefulWidget {
  const ProdOrdersScreen({super.key});

  @override
  State<ProdOrdersScreen> createState() => _ProdOrdersScreenState();
}

class _ProdOrdersScreenState extends State<ProdOrdersScreen> {
  String status = 'active';
  int stamp = 0;

  Future<void> open(Widget w) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => w));
    setState(() => stamp++);
  }

  Future<void> create() async {
    final k = await pickOne<String>(context, title: t('Yangi topshiriq'), items: [
      PickItem('kv', t("Hajm bo'yicha (ПВХ, ТЕРМО … m²)"), icon: Icons.square_foot),
      PickItem('tc', t("Texkarta bo'yicha (mahsulot)"), icon: Icons.inventory_2_outlined),
    ]);
    if (k == null || !mounted) return;
    final id = await Navigator.push<int>(context, MaterialPageRoute(builder: (_) => k == 'kv' ? const ManualPoScreen() : const TechcardPoScreen()));
    if (id != null && mounted) await open(ProdOrderScreen(id: id));
    setState(() => stamp++);
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Scaffold(
      floatingActionButton: s.can('production.orders', 'create') && !s.readOnly
          ? FloatingActionButton.extended(onPressed: create, icon: const Icon(Icons.add), label: Text(t('Topshiriq')))
          : null,
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: SizedBox(
            width: double.infinity,
            child: SegmentedButton<String>(
              segments: [
                ButtonSegment(value: 'active', label: SegText(t('Faol'))),
                ButtonSegment(value: 'done', label: SegText(t('Tugagan'))),
                ButtonSegment(value: '', label: SegText(t('Hammasi'))),
              ],
              selected: {status},
              showSelectedIcon: false,
              onSelectionChanged: (x) => setState(() => status = x.first),
            ),
          ),
        ),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey('$status-$stamp'),
            // server bitta holat bo'yicha filtrlaydi — faol (yangi + jarayonda) shu yerda ajratiladi
            load: () => Api.get('/production/orders/', query: {if (status == 'done') 'status': 'done', 'page': 1, 'page_size': 200}),
            builder: (context, d, reload) {
              final rows = asRows(d).where((po) => status != 'active' || po['status'] == 'new' || po['status'] == 'in_progress').toList();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
                for (final po in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: () => open(ProdOrderScreen(id: po['id'] as int)),
                        title: Row(children: [
                          Expanded(child: Text('№${po['code'] ?? po['number']}', style: const TextStyle(fontWeight: FontWeight.w700))),
                          Pill(t('${po['status_display']}'), color: _stColor(po['status'] as String?)),
                        ]),
                        subtitle: Text([
                          date(po['date']),
                          ((po['items'] as List?) ?? []).map((i) => '${i['product_name'] ?? i['name']} ${qty(i['qty'])} ${i['unit'] ?? ''}').join(', '),
                          if (po['client_order_number'] != null) t('buyurtma №{n}', {'n': po['client_order_number']}),
                          if (po['plan_date'] != null) t('muddat {d}', {'d': shortDate(po['plan_date'])}),
                        ].where((x) => x.toString().isNotEmpty).join(' · ')),
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Topshiriq yo'q")),
              ]);
            },
          ),
        ),
      ]),
    );
  }
}

/// Hajm bo'yicha topshiriq: ishlab chiqarish maydonlari (ПВХ, ТЕРМО …) kv
class ManualPoScreen extends StatefulWidget {
  const ManualPoScreen({super.key});

  @override
  State<ManualPoScreen> createState() => _ManualPoScreenState();
}

class _ManualPoScreenState extends State<ManualPoScreen> {
  List<Map<String, dynamic>> fields = [];
  final ctl = <String, TextEditingController>{};
  final note = TextEditingController();
  String? planDate;
  bool ready = false, busy = false;

  @override
  void initState() {
    super.initState();
    Refs.customFields('order').then((l) {
      if (!mounted) return;
      setState(() {
        fields = l.where((f) => f['production'] == true).toList();
        for (final f in fields) {
          ctl[f['key'] as String] = TextEditingController();
        }
        ready = true;
      });
    });
  }

  double get total => ctl.values.fold(0.0, (a, c) => a + parseAmount(c.text));

  Future<void> save() async {
    setState(() => busy = true);
    try {
      final r = await Api.post('/production/orders/manual/', {
        'fields': {for (final e in ctl.entries) if (parseAmount(e.value.text) > 0) e.key: parseAmount(e.value.text).toString()},
        if (planDate != null) 'plan_date': planDate,
        'note': note.text.trim(),
      }) as Map;
      if (!mounted) return;
      toast(context, t('Topshiriq {n} yaratildi', {'n': r['code'] ?? r['number']}));
      Navigator.pop(context, r['id']);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(t("Hajm bo'yicha topshiriq"))),
        body: !ready
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                if (fields.isEmpty) EmptyView(text: t("Ishlab chiqarish maydonlari yo'q — Sozlamalar → Qo'shimcha maydonlarda «Ishlab chiqarish hajmi» belgilang")),
                for (final f in fields)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: TextField(
                      controller: ctl[f['key']],
                      keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                      style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                      decoration: InputDecoration(labelText: '${f['name']}, m²', helperText: f['process_name'] == null ? null : t('texjarayon: {p}', {'p': f['process_name']})),
                      onChanged: (_) => setState(() {}),
                    ),
                  ),
                if (fields.isNotEmpty) Text(t('Jami: {n} m²', {'n': qty(total)}), style: const TextStyle(fontWeight: FontWeight.w700)),
                const SizedBox(height: 14),
                DateTimeField(label: t("Tayyor bo'lish sanasi"), date: planDate, time: null, withTime: false, clearable: true, onChanged: (d, _) => setState(() => planDate = d)),
                const SizedBox(height: 14),
                TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh'))),
              ]),
        bottomNavigationBar: !ready || fields.isEmpty
            ? null
            : SubmitBar(label: t('Topshiriq yaratish'), busy: busy, missing: total <= 0 ? t('Kamida bitta hajmni kiriting') : null, onSubmit: save),
      );
}

/// Texkarta bo'yicha topshiriq: mahsulotlar va miqdor
class TechcardPoScreen extends StatefulWidget {
  const TechcardPoScreen({super.key});

  @override
  State<TechcardPoScreen> createState() => _TechcardPoScreenState();
}

class _TechcardPoScreenState extends State<TechcardPoScreen> {
  final lines = <(Map<String, dynamic>, TextEditingController)>[];
  final note = TextEditingController();
  String? planDate;
  bool busy = false;

  Future<void> add() async {
    final list = await refRows('/production/techcards/');
    if (!mounted) return;
    final id = await pickOne<int>(context, title: t('Texkarta'), items: [
      for (final c in list.where((c) => c['is_active'] != false)) PickItem(c['id'] as int, '${c['name']}', sub: '${c['product_name'] ?? ''}'),
    ]);
    if (id != null) setState(() => lines.add((list.firstWhere((c) => c['id'] == id), TextEditingController(text: '1'))));
  }

  Future<void> save() async {
    setState(() => busy = true);
    try {
      final r = await Api.post('/production/orders/', {
        'date': isoDate(DateTime.now()),
        if (planDate != null) 'plan_date': planDate,
        'note': note.text.trim(),
        'items': [for (final (c, q) in lines) {'techcard': c['id'], 'product': c['product'], 'qty': parseAmount(q.text).toString()}],
      }) as Map;
      if (!mounted) return;
      toast(context, t('Topshiriq {n} yaratildi', {'n': r['code'] ?? r['number']}));
      Navigator.pop(context, r['id']);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(t("Texkarta bo'yicha topshiriq"))),
        body: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          for (final (i, (c, q)) in lines.indexed)
            Padding(
              key: ObjectKey(q),
              padding: const EdgeInsets.only(bottom: 8),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(14, 8, 6, 10),
                  child: Row(children: [
                    Expanded(child: Text('${c['name']}', style: const TextStyle(fontWeight: FontWeight.w600))),
                    SizedBox(
                      width: 110,
                      child: TextField(controller: q, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                          decoration: InputDecoration(labelText: t('Miqdor'), suffixText: '${c['product_unit'] ?? ''}', isDense: true)),
                    ),
                    IconButton(onPressed: () => setState(() => lines.removeAt(i)), icon: Icon(Icons.close, color: C.muted)),
                  ]),
                ),
              ),
            ),
          OutlinedButton.icon(onPressed: add, icon: const Icon(Icons.add), label: Text(t('Mahsulot (texkarta) qo\'shish'))),
          const SizedBox(height: 14),
          DateTimeField(label: t("Tayyor bo'lish sanasi"), date: planDate, time: null, withTime: false, clearable: true, onChanged: (d, _) => setState(() => planDate = d)),
          const SizedBox(height: 14),
          TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh'))),
        ]),
        bottomNavigationBar: SubmitBar(label: t('Topshiriq yaratish'), busy: busy, missing: lines.isEmpty ? t("Kamida bitta mahsulot qo'shing") : null, onSubmit: save),
      );
}

class ProdOrderScreen extends StatefulWidget {
  const ProdOrderScreen({super.key, required this.id});

  final int id;

  @override
  State<ProdOrderScreen> createState() => _ProdOrderScreenState();
}

class _ProdOrderScreenState extends State<ProdOrderScreen> {
  int stamp = 0;

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Loader<Map<String, dynamic>>(
      key: ValueKey(stamp),
      load: () async {
        final res = await Future.wait([Api.get('/production/orders/${widget.id}/'), Api.get('/production/jobs/', query: {'production_order': widget.id})]);
        return {...(res[0] as Map).cast<String, dynamic>(), 'jobs': asRows(res[1])};
      },
      builder: (context, po, reload) {
        final items = ((po['items'] as List?) ?? []).cast<Map>();
        final jobs = (po['jobs'] as List).cast<Map>();
        final open = items.any((i) => toNum(i['remaining'] ?? i['qty']) > 0) && po['status'] != 'cancelled' && po['status'] != 'done';
        return Scaffold(
          appBar: AppBar(title: Text('№${po['code'] ?? po['number']}'), actions: [
            if (s.can('production.orders', 'edit') && !s.readOnly && po['status'] == 'new')
              PopupMenuButton<String>(
                itemBuilder: (_) => [PopupMenuItem(value: 'cancel', child: Text(t('Bekor qilish'), style: TextStyle(color: C.red)))],
                onSelected: (_) async {
                  if (!await confirmDelete(context, t('Topshiriq bekor qilinsinmi?'))) return;
                  try {
                    await Api.post('/production/orders/${widget.id}/cancel/');
                    if (mounted) setState(() => stamp++);
                  } on ApiError catch (e) {
                    if (context.mounted) toast(context, e.message, error: true);
                  }
                },
              ),
          ]),
          body: ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Wrap(spacing: 6, runSpacing: 6, children: [
              Pill(t('${po['status_display']}'), color: _stColor(po['status'] as String?)),
              Pill(date(po['date']), color: C.muted),
              if (po['plan_date'] != null) Pill(t('muddat {d}', {'d': date(po['plan_date'])}), color: C.muted),
              if (po['client_order_number'] != null) Pill(t('Buyurtma №{n}', {'n': po['client_order_number']}), color: C.primary),
            ]),
            SectionTitle(t('Mahsulotlar')),
            for (final i in items)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Card(
                  child: ListTile(
                    title: Text('${i['product_name'] ?? i['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text([
                      i['techcard_name'] ?? i['process_name'] ?? '',
                      t('berilgan {n}', {'n': qty(i['started'])}),
                      t('qolgan {n}', {'n': qty(i['remaining'])}),
                      if (toNum(i['produced']) > 0) t('tayyor {n}', {'n': qty(i['produced'])}),
                    ].where((x) => '$x'.isNotEmpty).join(' · ')),
                    trailing: Text('${qty(i['qty'])} ${i['unit'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700)),
                  ),
                ),
              ),
            if (jobs.isNotEmpty) SectionTitle(t('Ishlar · {n}', {'n': jobs.length})),
            for (final j in jobs) JobCard(job: j.cast()),
            if ('${po['note'] ?? ''}'.isNotEmpty) ...[SectionTitle(t('Izoh')), Text('${po['note']}')],
          ]),
          bottomNavigationBar: open && s.can('production.start', 'edit') && !s.readOnly
              ? SafeArea(
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                    child: FilledButton.icon(
                      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(54), backgroundColor: C.green),
                      onPressed: () async {
                        final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => StartWorkScreen(po: po)));
                        if (ok == true) setState(() => stamp++);
                      },
                      icon: const Icon(Icons.play_arrow_rounded),
                      label: Text(jobs.isEmpty ? t('Ishni boshlash') : t('Qolganini berish')),
                    ),
                  ),
                )
              : null,
        );
      },
    );
  }
}

class JobCard extends StatelessWidget {
  const JobCard({super.key, required this.job});

  final Map<String, dynamic> job;

  @override
  Widget build(BuildContext context) {
    final stages = ((job['stages'] as List?) ?? []).cast<Map>();
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text('№${job['number']} · ${job['title'] ?? job['work_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700), maxLines: 2, overflow: TextOverflow.ellipsis)),
              Pill(t('${job['status_display']}'), color: _stColor(job['status'] as String?)),
            ]),
            const SizedBox(height: 6),
            LinearProgressIndicator(value: toNum(job['progress']).clamp(0, 1).toDouble(), minHeight: 5, borderRadius: BorderRadius.circular(3), backgroundColor: C.track),
            const SizedBox(height: 6),
            for (final st in stages)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(children: [
                  Icon(st['status'] == 'done' ? Icons.check_circle : (st['status'] == 'in_progress' ? Icons.play_circle : Icons.radio_button_unchecked),
                      size: 16, color: _stColor(st['status'] as String?)),
                  const SizedBox(width: 6),
                  Expanded(child: Text('${st['operation'] ?? st['operation_name'] ?? ''}${st['department'] != null ? ' · ${st['department']}' : ''}', style: const TextStyle(fontSize: 13))),
                  Text('${qty(st['done_qty'])} / ${qty(st['plan_qty'])}', style: TextStyle(fontSize: 12, color: C.muted, fontFeatures: tabular)),
                ]),
              ),
          ]),
        ),
      ),
    );
  }
}

/// Ishni boshlash: pozitsiya, miqdor, texjarayon (texkartasizga) va bosqich miqdori; texkartali bo'lsa — omborlar.
/// Ijrochi tanlanmaydi: ish bo'lim ekranida bosqich xodimlariga ko'rinadi, kim boshlasa — o'shaniki.
class StartWorkScreen extends StatefulWidget {
  const StartWorkScreen({super.key, required this.po});

  final Map<String, dynamic> po;

  @override
  State<StartWorkScreen> createState() => _StartWorkScreenState();
}

class _StartRow {
  _StartRow(this.item) : qty = TextEditingController(text: _n(toNum(item['remaining'] ?? item['qty'])));

  final Map item;
  bool on = true;
  final TextEditingController qty;
  int? process;
  final stages = <(Map, TextEditingController)>[];

  bool get techcard => item['techcard'] != null;
}

String _n(double v) => v.toStringAsFixed(3).replaceAll(RegExp(r'\.?0+$'), '');

class _StartWorkScreenState extends State<StartWorkScreen> {
  late final rows = [for (final i in ((widget.po['items'] as List?) ?? []).cast<Map>()) if (toNum(i['remaining'] ?? i['qty']) > 0) _StartRow(i)];
  List<Map<String, dynamic>> procs = [], ops = [], whs = [];
  int? mw, pw;
  bool ready = false, busy = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final res = await Future.wait([refRows('/production/processes/', fresh: true), refRows('/production/operations/', fresh: true), loadWarehouses()]);
    procs = res[0];
    ops = res[1];
    whs = res[2];
    mw = pw = whs.firstOrNull?['id'] as int?;
    for (final r in rows) {
      final p = (r.item['process'] ?? r.item['default_process']) as int?;
      if (!r.techcard && p != null) _pickProcess(r, p);
      r.on = r.techcard || r.process != null;
    }
    if (mounted) setState(() => ready = true);
  }

  void _pickProcess(_StartRow r, int pid) {
    final p = procs.where((x) => x['id'] == pid).firstOrNull;
    r.process = pid;
    r.stages
      ..clear()
      ..addAll([for (final st in ((p?['stages'] as List?) ?? []).cast<Map>()) (st, TextEditingController(text: r.qty.text))]);
  }

  List<_StartRow> get chosen => rows.where((r) => r.on && parseAmount(r.qty.text) > 0 && (r.techcard || r.stages.isNotEmpty)).toList();

  Future<void> start() async {
    setState(() => busy = true);
    final needWh = chosen.any((r) => r.techcard);
    try {
      final d = await Api.post('/production/orders/${widget.po['id']}/start/', {
        'materials_warehouse': needWh ? mw : null,
        'products_warehouse': needWh ? pw : null,
        'items': [
          for (final r in chosen)
            {
              'item': r.item['id'],
              'qty': parseAmount(r.qty.text).toString(),
              'process': r.process,
              'stages': r.techcard ? [] : [for (final (st, q) in r.stages) {'operation': st['operation'], 'qty': parseAmount(q.text).toString()}],
            },
        ],
      }) as Map;
      if (!mounted) return;
      toast(context, t('Ish boshlandi: {n} ta topshiriq', {'n': d['created']}));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final needWh = chosen.any((r) => r.techcard);
    return Scaffold(
      appBar: AppBar(title: Text(t('Ishni boshlash — №{n}', {'n': widget.po['code'] ?? widget.po['number']}))),
      body: !ready
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              Text(t("Faqat belgilangan ishlar boshlanadi, qolgani keyin beriladi. Ish bo'lim ekranida bosqich xodimlariga ko'rinadi — kim boshlasa, o'shaniki bo'ladi."),
                  style: TextStyle(color: C.muted, fontSize: 12)),
              const SizedBox(height: 10),
              for (final r in rows) _rowCard(r),
              if (rows.isEmpty) EmptyView(text: t('Hammasi berilgan')),
              if (needWh) ...[
                const SizedBox(height: 8),
                _whPick(t('Materiallar qaysi ombordan'), mw, (x) => setState(() => mw = x)),
                const SizedBox(height: 12),
                _whPick(t('Tayyor mahsulot qaysi omborga'), pw, (x) => setState(() => pw = x)),
              ],
            ]),
      bottomNavigationBar: !ready
          ? null
          : SubmitBar(
              label: t('Ishni boshlash ({n})', {'n': chosen.length}),
              color: C.green,
              busy: busy,
              missing: chosen.isEmpty ? t('Kamida bitta ishga texjarayon tanlang') : null,
              onSubmit: start,
            ),
    );
  }

  Widget _whPick(String label, int? v, ValueChanged<int> on) => PickerField(
        label: label,
        value: whs.where((w) => w['id'] == v).firstOrNull?['name'] as String?,
        icon: Icons.warehouse_outlined,
        onTap: () async {
          final x = await pickOne<int>(context, title: label, selected: v, items: [for (final w in whs) PickItem(w['id'] as int, '${w['name']}')]);
          if (x != null) on(x);
        },
      );

  Widget _rowCard(_StartRow r) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Card(
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: r.on ? C.primary : C.border, width: r.on ? 1.5 : 1)),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(4, 4, 12, 12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Checkbox(value: r.on, onChanged: r.techcard || r.process != null ? (x) => setState(() => r.on = x ?? false) : null),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${r.item['product_name'] ?? r.item['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                    Text(t('Qolgan: {n} / {q} {u}', {'n': qty(r.item['remaining'] ?? r.item['qty']), 'q': qty(r.item['qty']), 'u': r.item['unit'] ?? ''}),
                        style: TextStyle(color: C.muted, fontSize: 12)),
                  ]),
                ),
                SizedBox(
                  width: 96,
                  child: TextField(
                    controller: r.qty,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                    decoration: InputDecoration(labelText: t('Hozir'), suffixText: '${r.item['unit'] ?? ''}', isDense: true),
                    onChanged: (x) => setState(() {
                      for (final (_, q) in r.stages) {
                        q.text = x;
                      }
                    }),
                  ),
                ),
              ]),
              Padding(
                padding: const EdgeInsets.only(left: 12),
                child: r.techcard
                    ? Text(t('Texkarta: {n}', {'n': r.item['techcard_name']}), style: TextStyle(color: C.muted))
                    : PickerField(
                        label: t('Texjarayon'),
                        value: procs.where((p) => p['id'] == r.process).firstOrNull?['name'] as String?,
                        placeholder: t('— texjarayon tanlang —'),
                        onTap: () async {
                          final x = await pickOne<int>(context, title: t('Texjarayon'), selected: r.process, items: [
                            for (final p in procs.where((p) => p['is_active'] != false)) PickItem(p['id'] as int, '${p['name']}', sub: '${p['description'] ?? ''}'),
                          ]);
                          if (x != null) setState(() { _pickProcess(r, x); r.on = true; });
                        },
                      ),
              ),
              if (!r.techcard && r.on)
                for (final (i, (st, q)) in r.stages.indexed)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(12, 8, 0, 0),
                    child: Row(children: [
                      Text('${i + 1}. ', style: TextStyle(color: C.muted)),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text('${st['operation_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                          Text(_people(st['operation']), style: TextStyle(color: C.muted, fontSize: 12), maxLines: 1, overflow: TextOverflow.ellipsis),
                        ]),
                      ),
                      SizedBox(
                        width: 90,
                        child: TextField(controller: q, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt, decoration: const InputDecoration(isDense: true)),
                      ),
                    ]),
                  ),
            ]),
          ),
        ),
      );

  String _people(dynamic opId) {
    final op = ops.where((o) => o['id'] == opId).firstOrNull;
    final ppl = ((op?['people'] as List?) ?? []).map((p) => '${(p as Map)['name']}').toList();
    return ppl.isEmpty ? t('Xodim biriktirilmagan') : ppl.join(', ');
  }
}

// ================================================================ Topshiriqlar (ishlar)
class JobsScreen extends StatefulWidget {
  const JobsScreen({super.key});

  @override
  State<JobsScreen> createState() => _JobsScreenState();
}

class _JobsScreenState extends State<JobsScreen> {
  String status = 'new,in_progress';

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: SizedBox(
            width: double.infinity,
            child: SegmentedButton<String>(
              segments: [ButtonSegment(value: 'new,in_progress', label: SegText(t('Faol'))), ButtonSegment(value: 'done', label: SegText(t('Tugagan')))],
              selected: {status},
              showSelectedIcon: false,
              onSelectionChanged: (x) => setState(() => status = x.first),
            ),
          ),
        ),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey(status),
            load: () => Api.get('/production/jobs/', query: {if (status == 'done') 'status': 'done', 'page': 1, 'page_size': 200}),
            builder: (context, d, reload) {
              final rows = asRows(d).where((j) => status == 'done' || j['status'] == 'new' || j['status'] == 'in_progress').toList();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                for (final j in rows) JobCard(job: j),
                if (rows.isEmpty) EmptyView(text: t("Topshiriq yo'q")),
              ]);
            },
          ),
        ),
      ]);
}

// ================================================================ Bosqichlarni bajarish jurnali
class CompletionsScreen extends StatefulWidget {
  const CompletionsScreen({super.key});

  @override
  State<CompletionsScreen> createState() => _CompletionsScreenState();
}

class _CompletionsScreenState extends State<CompletionsScreen> {
  Period period = Period.of('week');

  @override
  Widget build(BuildContext context) => Column(children: [
        PeriodBar(value: period, onChanged: (p) => setState(() => period = p)),
        const SizedBox(height: 8),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey('${period.from}-${period.to}'),
            load: () => Api.get('/production/completions/', query: {...period.query, 'page': 1, 'page_size': 200}),
            builder: (context, d, reload) {
              final rows = asRows(d);
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                for (final c in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        dense: true,
                        title: Text('${c['operation_name']} · ${c['employee_name'] ?? '—'}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text([shortDate(c['date']), '${c['department_name'] ?? ''}', '№${c['job_number'] ?? ''} ${c['job_title'] ?? ''}'].join(' · '), maxLines: 2, overflow: TextOverflow.ellipsis),
                        trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                          Text('${qty(c['qty'])} ${c['unit'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700)),
                          if (toNum(c['amount']) > 0) Text(money(c['amount'], 'UZS'), style: TextStyle(color: C.green, fontSize: 12)),
                        ]),
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Davrda bajarilgan ish yo'q")),
              ]);
            },
          ),
        ),
      ]);
}

// ================================================================ Mehnatga haq
class LaborScreen extends StatefulWidget {
  const LaborScreen({super.key});

  @override
  State<LaborScreen> createState() => _LaborScreenState();
}

class _LaborScreenState extends State<LaborScreen> {
  Period period = Period.of('month');

  @override
  Widget build(BuildContext context) => Column(children: [
        PeriodBar(value: period, keys: const ['week', 'month', 'last_month'], onChanged: (p) => setState(() => period = p)),
        const SizedBox(height: 8),
        Expanded(
          child: Loader<Map<String, dynamic>>(
            key: ValueKey('${period.from}-${period.to}'),
            load: () async => ((await Api.get('/production/labor/', query: period.query)) as Map).cast(),
            builder: (context, d, reload) {
              final rows = ((d['rows'] as List?) ?? []).cast<Map>();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                Card(
                  color: C.surface2,
                  child: ListTile(title: Text(t('Jami ishbay haq')), trailing: Text(money(d['total'], 'UZS'), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16))),
                ),
                const SizedBox(height: 8),
                for (final r in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ExpansionTile(
                        title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        trailing: Text(money(r['amount'], 'UZS'), style: const TextStyle(fontWeight: FontWeight.w700)),
                        children: [
                          for (final o in ((r['operations'] as List?) ?? []).cast<Map>())
                            ListTile(dense: true, title: Text('${o['operation']}'), subtitle: Text(qty(o['qty'])), trailing: Text(money(o['amount'], 'UZS'))),
                        ],
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Davrda ishbay haq yo'q")),
              ]);
            },
          ),
        ),
      ]);
}

// ================================================================ Texjarayonlar
class ProcessesScreen extends StatefulWidget {
  const ProcessesScreen({super.key});

  @override
  State<ProcessesScreen> createState() => _ProcessesScreenState();
}

class _ProcessesScreenState extends State<ProcessesScreen> {
  int stamp = 0;

  Future<void> open([Map<String, dynamic>? p]) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => ProcessFormScreen(item: p)));
    if (ok == true) {
      clearRefCache();
      setState(() => stamp++);
    }
  }

  @override
  Widget build(BuildContext context) {
    final can = Session.I.can('production.processes', 'edit') && !Session.I.readOnly;
    return Scaffold(
      floatingActionButton: Session.I.can('production.processes', 'create') && !Session.I.readOnly
          ? FloatingActionButton.extended(onPressed: () => open(), icon: const Icon(Icons.add), label: Text(t('Texjarayon')))
          : null,
      body: Loader<dynamic>(
        key: ValueKey(stamp),
        load: () => Api.get('/production/processes/'),
        builder: (context, d, reload) {
          final rows = asRows(d);
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
            for (final p in rows)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Card(
                  child: ListTile(
                    onTap: can ? () => open(p) : null,
                    title: Text('${p['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text(((p['stages'] as List?) ?? []).map((s) => '${s['operation_name']}').join(' → ')),
                    trailing: p['is_active'] == false ? Pill(t('faol emas'), color: C.muted) : null,
                  ),
                ),
              ),
            if (rows.isEmpty) EmptyView(text: t("Texjarayon yo'q")),
          ]);
        },
      ),
    );
  }
}

class ProcessFormScreen extends StatefulWidget {
  const ProcessFormScreen({super.key, this.item});

  final Map<String, dynamic>? item;

  @override
  State<ProcessFormScreen> createState() => _ProcessFormScreenState();
}

class _ProcessFormScreenState extends State<ProcessFormScreen> {
  late final name = TextEditingController(text: '${widget.item?['name'] ?? ''}');
  late final desc = TextEditingController(text: '${widget.item?['description'] ?? ''}');
  late bool active = widget.item?['is_active'] != false;
  late final stages = <int>[for (final s in ((widget.item?['stages'] as List?) ?? [])) (s as Map)['operation'] as int];
  List<Map<String, dynamic>> ops = [];
  bool busy = false;

  @override
  void initState() {
    super.initState();
    refRows('/production/operations/', fresh: true).then((l) {
      if (mounted) setState(() => ops = l);
    });
  }

  String opName(int id) => '${ops.where((o) => o['id'] == id).firstOrNull?['name'] ?? '…'}';

  Future<void> save() async {
    setState(() => busy = true);
    final body = {
      'name': name.text.trim(),
      'description': desc.text.trim(),
      'is_active': active,
      'stages': [for (final (i, op) in stages.indexed) {'operation': op, 'position': i}],
    };
    try {
      widget.item == null ? await Api.post('/production/processes/', body) : await Api.patch('/production/processes/${widget.item!['id']}/', body);
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(widget.item == null ? t('Yangi texjarayon') : '${widget.item!['name']}')),
        body: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          TextField(controller: name, decoration: InputDecoration(labelText: '${t('Nomi')} *'), onChanged: (_) => setState(() {})),
          const SizedBox(height: 12),
          TextField(controller: desc, decoration: InputDecoration(labelText: t('Izoh'))),
          SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(t('Faol')), value: active, onChanged: (x) => setState(() => active = x)),
          SectionTitle(t('Bosqichlar ketma-ketligi')),
          ReorderableListView(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            onReorderItem: (a, b) => setState(() => stages.insert(b, stages.removeAt(a))),
            children: [
              for (final (i, op) in stages.indexed)
                Card(
                  key: ValueKey('$i-$op'),
                  margin: const EdgeInsets.only(bottom: 6),
                  child: ListTile(
                    leading: CircleAvatar(radius: 13, backgroundColor: C.tint, child: Text('${i + 1}', style: TextStyle(fontSize: 12, color: C.primary))),
                    title: Text(opName(op)),
                    trailing: IconButton(icon: Icon(Icons.close, color: C.muted), onPressed: () => setState(() => stages.removeAt(i))),
                  ),
                ),
            ],
          ),
          OutlinedButton.icon(
            onPressed: ops.isEmpty
                ? null
                : () async {
                    final x = await pickOne<int>(context, title: t('Bosqich'), items: [
                      for (final o in ops) PickItem(o['id'] as int, '${o['name']}', sub: '${o['department_name'] ?? ''}'),
                    ]);
                    if (x != null) setState(() => stages.add(x));
                  },
            icon: const Icon(Icons.add),
            label: Text(t("Bosqich qo'shish")),
          ),
        ]),
        bottomNavigationBar: SubmitBar(
          label: t('Saqlash'),
          busy: busy,
          missing: name.text.trim().isEmpty ? t('Nomini kiriting') : (stages.isEmpty ? t("Kamida bitta bosqich qo'shing") : null),
          onSubmit: save,
        ),
      );
}

// ================================================================ Texkartalar
class TechcardsScreen extends StatefulWidget {
  const TechcardsScreen({super.key});

  @override
  State<TechcardsScreen> createState() => _TechcardsScreenState();
}

class _TechcardsScreenState extends State<TechcardsScreen> {
  int stamp = 0;
  String q = '';

  Future<void> open([Map<String, dynamic>? c]) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => TechcardFormScreen(item: c)));
    if (ok == true) {
      clearRefCache();
      setState(() => stamp++);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Scaffold(
      floatingActionButton: s.can('production.processes', 'create') && !s.readOnly
          ? FloatingActionButton.extended(onPressed: () => open(), icon: const Icon(Icons.add), label: Text(t('Texkarta')))
          : null,
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: TextField(decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Qidirish'), isDense: true),
              onChanged: (x) => setState(() => q = x.trim().toLowerCase())),
        ),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey(stamp),
            load: () => Api.get('/production/techcards/'),
            builder: (context, d, reload) {
              final rows = asRows(d).where((c) => q.isEmpty || '${c['name']} ${c['product_name']}'.toLowerCase().contains(q)).toList();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
                for (final c in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: () => open(c),
                        title: Text('${c['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text([
                          '${c['product_name'] ?? ''}',
                          '${c['process_name'] ?? ''}',
                          t('{n} ta material', {'n': ((c['materials'] as List?) ?? []).length}),
                          if (c['cost'] != null && Session.I.can('production.cost')) money(c['cost'] is Map ? (c['cost'] as Map)['total'] : c['cost'], '${c['product_currency'] ?? 'UZS'}'),
                        ].where((x) => x.isNotEmpty).join(' · ')),
                        trailing: c['is_active'] == false ? Pill(t('faol emas'), color: C.muted) : null,
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Texkarta yo'q")),
              ]);
            },
          ),
        ),
      ]),
    );
  }
}

class TechcardFormScreen extends StatefulWidget {
  const TechcardFormScreen({super.key, this.item});

  final Map<String, dynamic>? item;

  @override
  State<TechcardFormScreen> createState() => _TechcardFormScreenState();
}

class _TechcardFormScreenState extends State<TechcardFormScreen> {
  late final it = widget.item;
  late final name = TextEditingController(text: '${it?['name'] ?? ''}');
  late final out = TextEditingController(text: it == null ? '1' : _n(toNum(it!['output_qty'])));
  late final note = TextEditingController(text: '${it?['instructions'] ?? ''}');
  late Map<String, dynamic>? product = it?['product'] == null ? null : {'id': it!['product'], 'name': it!['product_name']};
  late int? process = it?['process'] as int?;
  late bool active = it?['is_active'] != false;
  late final mats = <(Map, TextEditingController, int?)>[
    for (final m in ((it?['materials'] as List?) ?? []).cast<Map>()) ({'id': m['material'], 'name': m['material_name'], 'unit_display': m['unit']}, TextEditingController(text: _n(toNum(m['qty']))), m['operation'] as int?),
  ];
  List<Map<String, dynamic>> procs = [];
  bool busy = false, dirty = false;

  bool get canEdit => Session.I.can('production.processes', it == null ? 'create' : 'edit') && !Session.I.readOnly;

  @override
  void initState() {
    super.initState();
    refRows('/production/processes/').then((l) {
      if (mounted) setState(() => procs = l);
    });
  }

  Future<void> save() async {
    setState(() => busy = true);
    final body = {
      'name': name.text.trim(),
      'product': product?['id'],
      'output_qty': parseAmount(out.text).toString(),
      'process': process,
      'instructions': note.text.trim(),
      'is_active': active,
      'materials': [for (final (m, q, op) in mats) {'material': m['id'], 'qty': parseAmount(q.text).toString(), 'operation': op}],
    };
    try {
      it == null ? await Api.post('/production/techcards/', body) : await Api.patch('/production/techcards/${it!['id']}/', body);
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      dirty = false;
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final procStages = ((procs.where((p) => p['id'] == process).firstOrNull?['stages'] as List?) ?? []).cast<Map>();
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(it == null ? t('Yangi texkarta') : '${it!['name']}')),
        body: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          TextField(controller: name, enabled: canEdit, decoration: InputDecoration(labelText: '${t('Nomi')} *'), onChanged: (_) => setState(() => dirty = true)),
          const SizedBox(height: 12),
          PickerField(
            label: '${t('Mahsulot')} *',
            value: product?['name'] as String?,
            icon: Icons.inventory_2_outlined,
            onTap: !canEdit
                ? null
                : () async {
                    final p = await pickProduct(context);
                    if (p != null) setState(() { product = p; dirty = true; if (name.text.isEmpty) name.text = '${p['name']}'; });
                  },
          ),
          const SizedBox(height: 12),
          Row(children: [
            SizedBox(width: 120, child: TextField(controller: out, enabled: canEdit, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt, decoration: InputDecoration(labelText: t('Chiqadigan miqdor')))),
            const SizedBox(width: 10),
            Expanded(
              child: PickerField(
                label: t('Texjarayon'),
                value: procs.where((p) => p['id'] == process).firstOrNull?['name'] as String?,
                onTap: !canEdit
                    ? null
                    : () async {
                        final x = await pickOne<int>(context, title: t('Texjarayon'), selected: process, items: [for (final p in procs) PickItem(p['id'] as int, '${p['name']}')]);
                        if (x != null) setState(() { process = x; dirty = true; });
                      },
              ),
            ),
          ]),
          SectionTitle(t('Materiallar (1 dona mahsulot uchun me\'yor) · {n}', {'n': mats.length})),
          for (final (i, (m, q, op)) in mats.indexed)
            Padding(
              key: ObjectKey(q),
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(12, 8, 4, 8),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(children: [
                      Expanded(child: Text('${m['name']}', style: const TextStyle(fontWeight: FontWeight.w600))),
                      SizedBox(
                        width: 100,
                        child: TextField(controller: q, enabled: canEdit, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                            decoration: InputDecoration(isDense: true, suffixText: '${m['unit_display'] ?? ''}'), onChanged: (_) => dirty = true),
                      ),
                      if (canEdit) IconButton(icon: Icon(Icons.close, color: C.muted), onPressed: () => setState(() { mats.removeAt(i); dirty = true; })),
                    ]),
                    if (procStages.isNotEmpty)
                      Wrap(spacing: 6, children: [
                        for (final st in procStages)
                          ChoiceChip(
                            label: Text('${st['operation_name']}', style: const TextStyle(fontSize: 12)),
                            selected: op == st['operation'],
                            visualDensity: VisualDensity.compact,
                            onSelected: !canEdit ? null : (_) => setState(() { mats[i] = (m, q, op == st['operation'] ? null : st['operation'] as int); dirty = true; }),
                          ),
                      ]),
                  ]),
                ),
              ),
            ),
          if (canEdit)
            OutlinedButton.icon(
              onPressed: () async {
                final p = await pickProduct(context);
                if (p != null) setState(() { mats.add((p, TextEditingController(text: '1'), null)); dirty = true; });
              },
              icon: const Icon(Icons.add),
              label: Text(t("Material qo'shish")),
            ),
          const SizedBox(height: 12),
          TextField(controller: note, enabled: canEdit, minLines: 2, maxLines: 6, decoration: InputDecoration(labelText: t("Ko'rsatma (ishchilar uchun)")), onChanged: (_) => dirty = true),
          SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(t('Faol')), value: active, onChanged: !canEdit ? null : (x) => setState(() { active = x; dirty = true; })),
        ]),
        bottomNavigationBar: !canEdit
            ? null
            : SubmitBar(
                label: t('Saqlash'),
                busy: busy,
                missing: name.text.trim().isEmpty ? t('Nomini kiriting') : (product == null ? t('Mahsulotni tanlang') : null),
                onSubmit: save,
              ),
      ),
    );
  }
}
