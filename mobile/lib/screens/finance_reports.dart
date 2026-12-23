// Moliya hisobotlari — saytdagi Moliya bo'limi yorliqlari bilan bir xil:
//  · O'zaro hisob-kitoblar: har kontragentga bitta qator, hisobot valyutasida (MoySklad kabi; boshqa valyuta — bugungi kurs);
//    bosilsa — bitta akt-sverka (barcha valyutadagi hujjatlar shu valyutada, asl summasi bilan).
//  · Korrektirovkalar: hisob qoldig'i va kontragent balansini to'g'rilash (yaratish, tahrirlash, o'chirish).
//  · Pul oqimi: kun yoki oy bo'yicha kirim, chiqim, sof oqim va qoldiq.
//  · Foyda va zarar: bitta hisobot valyutasida, moddalar bo'yicha (faqat huquq berilganlarga — rahbar).
// Belgilar: manfiy qoldiq — kontragent bizga qarzdor (qizil), musbat — biz unga qarzdormiz.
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
import '../ui/report_currency.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';
import 'counterparty.dart';

/// {"UZS": "1200", "USD": "-5"} — nol bo'lmaganlari, har biri alohida qatorda
List<String> _bag(dynamic m) => [
      if (m is Map)
        for (final e in m.entries)
          if (toNum(e.value) != 0) money(e.value, '${e.key}'),
    ];

Widget _bagText(dynamic m, {Color? color, double size = 14, FontWeight weight = FontWeight.w600, bool end = true}) {
  final l = _bag(m);
  return Column(crossAxisAlignment: end ? CrossAxisAlignment.end : CrossAxisAlignment.start, children: [
    if (l.isEmpty) Text('0', style: TextStyle(color: C.muted, fontSize: size)),
    for (final x in l)
      Text(x, style: TextStyle(color: color ?? (x.startsWith('−') ? C.red : C.text), fontSize: size, fontWeight: weight, fontFeatures: tabular)),
  ]);
}

Color _tone(double n) => n < 0 ? C.red : (n > 0 ? C.green : C.muted);

// ================================================================ O'zaro hisob-kitoblar
class SettlementsScreen extends StatefulWidget {
  const SettlementsScreen({super.key});

  @override
  State<SettlementsScreen> createState() => _SettlementsScreenState();
}

class _SettlementsScreenState extends State<SettlementsScreen> {
  Period period = Period.of('month');
  String search = '';
  bool zero = false;
  Timer? _debounce;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
        child: TextField(
          decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Kontragent nomi yoki telefon'), isDense: true),
          onChanged: (v) {
            _debounce?.cancel();
            _debounce = Timer(const Duration(milliseconds: 400), () => setState(() => search = v.trim()));
          },
        ),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8),
        child: Row(children: [
          Checkbox(value: zero, onChanged: (v) => setState(() => zero = v ?? false)),
          Expanded(child: Text(t("Nol qoldiqlilarni ham ko'rsatish"), style: const TextStyle(fontSize: 13))),
          ReportCurrencySwitch(onChanged: () => setState(() {})),
          const SizedBox(width: 8),
        ]),
      ),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('${period.from}-${period.to}-$search-$zero-${Session.I.display}'),
          load: () async => ((await Api.get('/finance/settlements/', query: {
            ...period.query,
            if (search.isNotEmpty) 'search': search,
            if (zero) 'show_zero': 1,
            'display': Session.I.display,
          })) as Map)
              .cast<String, dynamic>(),
          builder: (context, d, reload) {
            final rows = ((d['rows'] as List?) ?? []).cast<Map>();
            final tot = (d['totals'] as Map?) ?? {};
            return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
              if (rows.isNotEmpty)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Expanded(
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text(t('Oxirgi qoldiq (jami)'), style: TextStyle(color: C.muted, fontSize: 12)),
                        _bagText(tot['closing'], size: 17, weight: FontWeight.w800, end: false),
                      ])),
                      Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                        Text(t('{n} ta kontragent', {'n': rows.length}), style: TextStyle(color: C.muted, fontSize: 12)),
                      ]),
                    ]),
                  ),
                ),
              const SizedBox(height: 8),
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: InkWell(
                      onTap: () async {
                        await Navigator.push(context, MaterialPageRoute(builder: (_) => StatementScreen(row: r.cast(), period: period)));
                        if (mounted) setState(() {}); // aktda valyuta almashtirilgan bo'lishi mumkin
                      },
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Row(children: [
                            Expanded(
                                child: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w700), maxLines: 1, overflow: TextOverflow.ellipsis)),
                            Text(money(r['closing'], '${r['currency']}'),
                                style: TextStyle(fontWeight: FontWeight.w800, color: _tone(toNum(r['closing'])), fontFeatures: tabular)),
                          ]),
                          const SizedBox(height: 2),
                          Text(
                            [
                              "${t("boshida")} ${money(r['opening'], '${r['currency']}')}",
                              if (toNum(r['income']) != 0) '${t('kirim')} ${money(r['income'], '${r['currency']}')}',
                              if (toNum(r['outcome']) != 0) '${t('chiqim')} ${money(r['outcome'], '${r['currency']}')}',
                            ].join(' · '),
                            style: TextStyle(color: C.muted, fontSize: 12),
                          ),
                        ]),
                      ),
                    ),
                  ),
                ),
              if (rows.isEmpty) EmptyView(text: t("Davrda hisob-kitob yo'q")),
              const SizedBox(height: 8),
              Text(
                  '${reportNote(d['display'] as String?)}. ${t("Manfiy qoldiq — kontragent bizga qarzdor, musbat — biz unga qarzdormiz. Kontragentni bosing — hujjatlar (akt-sverka).")}',
                  style: TextStyle(color: C.muted, fontSize: 12)),
            ]);
          },
        ),
      ),
    ]);
  }
}

