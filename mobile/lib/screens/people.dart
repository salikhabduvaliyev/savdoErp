// Kontragentni yaratish va tahrirlash, xodimlar (karta, balans, ish haqi to'lash, avans va ushlanma), KPI va ish kalendari.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/crud.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart';
import 'catalogs.dart';

// ================================================================ Kontragent formasi
final counterpartySpec = CrudSpec(
  title: 'Yangi kontragent',
  endpoint: '/crm/counterparties/',
  perm: 'counterparties',
  fields: const [
    Fld('name', 'Nomi', required: true),
    Fld('kind', 'Turi', type: 'select', options: [('legal', 'Yuridik shaxs'), ('individual', 'Jismoniy shaxs')]),
    Fld('is_client', 'Mijoz', type: 'bool'),
    Fld('is_supplier', 'Yetkazuvchi', type: 'bool'),
    Fld('phone', 'Telefon'),
    Fld('phone2', "Qo'shimcha telefon"),
    Fld('contact_person', "Mas'ul shaxs"),
    Fld('address', 'Manzil'),
    Fld('email', 'Email'),
    Fld('groups', 'Guruhlar', type: 'refs', ref: '/crm/groups/'),
    Fld('status', 'Holat', type: 'ref', ref: '/crm/statuses/'),
    Fld('price_type', 'Narx turi', type: 'ref', ref: '/warehouse/price-types/', hint: "Sotuv va buyurtmada narx shu turdan olinadi"),
    Fld('inn', 'INN'),
    Fld('bank_name', 'Bank'),
    Fld('bank_mfo', 'MFO'),
    Fld('bank_account', 'Hisob raqami'),
    Fld('source', 'Qayerdan keldi'),
    Fld('note', 'Izoh', type: 'area'),
    Fld('is_active', 'Faol', type: 'bool'),
  ],
  titleOf: (r) => '${r['name']}',
  defaults: const {'kind': 'individual', 'is_client': true, 'is_active': true},
);

/// Kontragent yaratish/tahrirlash: true — saqlandi
Future<bool> editCounterparty(BuildContext context, [Map<String, dynamic>? item]) async =>
    await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => CrudFormScreen(spec: counterpartySpec, item: item))) == true;

// ================================================================ Xodimlar
class EmployeesScreen extends StatefulWidget {
  const EmployeesScreen({super.key});

  @override
  State<EmployeesScreen> createState() => _EmployeesScreenState();
}

class _EmployeesScreenState extends State<EmployeesScreen> {
  int stamp = 0;
  String q = '';
  bool gone = false;

  Future<void> open(Widget w) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => w));
    clearRefCache();
    setState(() => stamp++);
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    return Scaffold(
      floatingActionButton: s.can('company.employees', 'create') && !s.readOnly
          ? FloatingActionButton.extended(onPressed: () => open(CrudFormScreen(spec: employeesSpec)), icon: const Icon(Icons.person_add_alt), label: Text(t('Xodim')))
          : null,
      body: Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 0),
          child: TextField(decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Ism, lavozim yoki bo\'lim'), isDense: true),
              onChanged: (x) => setState(() => q = x.trim().toLowerCase())),
        ),
        CheckboxListTile(dense: true, controlAffinity: ListTileControlAffinity.leading, value: gone, title: Text(t("Ishdan ketganlar ham")), onChanged: (x) => setState(() => gone = x ?? false)),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey(stamp),
            load: () => Api.get('/hr/employees/', query: {'page_size': 500}),
            builder: (context, d, reload) {
              final rows = asRows(d).where((e) => (gone || e['is_active'] != false) &&
                  (q.isEmpty || '${e['full_name']} ${e['position']} ${e['department_name']}'.toLowerCase().contains(q))).toList();
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
                for (final e in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: () => open(EmployeeScreen(emp: e)),
                        leading: CircleAvatar(backgroundColor: C.tint, child: Text('${e['full_name']}'.trim().isEmpty ? '?' : '${e['full_name']}'.trim()[0], style: TextStyle(color: C.primary, fontWeight: FontWeight.w700))),
                        title: Text('${e['full_name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text([e['position'], e['department_name'], t('${e['pay_system_display'] ?? ''}')].where((x) => x != null && '$x'.isNotEmpty).join(' · ')),
                        trailing: e['is_active'] == false ? Pill(t('ketgan'), color: C.muted) : const Icon(Icons.chevron_right),
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Xodim topilmadi")),
              ]);
            },
          ),
        ),
      ]),
    );
  }
}

