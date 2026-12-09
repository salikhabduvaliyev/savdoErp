// Tovar kartasi: jami qoldiq, bo'sh / rezerv, omborlar bo'yicha, narx turlari va oxirgi harakatlar.
// Minimal qoldiqdan kam bo'lsa — tepada sariq ogohlantirish. Harakatlar — faqat tarixni ko'rish huquqi bo'lsa.
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'product_form.dart';
import '../core/api.dart';

/// Birlik narxi: so'm — butun, boshqa valyuta — kerak bo'lsa 4 xonagacha (masalan $6,8500 emas, $6,85)
String unitPrice(dynamic v, String? cur) {
  final n = toNum(v);
  if ((cur ?? 'UZS') == 'UZS') return money(n, cur);
  final s = n.toStringAsFixed(4).replaceAll(RegExp(r'0{1,2}$'), '');
  return cur == 'USD' ? '\$ ${s.replaceAll('.', ',')}' : '${s.replaceAll('.', ',')} $cur';
}

class ProductScreen extends StatelessWidget {
  const ProductScreen({super.key, required this.id, this.name});

  final int id;
  final String? name;

  Future<Map<String, dynamic>> load() async {
    final s = Session.I;
    final res = await Future.wait([
      Api.get('/warehouse/products/$id/'),
      Api.get('/warehouse/stock/', query: {'material': id}),
      Api.get('/warehouse/price-types/'),
      if (s.can('warehouse.moves') || s.can('products.history')) Api.get('/warehouse/moves/', query: {'material': id, 'page': 1, 'page_size': 8}),
    ]);
    return {
      'p': res[0],
      'stock': ((res[1] as Map)['results'] as List),
      'types': res[2] is Map ? (res[2] as Map)['results'] : res[2],
      if (res.length > 3) 'moves': (res[3] as Map)['results'],
    };
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(name ?? t('Tovar')), actions: [
        if (Session.I.can('products', 'edit') && !Session.I.readOnly)
          IconButton(
            tooltip: t('Tahrirlash'),
            icon: const Icon(Icons.edit_outlined),
            onPressed: () => Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => ProductFormScreen(id: id))),
          ),
      ]),
      body: Loader<Map<String, dynamic>>(
        load: load,
        builder: (context, d, reload) {
          final p = (d['p'] as Map).cast<String, dynamic>();
          final rows = (d['stock'] as List).cast<Map>();
          final unit = t('${p['unit_display'] ?? ''}');
          final total = rows.fold<double>(0, (s, r) => s + toNum(r['qty']));
          final reserved = rows.fold<double>(0, (s, r) => s + toNum(r['reserved']));
          final minQ = toNum(p['min_qty']);
          final low = minQ > 0 && total - reserved < minQ;
          final prices = (p['prices'] as Map?) ?? {};
          final types = ((d['types'] as List?) ?? []).cast<Map>();
          final moves = ((d['moves'] as List?) ?? []).cast<Map>();
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Text('${p['name']}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
            Text([p['type_display'], p['group_name'], if ('${p['code'] ?? ''}'.isNotEmpty) p['code'], if ('${p['sku'] ?? ''}'.isNotEmpty) p['sku']]
                .where((x) => '${x ?? ''}'.isNotEmpty).join(' · '), style: TextStyle(color: C.muted)),
            if (low) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: C.amberBg, borderRadius: BorderRadius.circular(12)),
                child: Text(t("Bo'sh qoldiq minimaldan kam: {a} {u} (minimal {m})", {'a': qty(total - reserved), 'u': unit, 'm': qty(minQ)}),
                    style: TextStyle(color: C.amber, fontWeight: FontWeight.w600)),
              ),
            ],
            const SizedBox(height: 12),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(t('Jami qoldiq'), style: TextStyle(color: C.muted, fontSize: 12)),
                  Text('${qty(total)} $unit', style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800, fontFeatures: tabular)),
                  if (reserved != 0)
                    Text(t("Bo'sh {a} {u} · rezerv {r} {u}", {'a': qty(total - reserved), 'r': qty(reserved), 'u': unit}),
                        style: TextStyle(color: C.muted)),
                ]),
              ),
            ),
            if (rows.isNotEmpty) ...[
              SectionTitle(t("Omborlar bo'yicha")),
              Card(
                child: Column(children: [
                  for (final r in rows)
                    ListTile(
                      dense: true,
                      title: Text('${r['warehouse_name']}', style: const TextStyle(fontSize: 15)),
                      subtitle: toNum(r['reserved']) != 0 ? Text(t('rezerv {n}', {'n': qty(r['reserved'])})) : null,
                      trailing: Text('${qty(r['qty'])} $unit', style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700, fontFeatures: tabular)),
                    ),
                ]),
              ),
            ],
            SectionTitle(t('Narxlar')),
            Card(
              child: Column(children: [
                if (p['avg_cost'] != null)
                  _priceRow(t("O'rtacha tannarx"), unitPrice(p['avg_cost'], p['currency'] as String?)),
                if (toNum(p['purchase_price']) > 0) _priceRow(t('Xarid narxi'), unitPrice(p['purchase_price'], p['currency'] as String?)),
                for (final pt in types)
                  if (prices['${pt['id']}'] != null) _priceRow('${pt['name']}', unitPrice(prices['${pt['id']}'], pt['currency'] as String?)),
              ]),
            ),
            if (moves.isNotEmpty) ...[
              SectionTitle(t('Oxirgi harakatlar')),
              for (final m in moves) _MoveRow(m: m, unit: unit),
            ],
          ]);
        },
      ),
    );
  }

  Widget _priceRow(String label, String value) => ListTile(
        dense: true,
        title: Text(label, style: const TextStyle(fontSize: 15)),
        trailing: Text(value, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700, fontFeatures: tabular)),
      );
}

class _MoveRow extends StatelessWidget {
  const _MoveRow({required this.m, required this.unit});

  final Map m;
  final String unit;

  @override
  Widget build(BuildContext context) {
    // kirim (+), chiqim (−), ko'chirish (↔) va tuzatma — ishorasi bilan
    final type = m['type'];
    final sign = type == 'in' ? '+' : (type == 'out' ? '−' : (type == 'transfer' ? '' : (toNum(m['qty']) < 0 ? '' : '+')));
    final where = type == 'transfer' ? '${m['warehouse_name']} → ${m['to_warehouse_name']}' : '${m['warehouse_name']}';
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          child: Row(children: [
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('${(m['note'] ?? '') != '' ? m['note'] : m['type_display']}', style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 2, overflow: TextOverflow.ellipsis),
                Text('${shortDate(m['date'])} · $where', style: TextStyle(color: C.muted, fontSize: 12)),
              ]),
            ),
            const SizedBox(width: 8),
            Text('$sign${qty(m['qty'])} $unit',
                style: TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular, color: type == 'in' ? C.green : C.text)),
          ]),
        ),
      ),
    );
  }
}
