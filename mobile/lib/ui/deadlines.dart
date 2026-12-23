// Muddat ogohlantirishi (saytdagi kabi): qizil — topshirish kuni bugun yoki o'tib ketgan, sariq — yaqin kunlarda.
// Ma'lumot /dashboard/production/ javobidagi `deadlines` {late, soon, soon_days}. Ro'yxat bo'sh bo'lmasa karta
// "urib turadi" (qurilmada animatsiya o'chirilgan bo'lsa — urmaydi). Buyurtma bosilsa kartasi ochiladi.
import 'package:material_ui/material_ui.dart';

import '../core/fmt.dart';
import '../core/i18n.dart';
import '../screens/order_detail.dart';
import 'theme.dart';

String _days(int n) {
  if (n < 0) return t('{n} kun kechikkan', {'n': -n});
  if (n == 0) return t('bugun topshiriladi');
  if (n == 1) return t('ertaga');
  return t('{n} kun qoldi', {'n': n});
}

class DeadlineCards extends StatelessWidget {
  const DeadlineCards({super.key, required this.data});

  final Map? data;

  @override
  Widget build(BuildContext context) {
    final late = ((data?['late'] as List?) ?? []).cast<Map>();
    final soon = ((data?['soon'] as List?) ?? []).cast<Map>();
    if (data == null) return const SizedBox.shrink();
    return Column(children: [
      _DeadlineCard(late: true, title: t("Muddati bugun yoki o'tib ketgan"), rows: late),
      const SizedBox(height: 10),
      _DeadlineCard(late: false, title: t('Muddati yaqin: {n} kun ichida', {'n': data?['soon_days'] ?? 3}), rows: soon),
    ]);
  }
}

class _DeadlineCard extends StatefulWidget {
  const _DeadlineCard({required this.late, required this.title, required this.rows});

  final bool late;
  final String title;
  final List<Map> rows;

  @override
  State<_DeadlineCard> createState() => _DeadlineCardState();
}

class _DeadlineCardState extends State<_DeadlineCard> with SingleTickerProviderStateMixin {
  late final AnimationController beat = AnimationController(vsync: this, duration: const Duration(milliseconds: 1400));
  bool all = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final still = MediaQuery.of(context).disableAnimations;
    if (widget.rows.isNotEmpty && !still) {
      if (!beat.isAnimating) beat.repeat();
    } else {
      beat.stop();
      beat.value = 0;
    }
  }

  @override
  void dispose() {
    beat.dispose();
    super.dispose();
  }

  // yurak urishi: ikki qisqa zarba, keyin tinim
  double _pulse(double v) {
    double bump(double c) => (1 - ((v - c).abs() / 0.09)).clamp(0.0, 1.0);
    return bump(0.12) * 1.0 + bump(0.34) * 0.6;
  }

  @override
  Widget build(BuildContext context) {
    final color = widget.late ? C.red : C.amber;
    final bg = widget.late ? C.redBg : C.amberBg;
    final rows = all ? widget.rows : widget.rows.take(5).toList();
    final empty = widget.rows.isEmpty;
    return AnimatedBuilder(
      animation: beat,
      builder: (context, child) {
        final p = empty ? 0.0 : _pulse(beat.value);
        return Container(
          decoration: BoxDecoration(
            color: empty ? C.surface : bg,
            borderRadius: BorderRadius.circular(14),
            border: Border.all(color: empty ? C.border : color.withValues(alpha: 0.55 + 0.45 * p), width: 1 + p),
            boxShadow: p > 0 ? [BoxShadow(color: color.withValues(alpha: 0.28 * p), blurRadius: 14 * p, spreadRadius: 1.5 * p)] : null,
          ),
          child: child,
        );
      },
      child: Padding(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(widget.late ? Icons.error_rounded : Icons.schedule_rounded, color: empty ? C.muted : color, size: 20),
            const SizedBox(width: 8),
            Expanded(child: Text(widget.title, style: TextStyle(fontWeight: FontWeight.w700, color: empty ? C.muted : C.text))),
            Text('${widget.rows.length}', style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18, color: empty ? C.muted : color)),
          ]),
          if (empty) Padding(padding: const EdgeInsets.only(top: 4), child: Text(t("Yo'q"), style: TextStyle(color: C.muted))),
          for (final r in rows)
            InkWell(
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => OrderDetailScreen(id: r['order'] as int))),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 7),
                child: Row(children: [
                  Text('№${r['number']}', style: TextStyle(color: C.primary, fontWeight: FontWeight.w600)),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text('${r['client'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis),
                      Text('${shortDate(r['plan_date'])} · ${t('${r['status'] ?? ''}')}', style: TextStyle(color: C.muted, fontSize: 12)),
                    ]),
                  ),
                  Text(_days((r['days'] as num?)?.toInt() ?? 0), style: TextStyle(color: color, fontWeight: FontWeight.w700, fontSize: 13)),
                ]),
              ),
            ),
          if (widget.rows.length > 5)
            Align(
              alignment: Alignment.centerRight,
              child: TextButton(
                onPressed: () => setState(() => all = !all),
                child: Text(all ? t('Qisqartirish') : t('Yana {n} ta', {'n': widget.rows.length - 5})),
              ),
            ),
        ]),
      ),
    );
  }
}
