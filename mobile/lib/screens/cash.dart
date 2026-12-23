// Kassa: hisoblar qoldig'i va pul harakatlari jurnali (saytdagi Moliya → To'lovlar).
//  · Tepada hisoblar: "Hammasi" (valyuta bo'yicha jami) va har kassa — bosilsa jurnal shu kassaga filtrlanadi.
//  · Davr (bugun, kecha, hafta, oy, o'tgan oy, o'zi tanlash), kirim/chiqim, filtr (modda, kontragent), qidiruv.
//  · Davr jami: kirim, chiqim va sof oqim — har valyuta alohida.
//  · Jurnal kunlar bo'yicha guruhlanadi, pastga aylantirganda davomi yuklanadi. Qator bosilsa — hujjat (tahrirlash, o'chirish).
// Kassir faqat o'ziga biriktirilgan kassalarni ko'radi (server shuni qaytaradi).
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/models.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/period.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';
import 'counterparty.dart';
import 'tx_row.dart';

class CashScreen extends StatefulWidget {
  const CashScreen({super.key});

  @override
  State<CashScreen> createState() => _CashScreenState();
}

class _CashScreenState extends State<CashScreen> {
  static const _page = 30;

  // filtrlar
  Period period = Period.of('today');
  String dir = ''; // '' | in | out
  int? account;
  Category? category;
  Map<String, dynamic>? cp;
  String search = '';
  bool searching = false;
  Timer? _debounce;

  // ma'lumot
  List<Account> accounts = [];
  List<Category> cats = [];
  final rows = <Tx>[];
  int count = 0;
  Map in_ = {}, out = {};
  bool loading = true, more = false;
  ApiError? error;
  int _seq = 0;
  final scroll = ScrollController();

  bool get canJournal => Session.I.can('finance.payments');
  int get filters => (category != null ? 1 : 0) + (cp != null ? 1 : 0);

  @override
  void initState() {
    super.initState();
    scroll.addListener(() {
      if (scroll.position.pixels > scroll.position.maxScrollExtent - 400) _more();
    });
    tabSwitch.addListener(_onTab);
    load();
  }

  @override
  void dispose() {
    tabSwitch.removeListener(_onTab);
    _debounce?.cancel();
    scroll.dispose();
    super.dispose();
  }

  void _onTab() {
    if (mounted && TickerMode.valuesOf(context).enabled) load(quiet: true);
  }

  Map<String, dynamic> get query => {
        ...period.query,
        if (dir.isNotEmpty) 'direction': dir,
        if (account != null) 'account': account,
        if (category != null) 'category': category!.id,
        if (cp != null) 'counterparty': cp!['id'],
        if (search.isNotEmpty) 'search': search,
      };

  /// quiet — ekrandagi ro'yxat qoladi, yangisi kelganda almashadi (bo'limga qaytganda, saqlagandan keyin)
  Future<void> load({bool quiet = false}) async {
    final seq = ++_seq;
    if (!quiet) setState(() { loading = rows.isEmpty; error = null; });
    try {
      final res = await Future.wait([
        Refs.accounts(fresh: true),
        if (canJournal) Api.get('/finance/transactions/', query: {...query, 'page': 1, 'page_size': _page}),
        if (cats.isEmpty && canJournal) Refs.categories().catchError((_) => <Category>[]),
      ]);
      if (!mounted || seq != _seq) return;
      setState(() {
        accounts = res[0] as List<Account>;
        if (canJournal) {
          final tx = res[1] as Map;
          rows..clear()..addAll((tx['results'] as List).map((e) => Tx((e as Map).cast())));
          count = tx['count'] as int? ?? rows.length;
          in_ = (tx['in'] as Map?) ?? {};
          out = (tx['out'] as Map?) ?? {};
          if (res.length > 2) cats = res[2] as List<Category>;
        }
        loading = false;
        error = null;
      });
    } on ApiError catch (e) {
      if (!mounted || seq != _seq) return;
      setState(() { loading = false; if (rows.isEmpty && accounts.isEmpty) error = e; });
      if (rows.isNotEmpty || accounts.isNotEmpty) toast(context, e.message, error: true);
    }
  }

