// Kompaniya va sozlamalar: rekvizitlar, umumiy sozlamalar, rollar va huquqlar (saytdagi daraxt bilan bir xil), tarifni almashtirish.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import '../ui/crud.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

// ================================================================ Kompaniya rekvizitlari
class CompanyInfoScreen extends StatefulWidget {
  const CompanyInfoScreen({super.key});

  @override
  State<CompanyInfoScreen> createState() => _CompanyInfoScreenState();
}

const _companyFields = [
  ('name', 'Nomi'), ('legal_name', 'Yuridik nomi'), ('inn', 'INN'), ('oked', 'OKED'), ('vat_code', "QQS kodi"), ('director', 'Direktor'),
  ('accountant', 'Bosh hisobchi'), ('address', 'Manzil'), ('phone', 'Telefon'), ('email', 'Email'), ('website', 'Sayt'),
  ('bank_name', 'Bank'), ('bank_mfo', 'MFO'), ('bank_account', 'Hisob raqami'),
];

class _CompanyInfoScreenState extends State<CompanyInfoScreen> {
  final ctl = {for (final (k, _) in _companyFields) k: TextEditingController()};
  bool ready = false, busy = false, dirty = false;

  bool get canEdit => Session.I.can('company.info', 'edit') && !Session.I.readOnly;

  @override
  void initState() {
    super.initState();
    Api.get('/core/company/').then((r) {
      if (!mounted) return;
      for (final (k, _) in _companyFields) {
        ctl[k]!.text = '${(r as Map)[k] ?? ''}';
      }
      setState(() => ready = true);
    });
  }

  Future<void> save() async {
    setState(() => busy = true);
    try {
      await Api.patch('/core/company/', {for (final (k, _) in _companyFields) k: ctl[k]!.text.trim()});
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      setState(() => dirty = false);
      Session.I.reloadMe();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        body: !ready
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                for (final (k, l) in _companyFields)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: TextField(controller: ctl[k], enabled: canEdit, decoration: InputDecoration(labelText: t(l)), onChanged: (_) => setState(() => dirty = true)),
                  ),
                Text(t("Logotip — saytda (Kompaniya → Ma'lumotlar)."), style: TextStyle(color: C.muted, fontSize: 12)),
              ]),
        bottomNavigationBar: ready && canEdit && dirty ? SubmitBar(label: t('Saqlash'), busy: busy, onSubmit: save) : null,
      );
}

// ================================================================ Umumiy sozlamalar
class GeneralSettingsScreen extends StatefulWidget {
  const GeneralSettingsScreen({super.key});

  @override
  State<GeneralSettingsScreen> createState() => _GeneralSettingsScreenState();
}

class _GeneralSettingsScreenState extends State<GeneralSettingsScreen> {
  Map<String, dynamic> v = {};
  final nums = <String, TextEditingController>{};
  bool ready = false, busy = false, dirty = false;

  static const numbers = [
    ('order_number_start', 'Buyurtma raqami qaysi sondan', 'int'),
    ('sale_number_start', 'Sotuv raqami qaysi sondan', 'int'),
    ('daily_capacity', "Kunlik ishlab chiqarish sig'imi, m²", 'dec'),
    ('defect_norm_pct', 'Brak me\'yori, %', 'dec'),
    ('stock_near_min_ratio', 'Minimal qoldiqqa yaqin koeffitsiyenti', 'dec'),
    ('kanban_delivered_days', 'Ustunlarda topshirilganlar necha kun turadi', 'int'),
  ];

  bool get canEdit => Session.I.can('settings.general', 'edit') && !Session.I.readOnly;

  @override
  void initState() {
    super.initState();
    Api.get('/core/settings/').then((r) {
      if (!mounted) return;
      v = (r as Map).cast<String, dynamic>();
      for (final (k, _, _) in numbers) {
        nums[k] = TextEditingController(text: '${v[k] ?? ''}'.replaceAll(RegExp(r'\.0+$'), ''));
      }
      setState(() => ready = true);
    });
  }

