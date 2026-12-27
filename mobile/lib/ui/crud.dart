// Ma'lumotnomalar uchun umumiy qolip: ro'yxat (qidiruv, yaratish) va forma (yaratish, tahrirlash, o'chirish).
// Har bir ma'lumotnoma (tovar guruhlari, omborlar, filiallar, valyutalar, bosqichlar ...) faqat tavsif (CrudSpec) bilan beriladi:
// endpoint, huquq kaliti, maydonlar va ro'yxatdagi sarlavha. Huquq bo'lmasa — tugmalar ko'rinmaydi (server ham tekshiradi).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/refs.dart';
import '../core/session.dart';
import 'forms.dart';
import 'theme.dart';
import 'widgets.dart';

/// Maydon turlari: text, area, int, dec, money, bool, date, select, ref, refs (bir nechta), color, list (vergul bilan ro'yxat)
class Fld {
  const Fld(this.key, this.label, {this.type = 'text', this.options = const [], this.ref, this.refLabel = 'name', this.required = false, this.hint, this.createOnly = false, this.show});

  final String key;
  final String label;
  final String type;
  final List<(String, String)> options; // select uchun: (qiymat, yorliq)
  final String? ref; // ref/refs uchun endpoint: '/core/branches/'
  final String refLabel;
  final bool required;
  final String? hint;
  final bool createOnly; // faqat yaratishda o'zgaradi
  final bool Function(Map<String, dynamic> v)? show; // boshqa maydonga qarab ko'rinadi
}

class CrudSpec {
  const CrudSpec({
    required this.title,
    required this.endpoint,
    required this.perm,
    required this.fields,
    required this.titleOf,
    this.subOf,
    this.trailingOf,
    this.searchable = false,
    this.defaults = const {},
    this.query = const {},
    this.canDelete = true,
    this.empty,
    this.note,
    this.adminOnly = false,
    this.creatable = true,
  });

  final String title;
  final String endpoint; // '/core/branches/'
  final String perm; // huquq kaliti: create/edit/delete shu kalit bo'yicha
  final List<Fld> fields;
  final String Function(Map<String, dynamic>) titleOf;
  final String Function(Map<String, dynamic>)? subOf;
  final Widget Function(Map<String, dynamic>)? trailingOf;
  final bool searchable;
  final Map<String, dynamic> defaults;
  final Map<String, dynamic> query;
  final bool canDelete;
  final String? empty;
  final String? note; // ro'yxat tepasidagi izoh
  final bool adminOnly; // faqat kompaniya egasi va direktor
  final bool creatable; // false — faqat tahrirlanadi (masalan, foydalanuvchilar saytda qo'shiladi)

  /// Shu tavsif, boshqa boshlang'ich qiymatlar bilan (masalan, xodim kartasidan avans — xodim tanlangan)
  CrudSpec withDefaults(Map<String, dynamic> d) => CrudSpec(
      title: title, endpoint: endpoint, perm: perm, fields: fields, titleOf: titleOf, subOf: subOf, trailingOf: trailingOf, searchable: searchable,
      defaults: {...defaults, ...d}, query: query, canDelete: canDelete, empty: empty, note: note, adminOnly: adminOnly, creatable: creatable);

  bool can(String action) => !Session.I.readOnly && (adminOnly ? Session.I.isAdmin : Session.I.can(perm, action));
}

