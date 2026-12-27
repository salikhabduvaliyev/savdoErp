// Buyurtmalar kanbani: telefonda 2 ustun, qolganlari yon tomonga suriladi. Kartani bosib turib boshqa ustunga sudrasa —
// holat o'zgaradi (orders.status huquqi bo'lsa). Bekor qilish bu yerda yo'q — tasodifan bo'lmasin (buyurtma kartasida, saytda).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'order_detail.dart';

const boardStatuses = ['new', 'confirmed', 'in_production', 'ready', 'delivered'];

class OrdersBoard extends StatefulWidget {
  const OrdersBoard({super.key, this.search = ''});

  final String search;

  @override
  State<OrdersBoard> createState() => _OrdersBoardState();
}

class _OrdersBoardState extends State<OrdersBoard> {
  final data = <String, Map<String, dynamic>>{}; // holat → {count, results}
  Map<String, String> labels = {};
  ApiError? error;
  bool loading = true;
  String? hover; // sudralayotgan karta ustidagi ustun

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void didUpdateWidget(covariant OrdersBoard old) {
    super.didUpdateWidget(old);
    if (old.search != widget.search) load();
  }

  Future<void> load([List<String>? only]) async {
    setState(() { loading = data.isEmpty; error = null; });
    try {
      final which = only ?? boardStatuses;
      final res = await Future.wait([
        if (labels.isEmpty) Api.get('/core/meta/'),
        for (final s in which)
          // topshirilganlar ko'p bo'ladi — oxirgilari yetarli
          Api.get('/orders/', query: {'status': s, 'search': widget.search, 'page': 1, 'page_size': s == 'delivered' ? 15 : 40}),
      ]);
      var i = 0;
      if (labels.isEmpty) {
        labels = {for (final x in ((res[0] as Map)['order_statuses'] as List)) '${x['value']}': '${x['label']}'};
        i = 1;
      }
      if (!mounted) return;
      setState(() {
        for (final s in which) {
          data[s] = (res[i++] as Map).cast<String, dynamic>();
        }
        loading = false;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() { error = e; loading = false; });
    }
  }

  Future<void> move(Map o, String to) => runOnce('orders_board.dart:move:${o['id']}', () async {
    final from = o['status'] as String;
    if (from == to) return;
    try {
      await Api.post('/orders/${o['id']}/set_status/', {'status': to});
      if (!mounted) return;
      toast(context, t('№{n} → {s}', {'n': o['number'], 's': t(labels[to] ?? to)}));
      await load([from, to]);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  });

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (error != null) return ErrorView(error: error!, onRetry: load);
    final canMove = Session.I.can('orders.status', 'edit') && !Session.I.readOnly;
    final width = (MediaQuery.of(context).size.width - 16 * 2 - 10) / 2;
    final seesAmount = Session.I.can('orders.amount');
    return Column(children: [
      if (canMove)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 6),
          child: Text(t("Kartani bosib turib boshqa ustunga suring — holati o'zgaradi"), style: TextStyle(color: C.muted, fontSize: 12)),
        ),
      Expanded(
        child: ListView(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 16),
          children: [
            for (final s in boardStatuses) ...[
              SizedBox(
                width: width,
                child: DragTarget<Map>(
                  onWillAcceptWithDetails: (d) {
                    final ok = d.data['status'] != s;
                    if (ok) setState(() => hover = s);
                    return ok;
                  },
                  onLeave: (_) => setState(() => hover = null),
                  onAcceptWithDetails: (d) {
                    setState(() => hover = null);
                    move(d.data, s);
                  },
                  builder: (context, cand, rej) => _column(s, seesAmount, canMove),
                ),
              ),
              const SizedBox(width: 10),
            ],
          ],
        ),
      ),
    ]);
  }

  Widget _column(String s, bool seesAmount, bool canMove) {
    final d = data[s] ?? {};
    final rows = ((d['results'] as List?) ?? []).cast<Map>();
    final on = hover == s;
    return Container(
      decoration: BoxDecoration(
        color: on ? C.tint : C.surface2,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: on ? C.primary : Colors.transparent, width: 1.5),
      ),
      padding: const EdgeInsets.all(8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 2, 4, 8),
          child: Text('${t(labels[s] ?? s)} · ${d['count'] ?? 0}', style: const TextStyle(fontWeight: FontWeight.w700)),
        ),
        Expanded(
          child: rows.isEmpty
              ? Center(child: Text(t("Bo'sh"), style: TextStyle(color: C.muted)))
              : RefreshIndicator(
                  onRefresh: () => load([s]),
                  child: ListView.separated(
                    itemCount: rows.length,
                    separatorBuilder: (_, __) => const SizedBox(height: 6),
                    itemBuilder: (context, i) {
                      final card = _card(rows[i], seesAmount);
                      if (!canMove) return card;
                      return LongPressDraggable<Map>(
                        data: rows[i],
                        feedback: Material(color: Colors.transparent, child: SizedBox(width: 170, child: Opacity(opacity: .9, child: card))),
                        childWhenDragging: Opacity(opacity: .35, child: card),
                        child: card,
                      );
                    },
                  ),
                ),
        ),
      ]),
    );
  }

  Widget _card(Map o, bool seesAmount) => Card(
        child: InkWell(
          borderRadius: BorderRadius.circular(14),
          onTap: () async {
            await Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: o['id'] as int)));
            load([o['status'] as String]);
          },
          child: Padding(
            padding: const EdgeInsets.all(10),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Text('№${o['number']}', style: const TextStyle(fontWeight: FontWeight.w800)),
                if (o['is_overdue'] == true) ...[const SizedBox(width: 6), Flexible(child: Pill(t('kechikdi'), color: C.red))],
              ]),
              Text('${o['client_name'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: C.muted, fontSize: 13)),
              if (seesAmount) Text(short(o['amount'], o['currency'] as String?), style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13, fontFeatures: tabular)),
            ]),
          ),
        ),
      );
}
