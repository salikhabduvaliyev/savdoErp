// Ko'proq: pastki menyuga sig'magan bo'limlar va profil. Ruxsati yo'q bo'lim ko'rinmaydi.
// Ilovada hali yo'q bo'limlar uchun — saytni ochish (to'liq versiya kompyuter va brauzerda).
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import 'profile.dart';
import 'shell.dart';

class MoreScreen extends StatelessWidget {
  const MoreScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final all = allowedSections();
    final inBar = barSections(all).map((x) => x.id).toSet();
    final rest = all.where((x) => !inBar.contains(x.id));
    return ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
      Card(
        child: Column(children: [
          for (final s in rest)
            ListTile(
              leading: Icon(s.icon, color: C.primary),
              title: Text(s.label),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (ctx) => Scaffold(appBar: AppBar(title: Text(s.label)), body: s.builder(ctx)))),
            ),
          ListTile(
            leading: const Icon(Icons.person_outline, color: C.primary),
            title: Text(t('Profil')),
            subtitle: Text(t('Til, parol, chiqish')),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => Scaffold(appBar: AppBar(title: Text(t('Profil'))), body: const ProfileScreen()))),
          ),
        ]),
      ),
      const SizedBox(height: 14),
      Card(
        child: ListTile(
          leading: const Icon(Icons.open_in_browser, color: C.muted),
          title: Text(t("Saytni ochish")),
          subtitle: Text(t('Moliya, xodimlar, sozlamalar va boshqa bo\'limlar — to\'liq versiyada')),
          onTap: () => launchUrl(Uri.parse(Api.base), mode: LaunchMode.externalApplication),
        ),
      ),
    ]);
  }
}
