// Buyurtma hujjati — yaratish va tahrirlash (saytdagi OrderForm bilan bir xil qoida):
//  · Mijoz (balansi bilan), sana va vaqt, topshirish muddati (majburiy), ishlab chiqarish kuni, sotuvchi.
//  · Qo'shimcha maydonlar (Sozlamalar → Maydonlar): asosiy, ishlab chiqarish kv (ПВХ, ТЕРМО … — jami m²; ОЙНА kabi
//    "jami kv'ga qo'shilmaydi" maydonlar alohida), shartnoma summasi, boshqalari.
//  · Pozitsiyalar: tovar qidiruv yoki skaner; narx — mijozning narx turidan (yo'q bo'lsa standart), valyutaga bugungi kurs bilan.
//    Shartnoma maydoni bo'lsa — summa va qarz shartnoma summasidan; pozitsiya ham yo'q bo'lsa — summa qo'lda.
//  · Valyuta faqat yangi buyurtmada tanlanadi. Rezerv — omborda band qilish (huquq bo'lsa).
//  · Yangi buyurtmaga fayl (rasm, chizma) — saqlangach yuklanadi.
import 'package:file_picker/file_picker.dart';
import 'package:image_picker/image_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/scanner.dart';
import '../ui/theme.dart';
import '../ui/packs.dart';
import '../ui/widgets.dart';
import 'cash_form.dart' show PartyBalance;
import 'counterparty.dart';

class _Line with PackLine {
  _Line({this.product, required this.name, this.unit = '', double qty = 1, double? price, double disc = 0, this.prices = const {}})
      : qtyC = TextEditingController(text: _n(qty)),
        priceC = TextEditingController(text: price == null ? '' : priceText(price)),
        discC = TextEditingController(text: disc == 0 ? '' : _n(disc));

  final int? product;
  final String name;
  final String unit;
  final Map prices;
  final TextEditingController qtyC, priceC, discC;

  double get qty => parseAmount(qtyC.text);
  double get price => parseAmount(priceC.text);
  double get disc => parseAmount(discC.text);
  double get sum => qty * price * (1 - disc / 100);
}

String _n(double v) => v.toStringAsFixed(4).replaceAll(RegExp(r'\.?0+$'), '').replaceAll('.', ',');

/// Fayl: yuklashga tayyor (yangi buyurtmada saqlangach yuklanadi)
class PendingFile {
  PendingFile(this.name, this.bytes);

  final String name;
  final List<int> bytes;
}

/// Kameradan, galereyadan yoki fayllardan tanlash
Future<List<PendingFile>> pickFiles(BuildContext context) async {
  final src = await pickOne<String>(context, title: t('Fayl biriktirish'), items: [
    PickItem('camera', t('Kameradan rasm'), icon: Icons.photo_camera_outlined),
    PickItem('gallery', t('Galereyadan'), icon: Icons.photo_library_outlined),
    PickItem('file', t('Fayl (PDF, Word, chizma)'), icon: Icons.attach_file),
  ]);
  if (src == null) return [];
  if (src == 'file') {
    final r = await FilePicker.pickFiles(
        type: FileType.custom, allowedExtensions: ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'png', 'jpg', 'jpeg', 'dwg', 'dxf', 'zip']);
    return [for (final f in r) PendingFile(f.name, await f.xFile.readAsBytes())];
  }
  final picker = ImagePicker();
  if (src == 'camera') {
    final x = await picker.pickImage(source: ImageSource.camera, imageQuality: 80, maxWidth: 2400);
    return x == null ? [] : [PendingFile(x.name, await x.readAsBytes())];
  }
  final xs = await picker.pickMultiImage(imageQuality: 80, maxWidth: 2400);
  return [for (final x in xs) PendingFile(x.name, await x.readAsBytes())];
}

class OrderFormScreen extends StatefulWidget {
  const OrderFormScreen({super.key, this.id});

  final int? id; // null — yangi buyurtma

  @override
  State<OrderFormScreen> createState() => _OrderFormScreenState();
}