  Future<void> save() async {
    setState(() => busy = true);
    final body = <String, dynamic>{
      'default_currency': v['default_currency'],
      'allow_negative_stock': v['allow_negative_stock'] == true,
      'production_without_stock': v['production_without_stock'] == true,
      if (Session.I.me?['is_owner'] == true) 'production_price_source': v['production_price_source'],
      for (final (k, _, type) in numbers) k: type == 'int' ? int.tryParse(nums[k]!.text.trim()) ?? 0 : parseAmount(nums[k]!.text).toString(),
    };
    try {
      await Api.patch('/core/settings/', body);
      Refs.clear();
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      setState(() => dirty = false);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _set(String k, dynamic x) => setState(() { v[k] = x; dirty = true; });

  @override
  Widget build(BuildContext context) => Scaffold(
        body: !ready
            ? const Center(child: CircularProgressIndicator())
            : ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
                FutureBuilder<List<(String, String)>>(
                  future: Refs.currencies(),
                  builder: (context, snap) => PickerField(
                    label: t('Asosiy valyuta'),
                    value: '${v['default_currency'] ?? 'UZS'}',
                    onTap: !canEdit || !snap.hasData
                        ? null
                        : () async {
                            final x = await pickOne<String>(context, title: t('Asosiy valyuta'), selected: v['default_currency'] as String?, items: [for (final (c, l) in snap.data!) PickItem(c, '$l ($c)')]);
                            if (x != null) _set('default_currency', x);
                          },
                  ),
                ),
                const SizedBox(height: 12),
                for (final (k, l, type) in numbers)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 12),
                    child: TextField(
                      controller: nums[k],
                      enabled: canEdit,
                      keyboardType: TextInputType.numberWithOptions(decimal: type == 'dec'),
                      decoration: InputDecoration(labelText: t(l)),
                      onChanged: (_) => setState(() => dirty = true),
                    ),
                  ),
                SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(t("Omborda yo'q tovarni sotishga ruxsat (minus qoldiq)")), value: v['allow_negative_stock'] == true,
                    onChanged: canEdit ? (x) => _set('allow_negative_stock', x) : null),
                SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(t('Material yetmasa ham ishlab chiqarishni boshlash')), value: v['production_without_stock'] == true,
                    onChanged: canEdit ? (x) => _set('production_without_stock', x) : null),
                if (Session.I.me?['is_owner'] == true) ...[
                  const SizedBox(height: 8),
                  Text(t('Ishlab chiqarish materiali qaysi narxda hisoblanadi'), style: TextStyle(color: C.muted)),
                  const SizedBox(height: 6),
                  SegmentedButton<String>(
                    segments: [ButtonSegment(value: 'cost', label: Text(t('Tannarx'))), ButtonSegment(value: 'sale', label: Text(t('Sotuv narxi')))],
                    selected: {'${v['production_price_source'] ?? 'cost'}'},
                    showSelectedIcon: false,
                    onSelectionChanged: (x) => _set('production_price_source', x.first),
                  ),
                ],
              ]),
        bottomNavigationBar: ready && canEdit && dirty ? SubmitBar(label: t('Saqlash'), busy: busy, onSubmit: save) : null,
      );
}

// ================================================================ Rollar va huquqlar
class RolesScreen extends StatefulWidget {
  const RolesScreen({super.key});

  @override
  State<RolesScreen> createState() => _RolesScreenState();
}

class _RolesScreenState extends State<RolesScreen> {
  int stamp = 0;

  Future<void> open([Map<String, dynamic>? role]) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => RoleEditorScreen(role: role)));
    if (ok == true) {
      clearRefCache();
      setState(() => stamp++);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        floatingActionButton: Session.I.isAdmin && !Session.I.readOnly
            ? FloatingActionButton.extended(onPressed: () => open(), icon: const Icon(Icons.add), label: Text(t('Rol')))
            : null,
        body: Loader<dynamic>(
          key: ValueKey(stamp),
          load: () => Api.get('/auth/roles/'),
          builder: (context, d, reload) {
            final rows = asRows(d);
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
              for (final r in rows)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      onTap: Session.I.isAdmin ? () => open(r) : null,
                      title: Text('${r['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: Text([if ('${r['description'] ?? ''}'.isNotEmpty) '${r['description']}', t('{n} ta foydalanuvchi', {'n': r['users_count'] ?? 0})].join(' · '),
                          maxLines: 2, overflow: TextOverflow.ellipsis),
                      trailing: r['is_system'] == true ? Pill(t('tizim'), color: C.muted) : const Icon(Icons.chevron_right),
                    ),
                  ),
                ),
            ]);
          },
        ),
      );
}

class RoleEditorScreen extends StatefulWidget {
  const RoleEditorScreen({super.key, this.role});

  final Map<String, dynamic>? role;

  @override
  State<RoleEditorScreen> createState() => _RoleEditorScreenState();
}

