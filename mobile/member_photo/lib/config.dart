/// API base URL. Override at build time:
/// `flutter run --dart-define=API_BASE=http://10.0.2.2:8000`
class AppConfig {
  static const String apiBase = String.fromEnvironment(
    'API_BASE',
    defaultValue: 'https://app.skyhighgym.fitness',
  );

  static String get mobileApiRoot => '$apiBase/api/mobile';
}
