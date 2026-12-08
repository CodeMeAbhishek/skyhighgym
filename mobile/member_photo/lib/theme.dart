import 'package:flutter/material.dart';
import 'package:google_fonts/google_fonts.dart';

import 'models.dart';

Color parseHexColor(String hex, {Color fallback = const Color(0xFFF97316)}) {
  var h = hex.trim();
  if (h.startsWith('#')) h = h.substring(1);
  if (h.length == 3) {
    h = h.split('').map((c) => '$c$c').join();
  }
  if (h.length != 6) return fallback;
  try {
    return Color(int.parse('FF$h', radix: 16));
  } catch (_) {
    return fallback;
  }
}

ThemeData buildShgTheme(BrandInfo brand, {bool reduceMotion = false}) {
  final accent = parseHexColor(brand.accentColor);
  final onAccent = parseHexColor(
    brand.accentTextColor,
    fallback: Colors.white,
  );
  final scheme = ColorScheme.light(
    primary: accent,
    onPrimary: onAccent,
    secondary: accent.withValues(alpha: 0.85),
    onSecondary: onAccent,
    surface: const Color(0xFFF8FAFC),
    onSurface: const Color(0xFF0F172A),
    error: const Color(0xFFDC2626),
  );

  final base = ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: const Color(0xFFF1F5F9),
    appBarTheme: AppBarTheme(
      backgroundColor: accent,
      foregroundColor: onAccent,
      elevation: 0,
      centerTitle: false,
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: Colors.white,
      border: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Color(0xFFCBD5E1)),
      ),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: const BorderSide(color: Color(0xFFCBD5E1)),
      ),
      focusedBorder: OutlineInputBorder(
        borderRadius: BorderRadius.circular(12),
        borderSide: BorderSide(color: accent, width: 2),
      ),
      contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        minimumSize: const Size.fromHeight(52),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600, fontSize: 16),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        minimumSize: const Size.fromHeight(52),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    cardTheme: CardThemeData(
      color: Colors.white,
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(14),
        side: const BorderSide(color: Color(0xFFE2E8F0)),
      ),
    ),
  );

  final textTheme = GoogleFonts.barlowTextTheme(base.textTheme).apply(
    bodyColor: const Color(0xFF0F172A),
    displayColor: const Color(0xFF0F172A),
  );

  return base.copyWith(
    textTheme: textTheme,
    primaryTextTheme: GoogleFonts.barlowCondensedTextTheme(base.primaryTextTheme),
    pageTransitionsTheme: reduceMotion
        ? const PageTransitionsTheme(
            builders: {
              TargetPlatform.android: FadeUpwardsPageTransitionsBuilder(),
              TargetPlatform.iOS: FadeUpwardsPageTransitionsBuilder(),
            },
          )
        : base.pageTransitionsTheme,
  );
}
