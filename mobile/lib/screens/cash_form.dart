// Kassa amallari: kirim (mijozdan to'lov / boshqa kirim), chiqim (xarajat / yetkazuvchiga to'lov) va kassalar orasida ko'chirish.
// Mijoz yoki yetkazuvchi tanlanganda uning to'lanmagan hujjatlari chiqadi: to'lov o'sha hujjatga yoziladi (yoki avans bo'lib qoladi).
// Hujjat tanlansa — kassa faqat hujjat valyutasida (so'm qarzga dollar yozilmaydi). Kassalar — xodimga ruxsat etilganlari.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'counterparty.dart';

Future<List<Map<String, dynamic>>> _accounts() async {
  final r = await Api.get('/finance/accounts/');
  return ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).where((a) => a['is_active'] != false).toList();
}

String _accName(Map a) => '${a['name']}${a['branch_name'] != null ? ' · ${a['branch_name']}' : ''}';

class MoneyFormScreen extends StatefulWidget {
  const MoneyFormScreen({super.key, required this.direction, this.counterparty});

  final String direction; // in | out
  final Map<String, dynamic>? counterparty; // kontragent kartasidan — oldindan tanlangan

  @override
  State<MoneyFormScreen> createState() => _MoneyFormScreenState();
}

class _MoneyFormScreenState extends State<MoneyFormScreen> {
  late String kind = widget.direction == 'in' ? 'client_payment' : 'expense';
  Map<String, dynamic>? cp;
  List<Map<String, dynamic>>? docs; // to'lanmagan hujjatlar
  Map<String, dynamic>? doc; // null — hujjatsiz (avans)
  int? account;
  int? category;
  final amount = TextEditingController();
  final note = TextEditingController();
  bool busy = false;
  late Future<Map<String, dynamic>> refs = _refs();

  bool get inn => widget.direction == 'in';
  bool get needsCp => kind == 'client_payment' || kind == 'supplier_payment';

  @override
  void initState() {
    super.initState();
    if (widget.counterparty != null) {
      cp = widget.counterparty;
      _loadDocs();
    }
  }

  Future<Map<String, dynamic>> _refs() async {
    final res = await Future.wait([_accounts(), if (!inn) Api.get('/finance/categories/')]);
    return {'accounts': res[0], if (!inn) 'categories': ((res[1] as List).map((e) => (e as Map).cast<String, dynamic>()).toList())};
  }

