// Kontragentlar: ro'yxat, tanlash oynasi va karta. Bitta kartada ham mijoz, ham yetkazuvchi tomoni;
// qarz har valyutada alohida plitkada. Bo'limlar (hujjatlar, to'lovlar, hodisalar, rekvizit) — gorizontal chiplar.
import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import '../core/models.dart';
import 'cash_form.dart';
import 'tx_row.dart';
import 'order_detail.dart';
import 'people.dart' show editCounterparty;
import 'finance_reports.dart' show StatementScreen;
import '../ui/period.dart';
import '../ui/report_currency.dart';

String _role(Map c) => [if (c['is_client'] == true) t('Mijoz'), if (c['is_supplier'] == true) t('Yetkazuvchi')].join(' · ');

/// Kontragent tanlash (pastdan chiqadigan oyna, qidiruv bilan). role: 'client' | 'supplier' | null
Future<Map<String, dynamic>?> pickCounterparty(BuildContext context, {String? role}) => showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      // klaviatura ochilsa varaq qisqaradi — pastki natijalar klaviatura ortida qolmaydi
      builder: (ctx) => Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
          child: SizedBox(height: MediaQuery.of(ctx).size.height * .85, child: _CounterpartyList(role: role, pick: true))),
    );

/// Kontragentlar ro'yxati (Ko'proq → Kontragentlar)
class CounterpartiesScreen extends StatelessWidget {
  const CounterpartiesScreen({super.key});

  @override
  Widget build(BuildContext context) => const _CounterpartyListPage();
}

class _CounterpartyListPage extends StatefulWidget {
  const _CounterpartyListPage();

  @override
  State<_CounterpartyListPage> createState() => _CounterpartyListPageState();
}

class _CounterpartyListPageState extends State<_CounterpartyListPage> {
  int stamp = 0;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: _CounterpartyList(key: ValueKey(stamp)),
        floatingActionButton: Session.I.can('counterparties', 'create') && !Session.I.readOnly
            ? FloatingActionButton.extended(
                onPressed: () async {
                  if (await editCounterparty(context)) setState(() => stamp++);
                },
                icon: const Icon(Icons.person_add_alt),
                label: Text(t('Kontragent')),
              )
            : null,
      );
}

class _CounterpartyList extends StatefulWidget {
  const _CounterpartyList({super.key, this.role, this.pick = false});

  final String? role;
  final bool pick;

  @override
  State<_CounterpartyList> createState() => _CounterpartyListState();
}

class _CounterpartyListState extends State<_CounterpartyList> {
  String search = '';
  Timer? _debounce;
  int stamp = 0;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: TextField(
          autofocus: widget.pick,
          decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Nomi, telefon yoki INN')),
          onChanged: (v) {
            _debounce?.cancel();
            _debounce = Timer(
                const Duration(milliseconds: 350),
                () => setState(() {
                      search = v.trim();
                      stamp++;
                    }));
          },
        ),
      ),
      Expanded(
        child: Loader<List<dynamic>>(
          key: ValueKey(stamp),
          load: () async {
            final r = await Api.get('/crm/counterparties/', query: {
              'search': search,
              'is_active': 'true',
              if (widget.role == 'client') 'is_client': 'true',
              if (widget.role == 'supplier') 'is_supplier': 'true',
            });
            final l = (r is Map ? r['results'] : r) as List;
            return l.take(60).toList(); // telefonda uzun ro'yxat kerak emas — qidiruv bilan toraytiriladi
          },
          isEmpty: (l) => l.isEmpty,
          empty: EmptyView(text: search.isEmpty ? t("Kontragentlar yo'q") : t('«{q}» bo\'yicha hech narsa topilmadi', {'q': search})),
          builder: (context, list, reload) => ListView.separated(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
            itemCount: list.length,
            separatorBuilder: (_, __) => const SizedBox(height: 6),
            itemBuilder: (context, i) {
              final c = (list[i] as Map).cast<String, dynamic>();
              return Card(
                child: ListTile(
                  title: Text('${c['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text([_role(c), if ((c['phone'] ?? '') != '') c['phone']].where((x) => '$x'.isNotEmpty).join(' · ')),
                  trailing: widget.pick ? null : const Icon(Icons.chevron_right),
                  onTap: () => widget.pick
                      ? Navigator.pop(context, c)
                      : Navigator.push(context, MaterialPageRoute(builder: (_) => CounterpartyScreen(id: c['id'] as int, name: '${c['name']}'))),
                ),
              );
            },
          ),
        ),
      ),
    ]);
  }
}

