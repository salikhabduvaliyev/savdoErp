// Forma qismlari — hamma formada bir xil xatti-harakat:
//  · AmountField — summa yozilayotganda bo'linadi (8 400 000), so'mda butun, valyutada 2 xona;
//  · DateTimeField — hujjat sanasi va vaqti (sayt: date + time), bosilsa kalendar, keyin soat;
//  · PickerField + pickOne — uzun ro'yxatdan qidirib tanlash (pastdan chiqadigan varaq);
//  · FormGuard — saqlanmagan o'zgarish bo'lsa, "orqaga"da so'raydi;
//  · SubmitBar — pastdagi asosiy tugma: nima yetishmasa, bosilganda shuni aytadi (sababsiz bo'z tugma yo'q).
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import 'theme.dart';

/// Ming ajratuvchi bilan yozish: "8400000" → "8 400 000". Kasr — vergul yoki nuqta (ko'rinishda vergul).
class AmountFormatter extends TextInputFormatter {
  AmountFormatter({this.decimals = 0});

  final int decimals;

  @override
  TextEditingValue formatEditUpdate(TextEditingValue old, TextEditingValue value) {
    // Ming ajratuvchi (bo'shliq) o'chirilsa — uning yonidagi raqam o'chiriladi (aks holda ⌫ "qotib" qoladi)
    final at = value.selection.end;
    if (old.selection.isCollapsed && value.selection.isCollapsed && value.text.length == old.text.length - 1 && at >= 0 && at < old.text.length &&
        RegExp(r'[\s  ]').hasMatch(old.text[at]) && value.text == old.text.substring(0, at) + old.text.substring(at + 1)) {
      final back = old.selection.end == at + 1; // ⌫ — chapdagi raqam, Delete — o'ngdagi
      final i = back ? at - 1 : at;
      if (i >= 0 && i < value.text.length) {
        value = TextEditingValue(text: value.text.substring(0, i) + value.text.substring(i + 1), selection: TextSelection.collapsed(offset: back ? i : at));
      }
    }
    var raw = value.text.replaceAll(RegExp(r'[\s  ]'), '').replaceAll('.', ',');
    if (decimals == 0) raw = raw.split(',').first;
    raw = raw.replaceAll(RegExp(r'[^0-9,]'), '');
    final parts = raw.split(',');
    var intPart = parts.first.replaceFirst(RegExp(r'^0+(?=\d)'), '');
    if (intPart.isEmpty && parts.length > 1) intPart = '0';
    final grouped = intPart.replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ' ');
    var out = grouped;
    if (parts.length > 1) {
      final frac = parts.sublist(1).join();
      out = '$grouped,${frac.substring(0, frac.length < decimals ? frac.length : decimals)}';
    }
    // kursor: o'ngdan nechta raqam bor edi — shuni saqlaymiz
    final rightDigits = value.text.substring(value.selection.end.clamp(0, value.text.length)).replaceAll(RegExp(r'[^0-9,]'), '').length;
    var pos = out.length;
    var seen = 0;
    while (pos > 0 && seen < rightDigits) {
      pos--;
      if (RegExp(r'[0-9,]').hasMatch(out[pos])) seen++;
    }
    return TextEditingValue(text: out, selection: TextSelection.collapsed(offset: pos));
  }
}

/// Miqdor/narx maydoni: faqat raqam va bitta kasr belgisi (vergul yoki nuqta). Klaviaturadan "-", bo'shliq
/// yoki ikkinchi vergul kirsa olib tashlanadi — oldin "1.2.3" yozilsa jimgina 0 bo'lib saqlanardi.
class DecimalFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(TextEditingValue old, TextEditingValue value) {
    final src = value.text;
    final out = StringBuffer();
    var sep = false;
    var cursor = value.selection.end;
    for (var i = 0; i < src.length; i++) {
      final ch = src[i];
      final digit = ch.codeUnitAt(0) >= 48 && ch.codeUnitAt(0) <= 57;
      final isSep = ch == ',' || ch == '.';
      if (digit || (isSep && !sep)) {
        if (isSep) sep = true;
        out.write(ch);
      } else if (i < value.selection.end) {
        cursor--;
      }
    }
    final text = out.toString();
    if (text == src) return value;
    return TextEditingValue(text: text, selection: TextSelection.collapsed(offset: cursor.clamp(0, text.length)));
  }
}

