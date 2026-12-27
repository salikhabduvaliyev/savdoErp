// Kassa amallari — saytdagi to'lov hujjati (Moliya → To'lovlar) bilan bir xil qoida:
//  Kirim: mijozdan to'lov (mijoz va uning to'lanmagan hujjatlari) yoki boshqa kirim.
//  Chiqim: xarajat moddasi — oddiy modda, "Tovar xaridi" (yetkazuvchiga) yoki "Ish haqi" (xodimga).
//  Hujjatlar: kassa valyutasidagi bir nechta hujjatga taqsimlash mumkin (ortgani avans); boshqa valyutadagi hujjat — bittasi,
//  hujjat valyutasidagi summa ixtiyoriy (bo'sh — kurs bo'yicha).
//  Sana va vaqt tanlanadi (o'tgan kunni ham kiritish mumkin). Tahrirlash va o'chirish — "To'lovlar" huquqi bilan.
//  Oxirgi kassa va modda eslab qolinadi; "Saqlash va yana" — ketma-ket kiritish uchun.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/models.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'counterparty.dart';

String _now() {
  final n = DateTime.now();
  return '${n.hour.toString().padLeft(2, '0')}:${n.minute.toString().padLeft(2, '0')}';
}

/// Hujjat nomi tarjimasi: "Buyurtma №12" → t("Buyurtma") + " №12"
String docLabel(String label) {
  final i = label.indexOf(' №');
  return i < 0 ? t(label) : '${t(label.substring(0, i))}${label.substring(i)}';
}

/// Kimdan / kimga: kontragent, xodim (ish haqi) yoki kompaniyaning o'zi
class _Party {
  const _Party.cp(this.id, this.name) : type = 'cp';
  const _Party.emp(this.id, this.name) : type = 'emp';

  final String type;
  final int id;
  final String name;
}

class MoneyFormScreen extends StatefulWidget {
  const MoneyFormScreen({super.key, required this.direction, this.counterparty, this.item, this.order, this.employee});

  final String direction; // in | out
  final Map<String, dynamic>? counterparty; // kontragent kartasidan — oldindan tanlangan
  final Tx? item; // tahrirlash
  final Map<String, dynamic>? employee; // xodim kartasidan: ish haqi to'lash ({id, name})
  final Map<String, dynamic>? order; // buyurtma kartasidan: kirim — mijoz va shu buyurtma, chiqim — buyurtma xarajati

  @override
  State<MoneyFormScreen> createState() => _MoneyFormScreenState();
}

class _MoneyFormScreenState extends State<MoneyFormScreen> {
  late final bool inn = (widget.item?.isIn ?? widget.direction == 'in');
  Tx? get item => widget.item;

  late String date = item?.date ?? isoDate(DateTime.now());
  late String? time = item?.time?.substring(0, 5) ?? _now();
  Account? account;
  bool other = false; // kirim: boshqa kirim (mijoz to'lovi emas)
  String? category; // chiqim: '__supplier' | '__salary' | modda id
  _Party? party;
  String? accrual;
  final amount = TextEditingController();
  final note = TextEditingController();
  final orderAmount = TextEditingController();

  List<Map<String, dynamic>>? docs; // to'lanmagan hujjatlar
  Map<String, dynamic>? _presetDoc; // buyurtmadan ochilganda — shu hujjat tanlanadi
  final alloc = <String, TextEditingController>{}; // "type:id" → summa (kassa valyutasidagi hujjatlar)
  bool allocTouched = false; // hujjat summasi qo'lda yozilgan — umumiy summa o'zgarsa qayta taqsimlanmaydi
  Map<String, dynamic>? linked; // bitta hujjat (boshqa valyuta yoki tahrirlash)

  List<Account> accounts = [];
  List<Category> cats = [];
  bool ready = false;
  ApiError? loadError;
  bool busy = false;
  bool dirty = false;
  bool showErrors = false;
  int stamp = 0; // balans qayta so'ralishi uchun

  bool get isEmp => party?.type == 'emp';
  int? get cpId => party?.type == 'cp' ? party!.id : null;
  Category? get cat => cats.where((c) => '${c.id}' == category).firstOrNull;
  String get kind => inn
      ? (other || cpId == null ? 'other_income' : 'client_payment')
      : (isEmp || category == '__salary' ? 'salary' : (category == '__supplier' ? 'supplier_payment' : 'expense'));
  bool get showAccrual => !inn && (kind == 'salary' || (kind == 'expense' && (cat?.affectsProfit ?? false)));
  String? get cur => account?.currency;
  double get total => parseAmount(amount.text);
  double get allocated => alloc.values.fold(0.0, (a, c) => a + parseAmount(c.text));
  bool get canSave =>
      !Session.I.readOnly && (item == null ? Session.I.can(inn ? 'finance.income' : 'finance.expense', 'create') : Session.I.can('finance.payments', 'edit'));

