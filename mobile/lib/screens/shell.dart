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
import 'home.dart';
import 'hr.dart';
import 'more.dart';
import 'my_work.dart';
import 'orders.dart';
import 'production_status.dart';
import 'profile.dart';
import 'sales.dart';
import 'stock.dart';
import 'tasks.dart';

class Section {
  const Section(this.id, this.label, this.icon, this.builder);

  final String id;
  final String label;
  final IconData icon;
  final WidgetBuilder builder;
}

/// Ilovadagi bo'limlar va ularni ko'rish huquqi (saytdagi sidebar kalitlari bilan bir xil)
List<Section> allowedSections() {
  final s = Session.I;
  return [
    if (s.can('dashboard')) Section('home', t('Bosh'), Icons.home_outlined, (_) => const HomeScreen()),
    if (s.can('orders')) Section('orders', t('Buyurtmalar'), Icons.receipt_long_outlined, (_) => const OrdersScreen()),
    if (s.can('finance.payments') || s.can('company.accounts')) Section('cash', t('Kassa'), Icons.account_balance_wallet_outlined, (_) => const CashScreen()),
    if (s.can('warehouse.stock')) Section('stock', t('Ombor'), Icons.inventory_2_outlined, (_) => const StockScreen()),
    if (s.can('production.board')) Section('tasks', t('Ishlarim'), Icons.handyman_outlined, (_) => const TasksScreen()),
    if (s.can('sales')) Section('sales', t('Sotuvlar'), Icons.point_of_sale_outlined, (_) => const SalesScreen()),
    if (s.can('finance.settlements') || s.can('finance.summary')) Section('debts', t('Qarzlar'), Icons.request_quote_outlined, (_) => const DebtsScreen()),
    if (s.can('counterparties')) Section('counterparties', t('Kontragentlar'), Icons.people_alt_outlined, (_) => const CounterpartiesScreen()),
    if (s.can('production.status')) Section('production', t('Ishlab chiqarish'), Icons.precision_manufacturing_outlined, (_) => const ProductionStatusScreen()),
    if (s.can('hr.timesheet')) Section('timesheet', t('Tabel'), Icons.event_available_outlined, (_) => const TimesheetScreen()),
    if (s.can('hr.payroll')) Section('payroll', t('Oylik'), Icons.request_page_outlined, (_) => const PayrollScreen()),
    if (s.isAdmin) Section('billing', t('Tarif va balans'), Icons.workspace_premium_outlined, (_) => const BillingScreen()),
    if (s.employee != null) Section('work', t('Ishbay'), Icons.payments_outlined, (_) => const MyWorkScreen()),
  ];
}

/// Pastki menyuga sig'adigan bo'limlar (4 tagacha); qolgani "Ko'proq"da
Iterable<Section> barSections(List<Section> all) => all.where((x) => x.id != 'work').take(4);

class Shell extends StatefulWidget {
  const Shell({super.key});

  @override
  State<Shell> createState() => _ShellState();
}

class _ShellState extends State<Shell> {
  int index = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final cfg = remoteConfig;
      if (cfg != null && cfg.apkUrl.isNotEmpty && compareVersions(appVersion, cfg.latestVersion) < 0 && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text(t('Yangi versiya {v} chiqdi', {'v': cfg.latestVersion})),
          duration: const Duration(seconds: 8),
          action: SnackBarAction(label: t('Yangilash'), onPressed: () => launchUrl(Uri.parse(cfg.apkUrl), mode: LaunchMode.externalApplication)),
        ));
      }
    });
  }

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
                  Text(Session.I.branchName, style: const TextStyle(fontSize: 13, color: C.muted, fontWeight: FontWeight.w500)),
                  const Icon(Icons.arrow_drop_down, size: 18, color: C.muted),
                ]),
              ),
            ),
        ]),
      ),
      body: Column(children: [
        const ReadOnlyBanner(),
        // filial almashsa — ekran qayta yuklanadi
        Expanded(child: KeyedSubtree(key: ValueKey('${tab.id}-${Api.branch}'), child: tab.builder(context))),
      ]),
      bottomNavigationBar: tabs.length < 2
          ? null
          : NavigationBar(
              selectedIndex: index,
              onDestinationSelected: (i) => setState(() => index = i),
              destinations: [for (final x in tabs) NavigationDestination(icon: Icon(x.icon), label: x.label)],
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
          child: Text(t('Faqat sizga ruxsat etilgan filiallar ko\'rinadi.'), style: const TextStyle(color: C.muted, fontSize: 12)),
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