final numFmt = <TextInputFormatter>[DecimalFormatter()];
final intFmt = <TextInputFormatter>[FilteringTextInputFormatter.digitsOnly];

/// Raqamni maydonga yozish uchun: 8400000 → "8 400 000", 12.5 (USD) → "12,50"
String amountText(num v, String? cur) {
  if (v == 0) return '';
  final d = (cur ?? 'UZS') == 'UZS' ? 0 : 2;
  final s = v.toStringAsFixed(d).split('.');
  final i = s[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+(?!\d))'), (_) => ' ');
  return s.length > 1 && int.parse(s[1]) != 0 ? '$i,${s[1]}' : i;
}

class AmountField extends StatefulWidget {
  const AmountField({super.key, required this.controller, this.currency, this.label, this.helper, this.error, this.onChanged, this.autofocus = false, this.big = true, this.hint});

  final TextEditingController controller;
  final String? currency;
  final String? label;
  final String? helper;
  final String? error;
  final String? hint;
  final ValueChanged<String>? onChanged;
  final bool autofocus;
  final bool big;

  @override
  State<AmountField> createState() => _AmountFieldState();
}

/// Maydondagi matn yangi valyuta xonalariga keltiriladi: $ 12,50 → so'm 13 (yaxlitlab), so'm 12 → $ 12.
/// Oldin kasr qismi maydonda qolib, keyingi yozishda raqamlar yo'qolardi.
String fitAmountText(String text, int decimals) {
  if (text.trim().isEmpty) return text;
  final v = parseAmount(text);
  return v == 0 ? '' : amountText(v, decimals == 0 ? 'UZS' : 'USD');
}

class _AmountFieldState extends State<AmountField> {
  static int _dec(String? c) => (c ?? 'UZS') == 'UZS' ? 0 : 2;

  @override
  void didUpdateWidget(AmountField old) {
    super.didUpdateWidget(old);
    final d = _dec(widget.currency);
    if (_dec(old.currency) != d || old.controller != widget.controller) {
      // build vaqtida controller o'zgartirilmaydi — kadrdan keyin
      final c = widget.controller;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || widget.controller != c) return;
        final fixed = fitAmountText(c.text, d);
        if (fixed != c.text) c.value = TextEditingValue(text: fixed, selection: TextSelection.collapsed(offset: fixed.length));
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final w = widget;
    final controller = w.controller, currency = w.currency, autofocus = w.autofocus, big = w.big;
    final label = w.label, hint = w.hint, helper = w.helper, error = w.error, onChanged = w.onChanged;
    final dec = _dec(currency);
    return TextField(
      controller: controller,
      autofocus: autofocus,
      keyboardType: TextInputType.numberWithOptions(decimal: dec > 0),
      inputFormatters: [AmountFormatter(decimals: dec)],
      style: TextStyle(fontSize: big ? 26 : 17, fontWeight: big ? FontWeight.w800 : FontWeight.w600, fontFeatures: tabular),
      decoration: InputDecoration(
        labelText: label ?? t('Summa'),
        hintText: hint,
        suffixText: currency == null ? null : curLabel(currency),
        helperText: helper,
        helperMaxLines: 3,
        errorText: error,
      ),
      onChanged: onChanged,
    );
  }
}

/// Sana va vaqt: "06.12.2026 · 14:30". Bosilsa — kalendar, keyin soat. Kelajak sanasi ham mumkin (sayt kabi).
class DateTimeField extends StatelessWidget {
  const DateTimeField({super.key, required this.date, required this.time, required this.onChanged, this.label, this.withTime = true, this.enabled = true, this.clearable = false, this.hint});

  final String? date; // yyyy-mm-dd
  final String? time; // hh:mm
  final void Function(String? date, String? time) onChanged;
  final String? label;
  final bool withTime;
  final bool enabled;
  final bool clearable;
  final String? hint;