  @override
  void initState() {
    super.initState();
    final it = item;
    if (it != null) {
      amount.text = amountText(it.amount, it.currency);
      note.text = it.description;
      other = it.kind == 'other_income';
      category = switch (it.kind) { 'supplier_payment' => '__supplier', 'salary' => '__salary', _ => it.category?.toString() };
      if (it.employee != null) {
        party = _Party.emp(it.employee!, it.counterparty ?? '');
      } else if ((it.client ?? it.supplier) != null) {
        party = _Party.cp((it.client ?? it.supplier)!, it.counterparty ?? '');
      }
      accrual = it.accrualDate;
      if (it.order != null) linked = {'type': 'order', 'id': it.order, 'label': 'Buyurtma №${it.orderNumber}'};
      if (it.sale != null) linked = {'type': 'sale', 'id': it.sale, 'label': 'Sotuv №${it.saleNumber}'};
      if (it.stockDoc != null) linked = {'type': 'supply', 'id': it.stockDoc, 'label': 'Qabul qilish №${it.stockDocNumber}'};
      if (it.orderAmount != null && toNum(it.orderAmount) != 0) orderAmount.text = amountText(toNum(it.orderAmount), null).replaceAll(' ', '');
    } else if (widget.counterparty != null) {
      party = _Party.cp(widget.counterparty!['id'] as int, '${widget.counterparty!['name']}');
    } else if (widget.employee != null) {
      party = _Party.emp(widget.employee!['id'] as int, '${widget.employee!['name']}');
      category = '__salary';
    } else if (widget.order != null) {
      final o = widget.order!;
      final link = {'type': 'order', 'id': o['id'], 'label': 'Buyurtma №${o['number']}', 'currency': o['currency'], 'debt': o['debt']};
      if (inn) {
        party = _Party.cp(o['client'] as int, '${o['client_name']}');
        _presetDoc = link;
      } else {
        linked = link;
        category = null;
      }
    }
    _load();
  }

  Future<void> _load() async {
    setState(() {
      loadError = null;
      ready = false;
    });
    try {
      final res = await Future.wait([Refs.accounts(fresh: true), if (!inn) Refs.categories()]);
      accounts = res[0] as List<Account>;
      if (!inn) cats = res[1] as List<Category>;
      if (item != null) {
        account = accounts.where((a) => a.id == item!.account).firstOrNull;
      } else {
        final last = await Refs.lastInt('account.${inn ? 'in' : 'out'}');
        final want = widget.order?['currency'];
        account = accounts.where((a) => a.id == last && (want == null || a.currency == want)).firstOrNull ??
            accounts.where((a) => want != null && a.currency == want).firstOrNull ??
            accounts.firstOrNull;
        if (!inn && category == null) {
          final lc = await Refs.lastInt('category');
          if (lc != null && cats.any((c) => c.id == lc)) category = '$lc';
        }
      }
      if (cpId != null) await _loadDocs();
      if (mounted) setState(() => ready = true);
    } on ApiError catch (e) {
      if (mounted) setState(() => loadError = e);
    }
  }