  Future<void> _loadDocs() async {
    setState(() { docs = null; doc = null; });
    try {
      final r = await Api.get('/finance/transactions/open_documents/', query: {'counterparty': cp!['id'], 'direction': widget.direction});
      final l = (r as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
      if (!mounted) return;
      setState(() {
        docs = l;
        if (l.length == 1) _pickDoc(l.first);
      });
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => docs = []);
        toast(context, e.message, error: true);
      }
    }
  }

  void _pickDoc(Map<String, dynamic>? d) {
    doc = d;
    if (d != null) {
      final cur = d['currency'] as String?;
      amount.text = cur == 'UZS' ? toNum(d['debt']).round().toString() : toNum(d['debt']).toStringAsFixed(2);
    }
  }

  String? currencyOf(List<Map<String, dynamic>> accounts) {
    if (doc != null) return doc!['currency'] as String?;
    return accounts.where((a) => a['id'] == account).firstOrNull?['currency'] as String?;
  }

  Future<void> submit(List<Map<String, dynamic>> accounts) async {
    final cur = currencyOf(accounts);
    final v = parseAmount(amount.text);
    if (busy || account == null || v <= 0 || (needsCp && cp == null) || (kind == 'expense' && category == null)) return;
    setState(() => busy = true);
    final linkKey = doc == null ? null : {'order': 'order', 'sale': 'sale', 'supply': 'stock_doc'}[doc!['type']];
    try {
      await Api.post('/finance/transactions/', {
        'date': isoDate(DateTime.now()),
        'kind': kind,
        'account': account,
        'amount': amountOut(v, cur),
        if (kind == 'client_payment') 'client': cp!['id'],
        if (kind == 'supplier_payment') 'supplier': cp!['id'],
        if (linkKey != null) linkKey: doc!['id'],
        if (kind == 'expense') 'category': category,
        'description': note.text.trim(),
      });
      if (!mounted) return;
      toast(context, inn ? t('Kirim yozildi: {s}', {'s': money(v, cur)}) : t('Chiqim yozildi: {s}', {'s': money(v, cur)}));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final kinds = inn
        ? [('client_payment', t("Mijozdan to'lov")), ('other_income', t('Boshqa kirim'))]
        : [('expense', t('Xarajat')), ('supplier_payment', t("Yetkazuvchiga to'lov"))];
    return Scaffold(
      appBar: AppBar(title: Text(inn ? t('Kirim') : t('Chiqim'))),
      body: FutureBuilder<Map<String, dynamic>>(
        future: refs,
        builder: (context, snap) {
          if (snap.hasError) return ErrorView(error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'), onRetry: () => setState(() => refs = _refs()));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final all = snap.data!['accounts'] as List<Map<String, dynamic>>;
          final docCur = doc?['currency'];
          final accounts = docCur == null ? all : all.where((a) => a['currency'] == docCur).toList();
          if (account != null && !accounts.any((a) => a['id'] == account)) account = null;
          if (account == null && accounts.length == 1) account = accounts.first['id'] as int;
          final cur = currencyOf(all);
          final cats = (snap.data!['categories'] as List<Map<String, dynamic>>?) ?? [];
          if (all.isEmpty) return EmptyView(text: t("Sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting."));
          return ListView(padding: const EdgeInsets.all(16), children: [
            if (widget.counterparty == null)
              SegmentedButton<String>(
                segments: [for (final (k, l) in kinds) ButtonSegment(value: k, label: Text(l))],
                selected: {kind},
                showSelectedIcon: false,
                onSelectionChanged: (x) => setState(() {
                  kind = x.first;
                  cp = null;
                  docs = null;
                  doc = null;
                }),
              ),
            if (needsCp) ...[
              const SizedBox(height: 14),
              Card(
                child: ListTile(
                  leading: const Icon(Icons.person_outline),
                  title: Text(cp?['name'] as String? ?? (kind == 'client_payment' ? t('Mijozni tanlang') : t('Yetkazuvchini tanlang')),
                      style: TextStyle(fontWeight: FontWeight.w600, color: cp == null ? C.muted : C.text)),
                  trailing: widget.counterparty == null ? const Icon(Icons.chevron_right) : null,
                  onTap: widget.counterparty != null
                      ? null
                      : () async {
                          final c = await pickCounterparty(context, role: kind == 'client_payment' ? 'client' : 'supplier');
                          if (c != null) {
                            setState(() => cp = c);
                            _loadDocs();
                          }
                        },
                ),
              ),
              if (cp != null) ..._docChoice(),
            ],
            if (kind == 'expense') ...[
              const SizedBox(height: 14),
              DropdownButtonFormField<int>(
                initialValue: category,
                decoration: InputDecoration(labelText: t('Xarajat turi')),
                items: [for (final c in cats) DropdownMenuItem(value: c['id'] as int, child: Text('${c['name']}'))],
                onChanged: (v) => setState(() => category = v),
              ),
            ],
            const SizedBox(height: 14),
            DropdownButtonFormField<int>(
              key: ValueKey('acc-$docCur'),
              initialValue: account,
              decoration: InputDecoration(labelText: t('Kassa'), helperText: docCur != null ? t('Hujjat valyutasidagi kassalar') : null),
              items: [for (final a in accounts) DropdownMenuItem(value: a['id'] as int, child: Text(_accName(a), overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() => account = v),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: amount,
              keyboardType: TextInputType.numberWithOptions(decimal: cur != 'UZS'),
              style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800, fontFeatures: tabular),
              decoration: InputDecoration(
                labelText: t('Summa'),
                suffixText: cur == null ? null : curLabel(cur),
                helperText: doc != null && parseAmount(amount.text) > toNum(doc!['debt']) + 0.001 ? t("Summa qarzdan ko'p — ortig'i avans bo'lib qoladi") : null,
              ),
              onChanged: (_) => setState(() {}),
            ),
            const SizedBox(height: 14),
            TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)'))),
          ]);
        },
      ),
      bottomNavigationBar: FutureBuilder<Map<String, dynamic>>(
        future: refs,
        builder: (context, snap) {
          final all = (snap.data?['accounts'] as List<Map<String, dynamic>>?) ?? [];
          final cur = currencyOf(all);
          final v = parseAmount(amount.text);
          final ready = !busy && account != null && v > 0 && (!needsCp || cp != null) && (kind != 'expense' || category != null);
          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56), backgroundColor: inn ? null : C.navy),
                onPressed: ready ? () => submit(all) : null,
                child: busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : Text(v > 0 && cur != null
                        ? (inn ? t('{s} kirim qilish', {'s': money(v, cur)}) : t('{s} chiqim qilish', {'s': money(v, cur)}))
                        : (inn ? t('Kirim qilish') : t('Chiqim qilish'))),
              ),
            ),
          );
        },
      ),
    );
  }

  List<Widget> _docChoice() {
    if (docs == null) return [const Padding(padding: EdgeInsets.all(12), child: Center(child: CircularProgressIndicator()))];
    return [
      SectionTitle(inn ? t("Qaysi hujjat uchun") : t("Qaysi qabul qilish uchun")),
      for (final d in docs!)
        _choice(
          on: doc?['id'] == d['id'] && doc?['type'] == d['type'],
          title: t(d['label'] as String),
          sub: t('qarz {s}', {'s': money(d['debt'], d['currency'] as String?)}),
          onTap: () => setState(() => _pickDoc(d)),
        ),
      _choice(on: doc == null, title: t('Hujjatsiz (avans)'), sub: t("Keyin saytda hujjatga biriktirish mumkin"), onTap: () => setState(() => _pickDoc(null))),
    ];
  }

  Widget _choice({required bool on, required String title, required String sub, required VoidCallback onTap}) => Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Card(
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: on ? C.primary : C.border, width: on ? 1.5 : 1)),
          child: ListTile(
            onTap: onTap,
            leading: Icon(on ? Icons.radio_button_checked : Icons.radio_button_unchecked, color: on ? C.primary : C.muted),
            title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
            subtitle: Text(sub),
          ),
        ),
      );
}

