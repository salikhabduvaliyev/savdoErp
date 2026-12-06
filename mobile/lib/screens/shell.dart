// Asosiy qobiq: pastki menyu rolga (huquqlarga) qarab quriladi, tepada filial tanlash.
// Usta (faqat o'z ishlari): Ishlarim · Ishbay · Profil. Qolganlar: Bosh · Buyurtmalar · Kassa · Ombor (ruxsatiga qarab, 4 tagacha) · Ko'proq.
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../config.dart';
import '../core/api.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../main.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'billing.dart';
import 'cash.dart';
import 'counterparty.dart';
import 'debts.dart';
import 'finance_reports.dart';
import 'home.dart';
import 'hr.dart';
import 'more.dart';
import 'my_work.dart';
import 'orders.dart';
import 'orders_extra.dart';
import 'stock_docs.dart';
import 'production_status.dart';
import 'profile.dart';
import 'sales.dart';
import 'stock.dart';
import 'tasks.dart';

class Section {
  const Section(this.id, this.label, this.icon, this.builder, {this.group = ''});

  final String id;
  final String label;
  final IconData icon;
  final WidgetBuilder builder;
  final String group; // "Ko'proq"dagi guruh: Moliya, Savdo, Ombor, ...
}

/// Ilovadagi bo'limlar va ularni ko'rish huquqi (saytdagi sidebar kalitlari bilan bir xil)
List<Section> allowedSections() {
  final s = Session.I;
  final money = t('Moliya'), trade = t('Savdo'), stock = t('Ombor'), prod = t('Ishlab chiqarish'), hr = t('Xodimlar'), co = t('Kompaniya');
  return [
    if (s.can('dashboard')) Section('home', t('Bosh'), Icons.home_outlined, (_) => const HomeScreen()),
    if (s.can('orders')) Section('orders', t('Buyurtmalar'), Icons.receipt_long_outlined, (_) => const OrdersScreen(), group: trade),
    if (s.can('finance.payments') || s.can('company.accounts') || s.can('finance.income', 'create') || s.can('finance.expense', 'create'))
      Section('cash', t('Kassa'), Icons.account_balance_wallet_outlined, (_) => const CashScreen(), group: money),
    if (s.can('warehouse.stock')) Section('stock', t('Ombor'), Icons.inventory_2_outlined, (_) => const StockScreen(), group: stock),
    if (s.can('production.board')) Section('tasks', t('Ishlarim'), Icons.handyman_outlined, (_) => const TasksScreen(), group: prod),
    if (s.can('sales')) Section('sales', t('Sotuvlar'), Icons.point_of_sale_outlined, (_) => const SalesScreen(), group: trade),
    if (s.can('finance.settlements') || s.can('finance.summary')) Section('debts', t('Qarzlar'), Icons.request_quote_outlined, (_) => const DebtsScreen(), group: money),
    if (s.can('finance.settlements')) Section('settlements', t("O'zaro hisob-kitoblar"), Icons.compare_arrows_rounded, (_) => const SettlementsScreen(), group: money),
    if (s.can('finance.cashflow')) Section('cashflow', t('Pul oqimi'), Icons.waterfall_chart_rounded, (_) => const CashFlowScreen(), group: money),
    if (s.can('finance.pnl')) Section('pnl', t('Foyda va zarar'), Icons.trending_up_rounded, (_) => const PnlScreen(), group: money),
    if (s.can('finance.adjustments')) Section('adjustments', t('Korrektirovkalar'), Icons.tune_rounded, (_) => const AdjustmentsScreen(), group: money),
    if (s.can('orders.profit')) Section('orders_profit', t('Buyurtmalar foydasi'), Icons.insights_outlined, (_) => const OrdersProfitScreen(), group: trade),
    if (s.can('sales.profit')) Section('sales_profit', t('Savdo foydaliligi'), Icons.query_stats_rounded, (_) => const SalesProfitScreen(), group: trade),
    if (s.can('sales_returns')) Section('sales_returns', t('Mijoz qaytarishlari'), Icons.keyboard_return_rounded,
        (_) => const StockDocsScreen(only: ['sales_return'], embedded: true), group: trade),
    if (s.can('purchase_orders') || s.can('supplies') || s.can('purchase_returns'))
      Section('purchases', t('Xaridlar'), Icons.shopping_cart_outlined, (_) => const StockDocsScreen(only: purchaseTypes, embedded: true), group: trade),
    if (s.can('counterparties')) Section('counterparties', t('Kontragentlar'), Icons.people_alt_outlined, (_) => const CounterpartiesScreen(), group: trade),
    if (s.can('production.status')) Section('production', t('Ishlab chiqarish holati'), Icons.precision_manufacturing_outlined, (_) => const ProductionStatusScreen(), group: prod),
    if (s.can('hr.timesheet')) Section('timesheet', t('Tabel'), Icons.event_available_outlined, (_) => const TimesheetScreen(), group: hr),
    if (s.can('hr.payroll')) Section('payroll', t('Oylik'), Icons.request_page_outlined, (_) => const PayrollScreen(), group: hr),
    if (s.isAdmin) Section('billing', t('Tarif va balans'), Icons.workspace_premium_outlined, (_) => const BillingScreen(), group: co),
    if (s.employee != null) Section('work', t('Ishbay'), Icons.payments_outlined, (_) => const MyWorkScreen(), group: hr),
  ];
}