class EmployeeScreen extends StatefulWidget {
  const EmployeeScreen({super.key, required this.emp});

  final Map<String, dynamic> emp;

  @override
  State<EmployeeScreen> createState() => _EmployeeScreenState();
}

class _EmployeeScreenState extends State<EmployeeScreen> {
  late Map<String, dynamic> e = widget.emp;
  int stamp = 0;

  Future<void> reload() async {
    final r = await Api.get('/hr/employees/${e['id']}/');
    if (mounted) setState(() { e = (r as Map).cast(); stamp++; });
  }

  @override
  Widget build(BuildContext context) {
    final s = Session.I;
    final ro = s.readOnly;
    return Scaffold(
      appBar: AppBar(title: Text('${e['full_name']}'), actions: [
        if (s.can('company.employees', 'edit') && !ro)
          IconButton(
            tooltip: t('Tahrirlash'),
            icon: const Icon(Icons.edit_outlined),
            onPressed: () async {
              final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => CrudFormScreen(spec: employeesSpec, item: e)));
              if (ok == true) reload();
            },
          ),
      ]),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(children: [
              _kv(t('Lavozim'), '${e['position'] ?? '—'}'),
              _kv(t("Bo'lim"), '${e['department_name'] ?? '—'}'),
              _kv(t('Filial'), '${e['branch_name'] ?? '—'}'),
              _kv(t('Telefon'), '${e['phone'] ?? '—'}'),
              _kv(t('Ishga kirgan'), date(e['hired_at'])),
              _kv(t("Haq to'lash"), t('${e['pay_system_display'] ?? ''}')),
              if (s.can('company.salary') && toNum(e['base_salary']) > 0) _kv(t('Oklad'), money(e['base_salary'], 'UZS')),
              _kv(t('Tizimga kirish'), e['user'] == null ? t("yo'q") : t('bor')),
            ]),
          ),
        ),
        if (s.can('hr.payroll') || s.can('finance.payments'))
          FutureBuilder<dynamic>(
            key: ValueKey(stamp),
            future: Api.get('/hr/payroll/balance/', query: {'employee': e['id'], 'date': isoDate(DateTime.now())}),
            builder: (context, snap) {
              if (!snap.hasData) return const Padding(padding: EdgeInsets.all(16), child: Center(child: CircularProgressIndicator()));
              final d = snap.data as Map;
              final bal = toNum(d['balance']);
              return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                SectionTitle(t('Hisob-kitob (shu oy)')),
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(14),
                    child: Column(children: [
                      _kv(t('Hisoblangan'), money(toNum(d['accrued']) + toNum(d['bonus']), 'UZS')),
                      if (toNum(d['advance']) + toNum(d['deduction']) > 0) _kv(t('Avans va ushlanma'), '−${money(toNum(d['advance']) + toNum(d['deduction']), 'UZS')}'),
                      _kv(t("To'langan"), money(d['paid'], 'UZS')),
                      if (toNum(d['before']) != 0) _kv(t('Oldingi oylardan'), money(d['before'], 'UZS')),
                      const Divider(height: 16),
                      Row(children: [
                        Expanded(child: Text(bal >= 0 ? t('Xodimga qarzimiz') : t('Ortiqcha berilgan'), style: const TextStyle(fontWeight: FontWeight.w700))),
                        Text(money(bal.abs(), 'UZS'), style: TextStyle(fontWeight: FontWeight.w800, fontSize: 18, color: bal > 0 ? C.green : (bal < 0 ? C.red : C.text))),
                      ]),
                    ]),
                  ),
                ),
              ]);
            },
          ),
        const SizedBox(height: 12),
        if (!ro && s.can('finance.expense', 'create') && e['is_active'] != false)
          FilledButton.icon(
            onPressed: () async {
              final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => MoneyFormScreen(direction: 'out', employee: {'id': e['id'], 'name': e['full_name']})));
              if (ok == true) setState(() => stamp++);
            },
            icon: const Icon(Icons.payments_outlined),
            label: Text(t("Ish haqi to'lash")),
          ),
        const SizedBox(height: 8),
        if (!ro && s.can('hr.payroll', 'create'))
          OutlinedButton.icon(
            onPressed: () async {
              final ok = await Navigator.push<bool>(context, MaterialPageRoute(
                  builder: (_) => CrudFormScreen(spec: hrAdjustmentsSpec.withDefaults({'employee': e['id']}))));
              if (ok == true) setState(() => stamp++);
            },
            icon: const Icon(Icons.add),
            label: Text(t('Avans, ushlanma yoki bonus')),
          ),
        if ('${e['note'] ?? ''}'.isNotEmpty) ...[SectionTitle(t('Izoh')), Text('${e['note']}')],
      ]),
    );
  }

  Widget _kv(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(children: [Text(k, style: TextStyle(color: C.muted)), const SizedBox(width: 12), Expanded(child: Text(v, textAlign: TextAlign.end, style: const TextStyle(fontWeight: FontWeight.w600)))]),
      );
}

