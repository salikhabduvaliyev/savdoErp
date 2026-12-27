// Mening ishlarim — saytdagi bo'lim ekrani (DeptBoard) telefonga moslangan: bitta ustunda kartalar, katta tugmalar.
// Usta faqat o'ziga biriktirilganini ko'radi (backend cheklaydi). Bajarish — pastdan chiqadigan varaq: miqdor, kim bajardi, ishbay haq.
// Bosqichni qismlab bir necha xodim bajaradi: har "Bajarildi" alohida xodimga yoziladi, kartada "Bajarganlar".
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class TasksScreen extends StatefulWidget {
  const TasksScreen({super.key});

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  String? dept; // tanlangan bo'lim (chip)
  int stamp = 0;

  @override
  Widget build(BuildContext context) {
    return Loader<List<dynamic>>(
      cacheKey: 'tasks',
      key: ValueKey(stamp),
      load: () async => (await Api.get('/production/tasks/', query: {'active': 1})) as List<dynamic>,
      isEmpty: (d) => d.isEmpty,
      empty: EmptyView(text: t("Hozircha sizga ish yo'q. Yangi ish kelsa, shu yerda chiqadi.")),
      builder: (context, all, reload) {
        final depts = <String, int>{};
        for (final x in all) {
          depts['${x['department_name']}'] = (depts['${x['department_name']}'] ?? 0) + 1;
        }
        // avval jarayondagi, keyin navbatdagilar
        int rank(dynamic x) => const {'in_progress': 0, 'paused': 1, 'blocked': 2, 'waiting': 3}[x['status']] ?? 4;
        final list = all.where((x) => dept == null || x['department_name'] == dept).toList()..sort((a, b) => rank(a) - rank(b));
        return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
          if (depts.length > 1)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(children: [
                ChoiceChip(label: Text('${t('Hammasi')} ${all.length}'), selected: dept == null, onSelected: (_) => setState(() => dept = null)),
                for (final e in depts.entries)
                  Padding(
                    padding: const EdgeInsets.only(left: 8),
                    child: ChoiceChip(label: Text('${e.key} ${e.value}'), selected: dept == e.key, onSelected: (_) => setState(() => dept = e.key)),
                  ),
              ]),
            ),
          const SizedBox(height: 8),
          for (final x in list) Padding(padding: const EdgeInsets.only(bottom: 10), child: TaskCard(task: x as Map<String, dynamic>, onChanged: () => setState(() => stamp++))),
        ]);
      },
    );
  }
}

class TaskCard extends StatelessWidget {
  const TaskCard({super.key, required this.task, required this.onChanged});

  final Map<String, dynamic> task;
  final VoidCallback onChanged;

  Color get statusColor => switch (task['status']) {
        'in_progress' => C.primary,
        'paused' => C.amber,
        'blocked' => C.red,
        'done' => C.green,
        _ => C.muted,
      };

