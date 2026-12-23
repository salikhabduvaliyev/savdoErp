// Qarzlar: bizga qarz (debitor) va bizning qarz (kreditor) — o'zaro hisob-kitob balansidan, saytdagi bilan bir xil.
// MoySklad kabi: har kontragentga bitta saldo hisobot valyutasida (boshqa valyuta — bugungi kurs). Eng kattasi tepada.
// Kontragentga bosilsa — kartasi: qo'ng'iroq, to'lov yoki akt-sverka.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/report_currency.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'counterparty.dart';

class DebtsScreen extends StatefulWidget {
  const DebtsScreen({super.key});

  @override
  State<DebtsScreen> createState() => _DebtsScreenState();
}

class _DebtsScreenState extends State<DebtsScreen> {
  String side = 'client'; // client — bizga qarz, supplier — bizning qarz
  String search = '';

  Future<Map<String, dynamic>> load() async {
    final res = await Future.wait([
      Api.get(side == 'client' ? '/finance/client-debts/' : '/finance/supplier-debts/', query: {'display': Session.I.display}),
      Api.get('/core/meta/'),
    ]);
    return {...(res[0] as Map).cast<String, dynamic>(), 'rate': toNum((res[1] as Map)['usd_rate'])};
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<String>(
            segments: [ButtonSegment(value: 'client', label: SegText(t('Bizga qarz'))), ButtonSegment(value: 'supplier', label: SegText(t('Bizning qarz')))],
            selected: {side},
            showSelectedIcon: false,
            onSelectionChanged: (x) => setState(() => side = x.first),
          ),
        ),
      ),
      Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: ReportCurrencySwitch(onChanged: () => setState(() {}))),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('$side-${Session.I.display}'),
          load: load,
          builder: (context, d, reload) {
            final rate = (d['rate'] as double) > 0 ? d['rate'] as double : 1.0;
            double weight(Map debt) => debt.entries.fold(0.0, (s, e) => s + toNum(e.value) * (e.key == 'USD' ? rate : 1));
            final all = ((d['rows'] as List?) ?? []).cast<Map>().where((r) => ((r['debt'] as Map?) ?? {}).values.any((v) => toNum(v) != 0)).toList()
              ..sort((a, b) => weight(b['debt'] as Map).compareTo(weight(a['debt'] as Map)));
            final rows = search.isEmpty ? all : all.where((r) => '${r['name']}'.toLowerCase().contains(search.toLowerCase())).toList();
            final total = ((d['total'] as Map?) ?? {}).entries.where((e) => toNum(e.value) != 0).toList();
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              if (total.isNotEmpty)
                Row(children: [
                  for (final (i, e) in total.indexed) ...[
                    if (i > 0) const SizedBox(width: 8),
                    Expanded(
                      child: Tile(
                        label: t('Jami, {c}', {'c': curLabel(e.key as String)}),
                        lines: [short(e.value, e.key as String)],
                        color: side == 'client' ? C.red : C.amber,
                        sub: t('{n} ta', {'n': all.where((r) => toNum((r['debt'] as Map)[e.key]) > 0).length}),
                      ),
                    ),
                  ],
                ]),
              const SizedBox(height: 10),
              TextField(
                decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: side == 'client' ? t('Mijoz nomi') : t('Yetkazuvchi nomi')),
                onChanged: (v) => setState(() => search = v.trim()),
              ),
              const SizedBox(height: 10),
              if (rows.isEmpty)
                EmptyView(text: all.isEmpty ? (side == 'client' ? t("Mijozlarda qarz yo'q") : t("Yetkazuvchilarga qarzimiz yo'q")) : t('Hech narsa topilmadi')),
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      onTap: () => Navigator.push(
                          context, MaterialPageRoute(builder: (_) => CounterpartyScreen(id: (r['client'] ?? r['supplier']) as int, name: '${r['name']}'))),
                      title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                        for (final e in (r['debt'] as Map).entries)
                          if (toNum(e.value) != 0)
                            Text(
                              toNum(e.value) < 0 ? t('avans {s}', {'s': money(toNum(e.value).abs(), e.key as String)}) : money(e.value, e.key as String),
                              style: TextStyle(
                                  fontSize: 15,
                                  fontWeight: FontWeight.w700,
                                  fontFeatures: tabular,
                                  color: toNum(e.value) < 0 ? C.green : (side == 'client' ? C.red : C.text)),
                            ),
                      ]),
                    ),
                  ),
                ),
            ]);
          },
        ),
      ),
    ]);
  }
}
