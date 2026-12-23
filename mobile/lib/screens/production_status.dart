// Ishlab chiqarish holati (saytdagi status taxtasi): har bosqich (bo'lim) — bitta karta: jarayonda / navbatda / to'xtatilgan.
// Material yo'qligidan to'xtagan topshiriq bo'lsa — karta qizil. Kartaga bosilsa — shu bosqichdagi topshiriqlar va ularning bajarilishi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class ProductionStatusScreen extends StatefulWidget {
  const ProductionStatusScreen({super.key});

  @override
  State<ProductionStatusScreen> createState() => _ProductionStatusScreenState();
}

class _ProductionStatusScreenState extends State<ProductionStatusScreen> {
  String tab = 'stages'; // stages | late

  @override
  Widget build(BuildContext context) {
    return Loader<Map<String, dynamic>>(
      cacheKey: 'production_status',
      load: () async => ((await Api.get('/production/status/')) as Map).cast<String, dynamic>(),
      builder: (context, d, reload) {
        final deps = ((d['departments'] as List?) ?? []).cast<Map>();
        final jobs = ((d['jobs'] as List?) ?? []).cast<Map>();
        final today = isoDate(DateTime.now());
        final late = jobs.where((j) => j['plan_end'] != null && '${j['plan_end']}'.compareTo(today) < 0 && j['status'] != 'done').toList();
        final stages = [
          for (final dep in deps)
            (
              dep: dep,
              cells: [for (final j in jobs) if ((j['cells'] as Map)['${dep['id']}'] != null) (job: j, cell: (j['cells'] as Map)['${dep['id']}'] as Map)],
            ),
        ].where((s) => s.cells.isNotEmpty).toList();
        return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
          SizedBox(
            width: double.infinity,
            child: SegmentedButton<String>(
              segments: [
                ButtonSegment(value: 'stages', label: SegText(t('Bosqichlar'))),
                ButtonSegment(value: 'late', label: SegText(late.isEmpty ? t('Kechikkan') : t('Kechikkan {n}', {'n': late.length}))),
              ],
              selected: {tab},
              showSelectedIcon: false,
              onSelectionChanged: (x) => setState(() => tab = x.first),
            ),
          ),
          const SizedBox(height: 12),
          if (tab == 'stages') ...[
            if (stages.isEmpty) EmptyView(text: t("Faol topshiriq yo'q")),
            for (final s in stages) _StageCard(name: '${s.dep['name']}', cells: s.cells),
          ] else ...[
            if (late.isEmpty) EmptyView(text: t("Kechikkan topshiriq yo'q")),
            for (final j in late) _JobRow(job: j, late: true),
          ],
        ]);
      },
    );
  }
}

typedef _Cell = ({Map job, Map cell});

class _StageCard extends StatelessWidget {
  const _StageCard({required this.name, required this.cells});

  final String name;
  final List<_Cell> cells;

  @override
  Widget build(BuildContext context) {
    int n(String s) => cells.where((c) => c.cell['done'] == s).length;
    final active = n('active'), waiting = n('waiting'), blocked = n('blocked');
    final open = cells.where((c) => c.cell['done'] != 'done').toList();
    final problem = blocked > 0;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: problem ? C.red : C.border, width: problem ? 1.5 : 1)),
        child: InkWell(
          onTap: () => Navigator.push(context, MaterialPageRoute(
            builder: (_) => Scaffold(
              appBar: AppBar(title: Text(name)),
              body: ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                for (final c in open) _JobRow(job: c.job, cell: c.cell),
                if (open.isEmpty) EmptyView(text: t("Bu bosqichda ochiq topshiriq yo'q")),
              ]),
            ),
          )),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Expanded(child: Text(name, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700))),
                Text(t('{n} ta', {'n': open.length}), style: const TextStyle(fontWeight: FontWeight.w700)),
                Icon(Icons.chevron_right, color: C.muted),
              ]),
              const SizedBox(height: 4),
              Text(
                [
                  if (active > 0) t('{n} jarayonda', {'n': active}),
                  if (waiting > 0) t('{n} navbatda', {'n': waiting}),
                  if (blocked > 0) t("{n} to'xtatilgan", {'n': blocked}),
                  if (open.isEmpty) t('hammasi bajarildi'),
                ].join(' · '),
                style: TextStyle(color: problem ? C.red : C.muted, fontWeight: problem ? FontWeight.w600 : FontWeight.w400),
              ),
              if (problem)
                for (final c in cells.where((c) => c.cell['done'] == 'blocked').take(3))
                  Text('№${c.job['number']} · ${c.job['title']}', style: TextStyle(color: C.red, fontSize: 13), maxLines: 1, overflow: TextOverflow.ellipsis),
            ]),
          ),
        ),
      ),
    );
  }
}

class _JobRow extends StatelessWidget {
  const _JobRow({required this.job, this.cell, this.late = false});

  final Map job;
  final Map? cell; // bosqichdagi holat (bosqich ichidan ochilganda)
  final bool late;

  @override
  Widget build(BuildContext context) {
    final progress = toNum(cell?['progress'] ?? job['progress']).clamp(0.0, 1.0);
    final state = cell?['done'] as String?;
    final (label, color) = switch (state) {
      'active' => (t('jarayonda'), C.primary),
      'blocked' => (t("to'xtatilgan"), C.red),
      'waiting' => (t('navbatda'), C.muted),
      _ => (t('${job['status_display'] ?? ''}'), C.muted),
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text('№${job['number']} · ${job['title']}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 2, overflow: TextOverflow.ellipsis)),
              Pill(label, color: color),
            ]),
            const SizedBox(height: 8),
            ClipRRect(borderRadius: BorderRadius.circular(99), child: LinearProgressIndicator(value: progress, minHeight: 6, backgroundColor: C.track)),
            const SizedBox(height: 6),
            Text(
              [
                t('{p}% bajarildi', {'p': (progress * 100).round()}),
                if (job['plan_end'] != null) late ? t('muddat {d} — kechikdi', {'d': shortDate(job['plan_end'])}) : t('muddat {d}', {'d': shortDate(job['plan_end'])}),
              ].join(' · '),
              style: TextStyle(color: late ? C.red : C.muted, fontSize: 12),
            ),
          ]),
        ),
      ),
    );
  }
}
