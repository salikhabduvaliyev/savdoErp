// Umumiy bo'laklar: har ekranda yuklanmoqda / bo'sh / xato holati, status "pill", raqam plitkasi, xabar.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import 'theme.dart';

void toast(BuildContext context, String msg, {bool error = false}) {
  ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(msg), backgroundColor: error ? C.red : C.navy, behavior: SnackBarBehavior.floating));
}

/// Ma'lumotni serverdan yuklaydi: yuklanmoqda → tayyor / bo'sh / xato ("Qayta urinish"). Pastga tortib yangilash.
/// Lokal nusxa yo'q: xatoda eski ma'lumot ko'rsatilmaydi.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.isEmpty, this.empty});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final bool Function(T data)? isEmpty;
  final Widget? empty;

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  T? data;
  ApiError? error;
  bool loading = true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  Future<void> reload() async {
    setState(() {
      loading = data == null;
      error = null;
    });
    try {
      final d = await widget.load();
      if (mounted) setState(() { data = d; loading = false; });
    } on ApiError catch (e) {
      if (mounted) setState(() { error = e; data = null; loading = false; });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (error != null) return ErrorView(error: error!, onRetry: reload);
    final d = data as T;
    if (widget.isEmpty?.call(d) ?? false) {
      return RefreshIndicator(onRefresh: reload, child: ListView(children: [const SizedBox(height: 80), widget.empty ?? EmptyView(text: t("Hozircha hech narsa yo'q"))]));
    }
    return RefreshIndicator(onRefresh: reload, child: widget.builder(context, d, reload));
  }
}

class ErrorView extends StatelessWidget {
  const ErrorView({super.key, required this.error, required this.onRetry});

  final ApiError error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Icon(error.network ? Icons.wifi_off_rounded : Icons.error_outline_rounded, size: 44, color: error.network ? C.muted : C.red),
          const SizedBox(height: 12),
          Text(error.network ? t('Serverga ulanib bo\'lmadi') : t('Ma\'lumotni yuklab bo\'lmadi'),
              style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700), textAlign: TextAlign.center),
          const SizedBox(height: 6),
          Text(error.network ? t('Internet qaytgach "Qayta urinish"ni bosing. Ma\'lumot faqat serverda saqlanadi.') : error.message,
              style: const TextStyle(color: C.muted), textAlign: TextAlign.center),
          const SizedBox(height: 16),
          SizedBox(width: 200, child: OutlinedButton.icon(onPressed: onRetry, icon: const Icon(Icons.refresh), label: Text(t('Qayta urinish')))),
        ]),
      ),
    );
  }
}

class EmptyView extends StatelessWidget {
  const EmptyView({super.key, required this.text, this.action});

  final String text;
  final Widget? action;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.all(24),
        child: Column(children: [
          Text(text, style: const TextStyle(color: C.muted, fontSize: 15), textAlign: TextAlign.center),
          if (action != null) ...[const SizedBox(height: 12), action!],
        ]),
      );
}

/// Holat belgisi: rangi serverdan (buyurtma holati) yoki turidan
class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, this.color = C.primary});

  final String text;
  final Color color;

  static Color hex(String? h, [Color fallback = C.primary]) {
    if (h == null || !h.startsWith('#') || h.length != 7) return fallback;
    return Color(int.parse('FF${h.substring(1)}', radix: 16));
  }

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
        decoration: BoxDecoration(color: color.withValues(alpha: .12), borderRadius: BorderRadius.circular(99)),
        child: Text(text, style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600)),
      );
}

/// Raqam plitkasi (bosh sahifa, buyurtma kartasi)
class Tile extends StatelessWidget {
  const Tile({super.key, required this.label, required this.lines, this.color, this.sub});

  final String label;
  final List<String> lines;
  final Color? color;
  final String? sub;

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(label, style: const TextStyle(color: C.muted, fontSize: 12)),
            const SizedBox(height: 4),
            for (final (i, l) in lines.indexed)
              Text(l, style: TextStyle(fontSize: i == 0 ? 18 : 14, fontWeight: i == 0 ? FontWeight.w800 : FontWeight.w600, color: color, fontFeatures: tabular)),
            if (sub != null) Text(sub!, style: const TextStyle(color: C.muted, fontSize: 12)),
          ]),
        ),
      );
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key, this.trailing});

  final String text;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.fromLTRB(4, 18, 4, 8),
        child: Row(children: [
          Expanded(child: Text(text, style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700))),
          if (trailing != null) trailing!,
        ]),
      );
}

/// Balans tugagan: ko'rish mumkin, amal yo'q. Oddiy xodimga — "rahbaringizga ayting".
class ReadOnlyBanner extends StatelessWidget {
  const ReadOnlyBanner({super.key});

  @override
  Widget build(BuildContext context) {
    if (!Session.I.readOnly) return const SizedBox.shrink();
    return Container(
      width: double.infinity,
      color: C.amberBg,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      child: Text(
        Session.I.isAdmin
            ? t("Balans tugadi — faqat ko'rish rejimi. Balansni saytda to'ldiring (Kompaniya → Tarif va balans), to'lov tushishi bilan darhol ochiladi.")
            : t("Balans tugadi — faqat ko'rish rejimi. Ma'lumotlar saqlangan; rahbaringiz balansni to'ldirgach, darhol ochiladi."),
        style: const TextStyle(color: C.amber, fontSize: 13, fontWeight: FontWeight.w600),
      ),
    );
  }
}

/// Oy almashtirgich: ‹ Dekabr 2026 › — kelajak oylarga o'tilmaydi
class MonthBar extends StatelessWidget {
  const MonthBar({super.key, required this.month, required this.onChanged});

  final DateTime month;
  final ValueChanged<DateTime> onChanged;

  @override
  Widget build(BuildContext context) {
    final now = DateTime.now();
    final isCurrent = month.year == now.year && month.month == now.month;
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 8),
      child: Row(children: [
        IconButton(onPressed: () => onChanged(DateTime(month.year, month.month - 1)), icon: const Icon(Icons.chevron_left), tooltip: t('Oldingi oy')),
        Expanded(
          child: Text('${t(monthsUz[month.month - 1])} ${month.year}', textAlign: TextAlign.center, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
        ),
        IconButton(onPressed: isCurrent ? null : () => onChanged(DateTime(month.year, month.month + 1)), icon: const Icon(Icons.chevron_right), tooltip: t('Keyingi oy')),
      ]),
    );
  }
}