class CounterpartyScreen extends StatefulWidget {
  const CounterpartyScreen({super.key, required this.id, this.name});

  final int id;
  final String? name;

  @override
  State<CounterpartyScreen> createState() => _CounterpartyScreenState();
}

class _CounterpartyScreenState extends State<CounterpartyScreen> {
  String tab = 'docs';
  int stamp = 0;

  Future<Map<String, dynamic>> load() async {
    final s = Session.I;
    final seesBalance = s.can('counterparties.balance') || s.can('finance.settlements');
    final res = await Future.wait([
      Api.get('/crm/counterparties/${widget.id}/card/'),
      if (seesBalance) Api.get('/finance/settlements/balance/', query: {'counterparty': widget.id, 'display': s.display}),
    ]);
    return {...(res[0] as Map).cast<String, dynamic>(), if (seesBalance) 'bal': res[1]};
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Scaffold(
      appBar: AppBar(title: Text(widget.name ?? t('Kontragent')), actions: [
        if (s.can('counterparties', 'edit') && !s.readOnly)
          IconButton(
            tooltip: t('Tahrirlash'),
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              try {
                final c = (await Api.get('/crm/counterparties/${widget.id}/') as Map).cast<String, dynamic>();
                if (!context.mounted) return;
                if (await editCounterparty(context, c)) setState(() => stamp++);
              } on ApiError catch (e) {
                if (context.mounted) toast(context, e.message, error: true);
              }
            },
          ),
      ]),
      body: Loader<Map<String, dynamic>>(
        key: ValueKey(stamp),
        load: load,
        builder: (context, d, reload) {
          final c = (d['counterparty'] as Map).cast<String, dynamic>();
          final tabs = [
            if (s.can('counterparties.docs')) ('docs', t('Hujjatlar')),
            if (s.can('counterparties.docs')) ('pays', t("To'lovlar")),
            if (s.can('counterparties.events')) ('events', t('Hodisalar')),
            ('info', t('Rekvizit')),
          ];
          if (!tabs.any((x) => x.$1 == tab)) tab = tabs.first.$1;
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Row(children: [
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${c['name']}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                  Text(_role(c), style: TextStyle(color: C.muted)),
                ]),
              ),
              if ((c['phone'] ?? '') != '')
                IconButton.filledTonal(
                  tooltip: t("Qo'ng'iroq qilish"),
                  onPressed: () => launchUrl(Uri.parse('tel:${'${c['phone']}'.replaceAll(RegExp(r'[^\d+]'), '')}')),
                  icon: const Icon(Icons.call),
                ),
            ]),
            if (d['bal'] != null) ...[
              const SizedBox(height: 12),
              _Balance(data: (d['bal'] as Map).cast<String, dynamic>()),
              const SizedBox(height: 6),
              Row(children: [
                Expanded(
                  child: OutlinedButton.icon(
                    icon: const Icon(Icons.fact_check_outlined, size: 18),
                    label: Text(t('Akt-sverka')),
                    onPressed: () async {
                      await Navigator.push(
                          context,
                          MaterialPageRoute(
                              builder: (_) =>
                                  StatementScreen(row: {'counterparty': widget.id, 'name': widget.name ?? d['name'] ?? ''}, period: Period.of('year'))));
                      if (mounted) setState(() => stamp++);
                    },
                  ),
                ),
                const SizedBox(width: 8),
                ReportCurrencySwitch(onChanged: () => setState(() => stamp++)),
              ]),
            ],
            const SizedBox(height: 14),
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(children: [
                for (final (k, l) in tabs)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(label: Text(l), selected: tab == k, onSelected: (_) => setState(() => tab = k)),
                  ),
              ]),
            ),
            const SizedBox(height: 10),
            ...switch (tab) {
              'docs' => _docs(context, d),
              'pays' => _pays(d),
              'events' => _events(d),
              _ => _info(c),
            },
          ]);
        },
      ),
      bottomNavigationBar: s.readOnly ? null : _actions(context),
    );
  }

  Widget? _actions(BuildContext context) {
    final s = Session.I;
    final note = s.can('counterparties.events', 'create');
    final pay = s.can('finance.income', 'create');
    if (!note && !pay) return null;
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
        child: Row(children: [
          if (note)
            Expanded(
              flex: 2,
              // ikonkasiz — ikki tugma telefonda bir qatorga, yozuv bo'linmasdan sig'adi
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50), padding: const EdgeInsets.symmetric(horizontal: 8)),
                onPressed: () async {
                  if ((await writeNote(context, widget.id) == true) && mounted)
                    setState(() {
                      tab = 'events';
                      stamp++;
                    });
                },
                child: Text(t('Hodisa yozish'), maxLines: 1),
              ),
            ),
          if (note && pay) const SizedBox(width: 10),
          if (pay)
            Expanded(
              flex: 3,
              child: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(50), padding: const EdgeInsets.symmetric(horizontal: 8)),
                onPressed: () async {
                  final ok = await Navigator.push<bool>(
                      context, MaterialPageRoute(builder: (_) => MoneyFormScreen(direction: 'in', counterparty: {'id': widget.id, 'name': widget.name})));
                  if (ok == true) setState(() => stamp++);
                },
                child: Text(t("To'lov qabul qilish"), maxLines: 1),
              ),
            ),
        ]),
      ),
    );
  }

  List<Widget> _docs(BuildContext context, Map<String, dynamic> d) {
    final orders = (d['orders'] as List? ?? []).cast<Map>();
    final sales = (d['sales'] as List? ?? []).cast<Map>();
    final seesAmount = Session.I.can('orders.amount');
    if (orders.isEmpty && sales.isEmpty) return [EmptyView(text: t("Hujjatlar yo'q"))];
    return [
      for (final o in orders)
        _DocRow(
          title: t('Buyurtma №{n}', {'n': o['number']}),
          sub: '${shortDate(o['date'])} · ${o['status_display'] ?? ''}',
          amount: seesAmount ? money(o['amount'], o['currency'] as String?) : null,
          debt: seesAmount && toNum(o['debt']) > 0 ? t('qarz {s}', {'s': money(o['debt'], o['currency'] as String?)}) : null,
          onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: o['id'] as int))),
        ),
      for (final x in sales)
        _DocRow(
          title: t('Sotuv №{n}', {'n': x['number']}),
          sub: '${shortDate(x['date'])} · ${x['status_display'] ?? ''}',
          amount: money(x['total'], x['currency'] as String?),
          debt: toNum(x['debt']) > 0 ? t('qarz {s}', {'s': money(x['debt'], x['currency'] as String?)}) : null,
        ),
    ];
  }

  List<Widget> _pays(Map<String, dynamic> d) {
    final txs = (d['transactions'] as List? ?? []).cast<Map>();
    if (txs.isEmpty) return [EmptyView(text: t("To'lovlar yo'q"))];
    return [for (final x in txs) TxRow(x: Tx(x.cast<String, dynamic>()), onChanged: () => setState(() => stamp++))];
  }

  List<Widget> _events(Map<String, dynamic> d) {
    final notes = (d['notes'] as List? ?? []).cast<Map>();
    if (notes.isEmpty) return [EmptyView(text: t("Hodisalar yo'q. Qo'ng'iroqdan keyin qisqa izoh yozib qo'ying."))];
    return [
      for (final n in notes)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${n['text']}'),
              const SizedBox(height: 4),
              Text('${n['author'] ?? ''} · ${date(n['created_at'])} ${'${n['created_at'] ?? ''}'.length >= 16 ? '${n['created_at']}'.substring(11, 16) : ''}',
                  style: TextStyle(color: C.muted, fontSize: 12)),
            ]),
          ),
        ),
    ];
  }

  List<Widget> _info(Map<String, dynamic> c) {
    final rows = [
      (t('Telefon'), c['phone']),
      (t('Telefon 2'), c['phone2']),
      (t('Kontakt shaxs'), c['contact_person']),
      (t('Manzil'), c['address']),
      ('Email', c['email']),
      (t('INN'), c['inn']),
      (t('Bank'), c['bank_name']),
      (t('MFO'), c['bank_mfo']),
      (t('Hisob raqam'), c['bank_account']),
      (t('Izoh'), c['note']),
    ].where((r) => '${r.$2 ?? ''}'.trim().isNotEmpty).toList();
    if (rows.isEmpty) return [EmptyView(text: t("Rekvizitlar kiritilmagan"))];
    return [
      Card(
        child: Column(children: [
          for (final (l, v) in rows)
            ListTile(
                dense: true,
                title: Text(l, style: TextStyle(color: C.muted, fontSize: 12)),
                subtitle: SelectableText('$v', style: TextStyle(fontSize: 15, color: C.text))),
        ]),
      ),
    ];
  }
}

