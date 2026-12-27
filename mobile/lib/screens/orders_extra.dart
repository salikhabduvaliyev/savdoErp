// Buyurtmalar: kalendar va foyda (saytdagi OrderCalendar va OrdersProfit).
//  · Kalendar — hafta kunlari bo'yicha: ishlab chiqarish kuni yoki topshirish muddati; kun yuklamasi (sig'imdan %);
//    kartani bosib turib "Sanani ko'chirish" (holat huquqi emas, buyurtmani tahrirlash huquqi bilan).
//  · Foyda — davr bo'yicha sotilgan va kutilayotgan buyurtmalar: summa, tannarx, foyda, rentabellik (faqat foyda huquqi bilan).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/period.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'order_detail.dart';

class OrdersCalendar extends StatefulWidget {
  const OrdersCalendar({super.key, this.search = ''});

  final String search;

  @override
  State<OrdersCalendar> createState() => _OrdersCalendarState();
}

class _OrdersCalendarState extends State<OrdersCalendar> {
  late DateTime start = _monday(DateTime.now());
  String by = 'production'; // production | plan
  int stamp = 0;

  static DateTime _monday(DateTime d) => DateTime(d.year, d.month, d.day).subtract(Duration(days: d.weekday - 1));

  Future<void> move(Map o) => runOnce('orders_extra.dart:move:${o['id']}', () async {
    final cur = DateTime.tryParse('${o[by == 'plan' ? 'plan_date' : 'production_date'] ?? ''}') ?? DateTime.now();
    final d = await showDatePicker(context: context, initialDate: cur, firstDate: DateTime(2020), lastDate: DateTime.now().add(const Duration(days: 730)),
        helpText: by == 'plan' ? t('Topshirish muddati') : t('Ishlab chiqarish kuni'));
    if (d == null) return;
    try {
      await Api.post('/orders/${o['id']}/move/', by == 'plan' ? {'plan_date': isoDate(d)} : {'production_date': isoDate(d)});
      if (!mounted) return;
      toast(context, t('№{n} → {d}', {'n': o['number'], 'd': date(isoDate(d))}));
      setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  @override
  Widget build(BuildContext context) {
    final end = start.add(const Duration(days: 6));
    final canMove = Session.I.can('orders', 'edit') && !Session.I.readOnly;
    return Column(children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8),
        child: Row(children: [
          IconButton(onPressed: () => setState(() => start = start.subtract(const Duration(days: 7))), icon: const Icon(Icons.chevron_left), tooltip: t('Oldingi hafta')),
          Expanded(
            child: InkWell(
              onTap: () => setState(() => start = _monday(DateTime.now())),
              child: Text('${shortDate(isoDate(start))} — ${date(isoDate(end))}', textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700)),
            ),
          ),
          IconButton(onPressed: () => setState(() => start = start.add(const Duration(days: 7))), icon: const Icon(Icons.chevron_right), tooltip: t('Keyingi hafta')),
        ]),
      ),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 6),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<String>(
            segments: [ButtonSegment(value: 'production', label: SegText(t('Ishlab chiqarish kuni'))), ButtonSegment(value: 'plan', label: SegText(t('Topshirish muddati')))],
            selected: {by},
            showSelectedIcon: false,
            onSelectionChanged: (x) => setState(() => by = x.first),
          ),
        ),
      ),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('${isoDate(start)}-$by-$stamp-${widget.search}'),
          load: () async => ((await Api.get('/orders/calendar/', query: {'start': isoDate(start), 'days': 7, 'by': by, if (widget.search.isNotEmpty) 'search': widget.search})) as Map).cast(),
          builder: (context, d, reload) {
            final days = ((d['days'] as List?) ?? []).cast<Map>();
            final un = ((d['unscheduled'] as List?) ?? []).cast<Map>();
            final today = isoDate(DateTime.now());
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              for (final day in days) ...[
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 12, 4, 6),
                  child: Row(children: [
                    Expanded(
                      child: Text(_dayLabel('${day['date']}'),
                          style: TextStyle(fontWeight: FontWeight.w700, color: day['date'] == today ? C.primary : C.text)),
                    ),
                    if (toNum(day['load_pct']) > 0)
                      Text(t('yuklama {p}%', {'p': toNum(day['load_pct']).round()}),
                          style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: day['overload'] == true ? C.red : C.muted)),
                  ]),
                ),
                for (final o in (day['cards'] as List).cast<Map>()) _card(o, canMove),
                if ((day['cards'] as List).isEmpty) Padding(padding: const EdgeInsets.fromLTRB(4, 0, 4, 4), child: Text('—', style: TextStyle(color: C.muted))),
              ],
              if (un.isNotEmpty) ...[
                SectionTitle(t('Ishlab chiqarish kuni belgilanmagan · {n}', {'n': un.length})),
                for (final o in un) _card(o, canMove),
              ],
            ]);
          },
        ),
      ),
    ]);
  }

  String _dayLabel(String iso) {
    final d = DateTime.parse(iso);
    const names = ['Dushanba', 'Seshanba', 'Chorshanba', 'Payshanba', 'Juma', 'Shanba', 'Yakshanba'];
    return '${t(names[d.weekday - 1])}, ${d.day} ${t(monthsUz[d.month - 1]).toLowerCase()}';
  }

  Widget _card(Map o, bool canMove) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Card(
          child: ListTile(
            dense: true,
            onTap: () async {
              await Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: o['id'] as int)));
              setState(() => stamp++);
            },
            onLongPress: canMove ? () => move(o) : null,
            title: Text('№${o['number']} · ${o['client_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: Text([
              t('${o['status_display']}'),
              if (toNum(o['volume']) > 0) '${qty(o['volume'])} m²',
              if (by == 'production' && o['plan_date'] != null) t('muddat {d}', {'d': shortDate(o['plan_date'])}),
            ].join(' · ')),
            trailing: canMove ? IconButton(tooltip: t("Sanani ko'chirish"), onPressed: () => move(o), icon: const Icon(Icons.event_repeat_outlined)) : null,
          ),
        ),
      );
}