List<Map<String, dynamic>> asRows(dynamic r) => ((r is Map ? (r['results'] ?? []) : r) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();

final _refCache = <String, Future<List<Map<String, dynamic>>>>{};

/// Tanlash ro'yxati (ref maydoni): bir sahifa ochiq turganda bir marta yuklanadi
Future<List<Map<String, dynamic>>> refRows(String endpoint, {bool fresh = false}) {
  if (fresh) _refCache.remove(endpoint);
  return _refCache[endpoint] ??= Api.get(endpoint, query: {'page_size': 500}).then(asRows).catchError((Object e) {
    _refCache.remove(endpoint);
    throw e;
  });
}

void clearRefCache() => _refCache.clear();

class CrudListScreen extends StatefulWidget {
  const CrudListScreen({super.key, required this.spec, this.embedded = true});

  final CrudSpec spec;
  final bool embedded;

  @override
  State<CrudListScreen> createState() => _CrudListScreenState();
}

class _CrudListScreenState extends State<CrudListScreen> {
  int stamp = 0;
  String q = '';

  CrudSpec get spec => widget.spec;

  Future<void> open([Map<String, dynamic>? item]) async {
    final ok = await Navigator.push<bool>(context, MaterialPageRoute(builder: (_) => CrudFormScreen(spec: spec, item: item)));
    if (ok == true) {
      clearRefCache();
      setState(() => stamp++);
    }
  }

  @override
  Widget build(BuildContext context) {
    final body = Column(children: [
      if (spec.note != null) Padding(padding: const EdgeInsets.fromLTRB(16, 0, 16, 8), child: Text(spec.note!, style: TextStyle(color: C.muted, fontSize: 12))),
      if (spec.searchable)
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
          child: TextField(
            decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Qidirish'), isDense: true),
            onChanged: (v) => setState(() => q = v.trim().toLowerCase()),
          ),
        ),
      Expanded(
        child: Loader<List<Map<String, dynamic>>>(
          key: ValueKey(stamp),
          load: () async => asRows(await Api.get(spec.endpoint, query: {...spec.query, 'page_size': 500})),
          builder: (context, rows, reload) {
            final list = q.isEmpty ? rows : rows.where((r) => '${spec.titleOf(r)} ${spec.subOf?.call(r) ?? ''}'.toLowerCase().contains(q)).toList();
            return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 96), children: [
              for (final r in list)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Card(
                    child: ListTile(
                      onTap: spec.can('edit') ? () => open(r) : null,
                      title: Text(spec.titleOf(r), style: const TextStyle(fontWeight: FontWeight.w600)),
                      subtitle: spec.subOf == null || spec.subOf!(r).isEmpty ? null : Text(spec.subOf!(r)),
                      trailing: spec.trailingOf?.call(r) ?? (spec.can('edit') ? const Icon(Icons.chevron_right) : null),
                    ),
                  ),
                ),
              if (list.isEmpty) EmptyView(text: spec.empty ?? t("Hozircha hech narsa yo'q")),
            ]);
          },
        ),
      ),
    ]);
    return Scaffold(
      appBar: widget.embedded ? null : AppBar(title: Text(spec.title)),
      body: body,
      floatingActionButton: spec.creatable && spec.can('create')
          ? FloatingActionButton.extended(onPressed: () => open(), icon: const Icon(Icons.add), label: Text(t("Qo'shish")))
          : null,
    );
  }
}

class CrudFormScreen extends StatefulWidget {
  const CrudFormScreen({super.key, required this.spec, this.item});

  final CrudSpec spec;
  final Map<String, dynamic>? item;

  @override
  State<CrudFormScreen> createState() => _CrudFormScreenState();
}

class _CrudFormScreenState extends State<CrudFormScreen> {
  late final Map<String, dynamic> v = {...widget.spec.defaults, ...?widget.item};
  final ctl = <String, TextEditingController>{};
  bool busy = false, dirty = false, showErrors = false;

  CrudSpec get spec => widget.spec;
  bool get isNew => widget.item == null;

  @override
  void initState() {
    super.initState();
    for (final f in spec.fields) {
      if (const {'text', 'area', 'int', 'dec', 'money', 'color', 'list'}.contains(f.type)) {
        final x = v[f.key];
        ctl[f.key] = TextEditingController(
            text: x == null
                ? ''
                : f.type == 'list'
                    ? (x is List ? x.join(', ') : '$x')
                    : f.type == 'money'
                        ? amountText(toNum(x), null)
                        : (f.type == 'dec' ? '$x'.replaceAll(RegExp(r'\.?0+$'), '') : '$x'));
      }
    }
  }

