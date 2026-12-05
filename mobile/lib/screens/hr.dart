// Xodimlar: tabel (oy bo'yicha ishlagan kunlar) va oylik vedomost. Ma'lumot — saytdagi vedomost (/api/hr/payroll/).
// Tabelda kiritilmagan kun ish kalendaridan olinadi; o'zgartirilsa — qo'lda kiritilgan bo'ladi ("avtomatik"ka qaytarish mumkin).
// Yopilgan oy o'zgarmaydi (server rad etadi). "Oyni yopish" — tekshiruvlar ko'rsatilib, tasdiq so'raladi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

DateTime _thisMonth() => DateTime(DateTime.now().year, DateTime.now().month);

Future<Map<String, dynamic>> _payroll(DateTime month) async => ((await Api.get('/hr/payroll/', query: {'month': isoDate(month)})) as Map).cast<String, dynamic>();

/// Tabel: xodim · ishlagan kun / norma. Bosilsa — kunlarni o'zgartirish.
class TimesheetScreen extends StatefulWidget {
  const TimesheetScreen({super.key});

  @override
  State<TimesheetScreen> createState() => _TimesheetScreenState();
}

class _TimesheetScreenState extends State<TimesheetScreen> {
  DateTime month = _thisMonth();
  int stamp = 0;
  String? dept;

  Future<void> edit(Map r) async {
    final ctl = TextEditingController(text: '${r['days']}');
    final norm = toNum(r['norm']).round();
    final res = await showModalBottomSheet<int>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(builder: (ctx, set) {
        final v = int.tryParse(ctl.text) ?? 0;
        void step(int d) => set(() => ctl.text = '${(v + d).clamp(0, 31)}');
        return Padding(
          padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('${r['name']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            Text(t('{m} · norma {n} kun', {'m': '${t(monthsUz[month.month - 1])} ${month.year}', 'n': norm}), style: const TextStyle(color: C.muted)),
            const SizedBox(height: 14),
            Row(children: [
              IconButton.filledTonal(onPressed: () => step(-1), icon: const Icon(Icons.remove)),
              const SizedBox(width: 10),
              Expanded(
                child: TextField(
                  controller: ctl,
                  autofocus: true,
                  textAlign: TextAlign.center,
                  keyboardType: TextInputType.number,
                  style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w800, fontFeatures: tabular),
                  decoration: InputDecoration(labelText: t('Ishlagan kunlar'), suffixText: '/ $norm'),
                  onChanged: (_) => set(() {}),
                ),
              ),
              const SizedBox(width: 10),
              IconButton.filledTonal(onPressed: () => step(1), icon: const Icon(Icons.add)),
            ]),
            const SizedBox(height: 10),
            Wrap(spacing: 8, children: [
              ActionChip(label: Text(t("To'liq ({n})", {'n': norm})), onPressed: () => set(() => ctl.text = '$norm')),
              if (r['timesheet'] != null) ActionChip(label: Text(t('Avtomatik (ish kalendari)')), onPressed: () => Navigator.pop(ctx, -1)),
            ]),
            const SizedBox(height: 14),
            FilledButton(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
              onPressed: v > 31 ? null : () => Navigator.pop(ctx, v),
              child: Text(t('Saqlash')),
            ),
          ]),
        );
      }),
    );
    if (res == null || !mounted) return;
    try {
      if (res == -1) {
        await Api.delete('/hr/timesheets/${r['timesheet']}/');
      } else if (r['timesheet'] != null) {
        await Api.patch('/hr/timesheets/${r['timesheet']}/', {'days_worked': res});
      } else {
        await Api.post('/hr/timesheets/', {'employee': r['employee'], 'month': isoDate(month), 'days_worked': res});
      }
      if (mounted) {
        toast(context, t('{n}: tabel saqlandi', {'n': r['name']}));
        setState(() => stamp++);
      }
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final canEdit = Session.I.can('hr.timesheet', 'edit') && !Session.I.readOnly;
    return Column(children: [
      MonthBar(month: month, onChanged: (m) => setState(() => month = m)),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('$month-$stamp'),
          load: () => _payroll(month),
          builder: (context, d, reload) {
            final all = ((d['rows'] as List?) ?? []).cast<Map>().where((r) => r['is_active'] != false).toList();
            final depts = {for (final r in all) '${r['department'] ?? ''}'}.toList()..sort();
            final rows = dept == null ? all : all.where((r) => '${r['department'] ?? ''}' == dept).toList();
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              if (depts.length > 1)
                SizedBox(
                  height: 44,
                  child: ListView(scrollDirection: Axis.horizontal, children: [
                    Padding(padding: const EdgeInsets.only(right: 6), child: ChoiceChip(label: Text(t('Hammasi')), selected: dept == null, onSelected: (_) => setState(() => dept = null))),
                    for (final x in depts)
                      Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: ChoiceChip(label: Text(x.isEmpty ? t("Bo'limsiz") : x), selected: dept == x, onSelected: (_) => setState(() => dept = x)),
                      ),
                  ]),
                ),
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Text(
                  canEdit ? t("Xodimga bosing — kunlarni o'zgartiring. Kiritilmagani ish kalendaridan olinadi.") : t('Kiritilmagan kunlar ish kalendaridan olinadi.'),
                  style: const TextStyle(color: C.muted, fontSize: 12),
                ),
              ),
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      onTap: canEdit ? () => edit(r) : null,
                      title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text([if ((r['department'] ?? '') != '') r['department'], r['timesheet'] == null ? t('avtomatik') : t("qo'lda")].join(' · ')),
                      trailing: Text(t('{d} / {n}', {'d': r['days'], 'n': r['norm']}),
                          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, fontFeatures: tabular,
                              color: toNum(r['days']) < toNum(r['norm']) ? C.amber : C.text)),
                    ),
                  ),
                ),
              if (rows.isEmpty) EmptyView(text: t("Xodimlar yo'q")),
            ]);
          },
        ),
      ),
    ]);
  }
}

