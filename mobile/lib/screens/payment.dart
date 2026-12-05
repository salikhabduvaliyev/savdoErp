// To'lov qabul qilish. Summa sukut bo'yicha qolgan qarz. Kassa faqat buyurtma valyutasida (so'm qarzga dollar yozilmaydi)
// va xodimga ruxsat etilganlardan. Tugmada summa qayta yozilgan: noto'g'ri raqam bosilsa, ko'rinib qoladi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class PaymentScreen extends StatefulWidget {
  const PaymentScreen({super.key, required this.order});

  final Map<String, dynamic> order;

  @override
  State<PaymentScreen> createState() => _PaymentScreenState();
}

class _PaymentScreenState extends State<PaymentScreen> {
  late final TextEditingController amount;
  final note = TextEditingController();
  int? account;
  bool busy = false;

  String get cur => widget.order['currency'] as String? ?? 'UZS';
  double get debt => toNum(widget.order['debt']);
  double get value => double.tryParse(amount.text.replaceAll(RegExp(r'[\s ]'), '').replaceAll(',', '.')) ?? 0;

  @override
  void initState() {
    super.initState();
    amount = TextEditingController(text: cur == 'UZS' ? debt.round().toString() : debt.toStringAsFixed(2));
  }

  Future<void> submit() async {
    if (busy || account == null || value <= 0) return;
    setState(() => busy = true);
    try {
      await Api.post('/finance/transactions/', {
        'date': isoDate(DateTime.now()),
        'kind': 'client_payment',
        'account': account,
        'amount': cur == 'UZS' ? value.round() : value,
        'order': widget.order['id'],
        'client': widget.order['client'],
        'description': note.text.trim(),
      });
      if (!mounted) return;
      toast(context, t("To'lov qabul qilindi: {s}", {'s': money(value, cur)}));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.order;
    return Scaffold(
      appBar: AppBar(title: Text(t("To'lov qabul qilish"))),
      body: Loader<List<dynamic>>(
        load: () async {
          final r = await Api.get('/finance/accounts/');
          final list = (r is Map ? r['results'] : r) as List;
          final ok = list.where((a) => a['currency'] == cur && a['is_active'] != false).toList();
          if (account == null && ok.length == 1) account = ok.first['id'] as int;
          return ok;
        },
        isEmpty: (l) => l.isEmpty,
        empty: EmptyView(text: t("{c} valyutasidagi sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting.", {'c': cur == 'UZS' ? t("so'm") : cur})),
        builder: (context, accounts, reload) => ListView(padding: const EdgeInsets.all(16), children: [
          Text('№${o['number']} · ${o['client_name'] ?? ''}', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
          Text(t('Qarz: {s}', {'s': money(debt, cur)}), style: const TextStyle(color: C.red, fontWeight: FontWeight.w600)),
          const SizedBox(height: 18),
          TextField(
            controller: amount,
            keyboardType: TextInputType.numberWithOptions(decimal: cur != 'UZS'),
            style: const TextStyle(fontSize: 28, fontWeight: FontWeight.w800, fontFeatures: tabular),
            decoration: InputDecoration(labelText: t('Summa'), suffixText: cur == 'UZS' ? t("so'm") : cur,
                helperText: value > debt + 0.001 ? t("Summa qarzdan ko'p — ortig'i avans bo'lib qoladi") : t("Sukut bo'yicha qarzning hammasi · o'zgartirish mumkin")),
            onChanged: (_) => setState(() {}),
          ),
          const SizedBox(height: 14),
          DropdownButtonFormField<int>(
            initialValue: account,
            decoration: InputDecoration(labelText: t('Kassa')),
            items: [
              for (final a in accounts)
                DropdownMenuItem(value: a['id'] as int, child: Text('${a['name']}${a['branch_name'] != null ? ' · ${a['branch_name']}' : ''}')),
            ],
            onChanged: (v) => setState(() => account = v),
          ),
          const SizedBox(height: 14),
          TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)'))),
        ]),
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
          child: FilledButton(
            style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
            onPressed: busy || account == null || value <= 0 ? null : submit,
            child: busy
                ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                : Text(t('{s} qabul qilish', {'s': money(value, cur)})),
          ),
        ),
      ),
    );
  }
}
