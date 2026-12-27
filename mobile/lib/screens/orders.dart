// Buyurtmalar — jadval emas, kartalar. Summa va qarz o'z valyutasida; summani ko'rish huquqi (orders.amount) bo'lmasa — chiqmaydi.
import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'order_detail.dart';
import 'order_form.dart';
import 'orders_extra.dart';
import 'orders_board.dart';

class OrdersScreen extends StatefulWidget {
  const OrdersScreen({super.key});

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  static const filters = {
    'all': <String, String>{},
    'active': {'status': 'new,confirmed,in_production'},
    'ready': {'status': 'ready'},
    'debt': {'has_debt': 'true'},
    'late': {'overdue': 'true'},
  };
  String filter = 'active';
  String view = 'list'; // list | board | calendar
  bool get board => view == 'board';
  String search = '';
  Timer? _debounce;
  final items = <dynamic>[];
  int page = 1;
  int count = 0;
  bool loading = false;
  ApiError? error;
  final scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    load(reset: true);
    scroll.addListener(() {
      if (scroll.position.pixels > scroll.position.maxScrollExtent - 300 && !loading && items.length < count) load();
    });
  }

  @override
  void dispose() {
    _debounce?.cancel();
    scroll.dispose();
    super.dispose();
  }

  Future<void> load({bool reset = false}) async {
    if (reset) {
      page = 1;
      items.clear();
      count = 0;
    }
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final r = await Api.get('/orders/', query: {...filters[filter]!, 'search': search, 'page': page, 'page_size': 30}) as Map;
      if (!mounted) return;
      setState(() {
        items.addAll(r['results'] as List);
        count = r['count'] as int;
        page++;
      });
    } on ApiError catch (e) {
      setState(() => error = e);
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final seesAmount = Session.I.can('orders.amount');
    final labels = {'all': t('Hammasi'), 'active': t('Faol'), 'ready': t('Tayyor'), if (seesAmount) 'debt': t('Qarzdor'), 'late': t('Kechikkan')};
    final canCreate = Session.I.can('orders', 'create') && !Session.I.readOnly;
    return Scaffold(
      floatingActionButton: canCreate && view != 'calendar'
          ? FloatingActionButton.extended(
              onPressed: () async {
                final id = await Navigator.push<int>(context, MaterialPageRoute(builder: (_) => const OrderFormScreen()));
                if (id != null && context.mounted) {
                  await Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: id)));
                  load(reset: true);
                }
              },
              icon: const Icon(Icons.add),
              label: Text(t('Buyurtma')),
            )
          : null,
      body: Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
        child: Row(children: [
          Expanded(
            child: TextField(
              decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Mijoz, telefon yoki №'), isDense: true),
              onChanged: (v) {
                _debounce?.cancel();
                _debounce = Timer(const Duration(milliseconds: 400), () {
                  search = v.trim();
                  if (board) {
                    setState(() {});
                  } else {
                    load(reset: true);
                  }
                });
              },
            ),
          ),
          const SizedBox(width: 6),
          PopupMenuButton<String>(
            tooltip: t("Ko'rinish"),
            initialValue: view,
            onSelected: (v) => setState(() => view = v),
            icon: Icon(switch (view) { 'board' => Icons.view_kanban_outlined, 'calendar' => Icons.calendar_month_outlined, _ => Icons.view_agenda_outlined }),
            itemBuilder: (_) => [
              PopupMenuItem(value: 'list', child: ListTile(leading: const Icon(Icons.view_agenda_outlined), title: Text(t("Ro'yxat")))),
              PopupMenuItem(value: 'board', child: ListTile(leading: const Icon(Icons.view_kanban_outlined), title: Text(t('Ustunlar')))),
              PopupMenuItem(value: 'calendar', child: ListTile(leading: const Icon(Icons.calendar_month_outlined), title: Text(t('Kalendar')))),
            ],
          ),
        ]),
      ),
      if (board) Expanded(child: OrdersBoard(search: search)),
      if (view == 'calendar') Expanded(child: OrdersCalendar(search: search)),
      if (view == 'list') ...[
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 16),
        child: Row(children: [
          for (final e in labels.entries)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(label: Text(e.value), selected: filter == e.key, onSelected: (_) {
                setState(() => filter = e.key);
                load(reset: true);
              }),
            ),
        ]),
      ),
      Expanded(
        child: error != null && items.isEmpty
            ? ErrorView(error: error!, onRetry: () => load(reset: true))
            : loading && items.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : RefreshIndicator(
                    onRefresh: () => load(reset: true),
                    child: items.isEmpty
                        ? ListView(children: [const SizedBox(height: 60), EmptyView(text: t('Buyurtma topilmadi'))])
                        : ListView.separated(
                            controller: scroll,
                            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
                            itemCount: items.length + (items.length < count ? 1 : 0),
                            separatorBuilder: (_, __) => const SizedBox(height: 8),
                            itemBuilder: (context, i) {
                              if (i >= items.length) return const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()));
                              return OrderCard(o: items[i] as Map<String, dynamic>, seesAmount: seesAmount, onChanged: () => load(reset: true));
                            },
                          ),
                  ),
      ),
      ],
    ]));
  }
}

class OrderCard extends StatelessWidget {
  const OrderCard({super.key, required this.o, required this.seesAmount, this.onChanged});

  final Map<String, dynamic> o;
  final bool seesAmount;
  final VoidCallback? onChanged;

  @override
  Widget build(BuildContext context) {
    final debt = toNum(o['debt']);
    return Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(14),
        onTap: () async {
          final ch = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: o['id'] as int)));
          if (ch == true) onChanged?.call();
        },
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text('№${o['number']} · ${o['client_name'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15))),
              if (seesAmount) Text(money(o['amount'], o['currency'] as String?), style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular)),
            ]),
            const SizedBox(height: 6),
            Row(children: [
              Pill(t('${o['status_display']}'), color: Pill.hex(o['state_color'] as String?)),
              if (o['is_overdue'] == true) ...[const SizedBox(width: 6), Pill(t('{n} kun kechikdi', {'n': o['overdue_days']}), color: C.red)],
              const Spacer(),
              if (seesAmount)
                Text(debt > 0 ? '${t('qarz')} ${short(debt, o['currency'] as String?)}' : t("to'langan"),
                    style: TextStyle(color: debt > 0 ? C.red : C.green, fontSize: 13, fontWeight: FontWeight.w600)),
            ]),
          ]),
        ),
      ),
    );
  }
}