// ================================================================ Buyurtmalar foydasi
class OrdersProfitScreen extends StatefulWidget {
  const OrdersProfitScreen({super.key});

  @override
  State<OrdersProfitScreen> createState() => _OrdersProfitScreenState();
}

class _OrdersProfitScreenState extends State<OrdersProfitScreen> {
  Period period = Period.of('month');
  String state = 'all';
  bool losses = false;
  String? currency;

  @override
  void initState() {
    super.initState();
    Refs.baseCurrency().then((c) {
      if (mounted) setState(() => currency = c);
    }, onError: (_) {
      if (mounted) setState(() => currency = 'UZS');
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<String>(
            segments: [
              ButtonSegment(value: 'all', label: SegText(t('Hammasi'))),
              ButtonSegment(value: 'sold', label: SegText(t('Sotilgan'))),
              ButtonSegment(value: 'open', label: SegText(t('Kutilayotgan'))),
            ],
            selected: {state},
            showSelectedIcon: false,
            onSelectionChanged: (x) => setState(() => state = x.first),
          ),
        ),
      ),
      CheckboxListTile(
        dense: true,
        value: losses,
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(t('Faqat zarardagilar')),
        onChanged: (v) => setState(() => losses = v ?? false),
      ),
      Expanded(
        child: currency == null
            ? const Center(child: CircularProgressIndicator())
            : Loader<Map<String, dynamic>>(
                key: ValueKey('${period.from}-${period.to}-$state-$losses-$currency'),
                load: () async => ((await Api.get('/orders/profit/', query: {...period.query, 'state': state, if (losses) 'losses': 1, 'currency': currency})) as Map).cast(),
                builder: (context, d, reload) {
                  final c = '${d['currency'] ?? currency}';
                  final rows = ((d['rows'] as List?) ?? []).cast<Map>();
                  final tot = (((d['totals'] as Map?) ?? {})[state] as Map?) ?? {};
                  return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                    for (final w in ((d['warnings'] as List?) ?? []).take(3))
                      Card(color: C.amberBg, child: Padding(padding: const EdgeInsets.all(10), child: Text('$w', style: TextStyle(color: C.amber, fontSize: 12)))),
                    Row(children: [
                      Expanded(child: Tile(label: t('Summa'), lines: [short(tot['amount'], c)], sub: t('{n} ta buyurtma', {'n': tot['count'] ?? 0}))),
                      const SizedBox(width: 8),
                      Expanded(child: Tile(label: t('Tannarx'), lines: [short(tot['cost'], c)])),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Tile(label: t('Foyda'), lines: [short(tot['profit'], c)], color: toNum(tot['profit']) < 0 ? C.red : C.green, sub: '${tot['margin_pct'] ?? '—'}%'),
                      ),
                    ]),
                    const SizedBox(height: 10),
                    for (final r in rows)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Card(
                          child: ListTile(
                            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: r['id'] as int))),
                            title: Text('№${r['number']} · ${r['client']}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 1, overflow: TextOverflow.ellipsis),
                            subtitle: Text([
                              shortDate(r['date']),
                              r['sold'] == true ? t('sotilgan') : t('kutilayotgan'),
                              '${t('summa')} ${short(r['amount'], c)}',
                              '${t('tannarx')} ${short(r['cost'], c)}',
                            ].join(' · ')),
                            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                              Text(short(r['profit'], c), style: TextStyle(fontWeight: FontWeight.w800, color: toNum(r['profit']) < 0 ? C.red : C.green)),
                              if (r['margin_pct'] != null) Text('${r['margin_pct']}%', style: TextStyle(color: C.muted, fontSize: 12)),
                            ]),
                          ),
                        ),
                      ),
                    if (rows.isEmpty) EmptyView(text: t("Davrda buyurtma yo'q")),
                  ]);
                },
              ),
      ),
    ]);
  }
}