  Future<void> _pick(BuildContext context) async {
    final now = DateTime.now();
    final cur = DateTime.tryParse(date ?? '') ?? now;
    final d = await showDatePicker(context: context, initialDate: cur, firstDate: DateTime(2020), lastDate: DateTime(now.year + 2), helpText: label ?? t('Sana'));
    if (d == null || !context.mounted) return;
    String? tm = time;
    if (withTime) {
      final parts = (time ?? '').split(':');
      final init = parts.length >= 2 ? TimeOfDay(hour: int.tryParse(parts[0]) ?? now.hour, minute: int.tryParse(parts[1]) ?? now.minute) : TimeOfDay.fromDateTime(now);
      final r = await showTimePicker(context: context, initialTime: init, helpText: t('Vaqt'),
          builder: (ctx, child) => MediaQuery(data: MediaQuery.of(ctx).copyWith(alwaysUse24HourFormat: true), child: child!));
      if (r != null) tm = '${r.hour.toString().padLeft(2, '0')}:${r.minute.toString().padLeft(2, '0')}';
    }
    onChanged(isoDate(d), tm);
  }

  @override
  Widget build(BuildContext context) {
    final empty = date == null || date!.isEmpty;
    final text = empty ? (hint ?? '—') : [fmtDate(date), if (withTime && (time ?? '').length >= 5) time!.substring(0, 5)].join(' · ');
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: enabled ? () => _pick(context) : null,
      child: InputDecorator(
        decoration: InputDecoration(
          labelText: label ?? (withTime ? t('Sana va vaqt') : t('Sana')),
          suffixIcon: clearable && !empty
              ? IconButton(icon: const Icon(Icons.close), onPressed: () => onChanged(null, null), tooltip: t('Tozalash'))
              : Icon(Icons.event_outlined, color: C.muted),
        ),
        child: Text(text, style: TextStyle(fontSize: 16, color: empty ? C.muted : C.text, fontFeatures: tabular)),
      ),
    );
  }
}

String fmtDate(String? iso) => date(iso);

class PickItem<T> {
  const PickItem(this.value, this.label, {this.sub, this.trailing, this.icon});

  final T value;
  final String label;
  final String? sub;
  final String? trailing;
  final IconData? icon;
}

/// Ro'yxatdan qidirib tanlash. 8 tadan ko'p bo'lsa — qidiruv maydoni. null — bekor qilindi.
Future<T?> pickOne<T>(BuildContext context, {required String title, required List<PickItem<T>> items, T? selected, Widget? footer}) {
  return showModalBottomSheet<T>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (ctx) => _PickSheet<T>(title: title, items: items, selected: selected, footer: footer),
  );
}

class _PickSheet<T> extends StatefulWidget {
  const _PickSheet({super.key, required this.title, required this.items, this.selected, this.footer});

  final String title;
  final List<PickItem<T>> items;
  final T? selected;
  final Widget? footer;

  @override
  State<_PickSheet<T>> createState() => _PickSheetState<T>();
}

class _PickSheetState<T> extends State<_PickSheet<T>> {
  String q = '';

  @override
  Widget build(BuildContext context) {
    final needle = q.trim().toLowerCase();
    final rows = needle.isEmpty
        ? widget.items
        : widget.items.where((x) => x.label.toLowerCase().contains(needle) || (x.sub ?? '').toLowerCase().contains(needle)).toList();
    final h = MediaQuery.of(context).size.height;
    return Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.of(context).viewInsets.bottom),
      child: SizedBox(
        height: widget.items.length > 8 ? h * .8 : null,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
            child: Text(widget.title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
          ),
          if (widget.items.length > 8)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: TextField(
                autofocus: false,
                decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Qidirish'), isDense: true),
                onChanged: (v) => setState(() => q = v),
              ),
            ),
          Flexible(
            child: rows.isEmpty
                ? Padding(padding: const EdgeInsets.all(24), child: Text(t('Hech narsa topilmadi'), textAlign: TextAlign.center, style: TextStyle(color: C.muted)))
                : ListView.builder(
                    shrinkWrap: true,
                    itemCount: rows.length,
                    itemBuilder: (ctx, i) {
                      final x = rows[i];
                      final on = x.value == widget.selected;
                      return ListTile(
                        selected: on,
                        leading: x.icon != null ? Icon(x.icon, color: on ? C.primary : C.muted) : null,
                        title: Text(x.label, style: TextStyle(fontWeight: on ? FontWeight.w700 : FontWeight.w500)),
                        subtitle: x.sub == null || x.sub!.isEmpty ? null : Text(x.sub!),
                        trailing: x.trailing == null
                            ? (on ? Icon(Icons.check, color: C.primary) : null)
                            : Text(x.trailing!, style: TextStyle(fontWeight: FontWeight.w600, color: on ? C.primary : C.text, fontFeatures: tabular)),
                        onTap: () => Navigator.pop(ctx, x.value),
                      );
                    },
                  ),
          ),
          if (widget.footer != null) widget.footer!,
          SizedBox(height: MediaQuery.of(context).padding.bottom + 8),
        ]),
      ),
    );
  }
}