  Future<void> _loadDocs() async {
    setState(() {
      docs = null;
      _clearAlloc();
    });
    try {
      final r = await Api.get('/finance/transactions/open_documents/', query: {'counterparty': cpId, 'direction': inn ? 'in' : 'out'});
      final l = (r as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
      if (!mounted) return;
      setState(() {
        docs = l;
        final pre = _presetDoc == null ? null : l.where((d) => d['type'] == _presetDoc!['type'] && d['id'] == _presetDoc!['id']).firstOrNull;
        final wasDirty = dirty;
        if (pre != null) {
          _presetDoc = null;
          _toggle(pre);
        } else if (item == null && l.length == 1 && total == 0) {
          // bitta hujjat bo'lsa va summa hali yozilmagan — o'sha hujjat tanlanadi
          _toggle(l.first);
        }
        dirty = wasDirty; // avtomatik tanlov foydalanuvchi o'zgarishi emas
      });
    } on ApiError catch (e) {
      if (mounted) {
        setState(() => docs = []);
        toast(context, e.message, error: true);
      }
    }
  }

  void _clearAlloc() {
    _disposeLater(alloc.values.toList());
    alloc.clear();
    allocTouched = false;
    if (item == null && widget.order == null) linked = null;
  }

  // maydon hali ekranda (shu kadrda) — controller keyingi kadrdan keyin yopiladi
  void _disposeLater(List<TextEditingController> cs) => WidgetsBinding.instance.addPostFrameCallback((_) {
        for (final c in cs) {
          c.dispose();
        }
      });

  /// Umumiy summa o'zgardi: tanlangan hujjatlarga tanlangan tartibda qayta taqsimlanadi (har biri qarzigacha)
  void _refitAlloc() {
    if (alloc.isEmpty || allocTouched) return;
    var left = total;
    for (final e in alloc.entries) {
      final d = (docs ?? []).where((x) => _key(x) == e.key).firstOrNull;
      final debt = d == null ? parseAmount(e.value.text) : toNum(d['debt']);
      final part = left <= 0 ? 0.0 : (debt < left ? debt : left);
      e.value.text = amountText(part, cur);
      left -= part;
    }
  }

  String _key(Map d) => '${d['type']}:${d['id']}';
  bool _multiOk(Map d) => item == null && account != null && d['currency'] == account!.currency;

  void _touch(VoidCallback f) => setState(() {
        f();
        dirty = true;
      });

  void _toggle(Map<String, dynamic> d) {
    final k = _key(d);
    if (_multiOk(d)) {
      linked = null;
      if (alloc.containsKey(k)) {
        _disposeLater([alloc.remove(k)!]);
      } else {
        final free = total - allocated;
        final debt = toNum(d['debt']);
        final part = total > 0 ? (debt < free ? debt : (free > 0 ? free : 0.0)) : debt;
        alloc[k] = TextEditingController(text: amountText(part, cur));
        if (total == 0) amount.text = amountText(allocated, cur);
      }
      if (d['type'] == 'supply') category = '__supplier';
    } else {
      _clearAlloc();
      linked = linked != null && _key(linked!) == k ? null : d;
      if (linked != null && total == 0 && account?.currency == d['currency']) amount.text = amountText(toNum(d['debt']), cur);
      if (d['type'] == 'supply') category = '__supplier';
    }
    dirty = true;
  }

  void _autoAlloc() {
    var left = total;
    _clearAlloc();
    for (final d in (docs ?? []).where(_multiOk)) {
      if (left <= 0) break;
      final debt = toNum(d['debt']);
      final part = debt < left ? debt : left;
      alloc[_key(d)] = TextEditingController(text: amountText(part, cur));
      left -= part;
      if (d['type'] == 'supply') category = '__supplier';
    }
    setState(() => dirty = true);
  }

  String? get missing {
    if (account == null) return t('Kassani tanlang');
    if (total <= 0) return t('Summani kiriting');
    if (inn && !other && cpId == null) return t('Mijozni tanlang');
    if (!inn && category == null && !isEmp) return t('Xarajat moddasini tanlang');
    if (!inn && category == '__salary' && !isEmp) return t('Xodimni tanlang');
    if (!inn && category == '__supplier' && cpId == null) return t('Yetkazuvchini tanlang');
    if (allocated > total + 0.001) return t("Hujjatlarga taqsimlangan summa to'lovdan oshib ketdi");
    return null;
  }

  Future<void> submit({bool again = false}) async {
    if (busy) return;
    setState(() => busy = true);
    final c = cur;
    final payload = <String, dynamic>{
      'date': date,
      if (time != null) 'time': time,
      'account': account!.id,
      'amount': amountOut(total, c),
      'description': note.text.trim(),
      'kind': kind,
      'client': inn ? cpId : null,
      'supplier': !inn ? cpId : null,
      'employee': isEmp ? party!.id : null,
      'category': (kind == 'expense' || kind == 'salary') && category != null && !category!.startsWith('__') ? int.parse(category!) : null,
      'accrual_date': showAccrual ? accrual : null,
      'order': linked?['type'] == 'order' ? linked!['id'] : null,
      'sale': linked?['type'] == 'sale' ? linked!['id'] : null,
      'stock_doc': linked?['type'] == 'supply' ? linked!['id'] : null,
      if (linked != null && linked!['currency'] != null && linked!['currency'] != c && parseAmount(orderAmount.text) > 0)
        'order_amount': amountOut(parseAmount(orderAmount.text), linked!['currency'] as String?),
    };
    final parts = alloc.entries.where((e) => parseAmount(e.value.text) > 0).toList();
    try {
      if (item != null) {
        await Api.patch('/finance/transactions/${item!.id}/', payload);
      } else if (parts.isNotEmpty) {
        payload
          ..remove('order')
          ..remove('sale')
          ..remove('stock_doc');
        await Api.post('/finance/transactions/allocate/', {
          ...payload,
          'allocations': [
            for (final e in parts) {'type': e.key.split(':')[0], 'id': int.parse(e.key.split(':')[1]), 'amount': amountOut(parseAmount(e.value.text), c)},
          ],
        });
      } else {
        await Api.post('/finance/transactions/', payload);
      }
      Refs.changed();
      if (item == null) {
        await Refs.remember('account.${inn ? 'in' : 'out'}', account!.id);
        if (!inn && category != null && !category!.startsWith('__')) await Refs.remember('category', int.parse(category!));
      }
      if (!mounted) return;
      final msg = item != null ? t('Saqlandi') : (inn ? t('Kirim yozildi: {s}', {'s': money(total, c)}) : t('Chiqim yozildi: {s}', {'s': money(total, c)}));
      toast(context, msg);
      if (again) {
        // ketma-ket kiritish: kassa, modda, sana qoladi; summa, kim va izoh tozalanadi
        setState(() {
          amount.clear();
          note.clear();
          orderAmount.clear();
          if (widget.counterparty == null) {
            party = null;
            docs = null;
          }
          _clearAlloc();
          time = _now();
          dirty = false;
          showErrors = false;
          stamp++;
        });
        if (cpId != null) _loadDocs();
        // kassa qoldig'i yangilansin
        final fresh = await Refs.accounts(fresh: true);
        if (mounted)
          setState(() {
            accounts = fresh;
            account = fresh.where((a) => a.id == account?.id).firstOrNull ?? account;
          });
      } else {
        dirty = false;
        Navigator.pop(context, true);
      }
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> remove() async {
    final ok = await confirmDelete(context, t("To'lov o'chirilsinmi?"), t("Kassa qoldig'i va hujjat qarzi qayta hisoblanadi."));
    if (!ok || !mounted) return;
    try {
      await Api.delete('/finance/transactions/${item!.id}/');
      Refs.changed();
      if (!mounted) return;
      toast(context, t("O'chirildi"));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  // ---------------------------------------------------------------- tanlovlar
  Future<void> pickAccount() async {
    final a = await pickOne<Account>(context, title: t('Kassa yoki bank'), selected: account, items: [
      for (final a in accounts)
        PickItem(a, a.name,
            sub: [a.isBank ? t('Bank') : t('Kassa'), if (a.branchName != null) a.branchName!].join(' · '),
            trailing: a.balance == null ? curLabel(a.currency) : money(a.balance, a.currency),
            icon: a.isBank ? Icons.account_balance_outlined : Icons.payments_outlined),
    ]);
    if (a == null || a == account) return;
    _touch(() {
      final reload = docs != null && account?.currency != a.currency;
      account = a;
      if (reload) _clearAlloc();
    });
  }

  Future<void> pickCategory() async {
    final v = await pickOne<String>(context, title: t('Xarajat moddasi'), selected: category, items: [
      PickItem('__supplier', t("Tovar xaridi (yetkazuvchiga to'lov)"), icon: Icons.local_shipping_outlined),
      PickItem('__salary', t('Ish haqi'), icon: Icons.badge_outlined),
      for (final c in cats) PickItem('${c.id}', c.name, sub: c.affectsProfit ? null : t("foydaga ta'sir qilmaydi"), icon: Icons.label_outline),
    ]);
    if (v == null || v == category) return;
    _touch(() {
      category = v;
      // ish haqi ↔ boshqa modda: kim tanlovi mos kelmasa — tozalanadi
      if (v == '__salary' && party?.type == 'cp') {
        party = null;
        docs = null;
        _clearAlloc();
      }
      if (v != '__salary' && isEmp) party = null;
    });
  }

  Future<void> pickEmployee() async {
    try {
      final list = await Refs.employees();
      if (!mounted) return;
      final id = await pickOne<int>(context, title: t('Xodim'), selected: isEmp ? party!.id : null, items: [
        for (final e in list) PickItem(e['id'] as int, '${e['full_name']}', sub: '${e['position'] ?? ''}', icon: Icons.person_outline),
      ]);
      if (id == null) return;
      final e = list.firstWhere((x) => x['id'] == id);
      _touch(() {
        party = _Party.emp(id, '${e['full_name']}');
        category = '__salary';
        docs = null;
        linked = null;
        _clearAlloc();
        stamp++;
      });
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  Future<void> pickCp() async {
    final role = inn ? 'client' : (category == '__supplier' ? 'supplier' : null);
    final c = await pickCounterparty(context, role: role);
    if (c == null) return;
    _touch(() {
      party = _Party.cp(c['id'] as int, '${c['name']}');
      linked = null;
      stamp++;
    });
    _loadDocs();
  }

  // ---------------------------------------------------------------- ko'rinish
  @override
  Widget build(BuildContext context) {
    final title = item != null
        ? '${t(item!.docType)}${item!.number != null ? ' №${item!.number}' : ''}'
        : (inn ? (account?.isBank == true ? t("Kiruvchi to'lov") : t('Kirim')) : (account?.isBank == true ? t("Chiquvchi to'lov") : t('Chiqim')));
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(title), actions: [
          if (item != null && Session.I.can('finance.payments', 'delete') && !Session.I.readOnly)
            IconButton(onPressed: remove, icon: Icon(Icons.delete_outline, color: C.red), tooltip: t("O'chirish")),
        ]),
        body: loadError != null
            ? ErrorView(error: loadError!, onRetry: _load)
            : !ready
                ? const Center(child: CircularProgressIndicator())
                : accounts.isEmpty
                    ? EmptyView(text: t("Sizga ruxsat etilgan kassa yo'q. Rahbaringizga ayting."))
                    : _form(),
        bottomNavigationBar: !ready || !canSave
            ? null
            : SubmitBar(
                label: total > 0 && cur != null
                    ? (item != null
                        ? t('Saqlash · {s}', {'s': money(total, cur)})
                        : (inn ? t('{s} kirim qilish', {'s': money(total, cur)}) : t('{s} chiqim qilish', {'s': money(total, cur)})))
                    : (item != null ? t('Saqlash') : (inn ? t('Kirim qilish') : t('Chiqim qilish'))),
                color: inn ? null : C.navy,
                busy: busy,
                missing: missing,
                onMissing: () => setState(() => showErrors = true),
                onSubmit: submit,
                secondary: item != null
                    ? null
                    : OutlinedButton(
                        style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(56), padding: const EdgeInsets.symmetric(horizontal: 6)),
                        onPressed: busy ? null : () => missing == null ? submit(again: true) : setState(() => showErrors = true),
                        child: Text(t('Saqlash va yana'), textAlign: TextAlign.center, maxLines: 2, style: const TextStyle(fontSize: 13)),
                      ),
              ),
      ),
    );
  }

  Widget _form() {
    final err = showErrors;
    final emp = isEmp;
    final cpNeeded = inn ? !other : category == '__supplier';
    return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
      if (inn && widget.counterparty == null && widget.order == null && item == null) ...[
        SizedBox(
          width: double.infinity,
          child: SegmentedButton<bool>(
            segments: [ButtonSegment(value: false, label: SegText(t("Mijozdan to'lov"))), ButtonSegment(value: true, label: SegText(t('Boshqa kirim')))],
            selected: {other},
            showSelectedIcon: false,
            onSelectionChanged: (x) => _touch(() {
              other = x.first;
              if (other) {
                party = null;
                docs = null;
                _clearAlloc();
              }
            }),
          ),
        ),
        const SizedBox(height: 14),
      ],
      AmountField(
        controller: amount,
        currency: cur,
        error: err && total <= 0 ? t('Summani kiriting') : null,
        helper: _amountHelper(),
        onChanged: (_) => setState(() {
          dirty = true;
          _refitAlloc();
        }),
      ),
      const SizedBox(height: 14),
      PickerField(
        label: account?.isBank == true ? t('Bank hisobi') : t('Kassa'),
        value: account?.fullName,
        sub: account?.balance == null ? null : t('Qoldiq: {s}', {'s': money(account!.balance, account!.currency)}),
        icon: account?.isBank == true ? Icons.account_balance_outlined : Icons.payments_outlined,
        error: err && account == null ? t('Kassani tanlang') : null,
        onTap: canSave ? pickAccount : null,
      ),
      if (!inn) ...[
        const SizedBox(height: 14),
        PickerField(
          label: t('Xarajat moddasi'),
          value: switch (category) {
            '__supplier' => t("Tovar xaridi (yetkazuvchiga to'lov)"),
            '__salary' => t('Ish haqi'),
            _ => cat?.name,
          },
          icon: Icons.label_outline,
          placeholder: t('Moddani tanlang'),
          error: err && category == null && !emp ? t('Xarajat moddasini tanlang') : null,
          onTap: canSave ? pickCategory : null,
        ),
      ],
      if (!inn && widget.order != null && linked != null && cpId == null) ...[
        const SizedBox(height: 14),
        Card(
          color: C.surface2,
          child: ListTile(
            leading: Icon(Icons.receipt_long_outlined, color: C.primary),
            title: Text(t('Buyurtma xarajati'), style: const TextStyle(fontWeight: FontWeight.w600)),
            subtitle: Text(docLabel('${linked!['label']}')),
          ),
        ),
      ],
      if (!inn && (category == '__salary' || emp)) ...[
        const SizedBox(height: 14),
        PickerField(
          label: t('Xodim'),
          value: emp ? party!.name : null,
          icon: Icons.badge_outlined,
          placeholder: t('Xodimni tanlang'),
          error: err && !emp ? t('Xodimni tanlang') : null,
          onTap: canSave ? pickEmployee : null,
        ),
        if (emp) _EmployeeBalance(key: ValueKey('emp-${party!.id}-$stamp'), employee: party!.id, day: date, amount: total, editing: item != null),
      ] else if (!(inn && other)) ...[
        const SizedBox(height: 14),
        PickerField(
          label: inn ? t('Mijoz') : (category == '__supplier' ? t('Yetkazuvchi') : t('Kontragent (ixtiyoriy)')),
          value: cpId != null ? party!.name : null,
          icon: Icons.person_outline,
          placeholder: inn ? t('Mijozni tanlang') : (category == '__supplier' ? t('Yetkazuvchini tanlang') : t("Kompaniyaning o'z xarajati")),
          error: err && cpNeeded && cpId == null ? (inn ? t('Mijozni tanlang') : t('Yetkazuvchini tanlang')) : null,
          onTap: canSave && widget.counterparty == null && widget.order == null ? pickCp : null,
          onClear: canSave && widget.counterparty == null && widget.order == null && !cpNeeded && cpId != null
              ? () => _touch(() {
                    party = null;
                    docs = null;
                    linked = null;
                    _clearAlloc();
                  })
              : null,
        ),
        if (cpId != null) PartyBalance(key: ValueKey('cp-$cpId-$cur-$stamp'), counterparty: cpId!, currency: cur),
        if (cpId != null) ..._docsBlock(),
      ],
      if (showAccrual) ...[
        const SizedBox(height: 14),
        DateTimeField(
          label: t('Hisoblash sanasi'),
          date: accrual,
          time: null,
          withTime: false,
          clearable: true,
          hint: t("to'lov sanasi"),
          enabled: canSave,
          onChanged: (d, _) => _touch(() => accrual = d),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(4, 4, 4, 0),
          child: Text(t("Foyda va zararda xarajat shu sanada hisoblanadi (bo'sh — to'lov sanasi)"), style: TextStyle(color: C.muted, fontSize: 12)),
        ),
      ],
      const SizedBox(height: 14),
      DateTimeField(
          date: date,
          time: time,
          enabled: canSave,
          onChanged: (d, tm) => _touch(() {
                date = d ?? date;
                time = tm;
              })),
      const SizedBox(height: 14),
      TextField(
        controller: note,
        enabled: canSave,
        minLines: 1,
        maxLines: 4,
        decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)'), hintText: t('Asos / izoh')),
        onChanged: (_) => dirty = true,
      ),
    ]);
  }

