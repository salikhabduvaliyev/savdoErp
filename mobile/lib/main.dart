// Akfa ERP — Android ilova. Lokal baza yo'q: hamma ma'lumot saytdagi serverdan jonli olinadi.
// Ishga tushish: sozlama fayli (server manzili, eng kichik versiya) → saqlangan token bilan kirish → rolga qarab menyu.
import 'package:material_ui/material_ui.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import 'config.dart';
import 'core/api.dart';
import 'core/i18n.dart';
import 'core/refs.dart';
import 'core/session.dart';
import 'screens/login.dart';
import 'screens/shell.dart';
import 'ui/theme.dart';
import 'ui/widgets.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AkfaApp());
}

/// Rejim: Session.themeMode (system | light | dark). Tizim rejimi telefon sozlamasidan, o'zgarsa — darhol.
bool resolveDark(String mode) =>
    mode == 'dark' || (mode == 'system' && WidgetsBinding.instance.platformDispatcher.platformBrightness == Brightness.dark);

class AkfaApp extends StatefulWidget {
  const AkfaApp({super.key});

  @override
  State<AkfaApp> createState() => _AkfaAppState();
}

class _AkfaAppState extends State<AkfaApp> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    Session.I.addListener(_changed);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    Session.I.removeListener(_changed);
    super.dispose();
  }

  void _changed() {
    if (mounted) setState(() {});
  }

  @override
  void didChangePlatformBrightness() {
    if (Session.I.themeMode == 'system') Session.I.refreshLook();
  }

  @override
  Widget build(BuildContext context) {
    C.dark = resolveDark(Session.I.themeMode);
    return MaterialApp(
      title: 'Akfa ERP',
      theme: buildTheme(),
      debugShowCheckedModeBanner: false,
      // kalendar, soat va tizim tugmalari ("Bekor qilish", "OK") ilova tilida
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('uz'), Locale('ru')],
      locale: Locale(lang == 'ru' ? 'ru' : 'uz'),
      // bo'sh joyga bosilsa klaviatura yopiladi (tugma va maydonlar o'z bosilishini oladi — ichkisi yutadi)
      builder: (context, child) => GestureDetector(
        behavior: HitTestBehavior.translucent,
        onTap: () => FocusManager.instance.primaryFocus?.unfocus(),
        child: child,
      ),
      home: const Boot(),
    );
  }
}

String appVersion = '1.0.0';
RemoteConfig? remoteConfig;

class Boot extends StatefulWidget {
  const Boot({super.key});

  @override
  State<Boot> createState() => _BootState();
}

class _BootState extends State<Boot> {
  bool ready = false;
  ApiError? error;

  @override
  void initState() {
    super.initState();
    Session.I.addListener(_changed); // kirish/chiqish — Boot const, shuning uchun o'zi tinglaydi
    start();
  }

  void _changed() {
    if (!Session.I.loggedIn) {
      // boshqa foydalanuvchi kirsa — eski ma'lumot ko'rinmasin
      Loader.clearCache();
      Refs.clear();
    }
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    Session.I.removeListener(_changed);
    super.dispose();
  }

  Future<void> start() async {
    setState(() {
      ready = false;
      error = null;
    });
    appVersion = (await PackageInfo.fromPlatform()).version;
    final cfg = await RemoteConfig.load();
    remoteConfig = cfg;
    Api.base = cfg.api;
    try {
      await Session.I.restore();
    } on ApiError catch (e) {
      if (e.network) error = e;
    }
    Session.I.refreshLook(); // saqlangan rejim — butun ilova shu rangda
    if (mounted) setState(() => ready = true);
  }

  @override
  Widget build(BuildContext context) {
    if (!ready) return const Scaffold(body: Center(child: CircularProgressIndicator()));
    final cfg = remoteConfig!;
    if (compareVersions(appVersion, cfg.minVersion) < 0) return UpdateScreen(cfg: cfg, current: appVersion);
    if (error != null) return Scaffold(body: SafeArea(child: ErrorView(error: error!, onRetry: start)));
    // til yoki rejim almashsa — ekranlar yangi til bilan qayta quriladi (const vidjetlar ham)
    return KeyedSubtree(key: ValueKey('$lang-${C.dark}'), child: Session.I.loggedIn ? const Shell() : const LoginScreen());
  }
}

/// Majburiy yangilanish: API o'zgarganda eski APK xato ishlamasligi uchun (min_version sozlama faylida).
class UpdateScreen extends StatelessWidget {
  const UpdateScreen({super.key, required this.cfg, required this.current});

  final RemoteConfig cfg;
  final String current;

  @override
  Widget build(BuildContext context) => Scaffold(
        body: SafeArea(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(children: [
              const Spacer(),
              CircleAvatar(radius: 34, backgroundColor: C.tint, child: Icon(Icons.system_update_rounded, size: 36, color: C.primary)),
              const SizedBox(height: 18),
              Text(t('Yangi versiya chiqdi'), style: const TextStyle(fontSize: 22, fontWeight: FontWeight.w800)),
              const SizedBox(height: 8),
              Text(cfg.notes.isNotEmpty ? cfg.notes : t('Ishlashni davom ettirish uchun ilovani yangilang.'),
                  textAlign: TextAlign.center, style: TextStyle(color: C.muted)),
              const Spacer(),
              FilledButton.icon(
                onPressed: cfg.apkUrl.isEmpty ? null : () => launchUrl(Uri.parse(cfg.apkUrl), mode: LaunchMode.externalApplication),
                icon: const Icon(Icons.download_rounded),
                label: Text(t('Yangilash')),
              ),
              const SizedBox(height: 8),
              Text(t('Sizdagi versiya {v}', {'v': current}), style: TextStyle(color: C.muted, fontSize: 12)),
            ]),
          ),
        ),
      );
}
