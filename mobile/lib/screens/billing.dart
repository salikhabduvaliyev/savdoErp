// Tarif va balans — faqat kompaniya egasi va Direktorga. Saytdagi qoida: to'lov balansga tushadi, har kuni yechiladi,
// oldindan bir necha oyga to'lansa bonus. Telefonda: holat, foydalanuvchilar, balans va hisob-faktura olish (bank o'tkazmasi).
// Tarifni almashtirish va o'rin qo'shish — saytda (to'lov bilan bog'liq murakkab tanlov, xato qilib qo'ymaslik uchun).
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../main.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class BillingScreen extends StatefulWidget {
  const BillingScreen({super.key});

  @override
  State<BillingScreen> createState() => _BillingScreenState();
}

class _BillingScreenState extends State<BillingScreen> {
  int stamp = 0;
  int months = 1;
  bool busy = false;

  Future<void> invoice({required bool repick}) async {
    setState(() => busy = true);
    try {
      await Api.post('/billing/invoices/', {'months': months, if (repick) 'keep_target': true});
      if (!mounted) return;
      toast(context, t("Hisob-faktura tayyor — bank orqali to'lang, pul tushishi bilan balansga yoziladi"));
      setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Loader<Map<String, dynamic>>(
      key: ValueKey(stamp),
      load: () async => ((await Api.get('/billing/')) as Map).cast<String, dynamic>(),
      builder: (context, d, reload) {
        final plan = (d['plan'] as Map?) ?? {};
        final pending = d['pending'] as Map?;
        final packages = ((pending != null ? d['pending_packages'] : d['packages']) as List? ?? []).cast<Map>();
        final days = toNum(d['covered_days']).round();
        final low = days <= 7;
        final selected = packages.where((p) => p['months'] == months).firstOrNull ?? packages.firstOrNull;
        final canAct = !busy && Session.I.isAdmin;
        return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Expanded(child: Text('${plan['name'] ?? '—'}', style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800))),
                  Pill(t('${d['status_display'] ?? ''}'), color: d['read_only'] == true ? C.red : C.green),
                ]),
                const SizedBox(height: 4),
                Text(t('{f} / oy', {'f': money(d['monthly_fee'], 'UZS')}), style: const TextStyle(color: C.muted)),
                const SizedBox(height: 10),
                Text(t('Foydalanuvchilar: {a} / {l}', {'a': d['active_users'], 'l': d['user_limit'] ?? '∞'}), style: const TextStyle(fontWeight: FontWeight.w600)),
              ]),
            ),
          ),
          const SizedBox(height: 8),
          Card(
            color: low ? C.amberBg : null,
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(t('Balans'), style: const TextStyle(color: C.muted, fontSize: 12)),
                Text(money(d['balance'], 'UZS'), style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800, fontFeatures: tabular)),
                const SizedBox(height: 4),
                Text(
                  d['covered_until'] != null
                      ? t("{d} gacha to'langan · taxminan {n} kunga yetadi", {'d': date(d['covered_until']), 'n': days})
                      : t("Balans tugasa, tizim faqat ko'rish rejimiga o'tadi"),
                  style: TextStyle(color: low ? C.amber : C.muted, fontWeight: low ? FontWeight.w600 : FontWeight.w400),
                ),
              ]),
            ),
          ),
          if (pending != null) ...[
            SectionTitle(t('Kutilayotgan hisob-faktura')),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${pending['number']} · ${money(pending['amount'], 'UZS')}', style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700)),
                  Text(t('{p} · {m} oy', {'p': pending['plan_name'] ?? plan['name'] ?? '', 'm': pending['months']}), style: const TextStyle(color: C.muted)),
                  if ('${d['bank_details'] ?? ''}'.trim().isNotEmpty) ...[
                    const SizedBox(height: 8),
                    SelectableText('${d['bank_details']}', style: const TextStyle(fontSize: 13)),
                  ],
                  const SizedBox(height: 6),
                  Text(t("Pul tushishi bilan balansga yoziladi va darhol ishlaydi."), style: const TextStyle(color: C.muted, fontSize: 12)),
                ]),
              ),
            ),
          ],
          SectionTitle(pending != null ? t("Davrni o'zgartirish") : t("Balansni to'ldirish")),
          for (final p in packages)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Card(
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(14),
                  side: BorderSide(color: selected == p ? C.primary : C.border, width: selected == p ? 1.5 : 1),
                ),
                child: ListTile(
                  onTap: () => setState(() => months = p['months'] as int),
                  leading: Icon(selected == p ? Icons.radio_button_checked : Icons.radio_button_unchecked, color: selected == p ? C.primary : C.muted),
                  title: Text(t('{m} oy', {'m': p['months']}), style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: toNum(p['credit']) > toNum(p['amount'])
                      ? Text(t('+{b} bonus', {'b': money(toNum(p['credit']) - toNum(p['amount']), 'UZS')}), style: const TextStyle(color: C.green, fontWeight: FontWeight.w600))
                      : null,
                  trailing: Text(money(p['amount'], 'UZS'), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700, fontFeatures: tabular)),
                ),
              ),
            ),
          const SizedBox(height: 8),
          if (selected != null && (pending == null || pending['months'] != selected['months']))
            FilledButton(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52)),
              onPressed: canAct ? () => invoice(repick: pending != null) : null,
              child: Text(pending != null ? t("{m} oyga o'zgartirish", {'m': selected['months']}) : t('Hisob-faktura olish · {s}', {'s': money(selected['amount'], 'UZS')})),
            ),
          const SizedBox(height: 14),
          Text(t("Tarifni almashtirish va foydalanuvchi o'rni qo'shish — saytda (Kompaniya → Tarif va balans)."), style: const TextStyle(color: C.muted, fontSize: 12)),
          TextButton.icon(
            onPressed: () => launchUrl(Uri.parse('${remoteConfig?.api ?? Api.base}/company'), mode: LaunchMode.externalApplication),
            icon: const Icon(Icons.open_in_browser),
            label: Text(t('Saytni ochish')),
          ),
        ]);
      },
    );
  }
}