/// Akt-sverka: kontragent bo'yicha davr hujjatlari va har biridan keyingi qoldiq
class StatementScreen extends StatefulWidget {
  const StatementScreen({super.key, required this.row, required this.period});

  final Map<String, dynamic> row;
  final Period period;

  @override
  State<StatementScreen> createState() => _StatementScreenState();
}

/// Bitta akt — barcha valyutadagi hujjatlar hisobot valyutasida (bugungi kurs); boshqa valyutadagi hujjatning asl summasi ham ko'rinadi.
class _StatementScreenState extends State<StatementScreen> {
  Map<String, dynamic> get row => widget.row;
  Period get period => widget.period;

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
          title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${row['name']}'),
        Text('${t('Akt-sverka')} · ${period.label}', style: TextStyle(fontSize: 13, color: C.muted, fontWeight: FontWeight.w500)),
      ])),
      body: Loader<Map<String, dynamic>>(
        key: ValueKey(Session.I.display),
        load: () async =>
            ((await Api.get('/finance/settlements/statement/', query: {'counterparty': row['counterparty'], 'display': Session.I.display, ...period.query}))
                    as Map)
                .cast(),
        builder: (context, d, reload) {
          final c = '${d['display'] ?? 'UZS'}';
          final rows = ((d['rows'] as List?) ?? []).cast<Map>();
          final open = toNum((d['opening'] as Map?)?[c]);
          final close = toNum((d['closing'] as Map?)?[c] ?? open);
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Padding(padding: const EdgeInsets.only(bottom: 8), child: Center(child: ReportCurrencySwitch(onChanged: () => setState(() {})))),
            _line(t("Boshlang'ich qoldiq"), money(open, c), _tone(open), bold: true),
            const SizedBox(height: 6),
            for (final r in rows)
              Padding(
                padding: const EdgeInsets.only(bottom: 6),
                child: Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(children: [
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(docLabel('${r['label']}'), style: const TextStyle(fontWeight: FontWeight.w600)),
                          if (r['orig'] is Map)
                            Text(
                                t('asl summa: {s}',
                                    {'s': money(toNum(r['orig']['outcome']) != 0 ? r['orig']['outcome'] : r['orig']['income'], '${r['orig']['currency']}')}),
                                style: TextStyle(color: C.muted, fontSize: 12)),
                          Text([date(r['date']), if ('${r['time'] ?? ''}'.length >= 5) '${r['time']}'.substring(0, 5)].join(' · '),
                              style: TextStyle(color: C.muted, fontSize: 12)),
                        ]),
                      ),
                      Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                        if (toNum(r['income']) != 0)
                          Text('+${money(r['income'], c)}', style: TextStyle(color: C.green, fontWeight: FontWeight.w700, fontFeatures: tabular)),
                        if (toNum(r['outcome']) != 0) Text('−${money(r['outcome'], c)}', style: TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
                        Text(t('qoldiq {s}', {'s': money(r['balance'], c)}),
                            style: TextStyle(color: _tone(toNum(r['balance'])), fontSize: 12, fontFeatures: tabular)),
                      ]),
                    ]),
                  ),
                ),
              ),
            if (rows.isEmpty) EmptyView(text: t("Davrda hujjat yo'q")),
            const SizedBox(height: 6),
            _line(t('Oxirgi qoldiq'), money(close, c), _tone(close), bold: true),
            const SizedBox(height: 8),
            Text('${t('Bitta akt')}: ${reportNote(c)}.', style: TextStyle(color: C.muted, fontSize: 12)),
          ]);
        },
      ),
    );
  }

  Widget _line(String l, String v, Color color, {bool bold = false}) => Card(
        color: C.surface2,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(children: [
            Expanded(child: Text(l, style: TextStyle(fontWeight: bold ? FontWeight.w700 : FontWeight.w500))),
            Text(v, style: TextStyle(fontWeight: FontWeight.w800, color: color, fontFeatures: tabular)),
          ]),
        ),
      );
}