class _OrderFormScreenState extends State<OrderFormScreen> {
  Map<String, dynamic>? order;
  Map<String, dynamic>? client;
  late String date = isoDate(DateTime.now());
  String? time = '${DateTime.now().hour.toString().padLeft(2, '0')}:${DateTime.now().minute.toString().padLeft(2, '0')}';
  String? planDate;
  String? productionDate;
  int? manager;
  String currency = 'UZS';
  bool reserve = false;
  final note = TextEditingController();
  final amount = TextEditingController();
  final extra = <String, dynamic>{};
  final extraC = <String, TextEditingController>{}; // matn va son maydonlari
  final lines = <_Line>[];
  final files = <PendingFile>[];

  List<Map<String, dynamic>> fields = [], users = [], emps = [], priceTypes = [];
  List<(String, String)> curs = [];
  double rate = 0;
  Rates rates = Rates(); // bugungi kurslar — narxni o'girish (veb bilan bir xil)
  bool ready = false, busy = false, dirty = false, showErrors = false, more = false;
  ApiError? loadError;

  bool get seeMoney => Session.I.can('orders.amount') || order == null;
  bool get canItems => Session.I.can('orders.items', 'edit') && seeMoney;
  bool get sold => order?['is_sold'] == true;
  List<Map<String, dynamic>> get kvFields => fields.where((f) => f['production'] == true).toList();
  List<Map<String, dynamic>> get mainFields => fields.where((f) => f['main'] == true && f['production'] != true).toList();
  List<Map<String, dynamic>> get otherFields => fields.where((f) => f['main'] != true && f['production'] != true).toList();
  bool get hasContract => fields.any((f) => f['is_contract'] == true);
  // "Jami kv'ga qo'shilmaydi" belgili maydon (masalan ОЙНА) jamiga kirmaydi — saytdagi va serverdagi kabi
  double get kvTotal => kvFields
      .where((f) => f['in_total'] != false)
      .fold(0.0, (a, f) => a + parseAmount('${extraC[f['key']]?.text ?? extra[f['key']] ?? ''}'));
  double get linesTotal => lines.fold(0.0, (a, l) => a + l.sum);
  double get contract => fields.where((f) => f['is_contract'] == true).map((f) => parseAmount(extraC[f['key']]?.text ?? '')).firstWhere((x) => x != 0, orElse: () => 0);

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() { loadError = null; ready = false; });
    try {
      final res = await Future.wait([
        Refs.customFields('order'),
        Refs.users(),
        Refs.allEmployees(),
        Refs.priceTypes(),
        Refs.currencies(),
        Refs.meta(),
        Rates.load(),
        if (widget.id != null) Api.get('/orders/${widget.id}/'),
      ]);
      fields = (res[0] as List<Map<String, dynamic>>)..sort((a, b) => toNum(a['position']).compareTo(toNum(b['position'])));
      users = res[1] as List<Map<String, dynamic>>;
      emps = res[2] as List<Map<String, dynamic>>;
      priceTypes = res[3] as List<Map<String, dynamic>>;
      curs = res[4] as List<(String, String)>;
      rate = toNum((res[5] as Map)['usd_rate']);
      rates = res[6] as Rates;
      currency = curs.first.$1;
      if (!seeMoney) fields.removeWhere((f) => f['is_contract'] == true);
      if (widget.id != null) {
        final o = (res[7] as Map).cast<String, dynamic>();
        order = o;
        client = {'id': o['client'], 'name': o['client_name']};
        date = '${o['date']}';
        time = (o['time'] as String?)?.substring(0, 5);
        planDate = o['plan_date'] as String?;
        productionDate = o['production_date'] as String?;
        manager = o['manager'] as int?;
        currency = '${o['currency'] ?? currency}';
        reserve = o['reserve'] == true;
        note.text = '${o['note'] ?? ''}';
        if (toNum(o['amount']) != 0) amount.text = amountText(toNum(o['amount']), currency);
        extra.addAll(((o['extra'] as Map?) ?? {}).cast<String, dynamic>());
        for (final it in (o['items'] as List? ?? [])) {
          final pk = it['pack'] != null; // upakovkada: miqdor/narx upakovkada ko'rsatiladi
          lines.add(_Line(product: it['product'] as int?, name: '${it['name'] ?? ''}', unit: '${it['unit'] ?? ''}',
              qty: toNum(pk ? it['pack_qty'] : it['qty']), price: toNum(pk ? it['pack_price'] : it['price']), disc: toNum(it['discount_pct']))
            ..packFromItem(it as Map));
        }
      }
      for (final f in fields) {
        if (f['type'] == 'text' || f['type'] == 'number') {
          final v = extra[f['key']];
          extraC[f['key'] as String] = TextEditingController(text: v == null ? '' : (f['type'] == 'number' ? _n(toNum(v)) : '$v'));
        }
      }
      if (mounted) setState(() => ready = true);
    } on ApiError catch (e) {
      if (mounted) setState(() => loadError = e);
    }
  }

  /// Mijozning narx turi (valyutasi mos) → standart → shu valyutadagi birinchi → istalgani
  Map<String, dynamic>? get priceType {
    final own = client?['price_type'];
    return priceTypes.where((p) => p['id'] == own && p['currency'] == currency).firstOrNull ??
        priceTypes.where((p) => p['is_default'] == true && p['currency'] == currency).firstOrNull ??
        priceTypes.where((p) => p['currency'] == currency).firstOrNull ??
        priceTypes.where((p) => p['id'] == own).firstOrNull ??
        priceTypes.where((p) => p['is_default'] == true).firstOrNull ??
        priceTypes.firstOrNull;
  }

  /// Narx turidagi narx (asosiy birlik uchun) qatorga asl narx sifatida — buyurtma valyutasiga kurs bilan
  void _applyPt(_Line l) {
    final pt = priceType;
    final v = pt == null ? null : l.prices['${pt['id']}'];
    if (v == null) return;
    l.applySrc(l.priceC, toNum(v), '${pt!['currency'] ?? 'UZS'}', currency, rates);
  }

  void _addProduct(Map<String, dynamic>? p) {
    if (p == null) return;
    final id = p['id'] as int;
    final same = lines.where((l) => l.product == id && l.pack == p['_pack']).firstOrNull;
    setState(() {
      dirty = true;
      if (same != null) {
        same.qtyC.text = _n(same.qty + 1);
      } else {
        final prices = (p['prices'] as Map?) ?? {};
        final l = _Line(product: id, name: '${p['name']}', unit: t('${p['unit_display'] ?? ''}'), prices: prices)..packsFrom(p);
        _applyPt(l);
        lines.add(l);
      }
    });
  }

  Future<void> _scan() async {
    final code = await scanCode(context, title: t("Tovar qo'shish"));
    if (code == null || !mounted) return;
    final p = await findProduct(context, code);
    if (p != null) {
      _addProduct(p);
      if (mounted) toast(context, t("{n} qo'shildi", {'n': p['name']}));
    }
  }

  String? get missing {
    if (client == null) return t('Mijozni tanlang');
    if (planDate == null) return t('Topshirish muddatini tanlang');
    for (final f in fields.where((f) => f['required'] == true)) {
      if (_valueOf(f) == null) return t('«{f}» maydonini to\'ldiring', {'f': f['name']});
    }
    if (lines.any((l) => l.qty <= 0)) return t("Miqdor noldan katta bo'lishi kerak");
    return null;
  }

  dynamic _valueOf(Map f) {
    final k = f['key'] as String;
    switch (f['type']) {
      case 'text':
        final v = extraC[k]?.text.trim() ?? '';
        return v.isEmpty ? null : v;
      case 'number':
        final v = extraC[k]?.text.trim() ?? '';
        return v.isEmpty ? null : parseAmount(v);
      case 'bool':
        return extra[k] == true ? true : (f['required'] == true ? null : false);
      case 'employees':
        final l = (extra[k] as List?) ?? [];
        return l.isEmpty ? null : l;
      default:
        final v = extra[k];
        return v == null || '$v'.isEmpty ? null : v;
    }
  }

  Future<void> save() async {
    setState(() => busy = true);
    final ex = <String, dynamic>{...extra};
    for (final f in fields) {
      final v = _valueOf(f);
      if (v == null) {
        ex.remove(f['key']);
      } else {
        ex[f['key'] as String] = f['type'] == 'number' ? (v as double).toString() : v;
      }
    }
    final items = [
      for (final l in lines)
        {'product': l.product, 'name': l.name, 'qty': l.qty, 'price': l.price, 'discount_pct': l.disc, if (l.product != null) ...l.packJson(l.qty, l.price)},
    ];
    final body = <String, dynamic>{
      'date': date,
      if (time != null) 'time': time,
      'client': client!['id'],
      'plan_date': planDate,
      'production_date': productionDate,
      'manager': manager,
      'currency': currency,
      'note': note.text.trim(),
      'extra': ex,
      if (canItems) 'items': items,
      if (seeMoney && items.isEmpty && !hasContract) 'amount': amountOut(parseAmount(amount.text), currency),
      if (kvFields.isEmpty && order == null) 'volume': '0',
      if (order == null && Session.I.can('orders.reserve', 'edit')) 'reserve': reserve,
    };
    try {
      final o = (order == null ? await Api.post('/orders/', body) : await Api.patch('/orders/${order!['id']}/', body)) as Map;
      // rezerv — alohida amal (tahrirlashda)
      if (order != null && Session.I.can('orders.reserve', 'edit') && (order!['reserve'] == true) != reserve) {
        await Api.post('/orders/${o['id']}/reserve/', {'reserve': reserve});
      }
      var failed = 0;
      for (final f in files) {
        try {
          await Api.upload('/orders/${o['id']}/files/', f.bytes, f.name);
        } on ApiError {
          failed++;
        }
      }
      if (!mounted) return;
      toast(context, failed > 0 ? t('Saqlandi, lekin {n} ta fayl yuklanmadi', {'n': failed}) : t('Buyurtma №{n} saqlandi', {'n': o['number']}),
          error: failed > 0);
      dirty = false;
      Navigator.pop(context, o['id']);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final title = order == null ? t('Yangi buyurtma') : t('Buyurtma №{n}', {'n': order!['number']});
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(title), actions: [
          if (ready && canItems) IconButton(tooltip: t('Skaner'), onPressed: _scan, icon: const Icon(Icons.qr_code_scanner)),
        ]),
        body: loadError != null
            ? ErrorView(error: loadError!, onRetry: _load)
            : !ready
                ? const Center(child: CircularProgressIndicator())
                : _form(),
        bottomNavigationBar: !ready
            ? null
            : SubmitBar(
                label: order == null ? t('Buyurtma yaratish') : t('Saqlash'),
                busy: busy,
                missing: missing,
                onMissing: () => setState(() => showErrors = true),
                onSubmit: save,
              ),
      ),
    );
  }

  void _touch(VoidCallback f) => setState(() { f(); dirty = true; });

  Widget _form() {
    final err = showErrors;
    final total = hasContract ? contract : (lines.isNotEmpty ? linesTotal : parseAmount(amount.text));
    return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
      PickerField(
        label: t('Mijoz'),
        value: client?['name'] as String?,
        icon: Icons.person_outline,
        placeholder: t('Mijozni tanlang'),
        error: err && client == null ? t('Mijozni tanlang') : null,
        onTap: () async {
          final c = await pickCounterparty(context, role: 'client');
          if (c != null) {
            _touch(() => client = c);
            // narx turi o'zgargan bo'lishi mumkin — qo'lda yozilmagan narxlar qayta olinadi
            setState(() {
              for (final l in lines.where((l) => l.prices.isNotEmpty)) {
                _applyPt(l);
              }
            });
          }
        },
      ),
      if (client != null && Session.I.can('counterparties.balance')) PartyBalance(key: ValueKey('cp-${client!['id']}'), counterparty: client!['id'] as int, currency: currency),
      const SizedBox(height: 14),
      DateTimeField(label: t('Sana'), date: date, time: time, onChanged: (d, tm) => _touch(() { date = d ?? date; time = tm; })),
      const SizedBox(height: 14),
      Row(children: [
        Expanded(
          child: DateTimeField(
            label: t('Topshirish muddati'),
            date: planDate,
            time: null,
            withTime: false,
            hint: t('Tanlang'),
            onChanged: (d, _) => _touch(() => planDate = d),
          ),
        ),
        const SizedBox(width: 10),
        Expanded(
          child: DateTimeField(
            label: t('Ishlab chiqarish kuni'),
            date: productionDate,
            time: null,
            withTime: false,
            clearable: true,
            onChanged: (d, _) => _touch(() => productionDate = d),
          ),
        ),
      ]),
      if (err && planDate == null) Padding(padding: const EdgeInsets.fromLTRB(12, 4, 0, 0), child: Text(t('Topshirish muddatini tanlang'), style: TextStyle(color: C.red, fontSize: 12))),
      const SizedBox(height: 14),
      PickerField(
        label: t('Sotuvchi'),
        value: users.where((u) => u['id'] == manager).firstOrNull?['full_name'] as String?,
        placeholder: t('— men —'),
        icon: Icons.badge_outlined,
        onTap: () async {
          final id = await pickOne<int>(context, title: t('Sotuvchi'), selected: manager, items: [for (final u in users) PickItem(u['id'] as int, '${u['full_name']}')]);
          if (id != null) _touch(() => manager = id);
        },
        onClear: manager == null ? null : () => _touch(() => manager = null),
      ),
      if (seeMoney && curs.length > 1) ...[
        const SizedBox(height: 14),
        Row(children: [
          Text(t('Valyuta'), style: TextStyle(color: C.muted)),
          const Spacer(),
          SegmentedButton<String>(
            segments: [for (final (c, l) in curs) ButtonSegment(value: c, label: SegText(l))],
            selected: {currency},
            showSelectedIcon: false,
            onSelectionChanged: order != null
                ? null
                : (x) {
                    // narxlar asl narxdan yangi valyutaga o'giriladi (qaytilsa asl narx aynan tiklanadi)
                    final to = x.first;
                    if (lines.any((l) => !l.canMove(l.priceC, currency, to, rates))) {
                      toast(context, t("{c} kursi kiritilmagan — narx o'girilmadi", {'c': curLabel(to)}), error: true);
                      return;
                    }
                    _touch(() {
                      for (final l in lines) {
                        l.moveCurrency(l.priceC, currency, to, rates);
                      }
                      currency = to;
                    });
                  },
          ),
        ]),
      ],
      for (final f in mainFields) ...[const SizedBox(height: 14), _field(f)],
      if (kvFields.isNotEmpty) ...[
        SectionTitle(t('Ishlab chiqarish hajmi'), trailing: Text(t('Jami: {n} m²', {'n': qty(kvTotal)}), style: const TextStyle(fontWeight: FontWeight.w700))),
        Wrap(spacing: 10, runSpacing: 10, children: [
          for (final f in kvFields)
            SizedBox(
              width: (MediaQuery.of(context).size.width - 42) / 2,
              child: TextField(
                controller: extraC[f['key']] ??= TextEditingController(),
                keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular),
                decoration: InputDecoration(
                    labelText: '${f['name']}, m²',
                    helperText: f['in_total'] == false ? t('alohida, jamiga kirmaydi') : null,
                    isDense: true,
                    errorText: err && f['required'] == true && _valueOf(f) == null ? t('Kerak') : null),
                onChanged: (_) => setState(() => dirty = true),
              ),
            ),
        ]),
      ],
      if (otherFields.isNotEmpty) ...[
        const SizedBox(height: 8),
        TextButton.icon(
          onPressed: () => setState(() => more = !more),
          icon: Icon(more ? Icons.expand_less : Icons.expand_more),
          label: Text(t('Boshqa maydonlar ({n})', {'n': otherFields.length})),
        ),
        if (more) for (final f in otherFields) ...[_field(f), const SizedBox(height: 14)],
      ],
      if (canItems) ...[
        SectionTitle(t('Pozitsiyalar · {n}', {'n': lines.length}),
            trailing: priceType == null ? null : Text('${priceType!['name']}', style: TextStyle(color: C.muted, fontSize: 12))),
        for (final (i, l) in lines.indexed) _lineCard(i, l),
        Row(children: [
          Expanded(child: OutlinedButton.icon(onPressed: () async => _addProduct(await pickProduct(context)), icon: const Icon(Icons.add), label: Text(t("Tovar qo'shish")))),
          const SizedBox(width: 8),
          OutlinedButton(style: OutlinedButton.styleFrom(minimumSize: const Size(56, 48)), onPressed: _scan, child: const Icon(Icons.qr_code_scanner)),
        ]),
      ],
      if (seeMoney && !hasContract && lines.isEmpty) ...[
        const SizedBox(height: 14),
        AmountField(controller: amount, currency: currency, big: false, label: t('Summa (pozitsiyasiz)'), onChanged: (_) => setState(() => dirty = true)),
        if (sold) Padding(padding: const EdgeInsets.only(top: 4), child: Text(t("Buyurtma sotilgan — summa o'zgarmaydi"), style: TextStyle(color: C.muted, fontSize: 12))),
      ],
      if (seeMoney) ...[
        const SizedBox(height: 12),
        Card(
          color: C.surface2,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Row(children: [
              Expanded(child: Text(hasContract ? t('Jami (shartnoma summasi)') : t('Jami'), style: const TextStyle(fontWeight: FontWeight.w700))),
              Text(money(total, currency), style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w800, fontFeatures: tabular)),
            ]),
          ),
        ),
        if (hasContract && contract == 0)
          Padding(padding: const EdgeInsets.only(top: 4), child: Text(t('Shartnoma summasi kiritilmagan — summa va qarz 0'), style: TextStyle(color: C.amber, fontSize: 12))),
      ],
      if (Session.I.can('orders.reserve', 'edit') && !['delivered', 'cancelled'].contains(order?['status'])) ...[
        const SizedBox(height: 8),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          value: reserve,
          title: Text(t('Rezerv')),
          subtitle: Text(t('Pozitsiyalardagi tovarlar va smeta materiallari shu buyurtma uchun omborda band qilinadi'), style: const TextStyle(fontSize: 12)),
          onChanged: (v) => _touch(() => reserve = v),
        ),
      ],
      if (order == null && Session.I.can('orders.files', 'create')) ...[
        SectionTitle(t('Fayllar'), trailing: TextButton.icon(
          onPressed: () async {
            final add = await pickFiles(context);
            if (add.isNotEmpty) _touch(() => files.addAll(add));
          },
          icon: const Icon(Icons.attach_file, size: 18),
          label: Text(t('Biriktirish')),
        )),
        for (final (i, f) in files.indexed)
          ListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: const Icon(Icons.insert_drive_file_outlined),
            title: Text(f.name, maxLines: 1, overflow: TextOverflow.ellipsis),
            subtitle: Text('${(f.bytes.length / 1024).round()} KB'),
            trailing: IconButton(icon: const Icon(Icons.close), onPressed: () => setState(() => files.removeAt(i))),
          ),
        if (files.isEmpty) Text(t('Fayllar buyurtma saqlanganda biriktiriladi (chizma, rasm, PDF)'), style: TextStyle(color: C.muted, fontSize: 12)),
      ],
      const SizedBox(height: 14),
      TextField(controller: note, minLines: 1, maxLines: 4, decoration: InputDecoration(labelText: t('Izoh')), onChanged: (_) => dirty = true),
    ]);
  }

  Widget _field(Map<String, dynamic> f) {
    final k = f['key'] as String;
    final err = showErrors && f['required'] == true && _valueOf(f) == null ? t('Kerak') : null;
    final label = '${f['name']}${f['required'] == true ? ' *' : ''}';
    switch (f['type']) {
      case 'number':
        if (f['is_contract'] == true) {
          return AmountField(
            controller: extraC[k] ??= TextEditingController(),
            currency: currency,
            big: false,
            label: label,
            error: err,
            helper: sold ? t("Buyurtma sotilgan — summa o'zgarmaydi") : null,
            onChanged: (_) => setState(() => dirty = true),
          );
        }
        return TextField(
          controller: extraC[k] ??= TextEditingController(),
          keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
          decoration: InputDecoration(labelText: label, errorText: err),
          onChanged: (_) => setState(() => dirty = true),
        );
      case 'date':
        return DateTimeField(label: label, date: extra[k] as String?, time: null, withTime: false, clearable: true, onChanged: (d, _) => _touch(() => extra[k] = d));
      case 'bool':
        return SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(label), value: extra[k] == true, onChanged: (v) => _touch(() => extra[k] = v));
      case 'select':
        return PickerField(
          label: label,
          value: extra[k] as String?,
          error: err,
          onTap: () async {
            final v = await pickOne<String>(context, title: '${f['name']}', selected: extra[k] as String?, items: [for (final o in (f['options'] as List? ?? [])) PickItem('$o', '$o')]);
            if (v != null) _touch(() => extra[k] = v);
          },
          onClear: extra[k] == null ? null : () => _touch(() => extra.remove(k)),
        );
      case 'user':
        final id = int.tryParse('${extra[k] ?? ''}');
        return PickerField(
          label: label,
          value: users.where((u) => u['id'] == id).firstOrNull?['full_name'] as String?,
          error: err,
          onTap: () async {
            final v = await pickOne<int>(context, title: '${f['name']}', selected: id, items: [for (final u in users) PickItem(u['id'] as int, '${u['full_name']}')]);
            if (v != null) _touch(() => extra[k] = v);
          },
          onClear: id == null ? null : () => _touch(() => extra.remove(k)),
        );
      case 'employees':
        final ids = [for (final x in (extra[k] as List? ?? [])) int.tryParse('$x')].whereType<int>().toList();
        return PickerField(
          label: label,
          value: ids.isEmpty ? null : ids.map((id) => emps.where((e) => e['id'] == id).firstOrNull?['full_name'] ?? '…').join(', '),
          placeholder: t('Xodimlarni tanlang'),
          error: err,
          onTap: () async {
            final v = await _pickMany(context, '${f['name']}', ids);
            if (v != null) _touch(() => extra[k] = v);
          },
        );
      default:
        return TextField(controller: extraC[k] ??= TextEditingController(), decoration: InputDecoration(labelText: label, errorText: err), onChanged: (_) => dirty = true);
    }
  }

  Future<List<int>?> _pickMany(BuildContext context, String title, List<int> selected) {
    final picked = {...selected};
    return showModalBottomSheet<List<int>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => SizedBox(
          height: MediaQuery.of(ctx).size.height * .8,
          child: Column(children: [
            Padding(padding: const EdgeInsets.fromLTRB(20, 0, 20, 8), child: Align(alignment: Alignment.centerLeft, child: Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)))),
            Expanded(
              child: ListView(children: [
                for (final e in emps.where((e) => e['active'] != false || picked.contains(e['id'])))
                  CheckboxListTile(
                    value: picked.contains(e['id']),
                    title: Text('${e['full_name']}'),
                    subtitle: '${e['position'] ?? ''}'.isEmpty ? null : Text('${e['position']}'),
                    onChanged: (v) => set(() => v == true ? picked.add(e['id'] as int) : picked.remove(e['id'])),
                  ),
              ]),
            ),
            SafeArea(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                child: FilledButton(onPressed: () => Navigator.pop(ctx, picked.toList()), child: Text(t('Tanlash · {n}', {'n': picked.length}))),
              ),
            ),
          ]),
        ),
      ),
    );
  }

  Widget _lineCard(int i, _Line l) => Padding(
        key: ObjectKey(l),
        padding: const EdgeInsets.only(bottom: 8),
        child: Card(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(14, 8, 6, 10),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Expanded(child: Text(l.name, style: const TextStyle(fontWeight: FontWeight.w700))),
                IconButton(
                  tooltip: t("O'chirish"),
                  visualDensity: VisualDensity.compact,
                  onPressed: () => _touch(() => lines.removeAt(i)),
                  icon: Icon(Icons.close, size: 20, color: C.muted),
                ),
              ]),
              Row(children: [
                SizedBox(
                  width: 96,
                  child: TextField(
                    controller: l.qtyC,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                    style: const TextStyle(fontWeight: FontWeight.w700, fontFeatures: tabular),
                    decoration: InputDecoration(labelText: t('Miqdor'), suffixText: l.unitOf(l.unit), isDense: true),
                    onChanged: (_) => setState(() => dirty = true),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: l.priceC,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                    style: const TextStyle(fontFeatures: tabular),
                    decoration: InputDecoration(labelText: t('Narx, {c}', {'c': curLabel(currency)}), isDense: true),
                    onChanged: (_) => setState(() { dirty = true; l.manualPrice(); }),
                  ),
                ),
                const SizedBox(width: 8),
                SizedBox(
                  width: 92,
                  child: TextField(
                    controller: l.discC,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
                    decoration: InputDecoration(labelText: t('Chegirma'), suffixText: '%', isDense: true),
                    onChanged: (_) => setState(() => dirty = true),
                  ),
                ),
                const SizedBox(width: 8),
              ]),
              PackButton(line: l, baseUnit: l.unit, priceC: l.priceC, onChanged: () => setState(() => dirty = true)),
              if (l.sum > 0)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text(money(l.sum, currency), style: TextStyle(color: C.muted, fontSize: 12, fontFeatures: tabular)),
                ),
            ]),
          ),
        ),
      );
}
