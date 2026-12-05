// Formatlash — saytdagi format.js bilan bir xil: so'm butun son, $ — 2 xona; ming ajratuvchi — bo'sh joy.
// So'm va $ hech qachon bitta summaga qo'shilmaydi.
import 'i18n.dart';

const _nb = ' ';

double toNum(dynamic v) => v is num ? v.toDouble() : double.tryParse('${v ?? 0}') ?? 0;

String num0(dynamic value, [int digits = 0]) {
  final n = toNum(value);
  final parts = n.abs().toStringAsFixed(digits).split('.');
  final i = parts[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => _nb);
  return (n < 0 ? '−' : '') + i + (parts.length > 1 ? ',${parts[1]}' : '');
}

String money(dynamic value, String? currency) {
  if (currency == 'USD') return '${toNum(value) < 0 ? '− ' : ''}\$$_nb${num0(toNum(value).abs(), 2)}';
  if (currency != null && currency != 'UZS' && currency.isNotEmpty) return '${num0(value, 2)}$_nb$currency';
  return '${num0(value)}$_nb${t("so'm")}';
}

/// {"UZS": "1200", "USD": "0"} — nolga teng valyutalar tashlanadi; hammasi nol bo'lsa "0 so'm"
List<String> moneyMap(dynamic m) {
  if (m is! Map) return [money(0, 'UZS')];
  final out = <String>[];
  for (final e in m.entries) {
    if (toNum(e.value) != 0) out.add(money(e.value, e.key as String));
  }
  return out.isEmpty ? [money(0, 'UZS')] : out;
}

/// Qisqa: 12,6 mln — bosh sahifa plitkalari uchun (faqat so'm)
String short(dynamic value, String? currency) {
  final n = toNum(value);
  if ((currency ?? 'UZS') == 'UZS' && n.abs() >= 1e6) {
    final s = (n / 1e6).toStringAsFixed(n.abs() >= 1e8 ? 0 : 1).replaceAll('.', ',').replaceAll(RegExp(r',0$'), '');
    return '$s ${t('mln')}';
  }
  return money(n, currency);
}

String qty(dynamic value) {
  final n = toNum(value);
  final s = n.toStringAsFixed(3).replaceAll(RegExp(r'\.?0+$'), '');
  final parts = s.split('.');
  final i = parts[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => _nb);
  return parts.length > 1 ? '$i,${parts[1]}' : i;
}

String date(dynamic iso) {
  if (iso == null || '$iso'.length < 10) return '—';
  final s = '$iso';
  return '${s.substring(8, 10)}.${s.substring(5, 7)}.${s.substring(0, 4)}';
}

String shortDate(dynamic iso) {
  if (iso == null || '$iso'.length < 10) return '—';
  final s = '$iso';
  return '${s.substring(8, 10)}.${s.substring(5, 7)}';
}

String isoDate(DateTime d) => '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

const monthsUz = ['Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun', 'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr'];

/// Kiritilgan summa: "1 200 000" yoki "12,5" → son (bo'sh joy va vergul hisobga olinadi)
double parseAmount(String s) => double.tryParse(s.replaceAll(RegExp(r'[\s  ]'), '').replaceAll(',', '.')) ?? 0;

/// Valyuta belgisi maydon yonida: so'm yoki USD
String curLabel(String? c) => (c ?? 'UZS') == 'UZS' ? t("so'm") : c!;

/// Serverga yuboriladigan summa: so'm — butun, boshqa valyuta — 2 xona
num amountOut(double v, String? cur) => (cur ?? 'UZS') == 'UZS' ? v.round() : double.parse(v.toStringAsFixed(2));
