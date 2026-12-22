import 'package:flutter/foundation.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'api_client.dart';
import 'models.dart';

/// Android status-bar alerts for the owner/developer inbox.
///
/// These are local notifications posted while SHG Photos is running.
/// Android 13+ asks for POST_NOTIFICATIONS before the first tray alert.
class OwnerAlerts {
  OwnerAlerts._();

  static final FlutterLocalNotificationsPlugin _plugin =
      FlutterLocalNotificationsPlugin();
  static const _storage = FlutterSecureStorage();
  static const _seenKey = 'owner_alert_seen_ids';
  static const _channelId = 'shg_owner_inbox';
  static bool _ready = false;
  static bool _asked = false;

  static Future<void> ensureReady() async {
    if (_ready || kIsWeb) return;
    const android = AndroidInitializationSettings('@mipmap/ic_launcher');
    await _plugin.initialize(const InitializationSettings(android: android));
    final androidPlugin = _plugin.resolvePlatformSpecificImplementation<
        AndroidFlutterLocalNotificationsPlugin>();
    await androidPlugin?.createNotificationChannel(
      const AndroidNotificationChannel(
        _channelId,
        'Owner alerts',
        description: 'Login, OTP, and SMS logs for gym owners',
        importance: Importance.high,
      ),
    );
    _ready = true;
  }

  static Future<bool> requestPermission() async {
    try {
      await ensureReady();
      if (_asked) {
        final androidPlugin = _plugin.resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin>();
        return await androidPlugin?.areNotificationsEnabled() ?? true;
      }
      _asked = true;
      final androidPlugin = _plugin.resolvePlatformSpecificImplementation<
          AndroidFlutterLocalNotificationsPlugin>();
      final granted = await androidPlugin?.requestNotificationsPermission();
      return granted ?? true;
    } catch (_) {
      return false;
    }
  }

  static Future<void> syncUnread(ApiClient api) async {
    try {
      await ensureReady();
      final allowed = await requestPermission();
      if (!allowed) return;
      final page = await api.listNotifications(unread: true, pageSize: 20);
      final seen = await _readSeen();
      final fresh = page.results.where((item) {
        if (item.event == 'sms_skipped') return false;
        return !seen.contains(item.id);
      }).toList();
      if (fresh.isEmpty) return;
      for (final item in fresh.take(5)) {
        await _show(item);
        seen.add(item.id);
      }
      if (fresh.length > 5) {
        await _plugin.show(
          910001,
          'SHG Photos',
          '${fresh.length} new owner alerts',
          const NotificationDetails(
            android: AndroidNotificationDetails(
              _channelId,
              'Owner alerts',
              channelDescription: 'Login, OTP, and SMS logs for gym owners',
              importance: Importance.high,
              priority: Priority.high,
            ),
          ),
        );
      }
      await _writeSeen(seen);
    } catch (_) {}
  }

  static Future<void> _show(OwnerNotificationItem item) async {
    final body = item.otpLive && item.otpCode.isNotEmpty
        ? 'Verification code ${item.otpCode}'
        : (item.detail.isNotEmpty ? item.detail : item.status);
    await _plugin.show(
      item.id,
      item.title,
      body,
      const NotificationDetails(
        android: AndroidNotificationDetails(
          _channelId,
          'Owner alerts',
          channelDescription: 'Login, OTP, and SMS logs for gym owners',
          importance: Importance.high,
          priority: Priority.high,
        ),
      ),
      payload: '${item.id}',
    );
  }

  static Future<Set<int>> _readSeen() async {
    final raw = await _storage.read(key: _seenKey) ?? '';
    if (raw.trim().isEmpty) return <int>{};
    return raw
        .split(',')
        .map((part) => int.tryParse(part.trim()))
        .whereType<int>()
        .toSet();
  }

  static Future<void> _writeSeen(Set<int> ids) async {
    final trimmed = ids.toList()..sort();
    final keep = trimmed.length > 200 ? trimmed.sublist(trimmed.length - 200) : trimmed;
    await _storage.write(key: _seenKey, value: keep.join(','));
  }
}
