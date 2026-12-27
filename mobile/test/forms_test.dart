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

  test("bo'shliq oldida ⌫ / Delete raqamni o'chiradi", () {
    final f = AmountFormatter();
    TextEditingValue v(String s, int c) => TextEditingValue(text: s, selection: TextSelection.collapsed(offset: c));
    // "8 |400 000" da ⌫: bo'shliq emas, 8 o'chadi
    var r = f.formatEditUpdate(v('8 400 000', 2), v('8400 000', 1));
    expect(r.text, '400 000');
    expect(r.selection.baseOffset, 0);
    // "1 234 |567" da ⌫ → 4 o'chadi
    r = f.formatEditUpdate(v('1 234 567', 6), v('1 234567', 5));
    expect(r.text, '123 567');
    // "8| 400 000" da Delete → 4 o'chadi
    r = f.formatEditUpdate(v('8 400 000', 1), v('8400 000', 1));
    expect(r.text, '800 000');
    // oddiy ⌫ oxirida
    r = f.formatEditUpdate(v('1 234', 5), v('1 23', 4));
    expect(r.text, '123');
    expect(r.selection.baseOffset, 3);
    // o'rtaga yozish — kursor raqam ortida qoladi
    r = f.formatEditUpdate(v('8 400 000', 3), v('8 4500 000', 4));
    expect(r.text, '84 500 000');
    expect(r.selection.baseOffset, 4);
  });

  test("valyuta almashganda maydon matni yangi xonalarga keladi", () {
    expect(fitAmountText('12,50', 0), '13'); // $ → so'm: yaxlitlanadi, kasr qolmaydi
    expect(fitAmountText('1 234,4', 0), '1 234');
    expect(fitAmountText('8 400 000', 2), '8 400 000');
    expect(fitAmountText('12,5', 2), '12,50');
    expect(fitAmountText('', 0), '');
    // keyin yozish — raqam yo'qolmaydi
    final f = AmountFormatter();
    final t0 = fitAmountText('12,50', 0);
    expect(_type(f, '${t0}4').text, '134');
  });

  test('miqdor/narx maydoni: raqam va bitta kasr belgisi', () {
    final f = DecimalFormatter();
    TextEditingValue v(String s) => TextEditingValue(text: s, selection: TextSelection.collapsed(offset: s.length));
    expect(f.formatEditUpdate(v('1.2'), v('1.2.')).text, '1.2');
    expect(f.formatEditUpdate(v('12'), v('12,')).text, '12,');
    expect(f.formatEditUpdate(v(''), v('-5')).text, '5');
    expect(f.formatEditUpdate(v('1 23'), v('1 234')).text, '1234');
    final r = f.formatEditUpdate(v('8,5'), v('8,5x'));
    expect(r.text, '8,5');
    expect(r.selection.baseOffset, 3);
    expect(parseAmount(f.formatEditUpdate(v(''), v('2,75')).text), 2.75);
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
