import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:http_parser/http_parser.dart';

import 'config.dart';
import 'models.dart';

class ApiException implements Exception {
  final String message;
  final int? statusCode;

  ApiException(this.message, {this.statusCode});

  @override
  String toString() => message;
}

class ApiClient {
  ApiClient({http.Client? httpClient}) : _http = httpClient ?? http.Client();

  final http.Client _http;
  String? _token;

  void setToken(String? token) => _token = token;

  Map<String, String> _headers({bool jsonBody = false}) {
    final h = <String, String>{
      'Accept': 'application/json',
    };
    if (jsonBody) {
      h['Content-Type'] = 'application/json';
    }
    if (_token != null && _token!.isNotEmpty) {
      h['Authorization'] = 'Bearer $_token';
    }
    return h;
  }

  Uri _uri(String path, [Map<String, String>? query]) {
    final root = AppConfig.mobileApiRoot;
    return Uri.parse('$root$path').replace(queryParameters: query);
  }

  Future<Map<String, dynamic>> login(String email, String password) async {
    final resp = await _http.post(
      _uri('/login/'),
      headers: _headers(jsonBody: true),
      body: jsonEncode({'email': email.trim(), 'password': password}),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Login failed.',
        statusCode: resp.statusCode,
      );
    }
    return data;
  }

  Future<void> logout() async {
    try {
      await _http.post(_uri('/logout/'), headers: _headers());
    } catch (_) {
      // ignore network errors on logout
    }
  }

  Future<Map<String, dynamic>> me() async {
    final resp = await _http.get(_uri('/me/'), headers: _headers());
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Session expired.',
        statusCode: resp.statusCode,
      );
    }
    return data;
  }

  /// Browse directory (empty q) or search (q length >= 2). Paginated.
  Future<MemberPage> listMembers({
    String q = '',
    int page = 1,
    int pageSize = 25,
  }) async {
    final resp = await _http.get(
      _uri('/members/search/', {
        'q': q,
        'page': '$page',
        'page_size': '$pageSize',
      }),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load members.',
        statusCode: resp.statusCode,
      );
    }
    final list = (data['results'] as List<dynamic>? ?? [])
        .whereType<Map<String, dynamic>>()
        .map(MemberCard.fromJson)
        .toList();
    return MemberPage(
      results: list,
      page: (data['page'] as num?)?.toInt() ?? page,
      pageSize: (data['page_size'] as num?)?.toInt() ?? pageSize,
      total: (data['total'] as num?)?.toInt() ?? list.length,
      hasMore: data['has_more'] == true,
      q: (data['q'] as String?) ?? q,
    );
  }

  Future<MemberCard> memberDetail(int id) async {
    final resp = await _http.get(
      _uri('/members/$id/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load member.',
        statusCode: resp.statusCode,
      );
    }
    return MemberCard.fromJson(data['member'] as Map<String, dynamic>);
  }

  Future<PhotoUploadResult> uploadPhoto(int memberId, String filePath) async {
    final req = http.MultipartRequest(
      'POST',
      _uri('/members/$memberId/photo/'),
    );
    if (_token != null && _token!.isNotEmpty) {
      req.headers['Authorization'] = 'Bearer $_token';
    }
    req.headers['Accept'] = 'application/json';
    req.files.add(
      await http.MultipartFile.fromPath(
        'photo',
        filePath,
        contentType: MediaType('image', 'jpeg'),
      ),
    );
    final streamed = await _http.send(req);
    final body = await streamed.stream.bytesToString();
    Map<String, dynamic> data;
    try {
      data = jsonDecode(body) as Map<String, dynamic>;
    } catch (_) {
      throw ApiException(
        'Unexpected server response (${streamed.statusCode}).',
        statusCode: streamed.statusCode,
      );
    }
    if (streamed.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Photo upload failed.',
        statusCode: streamed.statusCode,
      );
    }
    return PhotoUploadResult(
      ok: true,
      photoUrl: (data['photo_url'] as String?) ?? '',
      photoVersion: (data['photo_version'] as num?)?.toInt() ?? 0,
      userpicQueued: (data['userpic_queued'] as num?)?.toInt() ?? 0,
      message: (data['message'] as String?) ?? 'Photo saved.',
      faceUnlockNote: (data['face_unlock_note'] as String?) ?? '',
    );
  }

  Future<StaffPage> listStaff({
    String q = '',
    int page = 1,
    int pageSize = 25,
  }) async {
    final resp = await _http.get(
      _uri('/staff/search/', {
        'q': q,
        'page': '$page',
        'page_size': '$pageSize',
      }),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode == 404) {
      throw ApiException(
        'Staff list is not available on this server yet.',
        statusCode: 404,
      );
    }
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load staff.',
        statusCode: resp.statusCode,
      );
    }
    final list = (data['results'] as List<dynamic>? ?? [])
        .whereType<Map<String, dynamic>>()
        .map(StaffCard.fromJson)
        .toList();
    return StaffPage(
      results: list,
      page: (data['page'] as num?)?.toInt() ?? page,
      pageSize: (data['page_size'] as num?)?.toInt() ?? pageSize,
      total: (data['total'] as num?)?.toInt() ?? list.length,
      hasMore: data['has_more'] == true,
      q: (data['q'] as String?) ?? q,
    );
  }

  Future<StaffCard> staffDetail(int id) async {
    final resp = await _http.get(
      _uri('/staff/$id/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load staff.',
        statusCode: resp.statusCode,
      );
    }
    return StaffCard.fromJson(data['staff'] as Map<String, dynamic>);
  }

  Future<PhotoUploadResult> uploadStaffPhoto(int staffId, String filePath) async {
    final req = http.MultipartRequest(
      'POST',
      _uri('/staff/$staffId/photo/'),
    );
    if (_token != null && _token!.isNotEmpty) {
      req.headers['Authorization'] = 'Bearer $_token';
    }
    req.headers['Accept'] = 'application/json';
    req.files.add(
      await http.MultipartFile.fromPath(
        'photo',
        filePath,
        contentType: MediaType('image', 'jpeg'),
      ),
    );
    final streamed = await _http.send(req);
    final body = await streamed.stream.bytesToString();
    Map<String, dynamic> data;
    try {
      data = jsonDecode(body) as Map<String, dynamic>;
    } catch (_) {
      throw ApiException(
        'Unexpected server response (${streamed.statusCode}).',
        statusCode: streamed.statusCode,
      );
    }
    if (streamed.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Photo upload failed.',
        statusCode: streamed.statusCode,
      );
    }
    return PhotoUploadResult(
      ok: true,
      photoUrl: (data['photo_url'] as String?) ?? '',
      photoVersion: (data['photo_version'] as num?)?.toInt() ?? 0,
      userpicQueued: (data['userpic_queued'] as num?)?.toInt() ?? 0,
      message: (data['message'] as String?) ?? 'Photo saved.',
      faceUnlockNote: (data['face_unlock_note'] as String?) ?? '',
    );
  }

  // ── Owner notifications (/api/mobile/notifications/) ─────────────────────

  Future<int> notificationUnreadCount() async {
    final resp = await _http.get(
      _uri('/notifications/unread-count/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load notifications.',
        statusCode: resp.statusCode,
      );
    }
    return (data['unread_count'] as num?)?.toInt() ?? 0;
  }

  Future<OwnerNotificationPage> listNotifications({
    String kind = '',
    String status = '',
    bool unread = false,
    String q = '',
    int page = 1,
    int pageSize = 25,
  }) async {
    final query = <String, String>{
      'page': '$page',
      'page_size': '$pageSize',
    };
    if (kind.isNotEmpty) query['kind'] = kind;
    if (status.isNotEmpty) query['status'] = status;
    if (unread) query['unread'] = '1';
    if (q.isNotEmpty) query['q'] = q;
    final resp = await _http.get(
      _uri('/notifications/', query),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not load notifications.',
        statusCode: resp.statusCode,
      );
    }
    final list = (data['results'] as List<dynamic>? ?? [])
        .whereType<Map<String, dynamic>>()
        .map(OwnerNotificationItem.fromJson)
        .toList();
    return OwnerNotificationPage(
      results: list,
      page: (data['page'] as num?)?.toInt() ?? page,
      pageSize: (data['page_size'] as num?)?.toInt() ?? pageSize,
      total: (data['total'] as num?)?.toInt() ?? list.length,
      hasMore: data['has_more'] == true,
      unreadCount: (data['unread_count'] as num?)?.toInt() ?? 0,
    );
  }

  Future<int> markNotificationRead(int id) async {
    final resp = await _http.post(
      _uri('/notifications/$id/read/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not update notification.',
        statusCode: resp.statusCode,
      );
    }
    return (data['unread_count'] as num?)?.toInt() ?? 0;
  }

  Future<int> markNotificationUnread(int id) async {
    final resp = await _http.post(
      _uri('/notifications/$id/unread/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not update notification.',
        statusCode: resp.statusCode,
      );
    }
    return (data['unread_count'] as num?)?.toInt() ?? 0;
  }

  Future<void> markAllNotificationsRead() async {
    final resp = await _http.post(
      _uri('/notifications/read-all/'),
      headers: _headers(),
    );
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? 'Could not update notifications.',
        statusCode: resp.statusCode,
      );
    }
  }

  // ── Owner vault (/api/mobile/vault/) ──────────────────────────────────────

  Map<String, dynamic> _vaultCheck(http.Response resp, String fallback) {
    final data = _decode(resp);
    if (resp.statusCode != 200 || data['ok'] != true) {
      throw ApiException(
        (data['error'] as String?) ?? fallback,
        statusCode: resp.statusCode,
      );
    }
    return data;
  }

  Future<VaultStatus> vaultStatus() async {
    final resp = await _http.get(_uri('/vault/status/'), headers: _headers());
    return VaultStatus.fromJson(_vaultCheck(resp, 'Not available.'));
  }

  Future<VaultStatus> vaultSetPin(String pin, {String? currentPin}) async {
    final resp = await _http.post(
      _uri('/vault/set-pin/'),
      headers: _headers(jsonBody: true),
      body: jsonEncode({
        'pin': pin,
        'current_pin': ?currentPin,
      }),
    );
    return VaultStatus.fromJson(_vaultCheck(resp, 'Could not save PIN.'));
  }

  Future<VaultStatus> vaultUnlock(String pin) async {
    final resp = await _http.post(
      _uri('/vault/unlock/'),
      headers: _headers(jsonBody: true),
      body: jsonEncode({'pin': pin}),
    );
    return VaultStatus.fromJson(_vaultCheck(resp, 'Wrong PIN.'));
  }

  Future<void> vaultLock() async {
    try {
      await _http.post(_uri('/vault/lock/'), headers: _headers());
    } catch (_) {
      // best effort
    }
  }

  Future<VaultPage> _vaultPage(String path, Map<String, String> query) async {
    final resp = await _http.get(_uri(path, query), headers: _headers());
    final data = _vaultCheck(resp, 'Could not load members.');
    final list = (data['results'] as List<dynamic>? ?? [])
        .whereType<Map<String, dynamic>>()
        .map(VaultMember.fromJson)
        .toList();
    return VaultPage(
      results: list,
      page: (data['page'] as num?)?.toInt() ?? 1,
      total: (data['total'] as num?)?.toInt() ?? list.length,
      hasMore: data['has_more'] == true,
    );
  }

  Future<VaultPage> vaultCandidates({
    required bool rs1,
    required bool uq,
    String q = '',
    int page = 1,
  }) {
    return _vaultPage('/vault/candidates/', {
      'rs1': rs1 ? '1' : '0',
      'uq': uq ? '1' : '0',
      'q': q,
      'page': '$page',
      'page_size': '100',
    });
  }

  Future<VaultPage> vaultHidden({String q = '', int page = 1}) {
    return _vaultPage('/vault/hidden/', {
      'q': q,
      'page': '$page',
      'page_size': '100',
    });
  }

  Future<int> vaultHide({
    List<int>? ids,
    bool selectAll = false,
    bool rs1 = false,
    bool uq = false,
    String q = '',
  }) async {
    final resp = await _http.post(
      _uri('/vault/hide/'),
      headers: _headers(jsonBody: true),
      body: jsonEncode(selectAll
          ? {'select_all': true, 'rs1': rs1, 'uq': uq, 'q': q}
          : {'ids': ids ?? const <int>[]}),
    );
    final data = _vaultCheck(resp, 'Could not hide members.');
    return (data['hidden'] as num?)?.toInt() ?? 0;
  }

  Future<int> vaultUnhide({
    List<int>? ids,
    bool selectAll = false,
    String q = '',
  }) async {
    final resp = await _http.post(
      _uri('/vault/unhide/'),
      headers: _headers(jsonBody: true),
      body: jsonEncode(
          selectAll ? {'select_all': true, 'q': q} : {'ids': ids ?? const <int>[]}),
    );
    final data = _vaultCheck(resp, 'Could not unhide members.');
    return (data['unhidden'] as num?)?.toInt() ?? 0;
  }

  Map<String, dynamic> _decode(http.Response resp) {
    try {
      final decoded = jsonDecode(resp.body);
      if (decoded is Map<String, dynamic>) return decoded;
      return {'ok': false, 'error': 'Unexpected response.'};
    } catch (_) {
      return {
        'ok': false,
        'error': 'Server error (${resp.statusCode}).',
      };
    }
  }
}