class _RoleEditorScreenState extends State<RoleEditorScreen> {
  late final name = TextEditingController(text: '${widget.role?['name'] ?? ''}');
  late final desc = TextEditingController(text: '${widget.role?['description'] ?? ''}');
  late final Map<String, Map<String, dynamic>> perms = {
    for (final e in ((widget.role?['permissions'] as Map?) ?? {}).entries) '${e.key}': Map<String, dynamic>.from(e.value as Map),
  };
  List<Map> menu = [];
  bool ready = false, busy = false, dirty = false;

  @override
  void initState() {
    super.initState();
    Api.get('/auth/modules/').then((r) {
      if (mounted) setState(() { menu = (((r as Map)['menu'] as List?) ?? []).cast<Map>(); ready = true; });
    });
  }

  bool _on(String key, String act) => perms[key]?[act] == true;

  void _toggle(String key, String act, bool x) => setState(() {
        final p = perms.putIfAbsent(key, () => {'scope': 'all'});
        p[act] = x;
        if (act == 'view' && !x) {
          for (final a in ['create', 'edit', 'delete', 'post', 'import', 'export']) {
            p[a] = false;
          }
        }
        if (act != 'view' && x) p['view'] = true;
        dirty = true;
      });

  Future<void> save() async {
    setState(() => busy = true);
    final body = {'name': name.text.trim(), 'description': desc.text.trim(), 'permissions': perms};
    try {
      widget.role == null ? await Api.post('/auth/roles/', body) : await Api.patch('/auth/roles/${widget.role!['id']}/', body);
      if (!mounted) return;
      toast(context, t('Saqlandi'));
      dirty = false;
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Widget _page(Map p, {int depth = 0}) {
    final key = '${p['key']}';
    final acts = ((p['acts'] as List?) ?? []).cast<Map>();
    final scopes = ((p['scopes'] as List?) ?? []).cast<Map>();
    final parts = ((p['parts'] as List?) ?? []).cast<Map>();
    final viewOn = _on(key, 'view') || !acts.any((a) => a['key'] == 'view');
    return Padding(
      padding: EdgeInsets.only(left: depth * 14.0, bottom: 6),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Text(t('${p['label']}'), style: TextStyle(fontWeight: depth == 0 ? FontWeight.w700 : FontWeight.w500))),
          if (p['profit'] == true) Pill(t('foyda'), color: C.amber),
        ]),
        Wrap(spacing: 6, runSpacing: 4, children: [
          for (final a in acts)
            FilterChip(
              label: Text(t('${a['label']}'), style: const TextStyle(fontSize: 12)),
              visualDensity: VisualDensity.compact,
              selected: _on(key, '${a['key']}'),
              onSelected: (x) => _toggle(key, '${a['key']}', x),
            ),
        ]),
        if (scopes.isNotEmpty && viewOn)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: DropdownButton<String>(
              isDense: true,
              value: scopes.any((s) => s['key'] == perms[key]?['scope']) ? '${perms[key]?['scope']}' : '${scopes.first['key']}',
              items: [for (final s in scopes) DropdownMenuItem(value: '${s['key']}', child: Text(t('${s['label']}'), style: const TextStyle(fontSize: 13)))],
              onChanged: (x) => setState(() { perms.putIfAbsent(key, () => {})['scope'] = x; dirty = true; }),
            ),
          ),
        if (viewOn) for (final c in parts) _page(c, depth: depth + 1),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) => FormGuard(
        dirty: dirty && !busy,
        child: Scaffold(
          appBar: AppBar(title: Text(widget.role == null ? t('Yangi rol') : '${widget.role!['name']}')),
          body: !ready
              ? const Center(child: CircularProgressIndicator())
              : ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
                  TextField(controller: name, decoration: InputDecoration(labelText: '${t('Nomi')} *'), onChanged: (_) => setState(() => dirty = true)),
                  const SizedBox(height: 12),
                  TextField(controller: desc, decoration: InputDecoration(labelText: t('Izoh')), onChanged: (_) => dirty = true),
                  const SizedBox(height: 6),
                  Text(t("Bo'lim yopiq bo'lsa (Ko'rish belgilanmagan) — menyuda ko'rinmaydi. Foyda belgili qismlar faqat ishonchli rollarga."), style: TextStyle(color: C.muted, fontSize: 12)),
                  for (final g in menu) ...[
                    SectionTitle(t('${g['title']}')),
                    for (final sec in ((g['sections'] as List?) ?? []).cast<Map>())
                      Card(
                        margin: const EdgeInsets.only(bottom: 8),
                        child: ExpansionTile(
                          title: Text(t('${sec['title']}'), style: const TextStyle(fontWeight: FontWeight.w600)),
                          childrenPadding: const EdgeInsets.fromLTRB(14, 0, 14, 10),
                          expandedCrossAxisAlignment: CrossAxisAlignment.start,
                          children: [for (final p in ((sec['pages'] as List?) ?? []).cast<Map>()) _page(p)],
                        ),
                      ),
                  ],
                ]),
          bottomNavigationBar: ready ? SubmitBar(label: t('Saqlash'), busy: busy, missing: name.text.trim().isEmpty ? t('Nomini kiriting') : null, onSubmit: save) : null,
        ),
      );
}