  String? _amountHelper() {
    if (alloc.isNotEmpty) {
      final rest = total - allocated;
      return rest < -0.001
          ? t("Hujjatlarga taqsimlangan summa to'lovdan oshib ketdi")
          : t('Hujjatlarga: {a} · qoldi (avans): {r}', {'a': money(allocated, cur), 'r': money(rest, cur)});
    }
    if (linked != null && linked!['debt'] != null && linked!['currency'] == cur && total > toNum(linked!['debt']) + 0.001) {
      return t("Summa qarzdan ko'p — ortig'i avans bo'lib qoladi");
    }
    return null;
  }

  List<Widget> _docsBlock() {
    if (docs == null) return [const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()))];
    final multi = docs!.any(_multiOk);
    final linkedOther = linked != null && linked!['currency'] != null && linked!['currency'] != cur;
    final linkedMissing = linked != null && !docs!.any((d) => _key(d) == _key(linked!));
    return [
      SectionTitle(
        inn ? t('Qaysi hujjat uchun') : t("Qaysi hujjat uchun to'lanadi"),
        trailing: multi && item == null
            ? TextButton.icon(
                onPressed: total > 0 && canSave ? _autoAlloc : () => toast(context, t('Avval summani kiriting'), error: true),
                icon: const Icon(Icons.bolt, size: 18),
                label: Text(t('Avtomatik taqsimlash')))
            : null,
      ),
      if (linkedMissing)
        _docCard(
            on: true,
            title: docLabel('${linked!['label']}'),
            sub: t("Bog'langan hujjat"),
            radio: true,
            onTap: canSave
                ? () => setState(() {
                      linked = null;
                      dirty = true;
                    })
                : null),
      for (final d in docs!)
        _docCard(
          on: alloc.containsKey(_key(d)) || (linked != null && _key(linked!) == _key(d)),
          radio: !_multiOk(d),
          title: docLabel('${d['label']}'),
          sub: [
            shortDate(d['date']),
            if (toNum(d['paid']) > 0) t("to'langan {s}", {'s': money(d['paid'], d['currency'] as String?)}),
            t('qarz {s}', {'s': money(d['debt'], d['currency'] as String?)}),
          ].join(' · '),
          alloc: alloc[_key(d)],
          cur: d['currency'] as String?,
          onTap: canSave ? () => setState(() => _toggle(d)) : null,
        ),
      if (docs!.isEmpty && linked == null)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Text(t("To'lanmagan hujjatlar yo'q — to'lov avans sifatida yoziladi"), style: TextStyle(color: C.muted)),
        ),
      if (docs!.isNotEmpty && alloc.isEmpty && linked == null)
        Text(t("Hujjat tanlanmasa — to'lov avans bo'lib yoziladi, keyin saytda biriktirish mumkin"), style: TextStyle(color: C.muted, fontSize: 12)),
      if (linkedOther) ...[
        const SizedBox(height: 8),
        AmountField(
          controller: orderAmount,
          currency: linked!['currency'] as String?,
          big: false,
          label: t('Hujjat valyutasida ({c})', {'c': curLabel(linked!['currency'] as String?)}),
          hint: t("bo'sh — kurs bo'yicha"),
          onChanged: (_) => dirty = true,
        ),
      ],
    ];
  }

  Widget _docCard(
          {required bool on,
          required bool radio,
          required String title,
          required String sub,
          TextEditingController? alloc,
          String? cur,
          VoidCallback? onTap}) =>
      Padding(
        padding: const EdgeInsets.only(bottom: 6),
        child: Card(
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: on ? C.primary : C.border, width: on ? 1.5 : 1)),
          child: Column(children: [
            ListTile(
              onTap: onTap,
              leading: Icon(
                radio ? (on ? Icons.radio_button_checked : Icons.radio_button_unchecked) : (on ? Icons.check_box : Icons.check_box_outline_blank),
                color: on ? C.primary : C.muted,
              ),
              title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
              subtitle: Text(sub),
            ),
            if (alloc != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                child: AmountField(controller: alloc, currency: cur, big: false, label: t("Shu to'lovdan"), onChanged: (_) => setState(() {
                  dirty = true;
                  allocTouched = true;
                })),
              ),
          ]),
        ),
      );
}