/// Tanlash maydoni: yorlig'i, tanlangan qiymat (yoki "Tanlang"), xato matni. Bosilsa — onTap (odatda pickOne).
class PickerField extends StatelessWidget {
  const PickerField({super.key, required this.label, required this.value, required this.onTap, this.sub, this.error, this.icon, this.placeholder, this.onClear});

  final String label;
  final String? value;
  final String? sub;
  final String? error;
  final IconData? icon;
  final String? placeholder;
  final VoidCallback? onTap;
  final VoidCallback? onClear;

  @override
  Widget build(BuildContext context) {
    final empty = value == null || value!.isEmpty;
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onTap,
      child: InputDecorator(
        isEmpty: false,
        decoration: InputDecoration(
          labelText: label,
          errorText: error,
          prefixIcon: icon == null ? null : Icon(icon, color: C.muted),
          suffixIcon: onClear != null && !empty
              ? IconButton(icon: const Icon(Icons.close), onPressed: onClear, tooltip: t('Tozalash'))
              : (onTap == null ? null : Icon(Icons.expand_more, color: C.muted)),
        ),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
          Text(empty ? (placeholder ?? t('Tanlang')) : value!,
              maxLines: 2, overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 16, color: empty ? C.muted : C.text, fontWeight: empty ? FontWeight.w400 : FontWeight.w600)),
          if (!empty && sub != null && sub!.isNotEmpty) Text(sub!, style: TextStyle(color: C.muted, fontSize: 12)),
        ]),
      ),
    );
  }
}

/// Saqlanmagan o'zgarish bo'lsa — "orqaga" bosilganda so'raydi.
class FormGuard extends StatelessWidget {
  const FormGuard({super.key, required this.dirty, required this.child});

  final bool dirty;
  final Widget child;

  @override
  Widget build(BuildContext context) => PopScope(
        canPop: !dirty,
        onPopInvokedWithResult: (didPop, _) async {
          if (didPop) return;
          final leave = await showDialog<bool>(
            context: context,
            builder: (ctx) => AlertDialog(
              title: Text(t('Kiritilganlar saqlanmagan')),
              content: Text(t("Chiqsangiz, kiritgan ma'lumotlaringiz o'chadi.")),
              actions: [
                TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('Saqlamasdan chiqish'), style: TextStyle(color: C.red))),
                FilledButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Davom etish'))),
              ],
            ),
          );
          if (leave == true && context.mounted) Navigator.of(context).pop();
        },
        child: child,
      );
}

/// Pastdagi asosiy tugma. missing — nima yetishmayapti (bosilganda shu aytiladi va onMissing chaqiriladi).
class SubmitBar extends StatelessWidget {
  const SubmitBar({super.key, required this.label, required this.onSubmit, this.missing, this.onMissing, this.busy = false, this.color, this.secondary});

  final String label;
  final VoidCallback onSubmit;
  final String? missing;
  final VoidCallback? onMissing;
  final bool busy;
  final Color? color;
  final Widget? secondary; // masalan "Saqlash va yana"

  @override
  Widget build(BuildContext context) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Row(children: [
            if (secondary != null) ...[Expanded(child: secondary!), const SizedBox(width: 10)],
            Expanded(
              flex: 2,
              child: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56), backgroundColor: color),
                onPressed: busy
                    ? null
                    : () {
                        if (missing != null) {
                          onMissing?.call();
                          ScaffoldMessenger.of(context)
                            ..hideCurrentSnackBar()
                            ..showSnackBar(SnackBar(content: Text(missing!), backgroundColor: C.red, behavior: SnackBarBehavior.floating));
                          return;
                        }
                        onSubmit();
                      },
                child: busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : FittedBox(fit: BoxFit.scaleDown, child: Text(label, maxLines: 1)), // summa to'liq ko'rinsin
              ),
            ),
          ]),
        ),
      );
}