// ================================================================ Savdo foydaliligi
/// Sotuvlar foydaliligi (saytdagi Savdo → Foydalilik): tovar, mijoz yoki sotuvchi bo'yicha; qaytarishlar ayiriladi.
class SalesProfitScreen extends StatefulWidget {
  const SalesProfitScreen({super.key});

  @override
  State<SalesProfitScreen> createState() => _SalesProfitScreenState();
}

class _SalesProfitScreenState extends State<SalesProfitScreen> {
  Period period = Period.of('month');
  String by = 'product';
  String? currency;

  @override
  void initState() {
    super.initState();
    Refs.baseCurrency().then((c) {
      if (mounted) setState(() => currency = c);
    }, onError: (_) {
      if (mounted) setState(() => currency = 'UZS');
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['week', 'month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
        child: SizedBox(
          width: double.infinity,
          child: SegmentedButton<String>(
            segments: [
              ButtonSegment(value: 'product', label: SegText(t('Tovarlar'))),
              ButtonSegment(value: 'client', label: SegText(t('Mijozlar'))),
              ButtonSegment(value: 'seller', label: SegText(t('Sotuvchilar'))),
            ],
            selected: {by},
            showSelectedIcon: false,
            onSelectionChanged: (x) => setState(() => by = x.first),
          ),
        ),
      ),
      Expanded(
        child: currency == null
            ? const Center(child: CircularProgressIndicator())
            : Loader<Map<String, dynamic>>(
                key: ValueKey('${period.from}-${period.to}-$by-$currency'),
                load: () async => ((await Api.get('/sales/profitability/', query: {...period.query, 'by': by, 'currency': currency})) as Map).cast(),
                builder: (context, d, reload) {
                  final c = '${d['currency'] ?? currency}';
                  final rows = ((d['rows'] as List?) ?? []).cast<Map>().toList()..sort((a, b) => toNum(b['profit']).compareTo(toNum(a['profit'])));
                  final tt = (d['totals'] as Map?) ?? {};
                  final noCost = ((d['no_cost'] as List?) ?? []).map((e) => '$e').toList();
                  return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                    Row(children: [
                      Expanded(child: Tile(label: t('Sotuv summasi'), lines: [short(tt['revenue'], c)])),
                      const SizedBox(width: 8),
                      Expanded(child: Tile(label: t('Tannarx'), lines: [short(toNum(tt['cost']) - toNum(tt['ret_cost']), c)])),
                      const SizedBox(width: 8),
                      Expanded(child: Tile(label: t('Foyda'), lines: [short(tt['profit'], c)], color: toNum(tt['profit']) < 0 ? C.red : C.green, sub: '${tt['margin_pct'] ?? '—'}%')),
                    ]),
                    if (toNum(tt['ret_amount']) != 0)
                      Padding(padding: const EdgeInsets.only(top: 6), child: Text(t('Qaytarishlar: {s}', {'s': money(tt['ret_amount'], c)}), style: TextStyle(color: C.muted))),
                    if (noCost.isNotEmpty)
                      Card(
                        color: C.amberBg,
                        child: Padding(
                          padding: const EdgeInsets.all(10),
                          child: Text('${t('Tannarxi kiritilmagan (0 deb olindi)')}: ${noCost.take(5).join(', ')}${noCost.length > 5 ? '…' : ''}',
                              style: TextStyle(color: C.amber, fontSize: 12)),
                        ),
                      ),
                    const SizedBox(height: 10),
                    for (final r in rows)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: Card(
                          child: ListTile(
                            title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 1, overflow: TextOverflow.ellipsis),
                            subtitle: Text([
                              if (by == 'product' && r['qty'] != null) '${qty(r['qty'])} ${t('${r['unit'] ?? ''}')}',
                              t('{n} ta hujjat', {'n': r['docs']}),
                              '${t('tushum')} ${short(r['revenue'], c)}',
                              if (toNum(r['ret_amount']) != 0) '${t('qaytarish')} ${short(r['ret_amount'], c)}',
                            ].join(' · ')),
                            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                              Text(short(r['profit'], c), style: TextStyle(fontWeight: FontWeight.w800, color: toNum(r['profit']) < 0 ? C.red : C.green)),
                              if (r['margin_pct'] != null) Text('${r['margin_pct']}%', style: TextStyle(color: C.muted, fontSize: 12)),
                            ]),
                          ),
                        ),
                      ),
                    if (rows.isEmpty) EmptyView(text: t("Davrda sotuv yo'q")),
                  ]);
                },
              ),
      ),
    ]);
  }
}
