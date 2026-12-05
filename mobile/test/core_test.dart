import 'package:akfa_erp/config.dart';
import 'package:akfa_erp/core/fmt.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  const nb = ' ';

  test('versiyalar raqam bo\'yicha solishtiriladi', () {
    expect(compareVersions('1.0.0', '1.0.0'), 0);
    expect(compareVersions('1.2.0', '1.10.0'), -1);
    expect(compareVersions('2.0', '1.9.9'), 1);
    expect(compareVersions('1.0.0+5', '1.0.0'), 0);
  });

  test('summa: so\'m butun, \$ 2 xona, valyutalar aralashmaydi', () {
    expect(money(12600000, 'UZS'), '12${nb}600${nb}000${nb}so\'m');
    expect(money('2140.5', 'USD'), '\$${nb}2${nb}140,50');
    expect(money(-500, 'USD'), '− \$${nb}500,00');
    expect(moneyMap({'UZS': '0', 'USD': '15'}), ['\$${nb}15,00']);
    expect(moneyMap({'UZS': '0', 'USD': '0'}), ['0${nb}so\'m']);
  });

  test('miqdor va sana', () {
    expect(qty('4.620'), '4,62');
    expect(qty(1500), '1${nb}500');
    expect(date('2026-12-05'), '05.12.2026');
    expect(shortDate('2026-12-05T10:00'), '05.12');
    expect(short(12600000, 'UZS'), '12,6 mln');
  });

  test('sozlama fayli', () {
    final c = RemoteConfig.fromJson({'api': 'https://x.uz/', 'min_version': '1.1.0'});
    expect(c.api, 'https://x.uz');
    expect(c.minVersion, '1.1.0');
    expect(c.latestVersion, '0.0.0');
  });
}
