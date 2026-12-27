// AI yordamchi (saytdagi AI yordamchi bo'limi): suhbatlar, savol-javob (qadamlab tayyorlanadi), tasdiqlash kartasi va
// amallar jurnali. AI xodimning o'z huquqidagi ma'lumotni ko'radi; amal faqat "Tasdiqlash" bosilgandan keyin bajariladi.
// Kalit, model va limit — saytda (Sozlamalar), telefonda faqat holati ko'rinadi.
import 'dart:async';

import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/fmt.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/forms.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'cash_form.dart' show confirmDelete;
import 'counterparty.dart' show CounterpartyScreen;
import 'order_detail.dart' show OrderDetailScreen;
import 'product.dart' show ProductScreen;
import 'sales.dart' show SaleScreen;

String _dateTime(dynamic iso) {
  final d = DateTime.tryParse('${iso ?? ''}')?.toLocal();
  if (d == null) return '';
  return '${date(d.toIso8601String())} ${d.hour.toString().padLeft(2, '0')}:${d.minute.toString().padLeft(2, '0')}';
}

String _amountText(Map a) => a['amount'] == null ? '' : money(a['amount'], '${a['currency'] ?? 'UZS'}');

/// Sayt havolasi (/orders/12) — telefondagi ekran; mos ekran bo'lmasa saytda ochiladi.
void openSiteLink(BuildContext context, String href) {
  final m = RegExp(r'^/(orders|counterparties|products|sales)/(\d+)').firstMatch(href);
  if (m != null) {
    final id = int.parse(m.group(2)!);
    final Widget w = switch (m.group(1)) {
      'orders' => OrderDetailScreen(id: id),
      'counterparties' => CounterpartyScreen(id: id),
      'products' => ProductScreen(id: id),
      _ => SaleScreen(id: id),
    };
    Navigator.push(context, MaterialPageRoute(builder: (_) => w));
    return;
  }
  final url = href.startsWith('/') ? '${Api.base}$href' : href;
  if (url.startsWith('https://')) launchUrl(Uri.parse(url), mode: LaunchMode.externalApplication);
}

// ================================================================ Bo'lim: Suhbat · Amallar
class AiScreen extends StatelessWidget {
  const AiScreen({super.key});

  @override
  Widget build(BuildContext context) => DefaultTabController(
        length: 2,
        child: Column(children: [
          TabBar(tabs: [Tab(text: t('Suhbat')), Tab(text: t('Amallar'))]),
          const Expanded(child: TabBarView(children: [AiConversations(), AiActionsLog()])),
        ]),
      );
}

// ================================================================ Suhbatlar ro'yxati
class AiConversations extends StatefulWidget {
  const AiConversations({super.key});

  @override
  State<AiConversations> createState() => _AiConversationsState();
}

