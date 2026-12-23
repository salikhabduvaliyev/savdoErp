// Profil: til, parolni o'zgartirish, chiqish (token telefondan o'chiriladi), ilova versiyasi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../main.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'guide.dart';
import 'shell.dart';

class ProfileScreen extends StatelessWidget {
  const ProfileScreen({super.key});

  // til, rejim va menyu o'zgarsa — sahifa darhol yangilanadi (u alohida oynada ochilgan bo'lishi mumkin)
  @override
  Widget build(BuildContext context) => ListenableBuilder(listenable: Session.I, builder: (context, _) => _build(context));

  Widget _build(BuildContext context) {
    final s = Session.I;
    final me = s.me ?? {};
    final name = '${me['full_name'] ?? me['username'] ?? ''}';
    final initials = name.trim().split(RegExp(r'\s+')).where((x) => x.isNotEmpty).take(2).map((x) => x[0].toUpperCase()).join();
    return ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 24), children: [
      Card(
        child: ListTile(
          contentPadding: const EdgeInsets.all(14),
          leading: CircleAvatar(radius: 26, backgroundColor: C.tint, child: Text(initials, style: TextStyle(fontWeight: FontWeight.w800, color: C.primary))),
          title: Text(name, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
          subtitle: Text([me['username'], me['role_name'], me['department_name']].where((x) => x != null && '$x'.isNotEmpty).join(' · ')),
        ),
      ),
      const SizedBox(height: 12),
      Card(
        child: Column(children: [
          ListTile(
            leading: const Icon(Icons.language),
            title: Text(t('Til')),
            subtitle: Padding(
              padding: const EdgeInsets.only(top: 8),
              child: SegmentedButton<String>(
                segments: [for (final (code, _, short) in langs) ButtonSegment(value: code, label: SegText(short))],
                selected: {lang},
                showSelectedIcon: false,
                onSelectionChanged: (v) => s.setLang(v.first),
              ),
            ),
          ),
          const Divider(),
          ListTile(
            leading: const Icon(Icons.dark_mode_outlined),
            title: Text(t('Rejim')),
            subtitle: Padding(
              padding: const EdgeInsets.only(top: 8),
              child: SegmentedButton<String>(
                segments: [
                  ButtonSegment(value: 'light', label: SegText(t("Yorug'"))),
                  ButtonSegment(value: 'dark', label: SegText(t('Tungi'))),
                  ButtonSegment(value: 'system', label: SegText(t('Tizim'))),
                ],
                selected: {s.themeMode},
                showSelectedIcon: false,
                onSelectionChanged: (v) => s.setTheme(v.first),
              ),
            ),
          ),
          const Divider(),
          ListTile(
            leading: const Icon(Icons.space_dashboard_outlined),
            title: Text(t('Pastki menyu')),
            subtitle: Text(s.tabs == null ? t('Rolga qarab avtomatik') : t("{n} ta bo'lim tanlangan", {'n': s.tabs!.length})),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const TabsSetupScreen())),
          ),
          const Divider(),
          ListTile(
            leading: const Icon(Icons.menu_book_outlined),
            title: Text(t("Qo'llanma")),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.push(
                context, MaterialPageRoute(builder: (_) => Scaffold(appBar: AppBar(title: Text(t("Qo'llanma"))), body: const GuideScreen()))),
          ),
          const Divider(),
          ListTile(
            leading: const Icon(Icons.lock_outline),
            title: Text(t("Parolni o'zgartirish")),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => showDialog(context: context, builder: (_) => const _PasswordDialog()),
          ),
          const Divider(),
          ListTile(
            leading: Icon(Icons.logout, color: C.red),
            title: Text(t('Chiqish'), style: TextStyle(color: C.red)),
            onTap: () async {
              final ok = await showDialog<bool>(
                context: context,
                builder: (ctx) => AlertDialog(
                  title: Text(t('Chiqilsinmi?')),
                  content: Text(t('Keyingi safar login va parolni qayta kiritasiz.')),
                  actions: [
                    TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text(t('Qolish'))),
                    FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text(t('Chiqish'))),
                  ],
                ),
              );
              if (ok == true) {
                if (context.mounted) Navigator.of(context).popUntil((r) => r.isFirst);
                await s.logout();
              }
            },
          ),
        ]),
      ),
      const SizedBox(height: 16),
      Text('Akfa ERP $appVersion · Android', textAlign: TextAlign.center, style: TextStyle(color: C.muted, fontSize: 12)),
      Text(s.company['name'] as String? ?? '', textAlign: TextAlign.center, style: TextStyle(color: C.muted, fontSize: 12)),
    ]);
  }
}

class _PasswordDialog extends StatefulWidget {
  const _PasswordDialog();

  @override
  State<_PasswordDialog> createState() => _PasswordDialogState();
}

class _PasswordDialogState extends State<_PasswordDialog> {
  final old = TextEditingController();
  final nw = TextEditingController();
  String? error;
  bool busy = false;

  Future<void> save() async {
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await Api.post('/auth/me/password/', {'old_password': old.text, 'new_password': nw.text});
      if (!mounted) return;
      Navigator.pop(context);
      toast(context, t("Parol o'zgartirildi"));
    } on ApiError catch (e) {
      setState(() => error = e.message);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(t("Parolni o'zgartirish")),
        content: Column(mainAxisSize: MainAxisSize.min, children: [
          TextField(controller: old, obscureText: true, decoration: InputDecoration(labelText: t('Hozirgi parol'))),
          const SizedBox(height: 10),
          TextField(controller: nw, obscureText: true, decoration: InputDecoration(labelText: t('Yangi parol'))),
          if (error != null) Padding(padding: const EdgeInsets.only(top: 10), child: Text(error!, style: TextStyle(color: C.red))),
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(t('Bekor qilish'))),
          FilledButton(onPressed: busy ? null : save, child: Text(t('Saqlash'))),
        ],
      );
}