/// Kontragent balansi (o'zaro hisob-kitob): har valyuta alohida. Manfiy — u bizga qarzdor (qizil), musbat — biz unga.
class PartyBalance extends StatelessWidget {
  const PartyBalance({super.key, required this.counterparty, this.currency});

  final int counterparty;
  final String? currency;

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    if (!(s.can('counterparties.balance') || s.can('finance.settlements') || s.can('finance.adjustments'))) return const SizedBox.shrink();
    return MemoFuture<dynamic>(
      deps: '$counterparty|$currency|${s.display}',
      load: () => Api.get('/finance/settlements/balance/', query: {'counterparty': counterparty, if (currency != null) 'currency': currency, 'display': s.display}),
      builder: (context, snap) {
        if (snap.hasError) return const SizedBox.shrink();
        if (!snap.hasData)
          return Padding(padding: const EdgeInsets.fromLTRB(4, 6, 4, 0), child: Text('${t('Balans')}: …', style: TextStyle(color: C.muted, fontSize: 13)));
        final data = snap.data as Map;
        final bal = (data['balance'] as Map?) ?? {};
        final parts = bal.entries.where((e) => toNum(e.value) != 0).toList();
        Color tone(double n) => n < 0 ? C.red : (n > 0 ? C.green : C.muted);
        // MoySklad kabi bitta raqam (hisobot valyutasida, bugungi kurs); hujjat valyutasi boshqa bo'lsa — "≈" bilan
        final totals = data['totals'] as Map?;
        final main = '${data['display'] ?? data['base'] ?? 'UZS'}';
        if (totals != null && totals[main] != null) {
          final n = toNum(totals[main]);
          final alt = currency != null && currency != main && totals[currency] != null ? ' ≈ ${money(totals[currency], currency)}' : '';
          return Padding(
            padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
            child: Wrap(spacing: 8, children: [
              Text('${t('Balans')}:', style: TextStyle(color: C.muted, fontSize: 13)),
              Text('${money(n, main)}$alt${n < 0 ? ' ${t('(qarzi)')}' : (n > 0 ? ' ${t('(bizning qarz)')}' : '')}',
                  style: TextStyle(color: tone(n), fontSize: 13, fontWeight: FontWeight.w600)),
            ]),
          );
        }
        return Padding(
          padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
          child: Wrap(spacing: 8, children: [
            Text('${t('Balans')}:', style: TextStyle(color: C.muted, fontSize: 13)),
            if (parts.isEmpty) Text(money(0, currency ?? 'UZS'), style: TextStyle(color: C.muted, fontSize: 13)),
            for (final e in parts)
              Text(
                '${money(e.value, '${e.key}')} ${toNum(e.value) < 0 ? t('(qarzi)') : t('(bizning qarz)')}',
                style: TextStyle(color: tone(toNum(e.value)), fontSize: 13, fontWeight: FontWeight.w600),
              ),
          ]),
        );
      },
    );
  }
}