class _AiConversationsState extends State<AiConversations> {
  Map<String, dynamic>? st;
  List<Map<String, dynamic>>? list;
  String q = '';
  ApiError? error;
  Timer? _deb;

  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    _deb?.cancel();
    super.dispose();
  }

  Future<void> load() async {
    try {
      final r = await Future.wait([Api.get('/ai/status/'), Api.get('/ai/conversations/', query: {if (q.isNotEmpty) 'q': q})]);
      if (!mounted) return;
      setState(() {
        st = (r[0] as Map).cast();
        list = (r[1] as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
        error = null;
      });
    } on ApiError catch (e) {
      if (mounted) setState(() => error = e);
    }
  }

  Future<void> open([int? id]) async {
    await Navigator.push(context, MaterialPageRoute(builder: (_) => AiChatScreen(id: id, status: st!)));
    load();
  }

  String _group(Map c) {
    if (c['pinned'] == true) return t('Qadalgan');
    final d = DateTime.tryParse('${c['updated_at']}')?.toLocal() ?? DateTime.now();
    final now = DateTime.now();
    final diff = DateTime(now.year, now.month, now.day).difference(DateTime(d.year, d.month, d.day)).inDays;
    if (diff <= 0) return t('Bugun');
    if (diff == 1) return t('Kecha');
    if (diff < 7) return t('Shu hafta');
    return t('Oldinroq');
  }

  Future<void> menu(Map<String, dynamic> c) async {
    final k = await showModalBottomSheet<String>(
      context: context,
      builder: (_) => SafeArea(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          ListTile(leading: Icon(c['pinned'] == true ? Icons.push_pin_outlined : Icons.push_pin), title: Text(c['pinned'] == true ? t('Qadashni olish') : t('Qadash')), onTap: () => Navigator.pop(context, 'pin')),
          ListTile(leading: const Icon(Icons.edit_outlined), title: Text(t("Nomini o'zgartirish")), onTap: () => Navigator.pop(context, 'rename')),
          ListTile(leading: Icon(Icons.delete_outline, color: C.red), title: Text(t("O'chirish"), style: TextStyle(color: C.red)), onTap: () => Navigator.pop(context, 'delete')),
        ]),
      ),
    );
    if (k == null || !mounted) return;
    try {
      if (k == 'pin') await Api.patch('/ai/conversations/${c['id']}/', {'pinned': c['pinned'] != true});
      if (k == 'rename') {
        final ctl = TextEditingController(text: '${c['title'] ?? ''}');
        if (!mounted) return;
        final v = await showDialog<String>(
          context: context,
          builder: (_) => AlertDialog(
            title: Text(t('Suhbat nomi')),
            content: TextField(controller: ctl, autofocus: true, maxLength: 120),
            actions: [
              TextButton(onPressed: () => Navigator.pop(context), child: Text(t('Bekor'))),
              FilledButton(onPressed: () => Navigator.pop(context, ctl.text.trim()), child: Text(t('Saqlash'))),
            ],
          ),
        );
        if (v == null || v.isEmpty) return;
        await Api.patch('/ai/conversations/${c['id']}/', {'title': v});
      }
      if (k == 'delete') {
        if (!mounted || !await confirmDelete(context, t("«{name}» suhbati o'chirilsinmi?", {'name': c['title']}))) return;
        await Api.delete('/ai/conversations/${c['id']}/');
        if (mounted) toast(context, t("Suhbat o'chirildi"));
      }
      load();
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (error != null && st == null) return ErrorView(error: error!, onRetry: load);
    if (st == null || list == null) return const Center(child: CircularProgressIndicator());
    final groups = <String, List<Map<String, dynamic>>>{};
    for (final c in list!) {
      groups.putIfAbsent(_group(c), () => []).add(c);
    }
    final lock = aiLockText(st!);
    return Scaffold(
      floatingActionButton: lock == null ? FloatingActionButton.extended(onPressed: () => open(), icon: const Icon(Icons.add), label: Text(t('Yangi suhbat'))) : null,
      body: RefreshIndicator(
        onRefresh: load,
        child: ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 96), children: [
          if (lock != null) _LockBanner(text: lock),
          if (st!['limit'] != null && toNum(st!['limit']) > 0)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text('${t('Bu oy qoldi')}: ${st!['left']} / ${st!['limit']}', style: TextStyle(color: C.muted, fontSize: 13)),
            ),
          TextField(
            decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t('Suhbatlardan qidirish'), isDense: true),
            onChanged: (v) {
              _deb?.cancel();
              _deb = Timer(const Duration(milliseconds: 350), () {
                q = v.trim();
                load();
              });
            },
          ),
          const SizedBox(height: 8),
          if (list!.isEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 40),
              child: EmptyView(text: q.isNotEmpty ? t('Hech narsa topilmadi') : t("Hali suhbat yo'q. Birinchi savolingizni yozing.")),
            ),
          for (final g in groups.entries) ...[
            SectionTitle(g.key),
            Card(
              child: Column(children: [
                for (final c in g.value)
                  ListTile(
                    leading: Icon(c['pinned'] == true ? Icons.push_pin : Icons.chat_bubble_outline, size: 20, color: C.muted),
                    title: Text('${c['title'] ?? ''}', maxLines: 1, overflow: TextOverflow.ellipsis),
                    trailing: c['running'] == true
                        ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                        : IconButton(icon: const Icon(Icons.more_vert), tooltip: t('Amallar'), onPressed: () => menu(c)),
                    onTap: () => open(c['id'] as int),
                    onLongPress: () => menu(c),
                  ),
              ]),
            ),
          ],
        ]),
      ),
    );
  }
}

/// Savol bera olmaslik sababi (yoqilmagan, kalit yo'q, limit tugagan) yoki null.
String? aiLockText(Map st) {
  if (st['enabled'] != true) {
    return st['can_settings'] == true
        ? t("AI yordamchi o'chirilgan. Yoqish — saytda: AI yordamchi → Sarf va sozlamalar.")
        : t('Kompaniyada AI yordamchi yoqilmagan — rahbaringizga ayting.');
  }
  if (st['connected'] != true) {
    return st['can_settings'] == true ? t('AI kaliti ulanmagan. Kalit saytda kiritiladi: AI yordamchi → Sarf va sozlamalar.') : t('AI kaliti ulanmagan — rahbaringizga ayting.');
  }
  if (st['limit'] != null && toNum(st['limit']) > 0 && toNum(st['left']) <= 0) {
    return t('Bu oy uchun savollar limiti tugadi. Yangi limit keyingi oyning 1-kunidan.');
  }
  return null;
}

class _LockBanner extends StatelessWidget {
  const _LockBanner({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Container(
        margin: const EdgeInsets.only(bottom: 12),
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(color: C.amberBg, borderRadius: BorderRadius.circular(12)),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(Icons.lock_outline, color: C.amber, size: 20),
          const SizedBox(width: 10),
          Expanded(child: Text(text, style: TextStyle(color: C.amber, fontWeight: FontWeight.w600))),
        ]),
      );
}

