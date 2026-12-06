// Davr tanlash: Bugun · Kecha · Hafta · Oy · O'tgan oy · Davr… (o'zi tanlash — kalendardan oraliq).
// Hamma jurnal va hisobotlarda bir xil.
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import 'theme.dart';

class Period {
  const Period(this.key, this.from, this.to);

  final String key; // today | yesterday | week | month | last_month | year | custom
  final String from;
  final String to;

  static Period of(String key) {
    final n = DateTime.now();
    final today = DateTime(n.year, n.month, n.day);
    return switch (key) {
      'yesterday' => Period(key, isoDate(today.subtract(const Duration(days: 1))), isoDate(today.subtract(const Duration(days: 1)))),
      'week' => Period(key, isoDate(today.subtract(Duration(days: today.weekday - 1))), isoDate(today)),
      'month' => Period(key, isoDate(DateTime(n.year, n.month)), isoDate(today)),
      'last_month' => Period(key, isoDate(DateTime(n.year, n.month - 1)), isoDate(DateTime(n.year, n.month, 0))),
      'year' => Period(key, isoDate(DateTime(n.year)), isoDate(today)),
      _ => Period('today', isoDate(today), isoDate(today)),
    };
  }

  String get label => from == to ? date(from) : '${shortDate(from)} — ${date(to)}';
  Map<String, String> get query => {'date_from': from, 'date_to': to};
}

class PeriodBar extends StatelessWidget {
  const PeriodBar({super.key, required this.value, required this.onChanged, this.keys = const ['today', 'yesterday', 'week', 'month', 'last_month'], this.padding = const EdgeInsets.symmetric(horizontal: 16)});

  final Period value;
  final ValueChanged<Period> onChanged;
  final List<String> keys;
  final EdgeInsets padding;

  static String name(String key) => switch (key) {
        'today' => t('Bugun'),
        'yesterday' => t('Kecha'),
        'week' => t('Shu hafta'),
        'month' => t('Shu oy'),
        'last_month' => t("O'tgan oy"),
        'year' => t('Shu yil'),
        _ => t('Davr'),
      };

  Future<void> _custom(BuildContext context) async {
    final r = await showDateRangePicker(
      context: context,
      firstDate: DateTime(2020),
      lastDate: DateTime.now().add(const Duration(days: 366)),
      initialDateRange: DateTimeRange(start: DateTime.parse(value.from), end: DateTime.parse(value.to)),
      helpText: t('Davrni tanlang'),
      saveText: t('Tanlash'),
    );
    if (r != null) onChanged(Period('custom', isoDate(r.start), isoDate(r.end)));
  }

  @override
  Widget build(BuildContext context) => SizedBox(
        height: 42,
        child: ListView(scrollDirection: Axis.horizontal, padding: padding, children: [
          for (final k in keys)
            Padding(
              padding: const EdgeInsets.only(right: 6),
              child: ChoiceChip(label: Text(name(k)), selected: value.key == k, showCheckmark: false, onSelected: (_) => onChanged(Period.of(k))),
            ),
          ChoiceChip(
            avatar: Icon(Icons.date_range, size: 18, color: value.key == 'custom' ? C.primary : C.muted),
            label: Text(value.key == 'custom' ? value.label : t('Davr…')),
            selected: value.key == 'custom',
            showCheckmark: false,
            onSelected: (_) => _custom(context),
          ),
        ]),
      );
}