/// Xodim bilan hisob (oylik vedomost bilan bir xil): balans, shu oy hisoblangan / ushlangan / to'langan, shu to'lovdan keyin.
class _EmployeeBalance extends StatelessWidget {
  const _EmployeeBalance({super.key, required this.employee, required this.day, required this.amount, required this.editing});

  final int employee;
  final String day;
  final double amount;
  final bool editing;

  @override
  Widget build(BuildContext context) {
    final hint = Padding(
      padding: const EdgeInsets.fromLTRB(4, 6, 4, 0),
      child: Text(t("Ish haqi to'lovi — oylik vedomostda «To'langan» ustuniga tushadi"), style: TextStyle(color: C.muted, fontSize: 12)),
    );
    if (!(Session.I.can('hr.payroll') || Session.I.can('finance.payments'))) return hint;
    return MemoFuture<dynamic>(
      deps: '$employee|$day',
      load: () => Api.get('/hr/payroll/balance/', query: {'employee': employee, 'date': day}),
      builder: (context, snap) {
        if (snap.hasError) return hint;
        if (!snap.hasData)
          return Padding(padding: const EdgeInsets.fromLTRB(4, 6, 4, 0), child: Text('${t('Balans')}: …', style: TextStyle(color: C.muted, fontSize: 13)));
        final d = snap.data as Map;
        final bal = toNum(d['balance']);
        final after = bal - amount;
        Color tone(double n) => n > 0 ? C.green : (n < 0 ? C.red : C.muted);
        final held = toNum(d['advance']) + toNum(d['deduction']);
        return Container(
          margin: const EdgeInsets.only(top: 8),
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: C.surface2, borderRadius: BorderRadius.circular(12)),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Text('${t('Balans')}: ', style: TextStyle(color: C.muted)),
              Text(money(bal, 'UZS'), style: TextStyle(fontWeight: FontWeight.w800, color: tone(bal), fontFeatures: tabular)),
              const SizedBox(width: 6),
              Flexible(
                  child: Text(bal > 0 ? t('(xodimga qarzimiz)') : (bal < 0 ? t('(ortiqcha berilgan)') : ''), style: TextStyle(color: C.muted, fontSize: 12))),
            ]),
            const SizedBox(height: 4),
            Text(
              [
                '${t('Shu oy')}: ${t('hisoblangan')} ${money(toNum(d['accrued']) + toNum(d['bonus']), 'UZS')}',
                if (held > 0) '${t('ushlangan')} ${money(held, 'UZS')}',
                "${t("to'langan")} ${money(d['paid'], 'UZS')}",
                if (toNum(d['before']) != 0) '${t('oldingi oylardan')} ${money(d['before'], 'UZS')}',
              ].join(' · '),
              style: TextStyle(color: C.muted, fontSize: 12),
            ),
            if (amount > 0 && !editing) ...[
              const SizedBox(height: 4),
              Row(children: [
                Text("${t("Shu to'lovdan keyin")}: ", style: TextStyle(color: C.muted, fontSize: 13)),
                Text(money(after, 'UZS'), style: TextStyle(fontWeight: FontWeight.w700, color: tone(after), fontSize: 13)),
              ]),
            ],
          ]),
        );
      },
    );
  }
}