  dynamic _value(Fld f) {
    final c = ctl[f.key];
    return switch (f.type) {
      'text' || 'area' || 'color' => c!.text.trim(),
      'int' => int.tryParse(c!.text.trim()),
      'dec' || 'money' => c!.text.trim().isEmpty ? null : parseAmount(c.text).toString(),
      'list' => [for (final x in c!.text.split(',')) if (x.trim().isNotEmpty) x.trim()],
      _ => v[f.key],
    };
  }

  bool _visible(Fld f) => f.show == null || f.show!({...v, for (final e in ctl.entries) e.key: e.value.text});

  String? get missing {
    for (final f in spec.fields.where((f) => f.required && _visible(f))) {
      final x = _value(f);
      if (x == null || (x is String && x.isEmpty) || (x is List && x.isEmpty)) return t('«{f}» maydonini to\'ldiring', {'f': t(f.label)});
    }
    return null;
  }

  Future<void> save() async {
    setState(() => busy = true);
    final body = <String, dynamic>{
      for (final f in spec.fields)
        if (_visible(f) && !(f.createOnly && !isNew)) f.key: _value(f),
    };
    if (isNew) {
      for (final e in spec.defaults.entries) {
        body.putIfAbsent(e.key, () => e.value);
      }
    }
    try {
      isNew ? await Api.post(spec.endpoint, body) : await Api.patch('${spec.endpoint}${widget.item!['id']}/', body);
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

  Future<void> remove() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(t('«{n}» o\'chirilsinmi?', {'n': spec.titleOf(widget.item!)})),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Bekor qilish'))),
          FilledButton(style: FilledButton.styleFrom(backgroundColor: C.red), onPressed: () => Navigator.pop(ctx, true), child: Text(t("O'chirish"))),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await Api.delete('${spec.endpoint}${widget.item!['id']}/');
      if (!mounted) return;
      toast(context, t("O'chirildi"));
      Navigator.pop(context, true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    return FormGuard(
      dirty: dirty && !busy,
      child: Scaffold(
        appBar: AppBar(title: Text(isNew ? spec.title : spec.titleOf(widget.item!)), actions: [
          if (!isNew && spec.canDelete && spec.can('delete'))
            IconButton(onPressed: remove, icon: Icon(Icons.delete_outline, color: C.red), tooltip: t("O'chirish")),
        ]),
        body: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
          for (final f in spec.fields)
            if (_visible(f)) Padding(key: ValueKey(f.key), padding: const EdgeInsets.only(bottom: 14), child: _field(f)),
        ]),
        bottomNavigationBar: SubmitBar(
          label: isNew ? t("Qo'shish") : t('Saqlash'),
          busy: busy,
          missing: missing,
          onMissing: () => setState(() => showErrors = true),
          onSubmit: save,
        ),
      ),
    );
  }

  void _set(String k, dynamic x) => setState(() { v[k] = x; dirty = true; });

