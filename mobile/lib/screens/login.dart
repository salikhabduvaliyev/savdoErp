// Kirish: saytdagi login va parol (ism@firma). Ro'yxatdan o'tish yo'q — kompaniyani integrator ulaydi.
// Xato bitta xabar bilan tugma ustida: qaysi maydon noto'g'ri ekanini aytmaymiz (xavfsizlik).
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import '../core/session.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final user = TextEditingController();
  final pass = TextEditingController();
  bool remember = true;
  bool hide = true;
  bool busy = false;
  String? error;

  Future<void> submit() async {
    if (busy) return;
    if (user.text.trim().isEmpty || pass.text.isEmpty) {
      setState(() => error = t('Login va parolni kiriting'));
      return;
    }
    setState(() {
      busy = true;
      error = null;
    });
    try {
      await Session.I.login(user.text, pass.text, remember);
    } on ApiError catch (e) {
      if (!mounted) return;
      setState(() => error = e.status == 401 || e.status == 400
          ? t("Login yoki parol noto'g'ri. Parolni unutgan bo'lsangiz, rahbaringizga murojaat qiling.")
          : e.message);
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(24, 48, 24, 24),
          children: [
            Row(children: [
              Image.asset('assets/brand/mark.png', width: 48, height: 48),
              const SizedBox(width: 12),
              Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Akfa ERP', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800)),
                Text('by Finora Systems', style: TextStyle(fontSize: 12, color: C.muted, letterSpacing: .5)),
              ]),
            ]),
            const SizedBox(height: 36),
            Text(t('Kirish'), style: const TextStyle(fontSize: 24, fontWeight: FontWeight.w800)),
            const SizedBox(height: 20),
            TextField(
              controller: user,
              keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              textInputAction: TextInputAction.next,
              decoration: InputDecoration(labelText: t('Login'), helperText: t('Login rahbaringiz bergan: ism@firma')),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: pass,
              obscureText: hide,
              onSubmitted: (_) => submit(),
              decoration: InputDecoration(
                labelText: t('Parol'),
                suffixIcon: IconButton(
                  tooltip: hide ? t("Parolni ko'rsatish") : t('Parolni yashirish'),
                  icon: Icon(hide ? Icons.visibility_outlined : Icons.visibility_off_outlined),
                  onPressed: () => setState(() => hide = !hide),
                ),
              ),
            ),
            CheckboxListTile(
              value: remember,
              onChanged: (v) => setState(() => remember = v ?? true),
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              title: Text(t('Shu telefonda eslab qolish')),
            ),
            if (error != null)
              Container(
                margin: const EdgeInsets.only(bottom: 12),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(color: C.redBg, borderRadius: BorderRadius.circular(10)),
                child: Text(error!, style: TextStyle(color: C.red, fontWeight: FontWeight.w600)),
              ),
            FilledButton(
              style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(56)),
              onPressed: busy ? null : submit,
              child: busy ? const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5, color: Colors.white)) : Text(t('Kirish')),
            ),
            const SizedBox(height: 14),
            Text(t('Parolni unutdingizmi? Rahbaringizga murojaat qiling'), textAlign: TextAlign.center, style: TextStyle(color: C.muted)),
            const SizedBox(height: 28),
            Center(
              child: SegmentedButton<String>(
                segments: [for (final (code, name, _) in langs) ButtonSegment(value: code, label: SegText(name))],
                showSelectedIcon: false,
                selected: {lang},
                onSelectionChanged: (s) => Session.I.setLang(s.first).then((_) => setState(() {})),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