  Future<void> _more() async {
    if (more || loading || rows.length >= count || !canJournal) return;
    setState(() => more = true);
    final seq = _seq;
    try {
      final tx = await Api.get('/finance/transactions/', query: {...query, 'page': rows.length ~/ _page + 1, 'page_size': _page}) as Map;
      if (!mounted || seq != _seq) return;
      setState(() => rows.addAll((tx['results'] as List).map((e) => Tx((e as Map).cast()))));
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => more = false);
    }
  }

  void _set(VoidCallback f) {
    setState(f);
    if (scroll.hasClients) scroll.jumpTo(0);
    load();
  }

  Future<void> open(Widget screen) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => screen));
    if (ok == true) load(quiet: true);
  }

  Future<void> filterSheet() async {
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(t('Filtr'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              const SizedBox(height: 12),
              PickerField(
                label: t('Xarajat moddasi'),
                value: category?.name,
                placeholder: t('Hammasi'),
                icon: Icons.label_outline,
                onTap: () async {
                  final c = await pickOne<Category>(ctx, title: t('Xarajat moddasi'), selected: category, items: [for (final c in cats) PickItem(c, c.name)]);
                  if (c != null) set(() => category = c);
                },
                onClear: () => set(() => category = null),
              ),
              const SizedBox(height: 12),
              PickerField(
                label: t('Kontragent'),
                value: cp?['name'] as String?,
                placeholder: t('Hammasi'),
                icon: Icons.person_outline,
                onTap: () async {
                  final c = await pickCounterparty(ctx);
                  if (c != null) set(() => cp = c);
                },
                onClear: () => set(() => cp = null),
              ),
              const SizedBox(height: 16),
              Row(children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: () {
                      set(() { category = null; cp = null; });
                      Navigator.pop(ctx);
                    },
                    child: Text(t('Tozalash')),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(child: FilledButton(onPressed: () => Navigator.pop(ctx), child: Text(t("Ko'rsatish")))),
              ]),
            ]),
          ),
        ),
      ),
    );
    _set(() {});
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final actions = [
      if (s.can('finance.income', 'create')) (t('Kirim'), Icons.south_west_rounded, () => open(const MoneyFormScreen(direction: 'in'))),
      if (s.can('finance.expense', 'create')) (t('Chiqim'), Icons.north_east_rounded, () => open(const MoneyFormScreen(direction: 'out'))),
      if (s.can('finance.transfer', 'create')) (t("Ko'chirish"), Icons.swap_horiz_rounded, () => open(const TransferScreen())),
    ];
    Widget body;
    if (loading) {
      body = const Center(child: CircularProgressIndicator());
    } else if (error != null) {
      body = ErrorView(error: error!, onRetry: load);
    } else {
      body = RefreshIndicator(onRefresh: load, child: _list());
    }
    return Scaffold(
      body: body,
      bottomNavigationBar: s.readOnly || actions.isEmpty
          ? null
          : SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: Row(children: [
                  for (final (i, (l, ic, fn)) in actions.indexed) ...[
                    if (i > 0) const SizedBox(width: 8),
                    // ikonka yozuv ustida — uchta tugma telefonda bir qatorga sig'adi, yozuv bo'linmaydi
                    Expanded(
                      child: i == 0
                          ? FilledButton(style: _btn, onPressed: fn, child: _label(ic, l))
                          : OutlinedButton(style: _btn, onPressed: fn, child: _label(ic, l)),
                    ),
                  ],
                ]),
              ),
            ),
    );
  }

  Widget _list() {
    // kunlar bo'yicha guruh
    final items = <Widget>[];
    String? day;
    for (final x in rows) {
      if (x.date != day) {
        day = x.date;
        items.add(Padding(padding: const EdgeInsets.fromLTRB(4, 12, 4, 6), child: Text(_dayName(x.date), style: TextStyle(color: C.muted, fontWeight: FontWeight.w700, fontSize: 13))));
      }
      items.add(TxRow(x: x, showDate: false, showAccount: account == null, onChanged: () => load(quiet: true)));
    }
    return ListView(controller: scroll, physics: const AlwaysScrollableScrollPhysics(), padding: const EdgeInsets.only(bottom: 24), children: [
      _accountsStrip(),
      if (canJournal) ...[
        const SizedBox(height: 10),
        PeriodBar(value: period, onChanged: (p) => _set(() => period = p)),
        const SizedBox(height: 8),
        _toolbar(),
        if (searching) _searchField(),
        _summary(),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (rows.isEmpty)
              EmptyView(
                text: filters > 0 || search.isNotEmpty || dir.isNotEmpty || account != null
                    ? t("Tanlangan filtr bo'yicha harakat yo'q")
                    : t("Bu davrda pul harakati yo'q"),
                action: filters > 0 || search.isNotEmpty || dir.isNotEmpty || account != null
                    ? OutlinedButton(onPressed: () => _set(() { dir = ''; account = null; category = null; cp = null; search = ''; searching = false; }), child: Text(t('Filtrni tozalash')))
                    : null,
              ),
            ...items,
            if (more) const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator())),
            if (!more && rows.isNotEmpty && rows.length >= count)
              Padding(
                padding: const EdgeInsets.all(12),
                child: Text(t('{n} ta harakat', {'n': count}), textAlign: TextAlign.center, style: TextStyle(color: C.muted, fontSize: 12)),
              ),
          ]),
        ),
      ] else
        Padding(
          padding: const EdgeInsets.all(16),
          child: Text(t("Harakatlar jurnalini ko'rish huquqingiz yo'q — faqat kirim va chiqim kiritasiz."), style: TextStyle(color: C.muted)),
        ),
    ]);
  }

  String _dayName(String iso) {
    final today = isoDate(DateTime.now());
    final yest = isoDate(DateTime.now().subtract(const Duration(days: 1)));
    if (iso == today) return t('Bugun');
    if (iso == yest) return t('Kecha');
    final d = DateTime.parse(iso);
    return '${d.day} ${t(monthsUz[d.month - 1]).toLowerCase()}${d.year != DateTime.now().year ? ' ${d.year}' : ''}';
  }

  Widget _accountsStrip() {
    if (accounts.isEmpty) return EmptyView(text: t("Sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting."));
    final totals = <String, double>{};
    for (final a in accounts) {
      if (a.balance != null) totals[a.currency] = (totals[a.currency] ?? 0) + a.balance!;
    }
    return SizedBox(
      height: 92,
      child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.fromLTRB(16, 4, 16, 0), children: [
        if (accounts.length > 1 && totals.isNotEmpty)
          _AccountChip(
            name: t('Hammasi'),
            lines: [for (final e in totals.entries) money(e.value, e.key)],
            icon: Icons.account_balance_wallet_outlined,
            on: account == null,
            onTap: () => _set(() => account = null),
          ),
        for (final a in accounts)
          _AccountChip(
            name: a.name,
            lines: [a.balance == null ? curLabel(a.currency) : money(a.balance, a.currency)],
            icon: a.isBank ? Icons.account_balance_outlined : Icons.payments_outlined,
            negative: (a.balance ?? 0) < 0,
            on: account == a.id,
            onTap: canJournal ? () => _set(() => account = account == a.id ? null : a.id) : null,
          ),
      ]),
    );
  }

  Widget _toolbar() => Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(children: [
          Expanded(
            child: SegmentedButton<String>(
              segments: [
                ButtonSegment(value: '', label: SegText(t('Hammasi'))),
                ButtonSegment(value: 'in', label: SegText(t('Kirim'))),
                ButtonSegment(value: 'out', label: SegText(t('Chiqim'))),
              ],
              selected: {dir},
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
              onSelectionChanged: (x) => _set(() => dir = x.first),
            ),
          ),
          const SizedBox(width: 6),
          IconButton(
            tooltip: t('Qidirish'),
            isSelected: searching,
            onPressed: () => setState(() {
              searching = !searching;
              if (!searching && search.isNotEmpty) _set(() => search = '');
            }),
            icon: const Icon(Icons.search),
          ),
          Badge(
            isLabelVisible: filters > 0,
            label: Text('$filters'),
            child: IconButton(tooltip: t('Filtr'), onPressed: filterSheet, icon: const Icon(Icons.tune)),
          ),
        ]),
      );

  Widget _searchField() => Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
        child: TextField(
          autofocus: true,
          decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Izoh yoki kontragent'), isDense: true),
          onChanged: (v) {
            _debounce?.cancel();
            _debounce = Timer(const Duration(milliseconds: 400), () => _set(() => search = v.trim()));
          },
        ),
      );

  Widget _summary() {
    final curs = {...in_.keys, ...out.keys}.map((e) => '$e').where((c) => toNum(in_[c]) != 0 || toNum(out[c]) != 0).toList()
      ..sort((a, b) => a == 'UZS' ? -1 : (b == 'UZS' ? 1 : a.compareTo(b)));
    if (curs.isEmpty) return const SizedBox(height: 4);
    Widget cell(String v, Color color, {bool end = false}) => Align(
          alignment: end ? Alignment.centerRight : Alignment.centerLeft,
          child: FittedBox(fit: BoxFit.scaleDown, child: Text(v, style: TextStyle(fontWeight: FontWeight.w700, color: color, fontFeatures: tabular))),
        );
    Widget head(String l, {bool end = false}) => Align(alignment: end ? Alignment.centerRight : Alignment.centerLeft, child: Text(l, style: TextStyle(color: C.muted, fontSize: 11)));
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 0),
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(children: [
            Row(children: [Expanded(child: head(t('Kirim'))), Expanded(child: head(t('Chiqim'))), Expanded(child: head(t('Sof'), end: true))]),
            const SizedBox(height: 2),
            for (final c in curs)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(children: [
                  Expanded(child: toNum(in_[c]) == 0 ? cell('—', C.muted) : cell('+${money(in_[c], c)}', C.green)),
                  const SizedBox(width: 6),
                  Expanded(child: toNum(out[c]) == 0 ? cell('—', C.muted) : cell('−${money(out[c], c)}', C.text)),
                  const SizedBox(width: 6),
                  Expanded(child: cell(money(toNum(in_[c]) - toNum(out[c]), c), toNum(in_[c]) - toNum(out[c]) < 0 ? C.red : C.text, end: true)),
                ]),
              ),
          ]),
        ),
      ),
    );
  }
}