/// Oylik vedomost: jami to'lanadi, tarkibi va xodimlar. Xodimga bosilsa — oklad, ishbay, KPI, avans va ushlanmalar.
class PayrollScreen extends StatefulWidget {
  const PayrollScreen({super.key});

  @override
  State<PayrollScreen> createState() => _PayrollScreenState();
}

class _PayrollScreenState extends State<PayrollScreen> {
  // odatda o'tgan oy ko'riladi (joriy oy hali tugamagan)
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month - 1);
  int stamp = 0;

  Future<Map<String, dynamic>> load() async {
    final s = Session.I;
    final res = await Future.wait([
      _payroll(month),
      if (s.can('hr.close')) Api.get('/hr/month-close/', query: {'month': isoDate(month)}),
    ]);
    return {...res[0] as Map<String, dynamic>, if (res.length > 1) 'close': res[1]};
  }

  Future<void> close(Map c) async {
    final checks = ((c['checks'] as List?) ?? []).cast<Map>();
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(t('{m} oyini yopasizmi?', {'m': '${t(monthsUz[month.month - 1])} ${month.year}'})),
        content: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(t("Yopilgan oyning tabeli, ishbayi va KPI'si o'zgarmaydi. Qayta ochishni faqat ega yoki Direktor qila oladi.")),
            for (final ch in checks) ...[
              const SizedBox(height: 10),
              Text(t('${ch['title']}'), style: TextStyle(fontWeight: FontWeight.w700, color: ch['level'] == 'error' ? C.red : (ch['level'] == 'warn' ? C.amber : C.muted))),
              for (final it in ((ch['items'] as List?) ?? []).take(6)) Text('· $it', style: const TextStyle(fontSize: 13)),
              if (((ch['items'] as List?) ?? []).length > 6) Text(t('va yana {n} ta', {'n': (ch['items'] as List).length - 6}), style: const TextStyle(fontSize: 13, color: C.muted)),
            ],
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Bekor qilish'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('Oyni yopish'))),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await Api.post('/hr/month-close/action/', {'month': isoDate(month), 'action': 'close'});
      if (mounted) {
        toast(context, t('{m} yopildi', {'m': '${t(monthsUz[month.month - 1])} ${month.year}'}));
        setState(() => stamp++);
      }
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  void details(Map r, String cur) {
    final rows = [
      (t('Oklad'), r['salary']),
      (t('Ishbay'), r['piece']),
      if (toNum(r['bonus']) != 0) (t('KPI va bonus'), r['bonus']),
      (t('Hisoblangan'), r['accrued']),
      if (toNum(r['advance']) != 0) (t('Avans'), '-${r['advance']}'),
      if (toNum(r['deduction']) != 0) (t('Ushlanma'), '-${r['deduction']}'),
      if (toNum(r['paid']) != 0) (t("To'langan"), '-${r['paid']}'),
    ];
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text('${r['name']}', style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            Text([if ((r['department'] ?? '') != '') r['department'], t('${r['pay_system_display']}'), t('{d} / {n} kun', {'d': r['days'], 'n': r['norm']})].join(' · '),
                style: const TextStyle(color: C.muted)),
            const SizedBox(height: 10),
            for (final (l, v) in rows)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 4),
                child: Row(children: [Expanded(child: Text(l)), Text(money(v, cur), style: const TextStyle(fontWeight: FontWeight.w600, fontFeatures: tabular))]),
              ),
            const Divider(height: 20),
            Row(children: [
              Expanded(child: Text(t("To'lanadi"), style: const TextStyle(fontWeight: FontWeight.w700))),
              Text(money(r['net'], cur), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, fontFeatures: tabular)),
            ]),
          ]),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      MonthBar(month: month, onChanged: (m) => setState(() => month = m)),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('$month-$stamp'),
          load: load,
          builder: (context, d, reload) {
            final cur = d['currency'] as String? ?? 'UZS';
            final tot = (d['totals'] as Map?) ?? {};
            final rows = ((d['rows'] as List?) ?? []).cast<Map>().where((r) => toNum(r['net']) != 0 || toNum(r['accrued']) != 0).toList()
              ..sort((a, b) => toNum(b['net']).compareTo(toNum(a['net'])));
            final c = d['close'] as Map?;
            final closed = c?['state'] is Map && c!['state']['closed'] == true;
            final canClose = c != null && c['can_close'] == true && !closed && Session.I.can('hr.close', 'edit') && !Session.I.readOnly;
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              Card(
                color: C.navy,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(children: [
                      Expanded(child: Text(t('{n} xodim', {'n': d['employees']}), style: const TextStyle(color: Colors.white70))),
                      if (c != null) Pill(closed ? t('Yopilgan') : t('Ochiq'), color: closed ? const Color(0xFF7CE0A9) : const Color(0xFFFFD27A)),
                    ]),
                    const SizedBox(height: 4),
                    Text(t('Jami to\'lanadi'), style: const TextStyle(color: Colors.white70)),
                    Text(money(tot['net'], cur), style: const TextStyle(color: Colors.white, fontSize: 26, fontWeight: FontWeight.w800, fontFeatures: tabular)),
                    const SizedBox(height: 4),
                    Text(
                      [
                        t('oklad {s}', {'s': short(tot['salary'], cur)}),
                        t('ishbay {s}', {'s': short(tot['piece'], cur)}),
                        if (toNum(tot['bonus']) != 0) t('KPI {s}', {'s': short(tot['bonus'], cur)}),
                      ].join(' · '),
                      style: const TextStyle(color: Colors.white70, fontSize: 13),
                    ),
                  ]),
                ),
              ),
              const SizedBox(height: 8),
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      onTap: () => details(r, cur),
                      title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text([if ((r['department'] ?? '') != '') r['department'], t('${r['pay_system_display']}')].join(' · ')),
                      trailing: Text(money(r['net'], cur), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700, fontFeatures: tabular)),
                    ),
                  ),
                ),
              if (rows.isEmpty) EmptyView(text: t("Bu oyda hisoblangan oylik yo'q")),
              if (canClose) ...[
                const SizedBox(height: 10),
                FilledButton.icon(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
                  onPressed: () => close(c),
                  icon: const Icon(Icons.lock_outline),
                  label: Text(t('Oyni yopish')),
                ),
              ] else if (c != null && !closed && c['why'] != null) ...[
                const SizedBox(height: 10),
                Text(t('${c['why']}'), textAlign: TextAlign.center, style: const TextStyle(color: C.muted, fontSize: 12)),
              ],
            ]);
          },
        ),
      ),
    ]);
  }
}