/// Pastki menyuga sig'adigan bo'limlar (4 tagacha); qolgani "Ko'proq"da.
/// Foydalanuvchi o'zi tanlagan bo'lsa (Profil → Pastki menyu) — o'sha tartibda, aks holda rolga qarab birinchi 4 tasi.
Iterable<Section> barSections(List<Section> all) {
  final chosen = Session.I.tabs;
  if (chosen != null) {
    final picked = [for (final id in chosen) ...all.where((x) => x.id == id)].take(4).toList();
    if (picked.isNotEmpty) return picked;
  }
  return all.where((x) => x.id != 'work').take(4);
}

class Shell extends StatefulWidget {
  const Shell({super.key});

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  // til yoki rejim almashganda qobiq qayta quriladi — tanlangan bo'lim saqlanib qoladi
  static int index = 0;
  final _visited = <String>{};
  bool _updateHidden = false;

  List<Section> tabs() {
    final all = allowedSections();
    // usta: faqat o'z ishlari va ishbayi (boshqa bo'lim huquqi yo'q) — kassir yoki omborchi bu menyuga tushmaydi
    final worker = all.every((x) => x.id == 'tasks' || x.id == 'work');
    if (worker) {
      return [
        ...all.where((x) => x.id == 'tasks' || x.id == 'work'),
        Section('profile', t('Profil'), Icons.person_outline, (_) => const ProfileScreen()),
      ];
    }
    return [...barSections(all), Section('more', t("Ko'proq"), Icons.apps_rounded, (_) => const MoreScreen())];
  }

  @override
  Widget build(BuildContext context) {
    final tabs = this.tabs();
    if (index >= tabs.length) index = 0;
    final tab = tabs[index];
    _visited.add(tab.id);
    final cfg = remoteConfig;
    final update = !_updateHidden && cfg != null && cfg.apkUrl.isNotEmpty && compareVersions(appVersion, cfg.latestVersion) < 0;
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(tab.label),
          if (Session.I.branches.length > 1)
            InkWell(
              onTap: () => pickBranch(context),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Text(Session.I.branchName, style: TextStyle(fontSize: 13, color: C.muted, fontWeight: FontWeight.w500)),
                  Icon(Icons.arrow_drop_down, size: 18, color: C.muted),
                ]),
              ),
            ),
        ]),
      ),
      body: Column(children: [
        const ReadOnlyBanner(),
        if (update)
          Container(
            color: C.tint,
            padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
            child: Row(children: [
              Icon(Icons.system_update_rounded, color: C.primary, size: 20),
              const SizedBox(width: 10),
              Expanded(child: Text(t('Yangi versiya {v} chiqdi', {'v': cfg.latestVersion}), style: const TextStyle(fontWeight: FontWeight.w600))),
              TextButton(onPressed: () => launchUrl(Uri.parse(cfg.apkUrl), mode: LaunchMode.externalApplication), child: Text(t('Yangilash'))),
              IconButton(onPressed: () => setState(() => _updateHidden = true), icon: const Icon(Icons.close, size: 18), tooltip: t('Yopish')),
            ]),
          ),
        // bo'limlar orasida o'tganda holat (ro'yxat, filtr, aylantirilgan joy) saqlanadi; filial almashsa — hammasi qayta yuklanadi
        Expanded(
          child: KeyedSubtree(
            key: ValueKey('branch-${Api.branch}'),
            child: IndexedStack(index: index, children: [
              for (final (i, x) in tabs.indexed)
                _visited.contains(x.id)
                    ? TickerMode(key: ValueKey(x.id), enabled: i == index, child: x.builder(context))
                    : const SizedBox.shrink(),
            ]),
          ),
        ),
      ]),
      bottomNavigationBar: tabs.length < 2
          ? null
          : NavigationBar(
              selectedIndex: index,
              onDestinationSelected: (i) {
                if (i == index) return;
                setState(() => index = i);
                // ochilgan bo'lim ma'lumotini jimgina yangilaydi (kadr chizilgach — TickerMode yangilangan bo'ladi)
                WidgetsBinding.instance.addPostFrameCallback((_) => tabSwitch.value++);
              },
              destinations: [for (final x in tabs) NavigationDestination(icon: Icon(x.icon), label: x.label)],
            ),
    );
  }
}

