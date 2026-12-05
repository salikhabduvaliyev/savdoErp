// Buyurtma kartasi: holat, qarz, sexdagi jarayon, mijozga qo'ng'iroq, to'lovlar va to'lov qabul qilish.
// Tugmalar pastda — bosh barmoq yetadigan joyda.
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'payment.dart';

class OrderDetailScreen extends StatefulWidget {
  const OrderDetailScreen({super.key, required this.id});

  final int id;

  @override
  State<OrderDetailScreen> createState() => _OrderDetailScreenState();
}

class _OrderDetailScreenState extends State<OrderDetailScreen> {
  int stamp = 0;
  Map<String, dynamic>? order;

  Future<Map<String, dynamic>> load() async {
    final s = Session.I;
    final o = await Api.get('/orders/${widget.id}/') as Map<String, dynamic>;
    final res = await Future.wait([
      s.can('orders.payments') ? Api.get('/finance/transactions/', query: {'order': widget.id}).catchError((_) => null) : Future.value(null),
      s.can('counterparties') && o['client'] != null ? Api.get('/crm/counterparties/${o['client']}/').catchError((_) => null) : Future.value(null),
    ]);
    final tx = res[0];
    return {'o': o, 'tx': tx is Map ? tx['results'] : tx, 'client': res[1]};
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final o = order;
    final debt = toNum(o?['debt']);
    final canPay = o != null && s.can('orders.payments', 'create') && s.can('orders.amount') && debt > 0 && !s.readOnly;
    return Scaffold(
      appBar: AppBar(title: Text(o == null ? t('Buyurtma') : '№${o['number']}')),
      body: Loader<Map<String, dynamic>>(
        key: ValueKey(stamp),
        load: () async {
          final d = await load();
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted) setState(() => order = d['o'] as Map<String, dynamic>);
          });
          return d;
        },
        builder: (context, d, reload) {
          final o = d['o'] as Map<String, dynamic>;
          final cur = o['currency'] as String?;
          final txs = (d['tx'] as List?) ?? [];
          final phone = (d['client'] as Map?)?['phone'] as String?;
          final pending = (o['production_pending'] as List?) ?? [];
          return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
            Row(children: [
              Expanded(child: Text('${o['client_name'] ?? ''}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800))),
              if (phone != null && phone.trim().isNotEmpty)
                IconButton.filledTonal(
                  tooltip: t("Qo'ng'iroq qilish"),
                  onPressed: () => launchUrl(Uri(scheme: 'tel', path: phone.replaceAll(RegExp(r'[^\d+]'), ''))),
                  icon: const Icon(Icons.call),
                ),
            ]),
            const SizedBox(height: 6),
            Wrap(spacing: 6, runSpacing: 6, children: [
              Pill(t('${o['status_display']}'), color: Pill.hex(o['state_color'] as String?)),
              if (o['plan_date'] != null) Pill(t('{d} gacha', {'d': date(o['plan_date'])}), color: o['is_overdue'] == true ? C.red : C.muted),
              if (o['is_overdue'] == true) Pill(t('{n} kun kechikdi', {'n': o['overdue_days']}), color: C.red),
            ]),
            if (s.can('orders.amount')) ...[
              const SizedBox(height: 14),
              Row(children: [
                Expanded(child: Tile(label: t('Summa'), lines: [short(o['amount'], cur)])),
                const SizedBox(width: 8),
                Expanded(child: Tile(label: t("To'langan"), lines: [short(o['paid'], cur)], color: C.green)),
                const SizedBox(width: 8),
                Expanded(child: Tile(label: t('Qarz'), lines: [short(o['debt'], cur)], color: toNum(o['debt']) > 0 ? C.red : null)),
              ]),
            ],
            SectionTitle(t('Ishlab chiqarish')),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Row(children: [
                    Expanded(child: Text(o['stage'] != null ? t('Bosqich: {s}', {'s': o['stage']}) : t("Hali sexga berilmagan"), style: const TextStyle(fontWeight: FontWeight.w600))),
                    Text('${(toNum(o['progress']) * 100).round()}%', style: const TextStyle(fontWeight: FontWeight.w700)),
                  ]),
                  const SizedBox(height: 8),
                  LinearProgressIndicator(value: toNum(o['progress']).clamp(0, 1).toDouble(), minHeight: 6, borderRadius: BorderRadius.circular(3)),
                  if (o['production_date'] != null) ...[
                    const SizedBox(height: 8),
                    Text(t('Ishlab chiqarish sanasi: {d}', {'d': date(o['production_date'])}), style: const TextStyle(color: C.muted)),
                  ],
                  if (pending.isNotEmpty) Text(t('Jarayonda: {x}', {'x': pending.join(', ')}), style: const TextStyle(color: C.muted)),
                ]),
              ),
            ),
            if (txs.isNotEmpty) ...[
              SectionTitle(t("To'lovlar")),
              Card(
                child: Column(children: [
                  for (final (i, x) in txs.indexed) ...[
                    if (i > 0) const Divider(),
                    ListTile(
                      dense: true,
                      title: Text('${x['account_name'] ?? ''}'),
                      subtitle: Text('${date(x['date'])}${x['description'] != null && '${x['description']}'.isNotEmpty ? ' · ${x['description']}' : ''}'),
                      trailing: Text(money(x['amount'], x['currency'] as String? ?? cur),
                          style: const TextStyle(fontWeight: FontWeight.w700, color: C.green, fontFeatures: tabular)),
                    ),
                  ],
                ]),
              ),
            ],
            if ('${o['note'] ?? ''}'.isNotEmpty) ...[SectionTitle(t('Izoh')), Text('${o['note']}')],
          ]);
        },
      ),
      bottomNavigationBar: canPay
          ? SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: FilledButton.icon(
                  style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
                  icon: const Icon(Icons.payments_outlined),
                  label: Text(t("To'lov qabul qilish")),
                  onPressed: () async {
                    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => PaymentScreen(order: o)));
                    if (ok == true) setState(() => stamp++);
                  },
                ),
              ),
            )
          : null,
    );
  }
}
