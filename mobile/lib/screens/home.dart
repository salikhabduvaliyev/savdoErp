// Rahbar bosh sahifasi: pul, qarz va sex bir qarashda; "Diqqat talab qiladi" — kechikkan buyurtmalar va balans.
// Kassa/qarz va foyda server tomonida huquqqa qarab yashiriladi (dashboard.money, dashboard.profit).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'order_detail.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  Future<Map<String, dynamic>> load() async {
    final s = Session.I;
    final res = await Future.wait([
      Api.get('/dashboard/director/',
          query: {'display': s.display, 'date_from': isoDate(DateTime(DateTime.now().year, DateTime.now().month)), 'date_to': isoDate(DateTime.now())}),
      s.can('orders') ? Api.get('/orders/', query: {'overdue': 'true', 'page_size': 5}) : Future.value(null),
      s.isAdmin ? Api.get('/billing/').catchError((_) => null) : Future.value(null),
    ]);
    return {'d': res[0], 'late': res[1], 'bill': res[2]};
  }

  @override
  Widget build(BuildContext context) {
    final name = (Session.I.me?['full_name'] as String? ?? '').split(' ').first;
    return Loader<Map<String, dynamic>>(
      cacheKey: 'home',
      load: load,
      builder: (context, data, reload) {
        final d = data['d'] as Map<String, dynamic>;
        final late = ((data['late'] as Map?)?['results'] as List?) ?? [];
        final lateCount = (data['late'] as Map?)?['count'] ?? 0;
        final bill = data['bill'] as Map?;
        final days = bill?['covered_days'] as int?;
        final statuses = (d['statuses'] as List?) ?? [];
        // bitta valyutada (saytdagi kabi, bugungi kurs); kurs kiritilmagan bo'lsa — valyuta bo'yicha
        final one = d['in_display'] as Map?;
        List<String> sum(String key, dynamic bag) => one != null && one[key] != null ? [money(one[key], '${one['currency']}')] : moneyMap(bag);
        return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          Text(t('Salom, {n}', {'n': name}), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
          Text(date(DateTime.now().toIso8601String()), style: TextStyle(color: C.muted)), // filial tepada yozilgan
          const SizedBox(height: 14),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            mainAxisSpacing: 10,
            crossAxisSpacing: 10,
            childAspectRatio: 1.45,
            children: [
              Tile(label: t('Shu oy tushum'), lines: sum('revenue', d['revenue'])),
              if (d['money_hidden'] != true && d['cash'] != null) Tile(label: t('Kassada'), lines: sum('cash', d['cash'])),
              if (d['money_hidden'] != true && d['debts'] != null) Tile(label: t('Mijozlar qarzi'), lines: moneyMap(d['debts']['clients']), color: C.red),
              if (d['pending'] != null)
                Tile(
                    label: t('Jarayondagi buyurtmalar'),
                    lines: ['${d['pending']['count']}'],
                    sub: lateCount > 0 ? t('{n} ta kechikkan', {'n': lateCount}) : null),
            ],
          ),
          if (late.isNotEmpty || (days != null && days <= 7)) SectionTitle(t('Diqqat talab qiladi')),
          if (days != null && days <= 7)
            _Alert(
              icon: Icons.account_balance_wallet_outlined,
              title: days <= 0 ? t('Balans tugadi') : t('Balans {n} kunga yetadi', {'n': days}),
              sub: t("Saytda: Kompaniya → Tarif va balans"),
              color: C.amber,
            ),
          for (final o in late)
            _Alert(
              icon: Icons.schedule,
              title: t('№{n} muddati o\'tdi · {d} kun', {'n': o['number'], 'd': o['overdue_days']}),
              sub: '${o['client_name'] ?? ''}${o['stage'] != null ? ' · ${o['stage']}' : ''}',
              color: C.red,
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: o['id'] as int))),
            ),
          if (statuses.isNotEmpty) SectionTitle(t('Buyurtmalar holati')),
          if (statuses.isNotEmpty)
            Card(
              child: Column(children: [
                for (final st in statuses)
                  ListTile(
                    dense: true,
                    leading: CircleAvatar(radius: 5, backgroundColor: Pill.hex(st['color'] as String?)),
                    title: Text(t('${st['label']}')),
                    trailing: Text('${st['count']}', style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 15)),
                  ),
              ]),
            ),
        ]);
      },
    );
  }
}

class _Alert extends StatelessWidget {
  const _Alert({required this.icon, required this.title, required this.sub, required this.color, this.onTap});

  final IconData icon;
  final String title;
  final String sub;
  final Color color;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: Card(
          child: ListTile(
            onTap: onTap,
            leading: Icon(icon, color: color),
            title: Text(title, style: TextStyle(fontWeight: FontWeight.w600, color: color)),
            subtitle: Text(sub),
            trailing: onTap != null ? const Icon(Icons.chevron_right) : null,
          ),
        ),
      );
}