// ================================================================ Korrektirovkalar
class AdjustmentsScreen extends StatefulWidget {
  const AdjustmentsScreen({super.key});

  @override
  State<AdjustmentsScreen> createState() => _AdjustmentsScreenState();
}

class _AdjustmentsScreenState extends State<AdjustmentsScreen> {
  String kind = '';
  int stamp = 0;

  Future<void> open(Map<String, dynamic>? item, String k) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => AdjustmentForm(item: item, kind: k)));
    if (ok == true) setState(() => stamp++);
  }

  Future<void> create() async {
    final k = await pickOne<String>(context, title: t('Korrektirovka'), items: [
      PickItem('account', t("Hisob (kassa/bank) qoldig'i"), icon: Icons.account_balance_wallet_outlined),
      PickItem('counterparty', t("O'zaro hisob-kitob (kontragent)"), icon: Icons.people_alt_outlined),
    ]);
    if (k != null) open(null, k);
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final canEdit = s.can('finance.adjustments', 'edit') && !s.readOnly;
    return Scaffold(
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: SizedBox(
            width: double.infinity,
            child: SegmentedButton<String>(
              segments: [
                ButtonSegment(value: '', label: SegText(t('Hammasi'))),
                ButtonSegment(value: 'account', label: SegText(t("Hisob qoldig'i"))),
                ButtonSegment(value: 'counterparty', label: SegText(t('Kontragent'))),
              ],
              selected: {kind},
              showSelectedIcon: false,
              onSelectionChanged: (x) => setState(() => kind = x.first),
            ),
          ),
        ),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey('$kind-$stamp'),
            load: () => Api.get('/finance/adjustments/', query: {if (kind.isNotEmpty) 'kind': kind, 'page_size': 200}),
            builder: (context, d, reload) {
              final list = ((d is Map ? d['results'] : d) as List).cast<Map>();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                for (final a in list)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: canEdit ? () => open(a.cast(), '${a['kind']}') : null,
                        title: Text('${a['account_name'] ?? a['counterparty_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text([
                          '№${'${a['number']}'.padLeft(5, '0')}',
                          date(a['date']),
                          t('${a['kind_display']}'),
                          if ('${a['note'] ?? ''}'.isNotEmpty) '${a['note']}',
                        ].join(' · ')),
                        trailing: Text('${toNum(a['amount']) > 0 ? '+' : ''}${money(a['amount'], '${a['currency']}')}',
                            style: TextStyle(fontWeight: FontWeight.w800, color: toNum(a['amount']) < 0 ? C.red : C.green, fontFeatures: tabular)),
                      ),
                    ),
                  ),
                if (list.isEmpty) EmptyView(text: t("Korrektirovkalar yo'q")),
              ]);
            },
          ),
        ),
      ]),
      floatingActionButton: s.can('finance.adjustments', 'create') && !s.readOnly
          ? FloatingActionButton.extended(onPressed: create, icon: const Icon(Icons.add), label: Text(t('Korrektirovka')))
          : null,
    );
  }
}

class AdjustmentForm extends StatefulWidget {
  const AdjustmentForm({super.key, this.item, required this.kind});

  final Map<String, dynamic>? item;
  final String kind; // account | counterparty

  @override
  State<AdjustmentForm> createState() => _AdjustmentFormState();
}

