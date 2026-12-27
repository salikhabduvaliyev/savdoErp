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

/// Bo'lim almashganda ko'rinib turgan ekranlar ma'lumotni jimgina yangilaydi (Shell oshiradi)
final tabSwitch = ValueNotifier<int>(0);

/// Ma'lumotni serverdan yuklaydi: yuklanmoqda → tayyor / bo'sh / xato ("Qayta urinish"). Pastga tortib yangilash.
/// cacheKey berilsa — oxirgi ma'lumot xotirada saqlanadi: ekran qayta ochilganda darhol ko'rinadi va orqada yangilanadi.
/// Ma'lumot bor paytda xato bo'lsa — ma'lumot qoladi, tepada "yangilab bo'lmadi" yozuvi chiqadi.
class Loader<T> extends StatefulWidget {
  const Loader({super.key, required this.load, required this.builder, this.isEmpty, this.empty, this.cacheKey});

  final Future<T> Function() load;
  final Widget Function(BuildContext context, T data, Future<void> Function() reload) builder;
  final bool Function(T data)? isEmpty;
  final Widget? empty;
  final String? cacheKey;

  static final _cache = <String, Object?>{};

  /// Chiqishda yoki filial almashganda
  static void clearCache() => _cache.clear();

  @override
  State<Loader<T>> createState() => _LoaderState<T>();
}

class _LoaderState<T> extends State<Loader<T>> {
  T? data;
  ApiError? error;
  bool loading = true;
  bool stale = false; // ma'lumot bor, lekin oxirgi yangilash xato bo'ldi
  int _seq = 0;

  String? get _key => widget.cacheKey == null ? null : '${widget.cacheKey}|${Api.branch}';

  @override
  void initState() {
    super.initState();
    final k = _key;
    if (k != null && Loader._cache[k] is T) {
      data = Loader._cache[k] as T;
      loading = false;
    }
    tabSwitch.addListener(_onTab);
    reload();
  }

  @override
  void dispose() {
    tabSwitch.removeListener(_onTab);
    super.dispose();
  }

  void _onTab() {
    // faqat ko'rinib turgan bo'limdagi ekran yangilanadi
    if (mounted && data != null && TickerMode.valuesOf(context).enabled) reload();
  }

  Future<void> reload() async {
    final seq = ++_seq;
    setState(() {
      loading = data == null;
      error = null;
    });
    try {
      final d = await widget.load();
      if (!mounted || seq != _seq) return;
      final k = _key;
      if (k != null) Loader._cache[k] = d;
      setState(() { data = d; loading = false; stale = false; });
    } on ApiError catch (e) {
      if (!mounted || seq != _seq) return;
      setState(() {
        loading = false;
        if (data != null) {
          stale = true; // eski ma'lumot qoladi
        } else {
          error = e;
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (error != null) return ErrorView(error: error!, onRetry: reload);
    final d = data as T;
    Widget body;
    if (widget.isEmpty?.call(d) ?? false) {
      body = RefreshIndicator(onRefresh: reload, child: ListView(children: [const SizedBox(height: 80), widget.empty ?? EmptyView(text: t("Hozircha hech narsa yo'q"))]));
    } else {
      body = RefreshIndicator(onRefresh: reload, child: widget.builder(context, d, reload));
    }
    if (!stale) return body;
    return Column(children: [
      Material(
        color: C.amberBg,
        child: InkWell(
          onTap: reload,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
            child: Row(children: [
              Icon(Icons.cloud_off_rounded, size: 18, color: C.amber),
              const SizedBox(width: 8),
              Expanded(child: Text(t("Yangilab bo'lmadi — oxirgi ma'lumot ko'rsatilmoqda"), style: TextStyle(color: C.amber, fontSize: 13, fontWeight: FontWeight.w600))),
              Text(t('Qayta urinish'), style: TextStyle(color: C.amber, fontSize: 13, fontWeight: FontWeight.w700)),
            ]),
          ),
        ),
      ),
      Expanded(child: body),
    ]);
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
              style: TextStyle(color: C.muted), textAlign: TextAlign.center),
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
          Text(text, style: TextStyle(color: C.muted, fontSize: 15), textAlign: TextAlign.center),
          if (action != null) ...[const SizedBox(height: 12), action!],
        ]),
      );
}