// ================================================================ Suhbat oynasi
class AiChatScreen extends StatefulWidget {
  const AiChatScreen({super.key, this.id, required this.status});

  final int? id;
  final Map<String, dynamic> status;

  @override
  State<AiChatScreen> createState() => _AiChatScreenState();
}

class _AiChatScreenState extends State<AiChatScreen> {
  int? id;
  Map<String, dynamic>? conv;
  Map<String, dynamic>? run; // ishlayotgan javob
  late Map<String, dynamic> st = widget.status;
  final text = TextEditingController();
  final scroll = ScrollController();
  bool sending = false, loading = false;
  String? sendError;
  int _loop = 0; // qaysi tsikl tirik (ekran yopilsa — to'xtaydi)

  @override
  void initState() {
    super.initState();
    id = widget.id;
    if (id != null) _openConv();
  }

  @override
  void dispose() {
    _loop++;
    text.dispose();
    scroll.dispose();
    super.dispose();
  }

  List<Map<String, dynamic>> get turns => ((conv?['turns'] as List?) ?? []).map((e) => (e as Map).cast<String, dynamic>()).toList();

  Future<Map<String, dynamic>?> _load() async {
    try {
      final c = ((await Api.get('/ai/conversations/$id/')) as Map).cast<String, dynamic>();
      if (mounted) setState(() => conv = c);
      _toEnd();
      return c;
    } on ApiError catch (e) {
      if (mounted) setState(() => sendError = e.message);
      return null;
    }
  }

  Future<void> _openConv() async {
    setState(() => loading = true);
    final c = await _load();
    if (mounted) setState(() => loading = false);
    if (c == null) return;
    final last = turns.lastWhere((x) => x['role'] == 'user', orElse: () => {});
    final r = last['run'] as Map?;
    if (r != null && r['status'] == 'running') _drive(r.cast<String, dynamic>());
  }

  void _toEnd() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (scroll.hasClients) scroll.animateTo(scroll.position.maxScrollExtent, duration: const Duration(milliseconds: 250), curve: Curves.easeOut);
      });

  // javob tayyor bo'lguncha qadam-baqadam (saytdagi kabi)
  Future<void> _drive(Map<String, dynamic> r) async {
    final me = ++_loop;
    var cur = r;
    setState(() => run = cur);
    _toEnd();
    var fails = 0;
    while (cur['status'] == 'running' && _loop == me) {
      try {
        cur = ((await Api.post('/ai/runs/${cur['id']}/step/')) as Map).cast<String, dynamic>();
        fails = 0;
        if (_loop == me && mounted) {
          setState(() => run = cur);
          _toEnd();
        }
      } on ApiError catch (e) {
        if (++fails >= 3) {
          if (mounted) setState(() => sendError = e.message);
          break;
        }
        await Future<void>.delayed(const Duration(milliseconds: 1500));
      }
    }
    if (_loop != me || !mounted) return;
    setState(() => run = null);
    await _load();
    try {
      final s = ((await Api.get('/ai/status/')) as Map).cast<String, dynamic>();
      if (mounted) setState(() => st = s);
    } catch (_) {}
  }

  Future<void> send([String? question]) async {
    final body = (question ?? text.text).trim();
    if (body.isEmpty || run != null || sending) return;
    setState(() {
      sending = true;
      sendError = null;
    });
    try {
      id ??= ((await Api.post('/ai/conversations/', {})) as Map)['id'] as int;
      final r = ((await Api.post('/ai/conversations/$id/messages/', {'text': body})) as Map).cast<String, dynamic>();
      text.clear();
      if (!mounted) return;
      setState(() {
        conv = {
          ...(conv ?? {'id': id, 'title': body}),
          'turns': [...turns, {'id': 'tmp${r['id']}', 'role': 'user', 'text': body, 'run': r}],
        };
      });
      _drive(r);
    } on ApiError catch (e) {
      if (mounted) setState(() => sendError = e.message);
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> stop() async {
    if (run == null) return;
    _loop++;
    try {
      await Api.post('/ai/runs/${run!['id']}/cancel/');
    } catch (_) {}
    if (!mounted) return;
    setState(() => run = null);
    _load();
  }

  @override
  Widget build(BuildContext context) {
    final lock = aiLockText(st);
    final ts = turns;
    final empty = !loading && ts.isEmpty;
    return Scaffold(
      appBar: AppBar(
        title: Text(conv?['title'] != null ? '${conv!['title']}' : t('AI yordamchi'), maxLines: 1, overflow: TextOverflow.ellipsis),
        bottom: st['model_label'] != null
            ? PreferredSize(
                preferredSize: const Size.fromHeight(18),
                child: Padding(padding: const EdgeInsets.only(bottom: 6), child: Text('${st['model_label']}', style: TextStyle(color: C.muted, fontSize: 12))),
              )
            : null,
      ),
      body: Column(children: [
        Expanded(
          child: loading
              ? const Center(child: CircularProgressIndicator())
              : ListView(controller: scroll, padding: const EdgeInsets.fromLTRB(14, 12, 14, 12), children: [
                  if (empty) _Welcome(st: st, disabled: lock != null, onPick: send, onFill: (s) => setState(() => text.text = s)),
                  for (final m in ts)
                    if (m['role'] == 'user')
                      _Question(text: '${m['text']}')
                    else
                      _Answer(
                        m: m,
                        run: (ts.firstWhere((u) => u['role'] == 'user' && (u['run'] as Map?)?['id'] == m['run_id'], orElse: () => {})['run'] as Map?),
                        readOnly: st['read_only'] == true,
                      ),
                  if (ts.isNotEmpty) _Tail(last: ts.last, run: run),
                ]),
        ),
        SafeArea(
          top: false,
          child: Container(
            decoration: BoxDecoration(color: C.surface, border: Border(top: BorderSide(color: C.border))),
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (sendError != null) Padding(padding: const EdgeInsets.only(bottom: 6), child: Text(sendError!, style: TextStyle(color: C.red))),
              if (lock != null)
                _LockBanner(text: lock)
              else
                Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                  Expanded(
                    child: TextField(
                      controller: text,
                      minLines: 1,
                      maxLines: 5,
                      maxLength: 2000,
                      buildCounter: (_, {required currentLength, required isFocused, maxLength}) => null,
                      textInputAction: TextInputAction.newline,
                      decoration: InputDecoration(hintText: t('Savolingizni yozing…'), isDense: true),
                      onChanged: (_) => setState(() {}),
                    ),
                  ),
                  const SizedBox(width: 8),
                  if (run != null)
                    IconButton.filledTonal(onPressed: stop, icon: const Icon(Icons.stop_rounded), tooltip: t("To'xtatish"))
                  else
                    IconButton.filled(
                      onPressed: text.text.trim().isEmpty || sending ? null : () => send(),
                      icon: sending ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.send_rounded),
                      tooltip: t('Yuborish'),
                    ),
                ]),
              const SizedBox(height: 4),
              Text(t('AI xato qilishi mumkin — muhim raqamlarni manbadan tekshiring.'), textAlign: TextAlign.center, style: TextStyle(color: C.muted, fontSize: 11)),
            ]),
          ),
        ),
      ]),
    );
  }
}