class _AdjustmentFormState extends State<AdjustmentForm> {
  late final item = widget.item;
  late final bool isAccount = widget.kind == 'account';
  late String date = item?['date'] as String? ?? isoDate(DateTime.now());
  late String? time = (item?['time'] as String?)?.substring(0, 5) ??
      (item == null ? '${DateTime.now().hour.toString().padLeft(2, '0')}:${DateTime.now().minute.toString().padLeft(2, '0')}' : null);
  Account? account;
  Map<String, dynamic>? cp;
  String? currency;
  double? current; // hozirgi qoldiq
  final amount = TextEditingController();
  final target = TextEditingController();
  final note = TextEditingController();
  bool neg = false; // summa ishorasi
  List<Account> accounts = [];
  List<(String, String)> curs = [];
  bool ready = false, busy = false, dirty = false, showErrors = false;

  @override
  void initState() {
    super.initState();
    if (item != null) {
      final a = toNum(item!['amount']);
      neg = a < 0;
      amount.text = amountText(a.abs(), '${item!['currency']}');
      note.text = '${item!['note'] ?? ''}';
      currency = '${item!['currency']}';
      if (item!['counterparty'] != null) cp = {'id': item!['counterparty'], 'name': item!['counterparty_name']};
    }
    _load();
  }