// ================================================================ KPI
class KpiScreen extends StatefulWidget {
  const KpiScreen({super.key});

  @override
  State<KpiScreen> createState() => _KpiScreenState();
}

class _KpiScreenState extends State<KpiScreen> {
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month);
  int stamp = 0;

  CrudSpec get resultSpec => CrudSpec(
        title: 'KPI natijasi',
        endpoint: '/hr/kpi-results/',
        perm: 'hr.give',
        fields: const [
          Fld('template', 'KPI', type: 'ref', ref: '/hr/kpi-templates/', required: true),
          Fld('employee', 'Xodim', type: 'ref', ref: '/hr/employees-lookup/', refLabel: 'full_name'),
          Fld('department', "yoki bo'lim", type: 'ref', ref: '/production/departments/'),
          Fld('month', 'Oy', type: 'date', required: true),
          Fld('plan', 'Reja', type: 'dec', required: true),
          Fld('fact', 'Fakt', type: 'dec'),
        ],
        titleOf: (r) => '${r['template_name'] ?? r['name']} · ${r['subject'] ?? ''}',
        defaults: {'month': isoDate(month)},
      );

  Future<void> setFact(Map r) async {
    final c = TextEditingController(text: '${r['fact'] ?? ''}'.replaceAll(RegExp(r'\.?0+$'), ''));
    final v = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('${r['template_name']} · ${r['subject']}'),
        content: TextField(controller: c, autofocus: true, keyboardType: const TextInputType.numberWithOptions(decimal: true), inputFormatters: numFmt,
            decoration: InputDecoration(labelText: t('Fakt'), helperText: t('Reja: {p} {u}', {'p': qty(r['plan']), 'u': r['unit'] ?? ''}))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('Bekor qilish'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, c.text), child: Text(t('Saqlash'))),
        ],
      ),
    );
    if (v == null) return;
    try {
      await Api.patch('/hr/kpi-results/${r['id']}/', {'fact': parseAmount(v).toString()});
      if (mounted) setState(() => stamp++);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final canGive = Session.I.can('hr.give', 'edit') && !Session.I.readOnly;
    return Scaffold(
      floatingActionButton: Session.I.can('hr.give', 'create') && !Session.I.readOnly
          ? FloatingActionButton.extended(
              onPressed: () async {
                final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => CrudFormScreen(spec: resultSpec)));
                if (ok == true) setState(() => stamp++);
              },
              icon: const Icon(Icons.add),
              label: Text(t('KPI berish')),
            )
          : null,
      body: Column(children: [
        MonthBar(month: month, onChanged: (m) => setState(() => month = m)),
        Expanded(
          child: Loader<dynamic>(
            key: ValueKey('$month-$stamp'),
            load: () => Api.get('/hr/kpi-results/', query: {'month': isoDate(month)}),
            builder: (context, d, reload) {
              final rows = asRows(d);
              return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
                for (final r in rows)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Card(
                      child: ListTile(
                        onTap: canGive ? () => setFact(r) : null,
                        title: Text('${r['subject'] ?? ''}', style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: Text([
                          '${r['template_name'] ?? r['name']}',
                          t('reja {p} · fakt {f} {u}', {'p': qty(r['plan']), 'f': qty(r['fact']), 'u': r['unit'] ?? ''}),
                          if (toNum(r['bonus_amount']) > 0) t('bonus {s}', {'s': money(r['bonus_amount'], 'UZS')}),
                        ].join(' · ')),
                        trailing: Text('${r['achievement_pct'] ?? '—'}%',
                            style: TextStyle(fontWeight: FontWeight.w800, color: toNum(r['achievement_pct']) >= 100 ? C.green : (toNum(r['achievement_pct']) >= 80 ? C.amber : C.red))),
                      ),
                    ),
                  ),
                if (rows.isEmpty) EmptyView(text: t("Bu oyda KPI berilmagan")),
              ]);
            },
          ),
        ),
      ]),
    );
  }
}