/// Balans — MoySklad kabi bitta raqam hisobot valyutasida (bugungi kurs): manfiy — u bizga qarz, musbat — biz unga qarzmiz.
/// Kurs kiritilmagan bo'lsa — valyuta bo'yicha alohida. Tarkibi (har valyuta) — kichik yozuvda.
class _Balance extends StatelessWidget {
  const _Balance({required this.data});

  final Map<String, dynamic> data;

  @override
  Widget build(BuildContext context) {
    final bal = ((data['balance'] as Map?) ?? {}).cast<String, dynamic>();
    final cur = '${data['display'] ?? data['base'] ?? 'UZS'}';
    final totals = data['totals'] as Map?;
    if (bal.isEmpty) {
      return Card(
          child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(t("Qarz yo'q — hisob-kitob yopilgan"), style: TextStyle(color: C.green, fontWeight: FontWeight.w600))));
    }
    if (totals == null || totals[cur] == null) {
      return Row(children: [
        for (final (i, e) in bal.entries.indexed) ...[
          if (i > 0) const SizedBox(width: 8),
          Expanded(
            child: Tile(
              label: toNum(e.value) < 0 ? t('Bizga qarz, {c}', {'c': curLabel(e.key)}) : t('Bizning qarz, {c}', {'c': curLabel(e.key)}),
              lines: [money(toNum(e.value).abs(), e.key)],
              color: toNum(e.value) < 0 ? C.red : C.amber,
            ),
          ),
        ],
      ]);
    }
    final n = toNum(totals[cur]);
    final mixed = bal.length > 1 || bal.keys.first != cur;
    if (n == 0) {
      return Card(
          child: Padding(
              padding: const EdgeInsets.all(12),
              child: Text(t("Qarz yo'q — hisob-kitob yopilgan"), style: TextStyle(color: C.green, fontWeight: FontWeight.w600))));
    }
    return Tile(
      label: n < 0 ? t('Bizga qarz') : t('Bizning qarz'),
      lines: [money(n.abs(), cur)],
      color: n < 0 ? C.red : C.amber,
      sub: mixed ? bal.entries.map((e) => money(e.value, e.key)).join(' + ') : null,
    );
  }
}

