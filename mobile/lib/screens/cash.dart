// Kassa va bank: har hisobning qoldig'i o'z valyutasida, bugungi harakatlar va uchta amal — kirim, chiqim, ko'chirish.
// Kassir faqat o'ziga biriktirilgan kassalarni ko'radi (server shuni qaytaradi). Hisobga bosilsa — shu hisobning oxirgi harakatlari.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';
import 'counterparty.dart';

class CashScreen extends StatefulWidget {
  const CashScreen({super.key});

  @override
  State<CashScreen> createState() => _CashScreenState();
}

class _CashScreenState extends State<CashScreen> {
  int? account; // tanlangan hisob — uning oxirgi harakatlari; null — bugun, hammasi
  int stamp = 0;

  Future<Map<String, dynamic>> load() async {
    final today = isoDate(DateTime.now());
    final res = await Future.wait([
      Api.get('/finance/accounts/'),
      if (Session.I.can('finance.payments'))
        Api.get('/finance/transactions/', query: {
          if (account == null) ...{'date_from': today, 'date_to': today} else 'account': account,
          'page': 1,
          'page_size': account == null ? 100 : 40,
        }),
    ]);
    final acc = ((res[0] is Map ? (res[0] as Map)['results'] : res[0]) as List).where((a) => a['is_active'] != false).toList();
    return {'accounts': acc, if (res.length > 1) 'tx': res[1]};
  }

  Future<void> open(Widget screen) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => screen));
    if (ok == true) setState(() => stamp++);
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final actions = [
      if (s.can('finance.income', 'create')) (t('Kirim'), Icons.south_west_rounded, () => open(const MoneyFormScreen(direction: 'in'))),
      if (s.can('finance.expense', 'create')) (t('Chiqim'), Icons.north_east_rounded, () => open(const MoneyFormScreen(direction: 'out'))),
      if (s.can('finance.transfer', 'create')) (t("Ko'chirish"), Icons.swap_horiz_rounded, () => open(const TransferScreen())),
    ];
    return Scaffold(
      body: Loader<Map<String, dynamic>>(
        key: ValueKey('$stamp-$account'),
        load: load,
        builder: (context, d, reload) {
          final accounts = (d['accounts'] as List).cast<Map>();
          final tx = d['tx'] as Map?;
          final rows = ((tx?['results'] as List?) ?? []).cast<Map>();
          final sel = accounts.where((a) => a['id'] == account).firstOrNull;
          return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
            if (accounts.isEmpty) EmptyView(text: t("Sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting.")),
            for (final a in accounts) _AccountCard(a: a, on: a['id'] == account, onTap: () => setState(() => account = account == a['id'] ? null : a['id'] as int)),
            if (tx != null) ...[
              SectionTitle(
                sel == null ? t('Bugun') : t('{a} · oxirgi harakatlar', {'a': sel['name']}),
                trailing: sel == null
                    ? Text(_totals(tx), style: const TextStyle(color: C.muted, fontSize: 12, fontFeatures: tabular))
                    : TextButton(onPressed: () => setState(() => account = null), child: Text(t('Hammasi'))),
              ),
              if (rows.isEmpty) EmptyView(text: sel == null ? t("Bugun harakat yo'q") : t("Bu hisobda harakat yo'q")),
              for (final x in rows) TxRow(x: x.cast<String, dynamic>(), showDate: sel != null),
            ],
          ]);
        },
      ),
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

/// Bugungi kirim va chiqim, har valyuta alohida: "+8 400 000 so'm  −6 000 000 so'm"
String _totals(Map tx) => [
      for (final (sign, key) in [('+', 'in'), ('−', 'out')])
        for (final e in ((tx[key] as Map?) ?? {}).entries)
          if (toNum(e.value) != 0) '$sign${money(e.value, e.key as String)}',
    ].join('  ');

class _AccountCard extends StatelessWidget {
  const _AccountCard({required this.a, required this.on, required this.onTap});

  final Map a;
  final bool on;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final bal = toNum(a['balance']);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: on ? C.primary : C.border, width: on ? 1.5 : 1)),
        child: InkWell(
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Row(children: [
              CircleAvatar(
                radius: 20,
                backgroundColor: const Color(0xFFDCE7FD),
                child: Icon(a['kind'] == 'bank' ? Icons.account_balance_outlined : Icons.payments_outlined, color: C.primary, size: 20),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${a['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                  Text([a['kind'] == 'bank' ? t('Bank') : t('Kassa'), if (a['branch_name'] != null) a['branch_name']].join(' · '),
                      style: const TextStyle(color: C.muted, fontSize: 12)),
                ]),
              ),
              Text(money(bal, a['currency'] as String?),
                  style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: bal < 0 ? C.red : C.text, fontFeatures: tabular)),
            ]),
          ),
        ),
      ),
    );
  }
}
