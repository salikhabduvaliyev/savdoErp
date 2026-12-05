// Dizayn tizimi (docs/ux/mobil-ilova.html, 10-bo'lim): saytdagi index.css ranglari bilan bir xil.
import 'package:material_ui/material_ui.dart';

class C {
  static const primary = Color(0xFF2563EB);
  static const navy = Color(0xFF0F2557);
  static const bg = Color(0xFFF1F4F9);
  static const green = Color(0xFF0A7A43);
  static const amber = Color(0xFF8A5A00);
  static const amberBg = Color(0xFFFFF4DB);
  static const red = Color(0xFFC0291D);
  static const redBg = Color(0xFFFDECEA);
  static const border = Color(0xFFDDE3EC);
  static const muted = Color(0xFF64748B);
  static const text = Color(0xFF0F172A);
}

ThemeData buildTheme() {
  const radius = 12.0;
  final base = ThemeData(useMaterial3: true, colorScheme: ColorScheme.fromSeed(seedColor: C.primary, primary: C.primary, surface: Colors.white));
  return base.copyWith(
    scaffoldBackgroundColor: C.bg,
    appBarTheme: const AppBarTheme(backgroundColor: C.bg, foregroundColor: C.text, elevation: 0, scrolledUnderElevation: 0,
        titleTextStyle: TextStyle(fontSize: 20, fontWeight: FontWeight.w700, color: C.text)),
    textTheme: base.textTheme.apply(bodyColor: C.text, displayColor: C.text),
    cardTheme: CardThemeData(
      color: Colors.white, elevation: 0, margin: EdgeInsets.zero, clipBehavior: Clip.antiAlias, // bosish izi burchakdan chiqmasin
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14), side: const BorderSide(color: C.border)),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52), textStyle: const TextStyle(fontSize: 16, fontWeight: FontWeight.w600),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(radius))),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(48), side: const BorderSide(color: C.border),
          textStyle: const TextStyle(fontSize: 15, fontWeight: FontWeight.w600), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(radius))),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true, fillColor: Colors.white, contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 14),
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(radius), borderSide: const BorderSide(color: C.border)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(radius), borderSide: const BorderSide(color: C.border)),
    ),
    navigationBarTheme: const NavigationBarThemeData(backgroundColor: Colors.white, indicatorColor: Color(0xFFDCE7FD), height: 66),
    chipTheme: base.chipTheme.copyWith(side: const BorderSide(color: C.border), shape: const StadiumBorder()),
    dividerTheme: const DividerThemeData(color: C.border, space: 1),
  );
}

/// Raqamlar ustunda tekis turishi uchun
const tabular = [FontFeature.tabularFigures()];