class _Welcome extends StatelessWidget {
  const _Welcome({required this.st, required this.disabled, required this.onPick, required this.onFill});

  final Map st;
  final bool disabled;
  final void Function(String) onPick;
  final void Function(String) onFill;

  @override
  Widget build(BuildContext context) {
    final groups = ((st['suggestions'] as List?) ?? []).cast<Map>();
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Icon(Icons.auto_awesome, size: 34, color: C.primary),
        const SizedBox(height: 8),
        Text(t('Nima bilmoqchisiz?'), textAlign: TextAlign.center, style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
        const SizedBox(height: 6),
        Text(
          t("Buyurtmalar, ombor, moliya, xodimlar va dastur bilan ishlash bo'yicha so'rang. Siz ko'ra oladigan ma'lumotlardan javob beradi, hech narsani o'zgartirmaydi."),
          textAlign: TextAlign.center,
          style: TextStyle(color: C.muted),
        ),
        for (final g in groups) ...[
          SectionTitle(t('${g['group']}')),
          for (final s in ((g['items'] as List?) ?? []))
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(alignment: Alignment.centerLeft, padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12)),
                onPressed: disabled ? null : () => g['group'] == 'Amal' ? onFill(t('$s')) : onPick(t('$s')),
                child: Text(t('$s'), style: const TextStyle(fontWeight: FontWeight.w500)),
              ),
            ),
        ],
      ]),
    );
  }
}

class _Question extends StatelessWidget {
  const _Question({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) => Align(
        alignment: Alignment.centerRight,
        child: Container(
          margin: const EdgeInsets.only(bottom: 12, left: 48),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(color: C.primary, borderRadius: BorderRadius.circular(16)),
          child: SelectableText(text, style: const TextStyle(color: Colors.white, fontSize: 15)),
        ),
      );
}

class _Steps extends StatelessWidget {
  const _Steps({required this.steps, this.live = false});

  final List steps;
  final bool live;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 6, runSpacing: 6, children: [
        for (final s in steps.cast<Map>())
          ActionChip(
            visualDensity: VisualDensity.compact,
            avatar: Icon(s['ok'] == true ? Icons.check : Icons.error_outline, size: 15, color: s['ok'] == true ? C.green : C.amber),
            label: Text(t('${s['source'] ?? s['label'] ?? ''}'), style: const TextStyle(fontSize: 12)),
            onPressed: s['page'] != null && s['ok'] == true ? () => openSiteLink(context, '${s['page']}') : null,
          ),
        if (live)
          Chip(
            visualDensity: VisualDensity.compact,
            avatar: const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
            label: Text(steps.isNotEmpty ? t('Javob yozilmoqda…') : t("Ma'lumot qidirilmoqda…"), style: const TextStyle(fontSize: 12)),
          ),
      ]);
}