/// O'chirishni tasdiqlash: nima o'chishi nomi bilan aytiladi, qizil tugma
Future<bool> confirmDelete(BuildContext context, String title, [String? body]) async =>
    await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(title),
        content: body == null ? null : Text(body),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Bekor qilish'))),
          FilledButton(style: FilledButton.styleFrom(backgroundColor: C.red), onPressed: () => Navigator.pop(ctx, true), child: Text(t("O'chirish"))),
        ],
      ),
    ) ==
    true;

/// Hisoblar orasida ko'chirish. Valyutasi boshqa bo'lsa — server sana kursi bilan hisoblaydi (yoki tushgan summa qo'lda yoziladi).
class TransferScreen extends StatefulWidget {
  const TransferScreen({super.key});

  @override
  State<TransferScreen> createState() => _TransferScreenState();
}

class _TransferScreenState extends State<TransferScreen> {
  Account? from;
  Account? to;
  final amount = TextEditingController();
  final toAmount = TextEditingController();
  final note = TextEditingController();
  late String date = isoDate(DateTime.now());
  String? time = _now();
  bool busy = false;
  bool dirty = false;
  bool showErrors = false;
  late Future<List<Account>> accounts = Refs.accounts(fresh: true);

  Future<Account?> _pick(List<Account> list, String title, Account? sel) => pickOne<Account>(context, title: title, selected: sel, items: [
        for (final a in list)
          PickItem(a, a.name,
              sub: [a.isBank ? t('Bank') : t('Kassa'), if (a.branchName != null) a.branchName!].join(' · '),
              trailing: a.balance == null ? curLabel(a.currency) : money(a.balance, a.currency),
              icon: a.isBank ? Icons.account_balance_outlined : Icons.payments_outlined),
      ]);

