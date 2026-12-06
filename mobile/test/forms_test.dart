import 'package:akfa_erp/core/fmt.dart';
import 'package:akfa_erp/core/i18n.dart';
import 'package:akfa_erp/ui/forms.dart';
import 'package:akfa_erp/ui/period.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

TextEditingValue _type(AmountFormatter f, String text) =>
    f.formatEditUpdate(TextEditingValue.empty, TextEditingValue(text: text, selection: TextSelection.collapsed(offset: text.length)));

void main() {
  test("summa yozilayotganda bo'linadi: so'm butun, valyuta 2 xona", () {
    final uzs = AmountFormatter();
    final usd = AmountFormatter(decimals: 2);
    expect(_type(uzs, '8400000').text, '8 400 000');
    expect(_type(uzs, '8400000,5').text, '8 400 000'); // so'mda kasr yo'q
    expect(_type(usd, '1234.567').text, '1 234,56');
    expect(_type(usd, ',5').text, '0,5');
    expect(_type(uzs, '0012').text, '12');
    expect(_type(uzs, 'ab12c').text, '12');
    // kursor oxirida qoladi
    expect(_type(uzs, '1234').selection.baseOffset, '1 234'.length);
    // yozilgan matn qayta o'qiladi
    expect(parseAmount(_type(uzs, '8400000').text), 8400000);
    expect(parseAmount(_type(usd, '12,5').text), 12.5);
  });

  test('raqamni maydonga yozish', () {
    expect(amountText(8400000, 'UZS'), '8 400 000');
    expect(amountText(12.5, 'USD'), '12,50');
    expect(amountText(12, 'USD'), '12');
    expect(amountText(0, 'UZS'), '');
  });

  test("lotin → kirill (saytdagi qoida bilan bir xil)", () {
    expect(toCyrillic("O'zbekcha"), 'Ўзбекча');
    expect(toCyrillic("Kassa qoldig'i"), 'Касса қолдиғи');
    expect(toCyrillic('Chiqim'), 'Чиқим');
    expect(toCyrillic("ta'sir"), 'таъсир');
    expect(toCyrillic('eshik'), 'эшик');
    expect(toCyrillic("USD'da"), "USD'да");
    expect(toCyrillic('{n} ta xodim'), '{n} та ходим');
    expect(toCyrillic('Yangi versiya'), 'Янги версия');
  });

  test('davrlar', () {
    final today = isoDate(DateTime.now());
    expect(Period.of('today').from, today);
    expect(Period.of('today').to, today);
    final m = Period.of('month');
    expect(m.from.substring(8), '01');
    final lm = Period.of('last_month');
    expect(DateTime.parse(lm.to).add(const Duration(days: 1)).day, 1); // o'tgan oyning oxirgi kuni
    final w = Period.of('week');
    expect(DateTime.parse(w.from).weekday, DateTime.monday);
  });
}