  Future<void> _load() async {
    try {
      accounts = await Refs.accounts(fresh: true);
      curs = await Refs.currencies();
      currency ??= curs.first.$1;
      if (item?['account'] != null) account = accounts.where((a) => a.id == item!['account']).firstOrNull;
      await _current();
      if (mounted) setState(() => ready = true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  String? get cur => isAccount ? account?.currency : currency;
  double get signed => (neg ? -1 : 1) * parseAmount(amount.text);

  Future<void> _current() async {
    current = null;
    if (isAccount) {
      current = account?.balance;
    } else if (cp != null) {
      try {
        final r = await Api.get('/finance/settlements/balance/', query: {'counterparty': cp!['id']}) as Map;
        current = toNum((r['balance'] as Map?)?[currency] ?? 0);
      } on ApiError {
        current = null;
      }
    }
    if (mounted) setState(() {});
  }

  void _applyTarget(String v) {
    if (v.trim().isEmpty || current == null) return;
    final tv = parseAmount(v) * (v.trim().startsWith('-') || v.trim().startsWith('−') ? -1 : 1);
    final diff = tv - current! + (item != null ? toNum(item!['amount']) : 0);
    neg = diff < 0;
    amount.text = amountText(diff.abs(), cur);
  }

  String? get missing {
    if (isAccount && account == null) return t('Hisobni tanlang');
    if (!isAccount && cp == null) return t('Kontragentni tanlang');
    if (parseAmount(amount.text) == 0) return t('Summani kiriting');
    return null;
  }

  Future<void> save() async {
    setState(() => busy = true);
    final body = {
      'kind': widget.kind,
      'date': date,
      if (time != null) 'time': time,
      'amount': amountOut(signed, cur),
      'note': note.text.trim(),
      if (isAccount) 'account': account!.id else ...{'counterparty': cp!['id'], 'currency': currency},
    };
    try {
      item != null ? await Api.patch('/finance/adjustments/${item!['id']}/', body) : await Api.post('/finance/adjustments/', body);
      Refs.changed();
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      dirty = false;
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> remove() async {
    if (!await confirmDelete(context, t("Korrektirovka №{n} o'chirilsinmi?", {'n': item!['number']}))) return;
    try {
      await Api.delete('/finance/adjustments/${item!['id']}/');
      Refs.changed();
      if (mounted) Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final err = showErrors;
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(
          title: Text(isAccount ? t("Korrektirovka: hisob qoldig'i") : t("Korrektirovka: o'zaro hisob-kitob")),
          actions: [
            if (item != null && Session.I.can('finance.adjustments', 'delete'))
              IconButton(onPressed: remove, icon: Icon(Icons.delete_outline, color: C.red), tooltip: t("O'chirish")),
          ],
        ),
        body: !ready
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                if (isAccount)
                  PickerField(
                    label: t('Hisob (kassa/bank)'),
                    value: account?.fullName,
                    icon: Icons.account_balance_wallet_outlined,
                    error: err && account == null ? t('Hisobni tanlang') : null,
                    onTap: () async {
                      final a = await pickOne<Account>(context, title: t('Hisob (kassa/bank)'), selected: account, items: [
                        for (final a in accounts) PickItem(a, a.name, trailing: a.balance == null ? curLabel(a.currency) : money(a.balance, a.currency)),
                      ]);
                      if (a != null) {
                        setState(() {
                          account = a;
                          dirty = true;
                        });
                        _current();
                      }
                    },
                  )
                else ...[
                  PickerField(
                    label: t('Kontragent'),
                    value: cp?['name'] as String?,
                    icon: Icons.person_outline,
                    error: err && cp == null ? t('Kontragentni tanlang') : null,
                    onTap: () async {
                      final c = await pickCounterparty(context);
                      if (c != null) {
                        setState(() {
                          cp = c;
                          dirty = true;
                        });
                        _current();
                      }
                    },
                  ),
                  const SizedBox(height: 14),
                  PickerField(
                    label: t('Valyuta'),
                    value: curs.where((c) => c.$1 == currency).firstOrNull?.$2 ?? currency,
                    onTap: () async {
                      final c = await pickOne<String>(context, title: t('Valyuta'), selected: currency, items: [for (final (k, l) in curs) PickItem(k, l)]);
                      if (c != null) {
                        setState(() {
                          currency = c;
                          dirty = true;
                        });
                        _current();
                      }
                    },
                  ),
                ],
                const SizedBox(height: 14),
                Card(
                  color: C.surface2,
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(children: [
                      Expanded(child: Text(t('Hozirgi qoldiq'), style: TextStyle(color: C.muted))),
                      Text(current == null ? '—' : money(current, cur),
                          style: TextStyle(fontWeight: FontWeight.w800, fontFeatures: tabular, color: _tone(current ?? 0))),
                    ]),
                  ),
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: target,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
                  decoration: InputDecoration(labelText: t('Yangi qoldiq'), helperText: t("Ixtiyoriy — farq o'zi hisoblanadi"), suffixText: curLabel(cur)),
                  onChanged: (v) => setState(() {
                    _applyTarget(v);
                    dirty = true;
                  }),
                ),
                const SizedBox(height: 14),
                Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SegmentedButton<bool>(
                    segments: const [ButtonSegment(value: false, label: SegText('+')), ButtonSegment(value: true, label: SegText('−'))],
                    selected: {neg},
                    showSelectedIcon: false,
                    onSelectionChanged: (x) => setState(() {
                      neg = x.first;
                      target.clear();
                      dirty = true;
                    }),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: AmountField(
                      controller: amount,
                      currency: cur,
                      big: false,
                      label: t('Korrektirovka summasi'),
                      error: err && parseAmount(amount.text) == 0 ? t('Summani kiriting') : null,
                      onChanged: (_) => setState(() {
                        target.clear();
                        dirty = true;
                      }),
                    ),
                  ),
                ]),
                Padding(
                  padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
                  child: Text(
                    isAccount
                        ? t("+ hisob qoldig'ini oshiradi, − kamaytiradi.")
                        : t("+ kontragent foydasiga (uning qarzi kamayadi / bizning qarzimiz oshadi), − uning qarzi oshadi."),
                    style: TextStyle(color: C.muted, fontSize: 12),
                  ),
                ),
                const SizedBox(height: 14),
                DateTimeField(
                    date: date,
                    time: time,
                    onChanged: (d, tm) => setState(() {
                          date = d ?? date;
                          time = tm;
                          dirty = true;
                        })),
                const SizedBox(height: 14),
                TextField(
                  controller: note,
                  decoration: InputDecoration(labelText: t('Izoh'), hintText: t("Masalan: boshlang'ich qoldiqni kiritish, inventarizatsiya farqi…")),
                  onChanged: (_) => dirty = true,
                ),
              ]),
        bottomNavigationBar: !ready
            ? null
            : SubmitBar(
                label: parseAmount(amount.text) != 0 ? t('Saqlash · {s}', {'s': '${neg ? '−' : '+'}${money(parseAmount(amount.text), cur)}'}) : t('Saqlash'),
                busy: busy,
                missing: missing,
                onMissing: () => setState(() => showErrors = true),
                onSubmit: save,
              ),
      ),
    );
  }
}

// ================================================================ Pul oqimi
class CashFlowScreen extends StatefulWidget {
  const CashFlowScreen({super.key});

  @override
  State<CashFlowScreen> createState() => _CashFlowScreenState();
}

