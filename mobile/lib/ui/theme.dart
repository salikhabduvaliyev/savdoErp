// Dizayn tizimi: saytdagi index.css ranglari bilan bir xil — yorug' (:root) va tungi ([data-theme="dark"]).
// Ranglar rejimga qarab o'zgaradi: C.dark ilova boshida va rejim almashganda o'rnatiladi, ekranlar qayta quriladi.
import 'package:material_ui/material_ui.dart';

class C {
  static bool dark = false;

  static Color _p(int light, int night) => Color(dark ? night : light);

  static Color get primary => _p(0xFF2563EB, 0xFF5B93FF);
  // to'ldirilgan tugma foni: tunda #5B93FF ustida oq yozuv 2.97:1 — to'qroq ko'k (4.6:1, saytdagi kabi)
  static Color get primaryBtn => _p(0xFF2563EB, 0xFF2F6FE6);
  static Color get navy => _p(0xFF0F2557, 0xFF1A2A52); // bosh plitka (oq yozuv bilan) — tunda ham ko'k
  static Color get bg => _p(0xFFF1F4F9, 0xFF0D121B);
  static Color get surface => _p(0xFFFFFFFF, 0xFF151B26); // karta, maydon
  static Color get surface2 => _p(0xFFE7ECF3, 0xFF1A2130); // kanban ustuni, ikkinchi qatlam
  static Color get tint => _p(0xFFDCE7FD, 0xFF1E2D4D); // tanlangan, ikonka foni
  static Color get track => _p(0xFFE2E8F0, 0xFF283244); // progress chizig'i
  static Color get green => _p(0xFF0A7A43, 0xFF3FD49B);
  static Color get greenBg => _p(0xFFE7F5EE, 0xFF143029);
  static Color get amber => _p(0xFF8A5A00, 0xFFFBBF3C);
  static Color get amberBg => _p(0xFFFFF4DB, 0xFF2F2814);
  static Color get red => _p(0xFFC0291D, 0xFFFF7A72);
  static Color get redBg => _p(0xFFFDECEA, 0xFF33191C);
  static Color get border => _p(0xFFDDE3EC, 0xFF283244);
  static Color get muted => _p(0xFF5F6B82, 0xFF8B97AD); // sayt --muted: fon ustida 4.9:1, kanban ustunida 4.5:1
  static Color get text => _p(0xFF0F172A, 0xFFE6EBF3);
  static Color get onNavyMuted => const Color(0xB3FFFFFF);
}

ThemeData buildTheme() {
  const radius = 12.0;
  final scheme = ColorScheme.fromSeed(
    seedColor: C.primary,
    brightness: C.dark ? Brightness.dark : Brightness.light,
    primary: C.primary,
    surface: C.surface,
    onSurface: C.text,
    error: C.red,
  );
  final base = ThemeData(useMaterial3: true, colorScheme: scheme);
  return base.copyWith(
    scaffoldBackgroundColor: C.bg,
    appBarTheme: AppBarTheme(backgroundColor: C.bg, foregroundColor: C.text, elevation: 0, scrolledUnderElevation: 0,
        titleTextStyle: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: C.text)),
    textTheme: base.textTheme.apply(bodyColor: C.text, displayColor: C.text),
    cardTheme: CardThemeData(
      color: C.surface, elevation: 0, margin: EdgeInsets.zero, clipBehavior: Clip.antiAlias, // bosish izi burchakdan chiqmasin
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: BorderSide(color: C.border)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52), backgroundColor: C.primaryBtn, foregroundColor: Colors.white,
          textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(radius))),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48), side: BorderSide(color: C.border), foregroundColor: C.primary,
          textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(radius))),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true, fillColor: C.surface, contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(radius), borderSide: BorderSide(color: C.border)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(radius), borderSide: BorderSide(color: C.border)),
    ),
    navigationBarTheme: NavigationBarThemeData(backgroundColor: C.surface, indicatorColor: C.tint, height: 66),
    bottomSheetTheme: BottomSheetThemeData(backgroundColor: C.surface, surfaceTintColor: Colors.transparent),
    dialogTheme: DialogThemeData(backgroundColor: C.surface, surfaceTintColor: Colors.transparent),
    // tanlov tugmalari: ichki chet kichik — tor ekranda ham matn sig'adi (matn SegText bilan bir qatorda qoladi)
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        padding: const WidgetStatePropertyAll(EdgeInsets.symmetric(horizontal: 8)),
        visualDensity: VisualDensity.compact,
        side: WidgetStatePropertyAll(BorderSide(color: C.border)),
      ),
    ),
    chipTheme: base.chipTheme.copyWith(side: BorderSide(color: C.border), shape: const StadiumBorder()),
    dividerTheme: DividerThemeData(color: C.border, space: 1),
  );
}

/// Raqamlar ustunda tekis turishi uchun
const tabular = [FontFeature.tabularFigures()];
