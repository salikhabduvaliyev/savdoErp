// Ilova sozlamalari. Server manzili APK ichida qattiq yozilmaydi: ishga tushganda serverdan mustaqil joydagi
// sozlama faylidan olinadi (repo ildizidagi mobile-config.json). Server ko'chsa — faqat shu fayl o'zgaradi.
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

/// Sozlama fayli (GitHub, serverdan mustaqil). O'zgartirilsa ~5 daqiqada hamma telefonga yetadi.
const configUrl = 'https://raw.githubusercontent.com/salikhabduvaliyev/savdoErp/main/mobile-config.json';

/// Fayl ham, oxirgi saqlangan nusxa ham bo'lmasa (birinchi ishga tushish + internet yomon) — zaxira manzil.
const fallbackApi = 'https://testapp12345.pythonanywhere.com';

class RemoteConfig {
  RemoteConfig({required this.api, this.minVersion = '0.0.0', this.latestVersion = '0.0.0', this.apkUrl = '', this.notes = ''});

  final String api; // https://server (oxirida / yo'q)
  final String minVersion; // bundan eski APK ishlamaydi — majburiy yangilanish
  final String latestVersion; // yangi versiya bor — eslatma
  final String apkUrl;
  final String notes;

  factory RemoteConfig.fromJson(Map<String, dynamic> j) => RemoteConfig(
        api: (j['api'] as String? ?? fallbackApi).replaceAll(RegExp(r'/+$'), ''),
        minVersion: j['min_version'] as String? ?? '0.0.0',
        latestVersion: j['latest_version'] as String? ?? '0.0.0',
        apkUrl: j['apk_url'] as String? ?? '',
        notes: j['notes'] as String? ?? '',
      );

  static const _key = 'remote_config';

  /// Fayl o'qiladi; ochilmasa — oxirgi muvaffaqiyatli nusxa; u ham bo'lmasa — zaxira manzil.
  static Future<RemoteConfig> load() async {
    // faqat sinov uchun: flutter run --dart-define=API=http://10.0.2.2:8001 (release APK'da bo'sh)
    const override = String.fromEnvironment('API');
    if (override.isNotEmpty) return RemoteConfig(api: override);
    final prefs = await SharedPreferences.getInstance();
    try {
      final r = await http.get(Uri.parse('$configUrl?t=${DateTime.now().millisecondsSinceEpoch ~/ 60000}'))
          .timeout(const Duration(seconds: 6));
      if (r.statusCode == 200) {
        final j = jsonDecode(utf8.decode(r.bodyBytes)) as Map<String, dynamic>;
        final cfg = RemoteConfig.fromJson(j);
        if (cfg.api.startsWith('https://')) {
          await prefs.setString(_key, jsonEncode(j));
          return cfg;
        }
      }
    } catch (_) {
      // internet yo'q yoki fayl ochilmadi — saqlangan nusxa
    }
    final saved = prefs.getString(_key);
    if (saved != null) {
      try {
        return RemoteConfig.fromJson(jsonDecode(saved) as Map<String, dynamic>);
      } catch (_) {}
    }
    return RemoteConfig(api: fallbackApi);
  }
}

/// "1.4.0" < "1.10.0" — raqamlar bo'yicha solishtirish.
int compareVersions(String a, String b) {
  List<int> p(String v) => v.split('+').first.split('.').map((x) => int.tryParse(x) ?? 0).toList();
  final x = p(a), y = p(b);
  for (var i = 0; i < 3; i++) {
    final d = (i < x.length ? x[i] : 0) - (i < y.length ? y[i] : 0);
    if (d != 0) return d.sign;
  }
  return 0;
}