  String? get missing {
    if (from == null) return t('Qaysi kassadan — tanlang');
    if (to == null) return t('Qaysi kassaga — tanlang');
    if (parseAmount(amount.text) <= 0) return t('Summani kiriting');
    return null;
  }

  Future<void> submit() async {
    setState(() => busy = true);
    final v = parseAmount(amount.text);
    final ta = parseAmount(toAmount.text);
    try {
      await Api.post('/finance/transactions/transfer/', {
        'from_account': from!.id,
        'to_account': to!.id,
        'amount': amountOut(v, from!.currency),
        if (ta > 0 && from!.currency != to!.currency) 'to_amount': amountOut(ta, to!.currency),
        'date': date,
        if (time != null) 'time': time,
        if (note.text.trim().isNotEmpty) 'description': note.text.trim(),
      });
      Refs.changed();
      if (!mounted) return;
      toast(context, t("Ko'chirildi: {s}", {'s': money(v, from!.currency)}));
      dirty = false;
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final v = parseAmount(amount.text);
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(t("Ko'chirish"))),
        body: FutureBuilder<List<Account>>(
          future: accounts,
          builder: (context, snap) {
            if (snap.hasError) {
              return ErrorView(
                  error: snap.error is ApiError ? snap.error as ApiError : ApiError('${snap.error}'),
                  onRetry: () => setState(() => accounts = Refs.accounts(fresh: true)));
            }
            if (!snap.hasData) return const Center(child: CircularProgressIndicator());
            final list = snap.data!;
            if (list.length < 2) return EmptyView(text: t("Ko'chirish uchun kamida ikkita kassa kerak"));
            final other = from != null && to != null && from!.currency != to!.currency;
            final err = showErrors;
            return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
              PickerField(
                label: t('Qaysi kassadan'),
                value: from?.fullName,
                sub: from?.balance == null ? null : t('Qoldiq: {s}', {'s': money(from!.balance, from!.currency)}),
                icon: Icons.north_east_rounded,
                error: err && from == null ? t('Tanlang') : null,
                onTap: () async {
                  final a = await _pick(list, t('Qaysi kassadan'), from);
                  if ((a != null) && mounted)
                    setState(() {
                      from = a;
                      if (to?.id == a.id) to = null;
                      dirty = true;
                    });
                },
              ),
              const SizedBox(height: 14),
              PickerField(
                label: t('Qaysi kassaga'),
                value: to?.fullName,
                sub: to?.balance == null ? null : t('Qoldiq: {s}', {'s': money(to!.balance, to!.currency)}),
                icon: Icons.south_west_rounded,
                error: err && to == null ? t('Tanlang') : null,
                onTap: () async {
                  final a = await _pick(list.where((x) => x.id != from?.id).toList(), t('Qaysi kassaga'), to);
                  if ((a != null) && mounted)
                    setState(() {
                      to = a;
                      dirty = true;
                    });
                },
              ),
              const SizedBox(height: 14),
              AmountField(
                controller: amount,
                currency: from?.currency,
                error: err && v <= 0 ? t('Summani kiriting') : null,
                helper: from?.balance != null && v > from!.balance! ? t("Kassadagi qoldiqdan ko'p") : null,
                onChanged: (_) => setState(() => dirty = true),
              ),
              if (other) ...[
                const SizedBox(height: 14),
                AmountField(
                  controller: toAmount,
                  currency: to!.currency,
                  big: false,
                  label: t('Tushadigan summa (ixtiyoriy)'),
                  helper: t("Bo'sh qolsa — shu sanadagi kurs bo'yicha hisoblanadi"),
                  onChanged: (_) => dirty = true,
                ),
              ],
              const SizedBox(height: 14),
              DateTimeField(
                  date: date,
                  time: time,
                  onChanged: (d, tm) => setState(() {
                        date = d ?? date;
                        time = tm;
                        dirty = true;
                      })),
              const SizedBox(height: 14),
              TextField(controller: note, decoration: InputDecoration(labelText: t('Izoh (ixtiyoriy)')), onChanged: (_) => dirty = true),
            ]);
          },
        ),
        bottomNavigationBar: SubmitBar(
          label: v > 0 && from != null ? t("{s} ko'chirish", {'s': money(v, from!.currency)}) : t("Ko'chirish"),
          busy: busy,
          missing: missing,
          onMissing: () => setState(() => showErrors = true),
          onSubmit: submit,
        ),
      ),
    );
  }
}