class _Bot extends StatelessWidget {
  const _Bot({required this.child, this.warn = false});

  final Widget child;
  final bool warn;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          CircleAvatar(
            radius: 14,
            backgroundColor: warn ? C.amberBg : C.tint,
            child: Icon(warn ? Icons.error_outline : Icons.auto_awesome, size: 15, color: warn ? C.amber : C.primary),
          ),
          const SizedBox(width: 10),
          Expanded(child: child),
        ]),
      );
}

class _Answer extends StatelessWidget {
  const _Answer({required this.m, required this.run, required this.readOnly});

  final Map<String, dynamic> m;
  final Map? run;
  final bool readOnly;

  @override
  Widget build(BuildContext context) {
    final steps = (run?['steps'] as List?) ?? [];
    final acts = ((run?['actions'] as List?) ?? []).cast<Map>();
    return _Bot(
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (steps.isNotEmpty) ...[_Steps(steps: steps), const SizedBox(height: 8)],
        MiniMarkdown(text: '${m['text'] ?? ''}'),
        for (final a in acts) Padding(padding: const EdgeInsets.only(top: 10), child: AiActionCard(action: a.cast<String, dynamic>(), readOnly: readOnly)),
        const SizedBox(height: 4),
        Row(children: [
          Text(_dateTime(m['created_at']), style: TextStyle(color: C.muted, fontSize: 12)),
          const Spacer(),
          TextButton.icon(
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: '${m['text'] ?? ''}'));
              if (context.mounted) toast(context, t('Nusxa olindi'));
            },
            icon: const Icon(Icons.copy, size: 15),
            label: Text(t('Nusxa')),
          ),
        ]),
      ]),
    );
  }
}

/// Oxirgi savol: javob kutilmoqda, xato yoki to'xtatilgan
class _Tail extends StatelessWidget {
  const _Tail({required this.last, required this.run});

  final Map<String, dynamic> last;
  final Map<String, dynamic>? run;

  @override
  Widget build(BuildContext context) {
    if (run != null) return _Bot(child: _Steps(steps: (run!['steps'] as List?) ?? [], live: true));
    final r = last['run'] as Map?;
    if (last['role'] != 'user' || r == null) return const SizedBox.shrink();
    if (r['status'] == 'error') {
      return _Bot(
        warn: true,
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${r['error'] ?? t('Javob olinmadi')}', style: TextStyle(color: C.red)),
          Text(t('Savolni qayta yuboring yoki boshqacha yozing.'), style: TextStyle(color: C.muted, fontSize: 12)),
        ]),
      );
    }
    if (r['status'] == 'cancelled') return _Bot(child: Text(t("To'xtatildi"), style: TextStyle(color: C.muted)));
    return const SizedBox.shrink();
  }
}

// ================================================================ Tasdiqlash kartasi
class AiActionCard extends StatefulWidget {
  const AiActionCard({super.key, required this.action, required this.readOnly});

  final Map<String, dynamic> action;
  final bool readOnly;

  @override
  State<AiActionCard> createState() => _AiActionCardState();
}

class _AiActionCardState extends State<AiActionCard> {
  late Map<String, dynamic> a = widget.action;
  bool busy = false, editing = false;
  Timer? _tick;

  @override
  void initState() {
    super.initState();
    _tick = Timer.periodic(const Duration(seconds: 15), (_) {
      if (mounted && a['status'] == 'pending') setState(() {});
    });
  }

  @override
  void didUpdateWidget(covariant AiActionCard old) {
    super.didUpdateWidget(old);
    if (old.action != widget.action) a = widget.action;
  }

  @override
  void dispose() {
    _tick?.cancel();
    super.dispose();
  }

  int get left {
    final until = DateTime.tryParse('${a['expires_at'] ?? ''}');
    if (until == null) return 10;
    return (until.difference(DateTime.now()).inSeconds / 60).ceil().clamp(0, 10);
  }

