// Hisobot valyutasi tanlovi (so'm | USD …) — saytdagi bilan bir xil: balans, qarz, akt-sverka va jamilar bitta valyutada,
// boshqa valyutadagi hujjatlar bugungi kurs bo'yicha o'giriladi. Tanlov telefonda eslab qolinadi, hamma ekranda bir xil.
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import 'widgets.dart';

class ReportCurrencySwitch extends StatelessWidget {
  const ReportCurrencySwitch({super.key, this.onChanged});

  final VoidCallback? onChanged;

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<(List<(String, String)>, String)>(
      future: Future.wait([Refs.currencies(), Refs.baseCurrency()]).then((r) => (r[0] as List<(String, String)>, r[1] as String)),
      builder: (context, snap) {
        if (!snap.hasData || snap.data!.$1.length < 2) return const SizedBox.shrink();
        final (list, base) = snap.data!;
        final cur = Session.I.reportCur != null && list.any((c) => c.$1 == Session.I.reportCur) ? Session.I.reportCur! : base;
        return SegmentedButton<String>(
          segments: [for (final (c, _) in list) ButtonSegment(value: c, label: SegText(curLabel(c)))],
          selected: {cur},
          showSelectedIcon: false,
          style: const ButtonStyle(visualDensity: VisualDensity.compact, tapTargetSize: MaterialTapTargetSize.shrinkWrap),
          onSelectionChanged: (x) async {
            await Session.I.setReportCur(x.first == base ? null : x.first);
            onChanged?.call();
          },
        );
      },
    );
  }
}

/// Izoh: "Barcha summalar so'mda, bugungi kurs bo'yicha"
String reportNote(String? cur) => t("Barcha summalar {c}da, boshqa valyutadagi hujjatlar bugungi kurs bo'yicha", {'c': curLabel(cur)});