class _CashFlowScreenState extends State<CashFlowScreen> {
  Period period = Period.of('month');
  String group = 'day';
  Account? account;

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['week', 'month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
        child: Row(children: [
          SegmentedButton<String>(
            segments: [ButtonSegment(value: 'day', label: SegText(t('Kunlik'))), ButtonSegment(value: 'month', label: SegText(t('Oylik')))],
            selected: {group},
            showSelectedIcon: false,
            style: const ButtonStyle(visualDensity: VisualDensity.compact),
            onSelectionChanged: (x) => setState(() => group = x.first),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: ActionChip(
              avatar: const Icon(Icons.account_balance_wallet_outlined, size: 18),
              label: Text(account?.name ?? t('Hamma hisoblar'), overflow: TextOverflow.ellipsis),
              onPressed: () async {
                final list = await Refs.accounts();
                if (!context.mounted) return;
                final a = await pickOne<int>(context, title: t('Hisob (kassa/bank)'), selected: account?.id ?? 0, items: [
                  PickItem(0, t('Hamma hisoblar')),
                  for (final a in list) PickItem(a.id, a.name, trailing: curLabel(a.currency)),
                ]);
                if (a != null) setState(() => account = a == 0 ? null : list.firstWhere((x) => x.id == a));
              },
            ),
          ),
        ]),
      ),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('${period.from}-${period.to}-$group-${account?.id}'),
          load: () async =>
              ((await Api.get('/finance/cash-flow/', query: {...period.query, 'group': group, if (account != null) 'account': account!.id})) as Map).cast(),
          builder: (context, d, reload) {
            final rows = ((d['rows'] as List?) ?? []).cast<Map>();
            final tot = (d['totals'] as Map?) ?? {};
            bool idle(Map r) => _bag(r['in']).isEmpty && _bag(r['out']).isEmpty;
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(children: [
                    _kv(t('Davr boshidagi qoldiq'), _bagText(d['opening'])),
                    _kv(t('Kirim'), _bagText(tot['in'], color: C.green)),
                    _kv(t('Chiqim'), _bagText(tot['out'])),
                    _kv(t('Sof oqim'), _bagText(tot['net'], weight: FontWeight.w800)),
                    const Divider(height: 16),
                    _kv(t('Davr oxiridagi qoldiq'), _bagText(d['closing'], weight: FontWeight.w800, size: 16)),
                  ]),
                ),
              ),
              const SizedBox(height: 8),
              for (final r in rows.reversed.where((r) => !idle(r)))
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(12),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Row(children: [
                          Expanded(
                            child: Text(group == 'month' ? _monthName('${r['month'] ?? r['key']}') : date(r['key']),
                                style: const TextStyle(fontWeight: FontWeight.w700)),
                          ),
                          _bagText(r['net'], weight: FontWeight.w800),
                        ]),
                        const SizedBox(height: 4),
                        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Expanded(
                              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            for (final x in _bag(r['in'])) Text('+$x', style: TextStyle(color: C.green, fontSize: 13, fontFeatures: tabular)),
                            for (final x in _bag(r['out'])) Text('−$x', style: TextStyle(fontSize: 13, fontFeatures: tabular)),
                          ])),
                          Column(crossAxisAlignment: CrossAxisAlignment.end, children: [
                            Text(t('qoldiq'), style: TextStyle(color: C.muted, fontSize: 11)),
                            _bagText(r['balance'], size: 13, weight: FontWeight.w500),
                          ]),
                        ]),
                      ]),
                    ),
                  ),
                ),
              if (rows.every(idle)) EmptyView(text: t("Davrda pul harakati yo'q")),
            ]);
          },
        ),
      ),
    ]);
  }

  String _monthName(String iso) {
    final d = DateTime.tryParse(iso.length == 7 ? '$iso-01' : iso);
    return d == null ? iso : '${t(monthsUz[d.month - 1])} ${d.year}';
  }

  Widget _kv(String k, Widget v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [Expanded(child: Text(k, style: TextStyle(color: C.muted))), v]),
      );
}

// ================================================================ Foyda va zarar
class PnlScreen extends StatefulWidget {
  const PnlScreen({super.key});

  @override
  State<PnlScreen> createState() => _PnlScreenState();
}

class _PnlScreenState extends State<PnlScreen> {
  Period period = Period.of('month');
  String? currency;
  final open = <String>{'opex', 'other'};
  List<(String, String)> curs = [];

