// Upakovka (MoySklad "Упаковки"): quti = 12 dona, hivich = 6 m ...
// Qatorda upakovka tanlansa miqdor va narx shu upakovkada; serverga pack/pack_qty/pack_price ketadi,
// qoldiq va tannarx asosiy birlikda qoladi (server hisoblaydi).
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import 'theme.dart';
import 'forms.dart';

mixin PackLine {
  List<Map<String, dynamic>> packs = [];
  int? pack;

  Map<String, dynamic>? get packObj => pack == null ? null : packs.where((p) => p['id'] == pack).firstOrNull;
  double get factor {
    final f = toNum(packObj?['factor']);
    return f > 0 ? f : 1;
  }

  /// Ko'rinadigan birlik: upakovka nomi yoki asosiy birlik
  String unitOf(String base) => packObj == null ? base : '${packObj!['name']}';

  /// Tovar kartasidan (qidiruv/skaner): upakovkalar ro'yxati va skanerlangan upakovka
  void packsFrom(Map p) {
    packs = [for (final x in (p['packs'] as List? ?? [])) (x as Map).cast<String, dynamic>()];
    final sc = p['_pack'];
    pack = sc is int && packs.any((x) => x['id'] == sc) ? sc : null;
  }

  /// Serverdan qator: upakovkada bo'lsa miqdor/narx upakovkada qaytadi
  void packFromItem(Map it) {
    packs = [for (final x in (it['packs'] as List? ?? [])) (x as Map).cast<String, dynamic>()];
    pack = it['pack'] is int ? it['pack'] as int : null;
  }

  Map<String, dynamic> packJson(double qty, double? price) =>
      pack == null ? {'pack': null} : {'pack': pack, 'pack_qty': qty, if (price != null) 'pack_price': price};
}

String _fmt(double v) => v.toStringAsFixed(4).replaceAll(RegExp(r'\.?0+$'), '').replaceAll('.', ',');

/// Birlik tugmasi: upakovkasi bor tovarda bosilsa tanlanadi; narx koeffitsiyent nisbatida qayta hisoblanadi
class PackButton extends StatelessWidget {
  const PackButton({super.key, required this.line, required this.baseUnit, this.priceC, required this.onChanged, this.enabled = true});

  final PackLine line;
  final String baseUnit;
  final TextEditingController? priceC;
  final VoidCallback onChanged;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    if (line.packs.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: !enabled
            ? null
            : () async {
                final v = await pickOne<int>(context, title: t('Birlik'), selected: line.pack ?? 0, items: [
                  PickItem(0, t(baseUnit)),
                  for (final p in line.packs) PickItem(p['id'] as int, '${p['name']} (${qty(toNum(p['factor']))} ${t(baseUnit)})'),
                ]);
                if (v == null) return;
                final oldF = line.factor;
                line.pack = v == 0 ? null : v;
                final c = priceC;
                if (c != null && c.text.trim().isNotEmpty) c.text = _fmt(parseAmount(c.text) * line.factor / oldF);
                onChanged();
              },
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 4, horizontal: 2),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.inventory_2_outlined, size: 16, color: C.primary),
            const SizedBox(width: 6),
            Flexible(
              child: Text(
                line.pack == null ? t('Birlik: {u}', {'u': t(baseUnit)}) : t('Upakovka: {p}', {'p': '${line.packObj!['name']} = ${qty(line.factor)} ${t(baseUnit)}'}),
                style: TextStyle(color: C.primary, fontSize: 13, fontWeight: FontWeight.w600),
                overflow: TextOverflow.ellipsis,
              ),
            ),
            if (enabled) Icon(Icons.arrow_drop_down, size: 18, color: C.primary),
          ]),
        ),
      ),
    );
  }
}
