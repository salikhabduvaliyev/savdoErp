// Ombor qoldig'i: tez qidiruv, qoldiq / rezerv / bo'sh bir qatorda, minimaldan kam — ogohlantirish.
// Kirim, chiqim va inventarizatsiya hujjatlari keyingi bosqichda (hozircha kompyuterda).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class StockScreen extends StatefulWidget {
  const StockScreen({super.key});

  @override
  State<StockScreen> createState() => _StockScreenState();
}

class _StockScreenState extends State<StockScreen> {
  String search = '';
  bool belowMin = false;
  Timer? _debounce;
  int stamp = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
        child: TextField(
          decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Tovar nomi yoki kodi'), isDense: true),
          onChanged: (v) {
            _debounce?.cancel();
            _debounce = Timer(const Duration(milliseconds: 400), () => setState(() {
                  search = v.trim();
                  stamp++;
                }));
          },
        ),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(children: [
          FilterChip(label: Text(t('Minimaldan kam')), selected: belowMin, onSelected: (v) => setState(() {
                belowMin = v;
                stamp++;
              })),
        ]),
      ),
      Expanded(
        child: Loader<List<dynamic>>(
          key: ValueKey(stamp),
          load: () async {
            final r = await Api.get('/warehouse/stock/', query: {'search': search, 'stock': 'nonzero', if (belowMin) 'below_min': 1, 'page_size': 100});
            return (r is Map ? r['results'] : r) as List;
          },
          isEmpty: (l) => l.isEmpty,
          empty: EmptyView(text: search.isEmpty ? t("Omborda qoldiq yo'q") : t('Tovar topilmadi')),
          builder: (context, rows, reload) => ListView.separated(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
            itemCount: rows.length,
            separatorBuilder: (_, __) => const SizedBox(height: 8),
            itemBuilder: (context, i) {
              final r = rows[i] as Map;
              final low = r['state'] == 'low' || r['state'] == 'negative' || (toNum(r['min_qty']) > 0 && toNum(r['qty']) < toNum(r['min_qty']));
              final unit = t('${r['unit']}');
              return Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Row(children: [
                      Expanded(child: Text('${r['material_name']}', style: const TextStyle(fontWeight: FontWeight.w700))),
                      Text('${qty(r['qty'])} $unit', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: low ? C.amber : null, fontFeatures: tabular)),
                    ]),
                    const SizedBox(height: 4),
                    Text(
                      [
                        '${r['warehouse_name']}',
                        if (toNum(r['reserved']) != 0) t('rezerv {n} · bo\'sh {a}', {'n': qty(r['reserved']), 'a': qty(r['available'])}),
                        if (low) t('minimal {n} dan kam', {'n': qty(r['min_qty'])}),
                      ].join(' · '),
                      style: TextStyle(color: low ? C.amber : C.muted, fontSize: 13),
                    ),
                  ]),
                ),
              );
            },
          ),
        ),
      ),
    ]);
  }
}