/// Kassalar orasida ko'chirish. Valyutasi boshqa bo'lsa — server bugungi kurs bilan hisoblaydi (yoki tushgan summa qo'lda yoziladi).
class TransferScreen extends StatefulWidget {
  const TransferScreen({super.key});

  @override
  State<TransferScreen> createState() => _TransferScreenState();
}

class _TransferScreenState extends State<TransferScreen> {
  int? from;
  int? to;
  final amount = TextEditingController();
  final toAmount = TextEditingController();
  final note = TextEditingController();
  bool busy = false;
  late Future<List<Map<String, dynamic>>> accounts = _accounts();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text(t("Ko'chirish"))),
      body: FutureBuilder<List<Map<String, dynamic>>>(
        future: accounts,
        builder: (context, snap) {
          if (snap.hasError) return ErrorView(error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'), onRetry: () => setState(() => accounts = _accounts()));
          if (!snap.hasData) return const Center(child: CircularProgressIndicator());
          final list = snap.data!;
          if (list.length < 2) return EmptyView(text: t("Ko'chirish uchun kamida ikkita kassa kerak"));
          final src = list.where((a) => a['id'] == from).firstOrNull;
          final dst = list.where((a) => a['id'] == to).firstOrNull;
          final other = src != null && dst != null && src['currency'] != dst['currency'];
          return ListView(padding: const EdgeInsets.all(16), children: [
            DropdownButtonFormField<int>(
              initialValue: from,
              decoration: InputDecoration(labelText: t('Qaysi kassadan')),
              items: [for (final a in list) DropdownMenuItem(value: a['id'] as int, child: Text('${_accName(a)} · ${money(a['balance'], a['currency'] as String?)}', overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() { from = v; if (to == v) to = null; }),
            ),
            const SizedBox(height: 14),
            DropdownButtonFormField<int>(
              key: ValueKey('to-$from'),
              initialValue: to,
              decoration: InputDecoration(labelText: t('Qaysi kassaga')),
              items: [for (final a in list.where((a) => a['id'] != from)) DropdownMenuItem(value: a['id'] as int, child: Text(_accName(a), overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() => to = v),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: amount,
              keyboardType: TextInputType.numberWithOptions(decimal: src?['currency'] != 'UZS'),
              style: const TextStyle(fontSize: 26, fontWeight: FontWeight.w800, fontFeatures: tabular),
              decoration: InputDecoration(labelText: t('Summa'), suffixText: src == null ? null : curLabel(src['currency'] as String?)),
              onChanged: (_) => setState(() {}),
            ),
            if (other) ...[
              const SizedBox(height: 14),
              TextField(
                controller: toAmount,
                keyboardType: TextInputType.numberWithOptions(decimal: dst['currency'] != 'UZS'),
                decoration: InputDecoration(labelText: t('Tushadigan summa (ixtiyoriy)'), suffixText: curLabel(dst['currency'] as String?),
                    helperText: t("Bo'sh qolsa — bugungi kurs bo'yicha hisoblanadi")),
              ),
            ],
            const SizedBox(height: 14),
            TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)'))),
          ]);
        },
      ),
      bottomNavigationBar: FutureBuilder<List<Map<String, dynamic>>>(
        future: accounts,
        builder: (context, snap) {
          final list = snap.data ?? [];
          final src = list.where((a) => a['id'] == from).firstOrNull;
          final dst = list.where((a) => a['id'] == to).firstOrNull;
          final v = parseAmount(amount.text);
          final ready = !busy && src != null && dst != null && v > 0;
          return SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: FilledButton(
                style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
                onPressed: !ready
                    ? null
                    : () async {
                        setState(() => busy = true);
                        final cur = src['currency'] as String?;
                        final ta = parseAmount(toAmount.text);
                        try {
                          await Api.post('/finance/transactions/transfer/', {
                            'from_account': from,
                            'to_account': to,
                            'amount': amountOut(v, cur),
                            if (ta > 0) 'to_amount': amountOut(ta, dst['currency'] as String?),
                            'date': isoDate(DateTime.now()),
                            if (note.text.trim().isNotEmpty) 'description': note.text.trim(),
                          });
                          if (!context.mounted) return;
                          toast(context, t("Ko'chirildi: {s}", {'s': money(v, cur)}));
                          Navigator.pop(context, true);
                        } on ApiError catch (e) {
                          if (context.mounted) toast(context, e.message, error: true);
                        } finally {
                          if (mounted) setState(() => busy = false);
                        }
                      },
                child: busy
                    ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white))
                    : Text(v > 0 && src != null ? t("{s} ko'chirish", {'s': money(v, src['currency'] as String?)}) : t("Ko'chirish")),
              ),
            ),
          );
        },
      ),
    );
  }
}
