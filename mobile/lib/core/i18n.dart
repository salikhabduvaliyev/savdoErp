// Tarjima: matnlar o'zbekcha yoziladi, ruschasi saytdagi lug'atdan (assets/ru.json — frontend/src/locales/ru.json nusxasi) va assets/ru_mobile.json dan.
import 'dart:convert';

import 'package:flutter/services.dart';

String lang = 'uz';
Map<String, String> _ru = {};

Future<void> loadLang(String code) async {
  lang = code;
  if (code == 'ru' && _ru.isEmpty) {
    // saytdagi lug'at + faqat ilovadagi matnlar (ustidan yoziladi)
    for (final f in ['assets/ru.json', 'assets/ru_mobile.json']) {
      final raw = await rootBundle.loadString(f);
      _ru.addAll((jsonDecode(raw) as Map<String, dynamic>).map((k, v) => MapEntry(k, '$v')));
    }
  }
}

/// t("{n} ta o'rin", {'n': 3})
String t(String uz, [Map<String, Object?> params = const {}]) {
  var s = lang == 'ru' ? (_ru[uz] ?? uz) : uz;
  params.forEach((k, v) => s = s.replaceAll('{$k}', '$v'));
  return s;
}