// ================================================================ Ish kalendari (ish kunlari va bayramlar)
class WorkScheduleScreen extends StatefulWidget {
  const WorkScheduleScreen({super.key});

  @override
  State<WorkScheduleScreen> createState() => _WorkScheduleScreenState();
}

class _WorkScheduleScreenState extends State<WorkScheduleScreen> {
  Set<int> days = {};
  List<Map<String, dynamic>> holidays = [];
  bool ready = false, busy = false, dirty = false;

  bool get canEdit => Session.I.can('company.schedule', 'edit') && !Session.I.readOnly;

  @override
  void initState() {
    super.initState();
    Api.get('/core/work-schedule/').then((r) {
      if (!mounted) return;
      setState(() {
        days = {for (final d in ((r as Map)['week_days'] as List? ?? [])) d as int};
        holidays = ((r['holidays'] as List?) ?? []).map((e) => (e as Map).cast<String, dynamic>()).toList();
        ready = true;
      });
    });
  }

  Future<void> save() async {
    setState(() => busy = true);
    try {
      await Api.patch('/core/work-schedule/', {'week_days': days.toList()..sort(), 'holidays': holidays});
      if (!mounted) return;
      toast(context, t('Saqlandi — joriy va keyingi oylar tabeli normasi yangilandi'));
      setState(() => dirty = false);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> addHoliday() async {
    final d = await showDatePicker(context: context, firstDate: DateTime(2024), lastDate: DateTime(DateTime.now().year + 2), initialDate: DateTime.now());
    if (d == null || !mounted) return;
    final name = TextEditingController();
    var yearly = false;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, set) => AlertDialog(
          title: Text(date(isoDate(d))),
          content: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: name, autofocus: true, decoration: InputDecoration(labelText: t('Bayram nomi'))),
            CheckboxListTile(contentPadding: EdgeInsets.zero, value: yearly, title: Text(t('Har yili')), onChanged: (x) => set(() => yearly = x ?? false)),
          ]),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Bekor qilish'))),
            FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t("Qo'shish"))),
          ],
        ),
      ),
    );
    if (ok == true) setState(() { holidays.add({'date': isoDate(d), 'name': name.text.trim(), 'yearly': yearly}); dirty = true; });
  }

  @override
  Widget build(BuildContext context) {
    const names = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya'];
    return Scaffold(
      body: !ready
          ? const Center(child: CircularProgressIndicator())
          : ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
              SectionTitle(t('Ish kunlari')),
              Wrap(spacing: 6, children: [
                for (var i = 1; i <= 7; i++)
                  FilterChip(
                    label: Text(t(names[i - 1])),
                    selected: days.contains(i),
                    onSelected: !canEdit ? null : (x) => setState(() { x ? days.add(i) : days.remove(i); dirty = true; }),
                  ),
              ]),
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(t("Tabel normasi shu kunlardan hisoblanadi. O'tgan oylar o'zgarmaydi."), style: TextStyle(color: C.muted, fontSize: 12)),
              ),
              SectionTitle(t('Bayramlar va dam olish kunlari'),
                  trailing: canEdit ? TextButton.icon(onPressed: addHoliday, icon: const Icon(Icons.add, size: 18), label: Text(t("Qo'shish"))) : null),
              for (final (i, h) in holidays.indexed)
                Card(
                  margin: const EdgeInsets.only(bottom: 6),
                  child: ListTile(
                    dense: true,
                    title: Text('${date(h['date'])} · ${h['name'] ?? ''}'),
                    subtitle: h['yearly'] == true ? Text(t('har yili')) : null,
                    trailing: canEdit ? IconButton(icon: Icon(Icons.close, color: C.muted), onPressed: () => setState(() { holidays.removeAt(i); dirty = true; })) : null,
                  ),
                ),
              if (holidays.isEmpty) Text(t("Bayram kiritilmagan"), style: TextStyle(color: C.muted)),
            ]),
      bottomNavigationBar: ready && canEdit && dirty ? SubmitBar(label: t('Saqlash'), busy: busy, onSubmit: save) : null,
    );
  }
}