class _DocRow extends StatelessWidget {
  const _DocRow({required this.title, required this.sub, this.amount, this.debt, this.onTap});

  final String title;
  final String sub;
  final String? amount;
  final String? debt;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Card(
          child: ListTile(
            onTap: onTap,
            title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
            subtitle: Text(sub),
            trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
              if (amount != null) Text(amount!, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: C.text, fontFeatures: tabular)),
              if (debt != null) Text(debt!, style: TextStyle(color: C.red, fontSize: 13, fontWeight: FontWeight.w600)),
            ]),
          ),
        ),
      );
}

/// Pul harakati qatori (kassa, kontragent kartasi): kim / nima, summa +/−, kassa va vaqt
/// Hodisa yozish: qo'ng'iroqdan keyin qisqa izoh. true — yozildi.
Future<bool?> writeNote(BuildContext context, int counterparty) {
  final text = TextEditingController();
  var busy = false;
  return showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (ctx) => StatefulBuilder(
      builder: (ctx, set) => Padding(
        padding: EdgeInsets.fromLTRB(16, 0, 16, MediaQuery.of(ctx).viewInsets.bottom + 16),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(t('Hodisa yozish'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
          const SizedBox(height: 12),
          TextField(
              controller: text,
              autofocus: true,
              minLines: 3,
              maxLines: 6,
              decoration: InputDecoration(hintText: t("Masalan: qo'ng'iroq qildim, juma kuni to'layman dedi"))),
          const SizedBox(height: 12),
          FilledButton(
            onPressed: busy
                ? null
                : () async {
                    if (text.text.trim().isEmpty) return;
                    set(() => busy = true);
                    try {
                      await Api.post('/crm/notes/', {'counterparty': counterparty, 'text': text.text.trim()});
                      if (ctx.mounted) Navigator.pop(ctx, true);
                    } on ApiError catch (e) {
                      if (ctx.mounted) toast(ctx, e.message, error: true);
                      set(() => busy = false);
                    }
                  },
            child: Text(t('Saqlash')),
          ),
        ]),
      ),
    ),
  );
}