  @override
  Widget build(BuildContext context) {
    final t0 = task;
    final flow = (t0['flow'] as Map?) ?? {};
    final ready = toNum(flow['ready'] ?? t0['remaining']);
    final unit = t('${t0['unit']}');
    final waitingPrev = flow['prev'] != null && ready <= 0 && toNum(t0['remaining']) > 0;
    final canWork = Session.I.can('production.board', 'edit') && !Session.I.readOnly;
    final mats = (t0['materials'] as List?) ?? [];
    final files = (t0['order_files'] as List?) ?? [];
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${t0['job_title'] ?? '${t('Buyurtma')} №${t0['order_number']}'}', style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                Text([if (t0['job_number'] != null) '№${t0['job_number']}', if (t0['client_name'] != null) t0['client_name']].join(' · '),
                    style: TextStyle(color: C.muted, fontSize: 13)),
              ]),
            ),
            Pill(t('${t0['status_display']}'), color: statusColor),
          ]),
          const SizedBox(height: 8),
          // bosqichlar zanjiri: oldingi (bajargani) → shu bosqich → keyingi. Belgilar o'rniga ikonka — har shriftda chiqadi
          Wrap(spacing: 4, runSpacing: 2, crossAxisAlignment: WrapCrossAlignment.center, children: [
            if (flow['prev'] != null) ...[
              Text('${flow['prev']}', style: TextStyle(color: C.muted, fontSize: 13)),
              Icon(Icons.check, size: 14, color: C.green),
              Text(qty(flow['prev_done']), style: TextStyle(color: C.muted, fontSize: 13)),
              Icon(Icons.arrow_forward, size: 14, color: C.muted),
            ],
            Text('${t0['operation_name']}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)),
            if (flow['next'] != null) ...[
              Icon(Icons.arrow_forward, size: 14, color: C.muted),
              Text('${flow['next']}', style: TextStyle(color: C.muted, fontSize: 13)),
            ],
          ]),
          const SizedBox(height: 10),
          Row(children: [
            _num(t('Reja'), '${qty(t0['plan_qty'])} $unit'),
            _num(t('Bajarildi'), qty(t0['done_qty']), color: C.green),
            _num(t('Hozir mumkin'), qty(ready)),
            _num(t('Muddat'), shortDate(t0['deadline']), color: t0['is_overdue'] == true ? C.red : null),
          ]),
          const SizedBox(height: 8),
          LinearProgressIndicator(value: toNum(t0['progress']).clamp(0, 1).toDouble(), minHeight: 6, borderRadius: BorderRadius.circular(3)),
          // kim qancha bajardi (bosqichni bir necha xodim qismlab bajarishi mumkin)
          if (((t0['done_by'] as List?) ?? []).isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text.rich(TextSpan(children: [
                TextSpan(text: '${t('Bajarganlar')}: ', style: TextStyle(color: C.muted, fontSize: 13)),
                TextSpan(
                  text: [for (final b in (t0['done_by'] as List).cast<Map>()) '${b['name']} — ${qty(b['qty'])} $unit'].join(', '),
                  style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
                ),
              ])),
            ),
          if (mats.isNotEmpty || t0['drawing'] != null || files.isNotEmpty) ...[
            const SizedBox(height: 10),
            Wrap(spacing: 6, runSpacing: 6, children: [
              for (final m in mats) Chip(visualDensity: VisualDensity.compact, label: Text('${m['name']} ${qty(m['qty'])} ${t('${m['unit']}')}', style: const TextStyle(fontSize: 12))),
              if (t0['drawing'] != null) ActionChip(avatar: const Icon(Icons.description_outlined, size: 16), label: Text(t('Chizma')), onPressed: () => _open('${t0['drawing']}')),
              for (final f in files) ActionChip(avatar: const Icon(Icons.attach_file, size: 16), label: Text('${f['name']}'), onPressed: () => _open('${f['url']}')),
            ]),
          ],
          if (t0['status'] == 'blocked' && '${t0['blocked_reason']}'.isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text('${t0['blocked_reason']}', style: TextStyle(color: C.red, fontWeight: FontWeight.w600))),
          if (waitingPrev)
            Padding(padding: const EdgeInsets.only(top: 8), child: Text(t('Oldingi bosqich ({d}) tugatishini kuting', {'d': flow['prev']}), style: TextStyle(color: C.muted))),
          if (canWork) ...[
            const SizedBox(height: 12),
            if (const ['waiting', 'paused', 'blocked'].contains(t0['status']))
              FilledButton.icon(
                onPressed: waitingPrev ? null : () => _act(context, 'start'),
                icon: const Icon(Icons.play_arrow_rounded),
                label: Text(t0['status'] == 'blocked' ? t('Qayta tekshirish') : t0['status'] == 'paused' ? t('Davom ettirish') : t('Boshlash')),
              ),
            if (t0['status'] == 'in_progress')
              FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: C.green),
                onPressed: ready > 0 ? () => _complete(context) : null,
                icon: const Icon(Icons.check_rounded),
                label: Text(t('Bajarildi…')),
              ),
          ],
        ]),
      ),
    );
  }

  Widget _num(String label, String value, {Color? color}) => Expanded(
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(label, style: TextStyle(color: C.muted, fontSize: 11)),
          Text(value, style: TextStyle(fontWeight: FontWeight.w700, color: color, fontFeatures: tabular)),
        ]),
      );

  Future<void> _open(String url) async {
    final u = url.startsWith('http') ? url : '${Api.base}$url';
    await launchUrl(Uri.parse(u), mode: LaunchMode.externalApplication);
  }

  Future<void> _act(BuildContext context, String action, [Map<String, dynamic>? body]) => runOnce('tasks.dart:_act:${task['id']}', () async {
    try {
      final r = await Api.post('/production/tasks/${task['id']}/$action/', body ?? {});
      if (context.mounted) toast(context, '№${task['job_number'] ?? task['order_number']}: ${t('${(r as Map)['status_display']}')}');
    } on ApiError catch (e) {
      if (context.mounted) {
        toast(context, e.status == 409 ? t('Material yetishmaydi — zayavka ishlab chiqarish menejeriga yuborildi') : e.message, error: true);
      }
    }
    onChanged();
  });

  Future<void> _complete(BuildContext context) async {
    final res = await showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => CompleteSheet(task: task),
    );
    if (res == null || !context.mounted) return;
    if (res['pause'] == true) {
      await _act(context, 'pause', {'reason': res['reason']});
    } else {
      await _act(context, 'complete', res);
    }
  }
}

