// Tarjima: matnlar o'zbekcha (lotin) yoziladi. Tillar saytdagi bilan bir xil:
//   uz — asl matn; uz-cyrl — avtomatik lotin → kirill (saytdagi i18n.js bilan bir xil qoida);
//   ru — saytdagi lug'at (assets/ru.json — frontend/src/locales/ru.json nusxasi) + assets/ru_mobile.json.
import 'dart:convert';

import 'package:flutter/services.dart';

const langs = [('uz', "O'zbekcha", 'UZ'), ('uz-cyrl', 'Ўзбекча', 'ЎЗ'), ('ru', 'Русский', 'RU')];

String lang = 'uz';
Map<String, String> _ru = {};

Future<void> loadLang(String code) async {
  lang = langs.any((l) => l.$1 == code) ? code : 'uz';
  if (lang == 'ru' && _ru.isEmpty) {
    // saytdagi lug'at + faqat ilovadagi matnlar (ustidan yoziladi)
    for (final f in ['assets/ru.json', 'assets/ru_mobile.json']) {
      final raw = await rootBundle.loadString(f);
      _ru.addAll((jsonDecode(raw) as Map<String, dynamic>).map((k, v) => MapEntry(k, '$v')));
    }
  }
}

/// t("{n} ta o'rin", {'n': 3})
String t(String uz, [Map<String, Object?> params = const {}]) {
  var s = switch (lang) { 'ru' => _ru[uz] ?? uz, 'uz-cyrl' => toCyrillic(uz), _ => uz };
  params.forEach((k, v) => s = s.replaceAll('{$k}', '$v'));
  return s;
}

// ---------------------------------------------------------------- lotin → kirill (saytdagi i18n.js dan)
const _keep = {'USD', 'KPI', 'PDF', 'CBU', 'SMS', 'API', 'ERP', 'Akfa', 'FinoraSystems', 'MoySklad', 'Excel', 'Django', 'ID', 'MChJ', 'URL', 'RAL', 'APK', 'UZ', 'RU'};
const _apos = "['ʻʼ‘’`]";
final _multi = <(RegExp, String)>[
  (RegExp('o$_apos'), 'ў'), (RegExp('O$_apos'), 'Ў'),
  (RegExp('g$_apos'), 'ғ'), (RegExp('G$_apos'), 'Ғ'),
  (RegExp('sh'), 'ш'), (RegExp('Sh'), 'Ш'), (RegExp('SH'), 'Ш'),
  (RegExp('ch'), 'ч'), (RegExp('Ch'), 'Ч'), (RegExp('CH'), 'Ч'),
  (RegExp('yo'), 'ё'), (RegExp('Yo'), 'Ё'), (RegExp('YO'), 'Ё'),
  (RegExp('yu'), 'ю'), (RegExp('Yu'), 'Ю'), (RegExp('YU'), 'Ю'),
  (RegExp('ya'), 'я'), (RegExp('Ya'), 'Я'), (RegExp('YA'), 'Я'),
  (RegExp('ye'), 'е'), (RegExp('Ye'), 'Е'), (RegExp('YE'), 'Е'),
];
const _single = {
  'a': 'а', 'b': 'б', 'd': 'д', 'e': 'е', 'f': 'ф', 'g': 'г', 'h': 'ҳ', 'i': 'и', 'j': 'ж', 'k': 'к', 'l': 'л', 'm': 'м', 'n': 'н', 'o': 'о',
  'p': 'п', 'q': 'қ', 'r': 'р', 's': 'с', 't': 'т', 'u': 'у', 'v': 'в', 'x': 'х', 'y': 'й', 'z': 'з', 'c': 'с', 'w': 'в',
};
final _abbr = RegExp("^([A-Z]{2,})(['ʻʼ‘’`])(.+)\$");
final _tutuq = RegExp('([a-zA-Z])$_apos');
final _latin = RegExp('[a-zA-Z]');
final _token = RegExp("\\{[^}]*\\}|https?://\\S+|[A-Za-zʻʼ‘’'`]+");

String _word(String w) {
  if (_keep.contains(w)) return w;
  // "USD'da" → "USD'да": qisqartma + qo'shimcha
  final m = _abbr.firstMatch(w);
  if (m != null && _keep.contains(m[1])) return '${m[1]}${m[2]}${_word(m[3]!)}';
  // so'z boshidagi "e" → "э"
  var s = w.replaceFirst(RegExp('^e'), 'э').replaceFirst(RegExp('^E'), 'Э');
  for (final (re, rep) in _multi) {
    s = s.replaceAll(re, rep);
  }
  s = s.replaceAllMapped(_tutuq, (x) => '${x[1]}ъ'); // ta'sir → таъсир
  return s.replaceAllMapped(_latin, (x) {
    final ch = x[0]!;
    final low = _single[ch.toLowerCase()];
    if (low == null) return ch;
    return ch == ch.toLowerCase() ? low : low.toUpperCase();
  });
}

final _cyrl = <String, String>{};

/// Lotin → kirill. {o'zgaruvchilar}, URL va raqamlar o'zgarmaydi.
String toCyrillic(String text) => _cyrl[text] ??= text.replaceAllMapped(_token, (m) {
      final x = m[0]!;
      return x.startsWith('{') || x.startsWith('http') ? x : _word(x);
    });