  Future<void> act(String what) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      final d = ((await Api.post('/ai/actions/${a['id']}/$what/')) as Map).cast<String, dynamic>();
      if (!mounted) return;
      setState(() => a = d);
      if (d['status'] == 'done') toast(context, t('Bajarildi'));
      if (d['status'] == 'error' || d['status'] == 'expired') toast(context, '${d['error'] ?? t('Bajarilmadi')}', error: true);
    } on ApiError catch (e) {
      if (mounted) toast(context, e.message, error: true);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final status = '${a['status']}';
    final pending = status == 'pending';
    final expired = pending && left <= 0;
    final done = status == 'done';
    final color = done ? C.green : (status == 'error' || status == 'cancelled' || expired ? C.muted : C.primary);
    final lines = ((a['lines'] as List?) ?? []).cast<List>();
    final form = ((a['form'] as List?) ?? []).cast<Map>();
    final result = a['result'] as Map?;
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: C.surface,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: done ? C.green : (pending && !expired ? C.primary : C.border), width: pending && !expired ? 1.5 : 1),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Icon(done ? Icons.check_circle_outline : Icons.bolt_rounded, size: 18, color: color),
          const SizedBox(width: 6),
          Expanded(child: Text(t('${a['title'] ?? ''}'), style: const TextStyle(fontWeight: FontWeight.w700))),
          Pill(expired ? t('Eskirdi') : t('${a['status_display'] ?? ''}'), color: color),
        ]),
        const SizedBox(height: 8),
        for (final l in lines)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SizedBox(width: 110, child: Text(t('${l[0]}'), style: TextStyle(color: C.muted, fontSize: 13))),
              Expanded(child: Text('${l[1]}', style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500))),
            ]),
          ),
        if ('${a['note'] ?? ''}'.isNotEmpty)
          Container(
            margin: const EdgeInsets.only(top: 6),
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(color: C.surface2, borderRadius: BorderRadius.circular(8)),
            child: Text('${a['note']}', style: const TextStyle(fontSize: 13)),
          ),
        if (status == 'error') Padding(padding: const EdgeInsets.only(top: 6), child: Text('${a['error'] ?? ''}', style: TextStyle(color: C.red))),
        if (status == 'expired')
          Padding(padding: const EdgeInsets.only(top: 6), child: Text('${a['error'] ?? t("Qoralama eskirdi — AI dan qayta so'rang")}', style: TextStyle(color: C.muted, fontSize: 12))),
        if (done)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Row(children: [
              Icon(Icons.check, size: 15, color: C.green),
              const SizedBox(width: 4),
              Expanded(child: Text('${t('Bajarildi')} · ${_dateTime(a['confirmed_at'])}', style: TextStyle(color: C.green, fontSize: 13))),
              if (result?['url'] != null)
                TextButton(onPressed: () => openSiteLink(context, '${result!['url']}'), child: Text('${result?['label'] ?? t('Ochish')} →')),
            ]),
          ),
        if (pending && !expired && editing)
          _ActionEditForm(
            a: a,
            onClose: () => setState(() => editing = false),
            onSaved: (d) {
              setState(() {
                a = d;
                editing = false;
              });
              toast(context, t('Qoralama yangilandi'));
            },
          ),
        if (pending && !expired && !editing) ...[
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: busy || widget.readOnly ? null : () => act('confirm'),
            icon: const Icon(Icons.check),
            label: Text('${t('Tasdiqlash')}${a['amount'] != null ? ' · ${_amountText(a)}' : ''}'),
          ),
          const SizedBox(height: 6),
          Row(children: [
            if (form.isNotEmpty && !widget.readOnly)
              Expanded(
                child: OutlinedButton.icon(onPressed: busy ? null : () => setState(() => editing = true), icon: const Icon(Icons.edit_outlined, size: 18), label: Text(t("O'zgartirish"))),
              ),
            if (form.isNotEmpty && !widget.readOnly) const SizedBox(width: 8),
            Expanded(child: TextButton(onPressed: busy ? null : () => act('cancel'), child: Text(t('Bekor')))),
          ]),
          Text('${t('Tasdiqlamaguningizcha hech narsa yozilmaydi.')} ${t('Qoralama {n} daqiqa amal qiladi.', {'n': left})}',
              style: TextStyle(color: C.muted, fontSize: 12)),
        ],
      ]),
    );
  }
}

/// «O'zgartirish»: kartaning o'zida qiymatlarni tuzatish — qoralama qaytadan tekshiriladi, hali bajarilmaydi
class _ActionEditForm extends StatefulWidget {
  const _ActionEditForm({required this.a, required this.onSaved, required this.onClose});

  final Map<String, dynamic> a;
  final void Function(Map<String, dynamic>) onSaved;
  final VoidCallback onClose;

  @override
  State<_ActionEditForm> createState() => _ActionEditFormState();
}

class _ActionEditFormState extends State<_ActionEditForm> {
  late final form = ((widget.a['form'] as List?) ?? []).cast<Map>();
  late final vals = {for (final f in form) '${f['name']}': '${f['value'] ?? ''}'};
  late final ctl = {for (final f in form) if (f['type'] != 'select') '${f['name']}': TextEditingController(text: '${f['value'] ?? ''}')};
  String err = '';
  bool busy = false;

  (String, String) _opt(dynamic o) => o is List ? ('${o[0]}', '${o[1]}') : ('$o', '$o');

