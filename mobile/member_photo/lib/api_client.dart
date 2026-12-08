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
