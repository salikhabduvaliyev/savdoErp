// Ko'proq: pastki menyuga sig'magan bo'limlar — guruhlarga bo'lib (Moliya, Savdo, Ombor, ...), va profil.
// Ruxsati yo'q bo'lim ko'rinmaydi.
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';
import 'profile.dart';
import 'shell.dart';

class MoreScreen extends StatefulWidget {
  const MoreScreen({super.key});

  @override
  State<MoreScreen> createState() => _MoreScreenState();
}

class _MoreScreenState extends State<MoreScreen> {
  String q = '';

  @override
  Widget build(BuildContext context) {
    final all = allowedSections();
    final inBar = barSections(all).map((x) => x.id).toSet();
    final needle = q.trim().toLowerCase();
    // qidirilganda — hamma bo'limlar (pastki menyudagilar ham) bitta ro'yxatda
    final rest = needle.isEmpty ? all.where((x) => !inBar.contains(x.id)).toList() : all.where((x) => x.label.toLowerCase().contains(needle) || x.group.toLowerCase().contains(needle)).toList();
    final groups = <String, List<Section>>{};
    for (final x in rest) {
      groups.putIfAbsent(x.group, () => []).add(x);
    }
    final me = Session.I.me ?? {};
    return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
      TextField(
        decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t("Bo'limni qidirish"), isDense: true),
        onChanged: (x) => setState(() => q = x),
      ),
      const SizedBox(height: 10),
      if (needle.isEmpty) Card(
        child: ListTile(
          leading: CircleAvatar(backgroundColor: C.tint, child: Icon(Icons.person_outline, color: C.primary)),
          title: Text('${me['full_name'] ?? me['username'] ?? t('Profil')}', style: const TextStyle(fontWeight: FontWeight.w700)),
          subtitle: Text(t('Til, rejim, pastki menyu, parol')),
          trailing: const Icon(Icons.chevron_right),
          onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => Scaffold(appBar: AppBar(title: Text(t('Profil'))), body: const ProfileScreen()))),
        ),
      ),
      for (final e in groups.entries) ...[
        if (e.key.isNotEmpty) SectionTitle(e.key) else const SizedBox(height: 12),
        Card(
          child: Column(children: [
            for (final (i, s) in e.value.indexed) ...[
              if (i > 0) const Divider(height: 1),
              ListTile(
                leading: Icon(s.icon, color: C.primary),
                title: Text(s.label),
                trailing: const Icon(Icons.chevron_right),
                onTap: () => Navigator.push(context, MaterialPageRoute(builder: (ctx) => Scaffold(appBar: AppBar(title: Text(s.label)), body: s.builder(ctx)))),
              ),
            ],
          ]),
        ),
      ],
      const SizedBox(height: 14),
      Card(
        child: ListTile(
          leading: Icon(Icons.open_in_browser, color: C.muted),
          title: Text(t("Saytni ochish")),
          subtitle: Text(t("To'liq versiya — kompyuter va brauzerda")),
          onTap: () => launchUrl(Uri.parse(Api.base), mode: LaunchMode.externalApplication),
        ),
      ),
    ]);
  }
}
