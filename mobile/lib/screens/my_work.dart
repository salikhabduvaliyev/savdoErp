// Ishbay: shu oy o'zim bajargan ishlar va haqim. Faqat o'z yozuvlari (/api/hr/my-work/). Oklad va KPI — oy yopilganda vedomostda.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class MyWorkScreen extends StatefulWidget {
  const MyWorkScreen({super.key});

  @override
  State<MyWorkScreen> createState() => _MyWorkScreenState();
}

class _MyWorkScreenState extends State<MyWorkScreen> {
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month);

  void shift(int d) => setState(() => month = DateTime(month.year, month.month + d));

  @override
  Widget build(BuildContext context) {
    final isCurrent = month.year == DateTime.now().year && month.month == DateTime.now().month;
    return Column(children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8),
        child: Row(children: [
          IconButton(onPressed: () => shift(-1), icon: const Icon(Icons.chevron_left), tooltip: t('Oldingi oy')),
          Expanded(child: Text('${t(monthsUz[month.month - 1])} ${month.year}', textAlign: TextAlign.center, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700))),
          IconButton(onPressed: isCurrent ? null : () => shift(1), icon: const Icon(Icons.chevron_right), tooltip: t('Keyingi oy')),
        ]),
      ),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey(month),
          load: () async => (await Api.get('/hr/my-work/', query: {'month': isoDate(month)})) as Map<String, dynamic>,
          builder: (context, d, reload) {
            final rows = (d['rows'] as List?) ?? [];
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              Card(
                color: C.navy,
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(isCurrent ? t('Shu oy ishlagan haqingiz') : t('Shu oyda ishlagan haqingiz'), style: const TextStyle(color: Colors.white70)),
                    const SizedBox(height: 4),
                    Text(money(d['total'], 'UZS'), style: const TextStyle(color: Colors.white, fontSize: 28, fontWeight: FontWeight.w800, fontFeatures: tabular)),
                    const SizedBox(height: 4),
                    Text(t('{c} ta yozuv · {d} ish kuni', {'c': d['count'], 'd': d['days']}), style: const TextStyle(color: Colors.white70)),
                  ]),
                ),
              ),
              if (d['employee'] == null)
                EmptyView(text: t("Login xodim kartochkasiga bog'lanmagan — rahbaringizga ayting."))
              else if (rows.isEmpty)
                EmptyView(text: t("Bu oyda bajarilgan ish yo'q."))
              else ...[
                SectionTitle(t('Bajarilgan ishlar')),
                Card(
                  child: Column(children: [
                    for (final (i, r) in rows.indexed) ...[
                      if (i > 0) const Divider(),
                      ListTile(
                        title: Text([if (r['order_number'] != null) '№${r['order_number']}', r['operation_name'] ?? r['note'] ?? ''].join(' · '),
                            style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text('${shortDate(r['date'])} · ${qty(r['qty'])} ${t('${r['unit'] ?? ''}')}'.trim()),
                        trailing: Text(money(r['amount'], 'UZS'), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
                      ),
                    ],
                  ]),
                ),
              ],
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(t('Oklad va KPI oy yopilganda vedomostda qo\'shiladi.'), style: const TextStyle(color: C.muted, fontSize: 12)),
              ),
            ]);
          },
        ),
      ),
    ]);
  }
}