  Future<void> save() async {
    if (busy) return;
    setState(() => busy = true);
    for (final e in ctl.entries) {
      vals[e.key] = e.value.text.trim();
    }
    try {
      final d = ((await Api.post('/ai/actions/${widget.a['id']}/update/', {'values': vals})) as Map).cast<String, dynamic>();
      widget.onSaved(d);
    } on ApiError catch (e) {
      if (mounted) setState(() => err = e.message);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(top: 10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final f in form)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: f['type'] == 'select'
                  ? DropdownButtonFormField<String>(
                      initialValue: ((f['options'] as List?) ?? []).map(_opt).any((o) => o.$1 == vals['${f['name']}']) ? vals['${f['name']}'] : null,
                      isExpanded: true,
                      decoration: InputDecoration(labelText: t('${f['label']}'), isDense: true),
                      items: [
                        for (final o in ((f['options'] as List?) ?? []).map(_opt)) DropdownMenuItem(value: o.$1, child: Text(t(o.$2), overflow: TextOverflow.ellipsis)),
                      ],
                      onChanged: (v) => setState(() {
                        vals['${f['name']}'] = v ?? '';
                        err = '';
                      }),
                    )
                  : TextField(
                      controller: ctl['${f['name']}'],
                      keyboardType: f['type'] == 'number' ? const TextInputType.numberWithOptions(decimal: true) : TextInputType.text,
                      inputFormatters: f['type'] == 'number' ? numFmt : null,
                      decoration: InputDecoration(labelText: t('${f['label']}'), hintText: f['type'] == 'date' ? 'YYYY-MM-DD' : null, isDense: true),
                      onChanged: (_) => setState(() => err = ''),
                    ),
            ),
          if (err.isNotEmpty) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text(err, style: TextStyle(color: C.red))),
          Row(children: [
            Expanded(child: FilledButton.icon(onPressed: busy ? null : save, icon: const Icon(Icons.check), label: Text(t('Saqlash')))),
            const SizedBox(width: 8),
            Expanded(child: TextButton(onPressed: busy ? null : widget.onClose, child: Text(t('Bekor qilish')))),
          ]),
        ]),
      );
}

// ================================================================ Amallar jurnali
class AiActionsLog extends StatefulWidget {
  const AiActionsLog({super.key});

  @override
  State<AiActionsLog> createState() => _AiActionsLogState();
}

class _AiActionsLogState extends State<AiActionsLog> {
  late String scope = Session.I.can('ai.log') ? 'all' : 'mine';
  DateTime month = DateTime(DateTime.now().year, DateTime.now().month);
  int stamp = 0;

  static const _stats = [('done', 'Bajarildi'), ('pending', 'Tasdiq kutilmoqda'), ('cancelled', 'Bekor qilindi'), ('expired', 'Eskirdi'), ('error', 'Xato')];

  @override
  Widget build(BuildContext context) {
    final m = '${month.year}-${month.month.toString().padLeft(2, '0')}';
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
        child: Row(children: [
          IconButton(onPressed: () => setState(() => month = DateTime(month.year, month.month - 1)), icon: const Icon(Icons.chevron_left), tooltip: t('Oldingi oy')),
          Expanded(child: Text(m, textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700))),
          IconButton(onPressed: () => setState(() => month = DateTime(month.year, month.month + 1)), icon: const Icon(Icons.chevron_right), tooltip: t('Keyingi oy')),
          if (Session.I.can('ai.log'))
            SegmentedButton<String>(
              showSelectedIcon: false,
              segments: [ButtonSegment(value: 'all', label: SegText(t('Hammasi'))), ButtonSegment(value: 'mine', label: SegText(t('Meniki')))],
              selected: {scope},
              onSelectionChanged: (x) => setState(() => scope = x.first),
            ),
        ]),
      ),
      Expanded(
        child: Loader<Map<String, dynamic>>(
          key: ValueKey('$scope$m$stamp'),
          load: () async => ((await Api.get('/ai/actions/', query: {'scope': scope, 'month': m})) as Map).cast(),
          builder: (context, d, reload) {
            final rows = ((d['results'] as List?) ?? []).cast<Map>();
            final counts = (d['counts'] as Map?) ?? {};
            return ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
              Text(t("AI tayyorlagan va xodim tasdiqlagan amallar. Har biri kompaniya tarixida «AI orqali» belgisi bilan turadi"), style: TextStyle(color: C.muted, fontSize: 12)),
              const SizedBox(height: 8),
              Wrap(spacing: 6, runSpacing: 6, children: [
                for (final (k, l) in _stats)
                  if (counts[k] != null) Pill('${t(l)}: ${counts[k]}', color: k == 'done' ? C.green : (k == 'pending' ? C.primary : C.muted)),
              ]),
              const SizedBox(height: 8),
              if (rows.isEmpty) Padding(padding: const EdgeInsets.only(top: 40), child: EmptyView(text: t("Bu oyda AI orqali amal bo'lmagan"))),
              for (final a in rows)
                Card(
                  child: ListTile(
                    title: Text(t('${a['title'] ?? ''}'), style: const TextStyle(fontWeight: FontWeight.w600)),
                    subtitle: Text([
                      _dateTime(a['confirmed_at'] ?? a['created_at']),
                      if (scope == 'all' && a['user_name'] != null) '${a['user_name']}',
                      ...((a['lines'] as List?) ?? []).take(2).map((l) => '${(l as List)[1]}'),
                      if (a['status'] == 'error' && a['error'] != null) '${a['error']}',
                    ].join(' · ')),
                    trailing: Column(mainAxisAlignment: MainAxisAlignment.center, crossAxisAlignment: CrossAxisAlignment.end, children: [
                      Pill(t('${a['status_display'] ?? ''}'), color: a['status'] == 'done' ? C.green : (a['status'] == 'pending' ? C.primary : C.muted)),
                      if (a['amount'] != null) Text(_amountText(a), style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600)),
                    ]),
                    onTap: a['status'] == 'done' && (a['result'] as Map?)?['url'] != null ? () => openSiteLink(context, '${(a['result'] as Map)['url']}') : null,
                  ),
                ),
            ]);
          },
        ),
      ),
    ]);
  }
}