final _btn = ButtonStyle(
  minimumSize: const WidgetStatePropertyAll(Size.fromHeight(60)),
  padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 4, vertical: 6)),
  shape: WidgetStatePropertyAll(RoundedRectangleBorder(borderRadius: BorderRadius.circular(12))),
);

Widget _label(IconData ic, String l) => Column(mainAxisSize: MainAxisSize.min, children: [
      Icon(ic, size: 20),
      const SizedBox(height: 2),
      Text(l, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
    ]);

class _AccountChip extends StatelessWidget {
  const _AccountChip({required this.name, required this.lines, required this.icon, required this.on, this.onTap, this.negative = false});

  final String name;
  final List<String> lines;
  final IconData icon;
  final bool on;
  final bool negative;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(right: 8),
        child: SizedBox(
          width: 170,
          child: Card(
            color: on ? C.tint : null,
            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: on ? C.primary : C.border, width: on ? 1.5 : 1)),
            child: InkWell(
              onTap: onTap,
              child: Padding(
                padding: const EdgeInsets.all(10),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [
                    Icon(icon, size: 16, color: on ? C.primary : C.muted),
                    const SizedBox(width: 6),
                    Expanded(child: Text(name, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 13, color: on ? C.primary : C.muted, fontWeight: FontWeight.w600))),
                  ]),
                  const Spacer(),
                  for (final l in lines.take(2))
                    FittedBox(
                      fit: BoxFit.scaleDown,
                      alignment: Alignment.centerLeft,
                      child: Text(l, style: TextStyle(fontSize: lines.length > 1 ? 14 : 17, fontWeight: FontWeight.w800, color: negative ? C.red : C.text, fontFeatures: tabular)),
                    ),
                ]),
              ),
            ),
          ),
        ),
      );
}