/// Holat belgisi: rangi serverdan (buyurtma holati) yoki turidan
class Pill extends StatelessWidget {
  Pill(this.text, {super.key, Color? color}) : color = color ?? C.primary;

  final String text;
  final Color color;

  static Color hex(String? h, [Color? fallback]) {
    if (h == null || !h.startsWith('#') || h.length != 7) return fallback ?? C.primary;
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
            Text(label, style: TextStyle(color: C.muted, fontSize: 12)),
            const SizedBox(height: 4),
            for (final (i, l) in lines.indexed)
              // summa plitkaga sig'masa — kichrayadi (bo'linib ketmaydi)
              FittedBox(
                fit: BoxFit.scaleDown,
                alignment: Alignment.centerLeft,
                child: Text(l, maxLines: 1, style: TextStyle(fontSize: i == 0 ? 18 : 14, fontWeight: i == 0 ? FontWeight.w800 : FontWeight.w600, color: color, fontFeatures: tabular)),
              ),
            if (sub != null) Text(sub!, style: TextStyle(color: C.muted, fontSize: 12)),
          ]),
        ),
      );
}

/// Plitkalar to'ri: balandlik matnga moslashadi (uzun sarlavha yoki rus tilida kesilib qolmaydi),
/// bir qatordagi plitkalar bir xil balandlikda.
class TileGrid extends StatelessWidget {
  const TileGrid({super.key, required this.columns, required this.children, this.spacing = 8});

  final int columns;
  final double spacing;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final rows = <Widget>[];
    for (var i = 0; i < children.length; i += columns) {
      final cells = <Widget>[];
      for (var j = 0; j < columns; j++) {
        if (j > 0) cells.add(SizedBox(width: spacing));
        final k = i + j;
        cells.add(Expanded(child: k < children.length ? children[k] : const SizedBox()));
      }
      if (rows.isNotEmpty) rows.add(SizedBox(height: spacing));
      rows.add(IntrinsicHeight(child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: cells)));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: rows);
  }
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
            ? t("Foydalanish muddati tugagan — faqat ko'rish rejimi. Ma'lumotlar saqlangan; uzaytirish uchun administratorga murojaat qiling.")
            : t("Foydalanish muddati tugagan — faqat ko'rish rejimi. Ma'lumotlar saqlangan; rahbaringiz muddatni uzaytirgach, darhol ochiladi."),
        style: TextStyle(color: C.amber, fontSize: 13, fontWeight: FontWeight.w600),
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

/// SegmentedButton tugmasi matni: hech qachon ikki qatorga bo'linmaydi ("Hammas / i" bo'lib qolmaydi) —
/// joy yetmasa harf biroz kichrayadi. Barcha ButtonSegment(label: ...) shu bilan yoziladi.
class SegText extends StatelessWidget {
  const SegText(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => FittedBox(
        fit: BoxFit.scaleDown,
        child: Text(text, maxLines: 1, softWrap: false),
      );
}

/// FutureBuilder, lekin so'rov faqat [deps] o'zgarganda qayta yuboriladi — forma har harfda qayta chizilsa ham
/// serverga takror so'rov ketmaydi (oldin summa yozilayotganda har bosishda balans so'ralardi).
class MemoFuture<T> extends StatefulWidget {
  const MemoFuture({super.key, required this.deps, required this.load, required this.builder});

  final Object? deps;
  final Future<T> Function() load;
  final AsyncWidgetBuilder<T> builder;

  @override
  State<MemoFuture<T>> createState() => _MemoFutureState<T>();
}

class _MemoFutureState<T> extends State<MemoFuture<T>> {
  late Future<T> _f = widget.load();

  @override
  void didUpdateWidget(MemoFuture<T> old) {
    super.didUpdateWidget(old);
    if (old.deps != widget.deps) _f = widget.load();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<T>(future: _f, builder: widget.builder);
}

final _running = <Object>{};

/// Ikki marta bosishdan himoya: [key] bo'yicha amal tugamaguncha qayta bosish e'tiborsiz qoladi
/// (sekin internetda tugma ikki marta bosilsa ikkita sotuv/topshiriq yaratilmasin).
Future<void> runOnce(Object key, Future<void> Function() f) async {
  if (!_running.add(key)) return;
  try {
    await f();
  } finally {
    _running.remove(key);
  }
}