// ================================================================ Tarifni almashtirish
class PlanChangeScreen extends StatefulWidget {
  const PlanChangeScreen({super.key, required this.current});

  final Map<String, dynamic> current; // /billing/ javobi

  @override
  State<PlanChangeScreen> createState() => _PlanChangeScreenState();
}

class _PlanChangeScreenState extends State<PlanChangeScreen> {
  late int? plan = (widget.current['plan'] as Map?)?['id'] as int?;
  late int extra = toNum(widget.current['extra_users']).round();
  bool busy = false;

  Future<void> save() async {
    setState(() => busy = true);
    try {
      final r = await Api.post('/billing/plan/', {'plan': plan, 'extra_users': extra, 'months': 1}) as Map;
      if (!mounted) return;
      final applied = r['applied'];
      toast(context, applied == 'payment'
          ? t("Balans yetmaydi — hisob-faktura yozildi, to'lov tushishi bilan tarif o'zgaradi")
          : (applied == 'next_month' ? t("Tarif keyingi oyning 1-kunidan o'zgaradi") : t("Tarif o'zgardi")));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(t('Tarifni almashtirish'))),
        body: Loader<dynamic>(
          load: () => Api.get('/core/public/plans/'),
          builder: (context, d, reload) {
            final plans = asRows(d);
            final sel = plans.where((p) => p['id'] == plan).firstOrNull;
            final fee = sel == null ? 0 : toNum(sel['base_price']) + extra * toNum(sel['extra_user_price']);
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              for (final p in plans)
                Padding(
                  padding: const EdgeInsets.only(bottom: 8),
                  child: Card(
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: plan == p['id'] ? C.primary : C.border, width: plan == p['id'] ? 1.5 : 1)),
                    child: ListTile(
                      onTap: () => setState(() => plan = p['id'] as int),
                      leading: Icon(plan == p['id'] ? Icons.radio_button_checked : Icons.radio_button_unchecked, color: plan == p['id'] ? C.primary : C.muted),
                      title: Text('${p['name']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                      subtitle: Text([t('{n} foydalanuvchi', {'n': p['included_users']}), '${p['tagline'] ?? ''}'].where((x) => x.isNotEmpty).join(' · ')),
                      trailing: Text(t('{s}/oy', {'s': short(p['base_price'], 'UZS')}), style: const TextStyle(fontWeight: FontWeight.w700)),
                    ),
                  ),
                ),
              if (sel != null && toNum(sel['extra_user_price']) > 0) ...[
                SectionTitle(t("Qo'shimcha foydalanuvchi o'rinlari")),
                Row(children: [
                  IconButton.filledTonal(onPressed: extra > 0 ? () => setState(() => extra--) : null, icon: const Icon(Icons.remove)),
                  Expanded(child: Text('$extra', textAlign: TextAlign.center, style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800))),
                  IconButton.filledTonal(onPressed: () => setState(() => extra++), icon: const Icon(Icons.add)),
                ]),
                Text(t("Har biri +{s}/oy", {'s': money(sel['extra_user_price'], 'UZS')}), textAlign: TextAlign.center, style: TextStyle(color: C.muted)),
              ],
              const SizedBox(height: 12),
              Card(color: C.surface2, child: ListTile(title: Text(t("Oylik to'lov")), trailing: Text(money(fee, 'UZS'), style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)))),
              Text(t("Arzonroq tarif — keyingi oyning 1-kunidan. Qimmatroq — balans yetsa darhol, yetmasa hisob-faktura yoziladi."), style: TextStyle(color: C.muted, fontSize: 12)),
            ]);
          },
        ),
        bottomNavigationBar: SubmitBar(label: t('Tarifni tanlash'), busy: busy, missing: plan == null ? t('Tarifni tanlang') : null, onSubmit: save),
      );
}