  @override
  void initState() {
    super.initState();
    Refs.currencies().then((l) {
      if (mounted)
        setState(() {
          curs = l;
          currency = l.first.$1;
        });
    }, onError: (_) {
      if (mounted) setState(() => currency = 'UZS');
    });
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      PeriodBar(value: period, keys: const ['month', 'last_month', 'year'], onChanged: (p) => setState(() => period = p)),
      if (curs.length > 1)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 4),
          child: Row(children: [
            Text(t('Hisobot valyutasi'), style: TextStyle(color: C.muted)),
            const Spacer(),
            SegmentedButton<String>(
              segments: [for (final (c, l) in curs) ButtonSegment(value: c, label: SegText(l))],
              selected: {currency!},
              showSelectedIcon: false,
              style: const ButtonStyle(visualDensity: VisualDensity.compact),
              onSelectionChanged: (x) => setState(() => currency = x.first),
            ),
          ]),
        )
      else
        const SizedBox(height: 8),
      Expanded(
        child: currency == null
            ? const Center(child: CircularProgressIndicator())
            : Loader<Map<String, dynamic>>(
                key: ValueKey('${period.from}-${period.to}-$currency'),
                load: () async => ((await Api.get('/finance/pnl/', query: {...period.query, 'currency': currency})) as Map).cast(),
                builder: (context, d, reload) {
                  final rows = ((d['rows'] as List?) ?? []).cast<Map>();
                  final c = '${d['currency'] ?? currency}';
                  final warnings = ((d['warnings'] as List?) ?? []).map((e) => '$e').toList();
                  String? group;
                  final out = <Widget>[];
                  for (var i = 0; i < rows.length; i++) {
                    final r = rows[i];
                    final level = toNum(r['level']).round();
                    if (level == 0) group = '${r['key']}';
                    if (level > 0 && !open.contains(group)) continue;
                    final hasKids = level == 0 && i + 1 < rows.length && toNum(rows[i + 1]['level']) == 1;
                    final total = r['total'] == true;
                    final neg = toNum(r['amount']) < 0;
                    final key = '${r['key']}';
                    out.add(Container(
                      decoration: BoxDecoration(
                        color: total ? C.surface2 : null,
                        border: Border(bottom: BorderSide(color: C.border)),
                      ),
                      child: InkWell(
                        onTap: hasKids ? () => setState(() => open.contains(key) ? open.remove(key) : open.add(key)) : null,
                        child: Padding(
                          padding: EdgeInsets.fromLTRB(level > 0 ? 34 : 12, 11, 12, 11),
                          child: Row(children: [
                            if (hasKids) Icon(open.contains(key) ? Icons.expand_more : Icons.chevron_right, size: 18, color: C.muted),
                            Expanded(
                              child: Text(t('${r['label']}'),
                                  style: TextStyle(
                                      fontWeight: total ? FontWeight.w800 : (level == 0 ? FontWeight.w600 : FontWeight.w400), fontSize: level > 0 ? 13 : 14)),
                            ),
                            Text(money(r['amount'], c),
                                style: TextStyle(
                                    fontWeight: total ? FontWeight.w800 : FontWeight.w600,
                                    color: neg ? C.red : C.text,
                                    fontFeatures: tabular,
                                    fontSize: level > 0 ? 13 : 14)),
                          ]),
                        ),
                      ),
                    ));
                  }
                  return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                    for (final w in warnings)
                      Card(color: C.amberBg, child: Padding(padding: const EdgeInsets.all(10), child: Text(w, style: TextStyle(color: C.amber, fontSize: 13)))),
                    Card(child: Column(children: out)),
                    const SizedBox(height: 10),
                    Row(children: [
                      Expanded(child: Tile(label: t('Yalpi rentabellik'), lines: ['${d['gross_margin_pct'] ?? '—'}%'])),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Tile(
                          label: t('Sof rentabellik'),
                          lines: ['${d['net_margin_pct'] ?? '—'}%'],
                          color: toNum(d['net_margin_pct']) < 0 ? C.red : null,
                        ),
                      ),
                    ]),
                    const SizedBox(height: 10),
                    Text(t("Har bir summa o'z sanasidagi kurs bo'yicha hisobot valyutasiga aylantiriladi. Tushum va tannarx buyurtma sotilganda hisoblanadi."),
                        style: TextStyle(color: C.muted, fontSize: 12)),
                  ]);
                },
              ),
      ),
    ]);
  }
}