  Widget _field(Fld f) {
    final label = '${t(f.label)}${f.required ? ' *' : ''}';
    final err = showErrors && f.required && (() {
      final x = _value(f);
      return x == null || (x is String && x.isEmpty) || (x is List && x.isEmpty);
    })()
        ? t('Kerak')
        : null;
    final locked = f.createOnly && !isNew;
    switch (f.type) {
      case 'bool':
        return SwitchListTile(contentPadding: EdgeInsets.zero, title: Text(label), subtitle: f.hint == null ? null : Text(t(f.hint!)), value: v[f.key] == true,
            onChanged: locked ? null : (x) => _set(f.key, x));
      case 'date':
        return DateTimeField(label: label, date: v[f.key] as String?, time: null, withTime: false, clearable: !f.required, onChanged: (d, _) => _set(f.key, d));
      case 'select':
        final cur = f.options.where((o) => o.$1 == '${v[f.key]}').firstOrNull;
        return PickerField(
          label: label,
          value: cur == null ? null : t(cur.$2),
          error: err,
          onTap: locked
              ? null
              : () async {
                  final x = await pickOne<String>(context, title: t(f.label), selected: '${v[f.key]}', items: [for (final o in f.options) PickItem(o.$1, t(o.$2))]);
                  if (x != null) _set(f.key, x);
                },
        );
      case 'cur':
        return FutureBuilder<List<(String, String)>>(
          future: Refs.currencies(),
          builder: (context, snap) => PickerField(
            label: label,
            value: v[f.key] == null ? null : (snap.data?.where((c) => c.$1 == v[f.key]).firstOrNull?.$2 ?? '${v[f.key]}'),
            error: err,
            onTap: locked || !snap.hasData
                ? null
                : () async {
                    final x = await pickOne<String>(context, title: t(f.label), selected: v[f.key] as String?, items: [for (final (c, l) in snap.data!) PickItem(c, '$l ($c)')]);
                    if (x != null) _set(f.key, x);
                  },
          ),
        );
      case 'ref':
      case 'refs':
        return FutureBuilder<List<Map<String, dynamic>>>(
          future: refRows(f.ref!),
          builder: (context, snap) {
            final rows = snap.data ?? [];
            String nameOf(dynamic id) => '${rows.where((r) => '${r['id']}' == '$id').firstOrNull?[f.refLabel] ?? '…'}';
            if (f.type == 'ref') {
              return PickerField(
                label: label,
                value: v[f.key] == null ? null : nameOf(v[f.key]),
                error: err,
                onClear: f.required || v[f.key] == null ? null : () => _set(f.key, null),
                onTap: locked || !snap.hasData
                    ? null
                    : () async {
                        final x = await pickOne<int>(context, title: t(f.label), selected: v[f.key] as int?, items: [
                          for (final r in rows) PickItem(r['id'] as int, '${r[f.refLabel]}'),
                        ]);
                        if (x != null) _set(f.key, x);
                      },
              );
            }
            final ids = [for (final x in (v[f.key] as List? ?? [])) int.tryParse('$x')].whereType<int>().toList();
            return PickerField(
              label: label,
              value: ids.isEmpty ? null : ids.map(nameOf).join(', '),
              error: err,
              onTap: !snap.hasData ? null : () async {
                final x = await pickMany(context, t(f.label), [for (final r in rows) (r['id'] as int, '${r[f.refLabel]}')], ids);
                if (x != null) _set(f.key, x);
              },
            );
          },
        );
      case 'money':
        return AmountField(controller: ctl[f.key]!, big: false, label: label, error: err, helper: f.hint == null ? null : t(f.hint!), onChanged: (_) => setState(() => dirty = true));
      default:
        return TextField(
          controller: ctl[f.key],
          enabled: !locked,
          minLines: f.type == 'area' ? 2 : 1,
          maxLines: f.type == 'area' ? 5 : 1,
          keyboardType: switch (f.type) { 'int' => TextInputType.number, 'dec' => const TextInputType.numberWithOptions(decimal: true), _ => null },
          inputFormatters: switch (f.type) { 'int' => intFmt, 'dec' => numFmt, _ => null },
          decoration: InputDecoration(
            labelText: label,
            errorText: err,
            helperText: f.hint == null ? null : t(f.hint!),
            helperMaxLines: 3,
            prefixIcon: f.type == 'color' && ctl[f.key]!.text.startsWith('#') ? Icon(Icons.circle, color: Pill.hex(ctl[f.key]!.text)) : null,
          ),
          onChanged: (_) => setState(() => dirty = true),
        );
    }
  }
}

/// Bir nechtasini tanlash (xodimlar, filiallar, kassalar)
Future<List<int>?> pickMany(BuildContext context, String title, List<(int, String)> items, List<int> selected) {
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
              for (final (id, name) in items)
                CheckboxListTile(value: picked.contains(id), title: Text(name), onChanged: (x) => set(() => x == true ? picked.add(id) : picked.remove(id))),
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