// ================================================================ Kichik markdown (saytdagi kabi): sarlavha, ro'yxat, jadval, qalin, kod, havola
class MiniMarkdown extends StatelessWidget {
  const MiniMarkdown({super.key, required this.text});

  final String text;

  static final _inline = RegExp(r'(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))');
  static List<String> _cells(String l) => l.trim().replaceAll(RegExp(r'^\||\|$'), '').split('|').map((c) => c.trim()).toList();
  static bool _isSep(String l) => RegExp(r'^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$').hasMatch(l);

  List<InlineSpan> _spans(BuildContext context, String s, TextStyle base) {
    final out = <InlineSpan>[];
    var last = 0;
    for (final m in _inline.allMatches(s)) {
      if (m.start > last) out.add(TextSpan(text: s.substring(last, m.start)));
      final tok = m.group(0)!;
      if (tok.startsWith('**')) {
        out.add(TextSpan(text: tok.substring(2, tok.length - 2), style: const TextStyle(fontWeight: FontWeight.w700)));
      } else if (tok.startsWith('`')) {
        out.add(TextSpan(text: tok.substring(1, tok.length - 1), style: TextStyle(fontFamily: 'monospace', backgroundColor: C.surface2)));
      } else {
        final lm = RegExp(r'^\[([^\]]+)\]\(([^)\s]+)\)$').firstMatch(tok)!;
        final href = lm.group(2)!;
        out.add(WidgetSpan(
          alignment: PlaceholderAlignment.baseline,
          baseline: TextBaseline.alphabetic,
          child: GestureDetector(
            onTap: () => openSiteLink(context, href),
            child: Text(lm.group(1)!, style: base.copyWith(color: C.primary, decoration: TextDecoration.underline, decorationColor: C.primary)),
          ),
        ));
      }
      last = m.end;
    }
    if (last < s.length) out.add(TextSpan(text: s.substring(last)));
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final base = TextStyle(fontSize: 15, height: 1.4, color: C.text);
    final lines = text.split('\n');
    final blocks = <Widget>[];
    Widget para(String s, {TextStyle? style}) => Text.rich(TextSpan(style: style ?? base, children: _spans(context, s, style ?? base)));
    for (var i = 0; i < lines.length; i++) {
      final l = lines[i];
      if (l.trim().isEmpty) continue;
      // jadval
      if (l.contains('|') && i + 1 < lines.length && _isSep(lines[i + 1])) {
        final head = _cells(l);
        final rows = <List<String>>[];
        i += 2;
        while (i < lines.length && lines[i].contains('|') && lines[i].trim().isNotEmpty) {
          rows.add(_cells(lines[i]));
          i++;
        }
        i--;
        blocks.add(SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            headingRowHeight: 36,
            dataRowMinHeight: 32,
            dataRowMaxHeight: 48,
            columnSpacing: 16,
            horizontalMargin: 8,
            columns: [for (final h in head) DataColumn(label: Text(h, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13)))],
            rows: [
              for (final r in rows)
                DataRow(cells: [for (var c = 0; c < head.length; c++) DataCell(para(c < r.length ? r[c] : '', style: base.copyWith(fontSize: 13)))]),
            ],
          ),
        ));
        continue;
      }
      final h = RegExp(r'^(#{1,4})\s+(.*)$').firstMatch(l);
      if (h != null) {
        blocks.add(para(h.group(2)!, style: base.copyWith(fontWeight: FontWeight.w800, fontSize: h.group(1)!.length <= 2 ? 17 : 15.5)));
        continue;
      }
      final li = RegExp(r'^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$').firstMatch(l);
      if (li != null) {
        blocks.add(Padding(
          padding: const EdgeInsets.only(left: 4),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            SizedBox(width: 20, child: Text(li.group(1) != null ? '${li.group(1)}.' : '•', style: base)),
            Expanded(child: para(li.group(2)!)),
          ]),
        ));
        continue;
      }
      blocks.add(para(l));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final b in blocks) Padding(padding: const EdgeInsets.only(bottom: 6), child: b),
    ]);
  }
}