/// Bajarish varag'i: miqdor −/+ (sukut — hozir mumkin bo'lgan hammasi), ijrochi, ishbay haq darhol ko'rinadi.
class CompleteSheet extends StatefulWidget {
  const CompleteSheet({super.key, required this.task});

  final Map<String, dynamic> task;

  @override
  State<CompleteSheet> createState() => _CompleteSheetState();
}

class _CompleteSheetState extends State<CompleteSheet> {
  late double ready;
  late TextEditingController amount;
  List<Map<String, dynamic>> pool = [];
  int? emp;
  bool self = false;

  @override
  void initState() {
    super.initState();
    final flow = (widget.task['flow'] as Map?) ?? {};
    ready = toNum(flow['ready'] ?? widget.task['remaining']);
    amount = TextEditingController(text: qty(ready).replaceAll(' ', ''));
    final me = Session.I.employee;
    final worker = Session.I.scope('production.board') == 'own';
    final assigned = ((widget.task['assigned'] as List?) ?? []).map((x) => {'id': x['id'], 'full_name': x['name']}).toList();
    // ishchi (faqat o'z ishi) har doim o'z nomidan yozadi — server ham shunday qiladi; boshqa xodim tanlanmaydi
    self = worker && me != null;
    if (self) {
      pool = [me!.cast<String, dynamic>()];
      emp = me['id'] as int;
    } else if (assigned.isNotEmpty) {
      pool = assigned.cast<Map<String, dynamic>>();
      if (assigned.length == 1) emp = assigned.first['id'] as int;
    } else {
      Api.get('/hr/employees-lookup/').then((r) {
        if (!mounted) return;
        setState(() {
          pool = (r as List).where((e) => e['active'] != false).map((e) => (e as Map).cast<String, dynamic>()).toList();
          if (me != null && pool.any((e) => e['id'] == me['id'])) emp = me['id'] as int;
        });
      }).catchError((_) {});
    }
    if (widget.task['executor'] != null) emp ??= widget.task['executor'] as int?;
  }

  double get value => double.tryParse(amount.text.replaceAll(',', '.').replaceAll(' ', '')) ?? 0;

  void step(double d) {
    final v = (value + d).clamp(0, ready).toDouble();
    setState(() => amount.text = qty(v).replaceAll(' ', '').replaceAll(',', '.'));
  }

