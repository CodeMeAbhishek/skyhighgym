import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api_client.dart';
import 'models.dart';

class SessionController extends ChangeNotifier {
  SessionController({
    ApiClient? api,
    FlutterSecureStorage? storage,
  })  : _api = api ?? ApiClient(),
        _storage = storage ?? const FlutterSecureStorage();

  static const _tokenKey = 'shg_mobile_token';

  final ApiClient _api;
  final FlutterSecureStorage _storage;

  StaffUser? user;
  BrandInfo brand = const BrandInfo();
  bool photosEnabled = true;
  bool ready = false;
  bool busy = false;
  String? error;

  ApiClient get api => _api;
  bool get isLoggedIn => user != null;
  bool get canOpenVault => user?.canOpenVault == true;
  bool get canViewNotifications => user?.canViewNotifications == true;
  bool get canViewStaff => user?.canViewStaff == true;

  Future<void> bootstrap() async {
    ready = false;
    notifyListeners();
    final token = await _storage.read(key: _tokenKey);
    if (token == null || token.isEmpty) {
      ready = true;
      notifyListeners();
      return;
    }
    _api.setToken(token);
    try {
      final data = await _api.me();
      user = StaffUser.fromJson(data['user'] as Map<String, dynamic>);
      brand = BrandInfo.fromJson(data['brand'] as Map<String, dynamic>?);
      photosEnabled = data['photos_enabled'] != false;
    } on ApiException {
      await _clearToken();
      user = null;
    } catch (_) {
      await _clearToken();
      user = null;
    }
    ready = true;
    notifyListeners();
  }

  Future<bool> login(String email, String password) async {
    busy = true;
    error = null;
    notifyListeners();
    try {
      final data = await _api.login(email, password);
      final token = data['token'] as String;
      await _storage.write(key: _tokenKey, value: token);
      _api.setToken(token);
      user = StaffUser.fromJson(data['user'] as Map<String, dynamic>);
      brand = BrandInfo.fromJson(data['brand'] as Map<String, dynamic>?);
      photosEnabled = true;
      busy = false;
      notifyListeners();
      return true;
    } on ApiException catch (e) {
      error = e.message;
      busy = false;
      notifyListeners();
      return false;
    } catch (_) {
      error = 'Could not reach the server. Check your connection.';
      busy = false;
      notifyListeners();
      return false;
    }
  }

  Future<void> logout() async {
    try {
      await _api.logout();
    } catch (_) {}
    await _clearToken();
    user = null;
    error = null;
    notifyListeners();
  }

  Future<void> _clearToken() async {
    _api.setToken(null);
    await _storage.delete(key: _tokenKey);
  }
}