/// Profil → Pastki menyu: 4 tagacha bo'lim, tartibini sudrab o'zgartirish. "Avtomatik" — rolga qarab.
class TabsSetupScreen extends StatefulWidget {
  const TabsSetupScreen({super.key});

  @override
  State<TabsSetupScreen> createState() => _TabsSetupScreenState();
}

class _TabsSetupScreenState extends State<TabsSetupScreen> {
  late final all = allowedSections();
  late List<String> picked = barSections(all).map((x) => x.id).toList();

  @override
  Widget build(BuildContext context) {
    final order = [...picked.map((id) => all.firstWhere((x) => x.id == id)), ...all.where((x) => !picked.contains(x.id))];
    return Scaffold(
      appBar: AppBar(title: Text(t('Pastki menyu'))),
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: Text(t("Pastda turadigan 4 tagacha bo'limni belgilang. Tartibini o'ngdagi tutqichdan sudrab o'zgartiring. Qolganlari «Ko'proq»da."),
              style: TextStyle(color: C.muted)),
        ),
        Expanded(
          child: ReorderableListView(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            onReorderItem: (a, b) => setState(() {
              if (a >= picked.length) return; // faqat tanlanganlar tartiblanadi
              b = b.clamp(0, picked.length - 1);
              picked.insert(b, picked.removeAt(a));
            }),
            children: [
              for (final x in order)
                Card(
                  key: ValueKey(x.id),
                  margin: const EdgeInsets.only(bottom: 6),
                  child: CheckboxListTile(
                    value: picked.contains(x.id),
                    controlAffinity: ListTileControlAffinity.leading,
                    secondary: Icon(x.icon, color: C.primary),
                    title: Text(x.label),
                    onChanged: (on) => setState(() {
                      if (on == true) {
                        if (picked.length >= 4) {
                          toast(context, t("Pastda ko'pi bilan 4 ta bo'lim turadi — avval birini olib tashlang"), error: true);
                          return;
                        }
                        picked.add(x.id);
                      } else {
                        picked.remove(x.id);
                      }
                    }),
                  ),
                ),
            ],
          ),
        ),
      ]),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: Row(children: [
            Expanded(
              child: OutlinedButton(
                onPressed: () async {
                  await Session.I.setTabs(null);
                  if (context.mounted) Navigator.pop(context);
                },
                child: Text(t('Avtomatik')),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: FilledButton(
                onPressed: picked.isEmpty
                    ? null
                    : () async {
                        await Session.I.setTabs(List.of(picked));
                        if (context.mounted) Navigator.pop(context);
                      },
                child: Text(t('Saqlash')),
              ),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Filial tanlash — pastdan chiqadigan varaq. Faqat ruxsat etilgan filiallar; cheklangan xodimga "Barcha filiallar" yo'q.
Future<void> pickBranch(BuildContext context) async {
  final s = Session.I;
  await showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    builder: (ctx) => SafeArea(
      child: ListView(shrinkWrap: true, children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 8),
          child: Text(t('Filialni tanlang'), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        ),
        if (!s.branchLimited) _branchTile(ctx, null, t('Barcha filiallar'), t('Hammasi birga')),
        for (final b in s.branches) _branchTile(ctx, b['id'] as int, b['name'] as String, null),
        Padding(
          padding: const EdgeInsets.all(16),
          child: Text(t('Faqat sizga ruxsat etilgan filiallar ko\'rinadi.'), style: TextStyle(color: C.muted, fontSize: 12)),
        ),
      ]),
    ),
  );
}

Widget _branchTile(BuildContext ctx, int? id, String name, String? sub) {
  final on = Api.branch == id;
  return ListTile(
    selected: on,
    leading: Icon(on ? Icons.radio_button_checked : Icons.radio_button_unchecked, color: on ? C.primary : C.muted),
    title: Text(name),
    subtitle: sub == null ? null : Text(sub),
    onTap: () {
      Session.I.setBranch(id);
      Navigator.pop(ctx);
    },
  );
}
