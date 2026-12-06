// Pul harakati qatori — kassa jurnali va kontragent kartasida bir xil. Bosilsa ochiladi:
// kirim/chiqim — to'lov hujjati (huquq bo'lsa tahrirlash va o'chirish), ko'chirish — ma'lumot va o'chirish (tahrirlanmaydi).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/models.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';

/// true — o'zgardi (ro'yxat yangilansin)
Future<bool> openTx(BuildContext context, Tx x) async {
  if (x.isTransfer) return await _transferSheet(context, x) == true;
  return await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => MoneyFormScreen(direction: x.isIn ? 'in' : 'out', item: x))) == true;
}

Future<bool?> _transferSheet(BuildContext context, Tx x) => showModalBottomSheet<bool>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(20, 0, 20, 16),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Text("${t("Ko'chirish")}${x.number != null ? ' №${x.number}' : ''}", style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            Text([date(x.date), if (x.time != null) x.time!.substring(0, 5)].join(' · '), style: TextStyle(color: C.muted)),
            const SizedBox(height: 14),
            Row(children: [
              Expanded(child: Text(x.isIn ? (x.pairAccount ?? '—') : x.accountName, style: const TextStyle(fontWeight: FontWeight.w600))),
              Icon(Icons.arrow_forward, color: C.muted),
              const SizedBox(width: 8),
              Expanded(child: Text(x.isIn ? x.accountName : (x.pairAccount ?? '—'), textAlign: TextAlign.end, style: const TextStyle(fontWeight: FontWeight.w600))),
            ]),
            const SizedBox(height: 8),
            Text('${x.isIn ? '+' : '−'}${money(x.amount, x.currency)}',
                style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800, color: x.isIn ? C.green : C.text, fontFeatures: tabular)),
            if (x.description.isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(x.description, style: TextStyle(color: C.muted))),
            const SizedBox(height: 10),
            Text(t("Ko'chirishni tahrirlab bo'lmaydi — o'chirib qayta yarating"), style: TextStyle(color: C.muted, fontSize: 12)),
            if (Session.I.can('finance.payments', 'delete') && !Session.I.readOnly) ...[
              const SizedBox(height: 12),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(foregroundColor: C.red),
                onPressed: () async {
                  if (!await confirmDelete(ctx, t("Ko'chirish o'chirilsinmi?"), t("Ikkala kassadagi yozuv ham o'chadi."))) return;
                  try {
                    await Api.delete('/finance/transactions/${x.id}/');
                    Refs.changed();
                    if (ctx.mounted) {
                      toast(ctx, t("O'chirildi"));
                      Navigator.pop(ctx, true);
                    }
                  } on ApiError catch (e) {
                    if (ctx.mounted) toast(ctx, e.message, error: true);
                  }
                },
                icon: const Icon(Icons.delete_outline),
                label: Text(t("O'chirish")),
              ),
            ],
          ]),
        ),
      ),
    );

class TxRow extends StatelessWidget {
  const TxRow({super.key, required this.x, this.showDate = true, this.showAccount = true, this.onChanged});

  final Tx x;
  final bool showDate;
  final bool showAccount;
  final VoidCallback? onChanged;

  @override
  Widget build(BuildContext context) {
    // ko'chirish: sarlavha "Ko'chirish", ostida yo'nalish
    final who = x.isTransfer
        ? t("Ko'chirish")
        : (x.counterparty ?? x.categoryName ?? (x.kind == 'other_income' ? t('Boshqa kirim') : t(x.kindDisplay)));
    final doc = [
      if (x.orderNumber != null) '№${x.orderNumber}',
      if (x.saleNumber != null) t('Sotuv №{n}', {'n': x.saleNumber}),
      if (x.stockDocNumber != null) t('Qabul №{n}', {'n': x.stockDocNumber}),
    ].join(' ');
    final when = [if (showDate) shortDate(x.date), if ((x.time ?? '').length >= 5) x.time!.substring(0, 5)].join(' ');
    final route = x.isTransfer ? (x.isIn ? '${x.pairAccount ?? '?'} → ${x.accountName}' : '${x.accountName} → ${x.pairAccount ?? '?'}') : null;
    final sub = [
      if (route != null) route else if (showAccount) x.accountName,
      if (x.counterparty != null && x.categoryName != null) x.categoryName!,
      when,
      if (x.description.isNotEmpty && x.description != who && x.description != route) x.description,
    ].where((s) => s.isNotEmpty).join(' · ');
    return Padding(
      padding: const EdgeInsets.only(bottom: 6),
      child: Card(
        child: InkWell(
          onTap: () async {
            if (await openTx(context, x)) onChanged?.call();
          },
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Row(children: [
              CircleAvatar(
                radius: 17,
                backgroundColor: x.isTransfer ? C.surface2 : (x.isIn ? C.greenBg : C.redBg),
                child: Icon(
                  x.isTransfer ? Icons.swap_horiz_rounded : (x.isIn ? Icons.south_west_rounded : Icons.north_east_rounded),
                  size: 18,
                  color: x.isTransfer ? C.muted : (x.isIn ? C.green : C.red),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text([who, if (doc.isNotEmpty) doc].join(' · '), style: const TextStyle(fontWeight: FontWeight.w600), maxLines: 1, overflow: TextOverflow.ellipsis),
                  Text(sub, style: TextStyle(color: C.muted, fontSize: 12), maxLines: 2, overflow: TextOverflow.ellipsis),
                ]),
              ),
              const SizedBox(width: 8),
              Text('${x.isIn ? '+' : '−'}${money(x.amount, x.currency)}',
                  style: TextStyle(color: x.isIn ? C.green : C.text, fontWeight: FontWeight.w700, fontFeatures: tabular)),
            ]),
          ),
        ),
      ),
    );
  }
}
