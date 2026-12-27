// Upakovka (MoySklad "Упаковки"): quti = 12 dona, hivich = 6 m ...
// Qatorda upakovka tanlansa miqdor va narx shu upakovkada; serverga pack/pack_qty/pack_price ketadi,
// qoldiq va tannarx asosiy birlikda qoladi (server hisoblaydi).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import 'theme.dart';
import 'forms.dart';

/// Narx 2 xona (HALF_UP, ikkilik kasr xatosisiz) — veb `convertPrice` bilan bir xil
double round2(double v) => (v.sign * (double.parse((v.abs() * 100).toStringAsPrecision(15))).round()) / 100;

/// Narx matni: 2 xonagacha, keraksiz nollarsiz (8,5 · 120000)
String priceText(double v) => round2(v).toStringAsFixed(2).replaceAll(RegExp(r'\.?0+$'), '').replaceAll('.', ',');

/// Kurslar {kod: so'm} — /core/currencies/rates/ (veb va server bilan bir xil kurs)
class Rates {
  Rates([Map? m]) : _m = {for (final e in (m ?? const {}).entries) '${e.key}': toNum(e.value)};
  final Map<String, double> _m;

  static Future<Rates> load([String? date]) async {
    try {
      final r = await Api.get('/core/currencies/rates/', query: {if (date != null) 'date': date});
      return Rates(r is Map ? r : null);
    } on ApiError {
      return Rates();
    }
  }

  double? _of(String c) => c == 'UZS' ? 1.0 : (_m[c] != null && _m[c]! > 0 ? _m[c] : null);

  /// so'm orqali o'girish (yaxlitlanmagan); kurs kiritilmagan bo'lsa — null
  double? conv(double v, String from, String to) {
    if (from == to) return v;
    final a = _of(from), b = _of(to);
    return a == null || b == null ? null : v * a / b;
  }
}

mixin PackLine {
  List<Map<String, dynamic>> packs = [];
  int? pack;

  // Asl narx (veb `src` kabi): asosiy birlik uchun, o'z valyutasida. Valyuta qayta-qayta almashsa ham
  // narx shundan hisoblanadi — so'm → $ → so'm 100 000 aynan 100 000 ga qaytadi. Qo'lda yozilsa — tozalanadi.
  double? srcBase;
  String? srcCur;
  // Ko'rinib turgan narxning yaxlitlanmagan asosi (dona → quti → dona narx siljimaydi)
  double? _shownBase;
  String? _shownText;

  void manualPrice() {
    srcBase = null;
    srcCur = null;
  }

  double? _curBase(TextEditingController c) {
    if (c.text.trim().isEmpty) return null;
    return _shownText == c.text && _shownBase != null ? _shownBase : parseAmount(c.text) / factor;
  }

  void _show(TextEditingController c, double base) {
    _shownBase = base;
    c.text = priceText(base * factor);
    _shownText = c.text;
  }

  /// Narx turidan: [base] — asosiy birlik narxi [from] valyutasida; qatorda [cur] da ko'rinadi. Kurs yo'q — false.
  bool applySrc(TextEditingController c, double base, String from, String cur, Rates r) {
    final p = r.conv(base, from, cur);
    if (p == null) return false;
    srcBase = base;
    srcCur = from;
    _show(c, p);
    return true;
  }

  /// Qatorni [to] valyutasiga o'tkazib bo'ladimi (kurs bormi)
  bool canMove(TextEditingController c, String from, String to, Rates r) =>
      (srcBase == null && c.text.trim().isEmpty) || r.conv(1, srcCur ?? from, to) != null;

  /// Hujjat valyutasi almashdi: narx asl narxdan qayta hisoblanadi
  void moveCurrency(TextEditingController c, String from, String to, Rates r) {
    if (srcBase == null) {
      final b = _curBase(c);
      if (b == null) return;
      srcBase = b;
      srcCur = from;
    }
    final p = r.conv(srcBase!, srcCur!, to);
    if (p != null) _show(c, p);
  }

  /// Upakovka almashdi: narx koeffitsiyent nisbatida, yaxlitlanmagan asosdan
  void changePack(int? v, TextEditingController? c) {
    final b = c == null ? null : _curBase(c);
    pack = v;
    if (b != null) _show(c!, b);
  }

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
                line.changePack(v == 0 ? null : v, priceC);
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