  Future<void> pause() async {
    final c = TextEditingController();
    final r = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(t("To'xtatish sababi")),
        content: TextField(controller: c, autofocus: true, decoration: InputDecoration(hintText: t('Masalan: material kutilmoqda'))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('Bekor qilish'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text.trim()), child: Text(t("To'xtatish"))),
        ],
      ),
    );
    if (r != null && mounted) Navigator.pop(context, {'pause': true, 'reason': r});
  }

  @override
  Widget build(BuildContext context) {
    final tk = widget.task;
    final unit = t('${tk['unit']}');
    final rate = toNum(tk['piece_rate']);
    final v = value;
    final ok = v > 0 && v <= ready + 1e-9 && (pool.length <= 1 || emp != null);
    return Padding(
      padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.of(context).viewInsets.bottom),
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('${tk['job_title'] ?? '№${tk['order_number']}'} · ${tk['operation_name']}', style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
        Text(t('Hozir bajarsa bo\'ladi: {n} {u}', {'n': qty(ready), 'u': unit}), style: TextStyle(color: C.muted)),
        const SizedBox(height: 16),
        Row(children: [
          IconButton.filledTonal(iconSize: 28, onPressed: () => step(-1), icon: const Icon(Icons.remove), tooltip: t('Kamaytirish')),
          Expanded(
            child: TextField(
              controller: amount,
              textAlign: TextAlign.center,
              keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
              style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800),
              decoration: InputDecoration(suffixText: unit, border: InputBorder.none, filled: false),
              onChanged: (_) => setState(() {}),
            ),
          ),
          IconButton.filledTonal(iconSize: 28, onPressed: () => step(1), icon: const Icon(Icons.add), tooltip: t("Ko'paytirish")),
        ]),
        if (v > ready + 1e-9) Text(t('Oldingi bosqichdan faqat {n} keldi', {'n': qty(ready)}), style: TextStyle(color: C.red)),
        const SizedBox(height: 12),
        DropdownButtonFormField<int>(
          key: ValueKey(pool.length), // ijrochilar ro'yxati kelganda qayta quriladi
          initialValue: pool.any((e) => e['id'] == emp) ? emp : null,
          decoration: InputDecoration(labelText: t('Kim bajardi'), helperText: self ? null : t("Bosqichni qismlab bir necha xodim bajarishi mumkin")),
          items: [
            for (final e in pool)
              DropdownMenuItem(value: e['id'] as int, child: Text('${e['full_name']}${e['id'] == Session.I.employee?['id'] ? ' (${t('men')})' : ''}')),
          ],
          onChanged: self || pool.length == 1 ? null : (x) => setState(() => emp = x),
        ),
        if (rate > 0 && v > 0) ...[
          const SizedBox(height: 12),
          Container(
            padding: const EdgeInsets.all(12),
            decoration: BoxDecoration(color: C.greenBg, borderRadius: BorderRadius.circular(10)),
            child: Row(children: [
              Expanded(child: Text(t('Ishbay haq'), style: TextStyle(color: C.green))),
              Text('+${money(rate * v.clamp(0, ready), 'UZS')}', style: TextStyle(color: C.green, fontWeight: FontWeight.w800, fontSize: 16)),
            ]),
          ),
        ],
        const SizedBox(height: 16),
        FilledButton.icon(
          style: FilledButton.styleFrom(backgroundColor: C.green, minimumSize: const Size.fromHeight(56)),
          onPressed: ok ? () => Navigator.pop(context, {'qty': v, if (emp != null) 'employee': emp}) : null,
          icon: const Icon(Icons.check_rounded),
          label: Text(t('Bajarildi {n} {u}', {'n': qty(v), 'u': unit})),
        ),
        const SizedBox(height: 8),
        OutlinedButton.icon(onPressed: pause, icon: const Icon(Icons.pause_rounded), label: Text(t("To'xtatish"))),
      ]),
    );
  }
}
