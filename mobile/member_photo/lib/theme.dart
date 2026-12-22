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

/// Web desk palette (templates/base.html :root) — header is slate, gym accent for actions.
class ShgColors {
  static const primaryDark = Color(0xFF2C3E50);
  static const primaryLight = Color(0xFF34495E);
  static const textLight = Color(0xFFECF0F1);
  static const textDark = Color(0xFF2C3E50);
  static const bgLight = Color(0xFFF8F9FA);
  static const bgHover = Color(0xFFF1F5F9);
  static const success = Color(0xFF27AE60);
  static const danger = Color(0xFFE74C3C);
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
    secondary: ShgColors.primaryLight,
    onSecondary: ShgColors.textLight,
    secondaryContainer: accent.withValues(alpha: 0.22),
    onSecondaryContainer: ShgColors.textDark,
    surface: ShgColors.bgLight,
    onSurface: ShgColors.textDark,
    onSurfaceVariant: const Color(0xFF334155),
    error: ShgColors.danger,
  );

  final base = ThemeData(
    useMaterial3: true,
    colorScheme: scheme,
    scaffoldBackgroundColor: ShgColors.bgHover,
    appBarTheme: const AppBarTheme(
      backgroundColor: ShgColors.primaryDark,
      foregroundColor: ShgColors.textLight,
      elevation: 0,
      centerTitle: false,
    ),
    tabBarTheme: TabBarThemeData(
      labelColor: ShgColors.textLight,
      unselectedLabelColor: ShgColors.textLight.withValues(alpha: 0.7),
      indicatorColor: accent,
    ),
    chipTheme: ChipThemeData(
      backgroundColor: Colors.white,
      selectedColor: accent,
      checkmarkColor: onAccent,
      labelStyle: const TextStyle(
        color: ShgColors.textDark,
        fontWeight: FontWeight.w600,
      ),
      secondaryLabelStyle: TextStyle(
        color: onAccent,
        fontWeight: FontWeight.w700,
      ),
      side: const BorderSide(color: Color(0xFF94A3B8)),
    ),
    checkboxTheme: CheckboxThemeData(
      fillColor: WidgetStateProperty.resolveWith(
        (s) => s.contains(WidgetState.selected) ? accent : null,
      ),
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
    bodyColor: ShgColors.textDark,
    displayColor: ShgColors.textDark,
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
