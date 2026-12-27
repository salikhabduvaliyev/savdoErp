// Server bilan aloqa: saytdagi o'sha API (/api/...). Token, filial (X-Branch), tokenni yangilash va xatolarni o'qish.
// Lokal baza yo'q: har ekran ma'lumotni shu yerdan jonli oladi.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import 'i18n.dart';

class ApiError implements Exception {
  ApiError(this.message, {this.status, this.network = false});

  final String message;
  final int? status;
  final bool network; // internet yoki server ishlamayapti

  @override
  String toString() => message;
}

class Api {
  static String base = ''; // https://server
  static String? access;
  static String? refresh;
  static int? branch; // null — barcha filiallar
  static Future<void> Function(String access, String? refresh)? onTokens;
  static Future<void> Function()? onUnauthorized;

  static Uri _uri(String path, [Map<String, dynamic>? query]) {
    final q = <String, String>{};
    query?.forEach((k, v) {
      if (v != null && v != '') q[k] = '$v';
    });
    return Uri.parse('$base/api$path').replace(queryParameters: q.isEmpty ? null : q);
  }

  static Map<String, String> _headers() => {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (access != null) 'Authorization': 'Bearer $access',
        if (branch != null) 'X-Branch': '$branch',
      };

  static Future<dynamic> get(String path, {Map<String, dynamic>? query}) => _send('GET', path, query: query);
  static Future<dynamic> post(String path, [Object? body]) => _send('POST', path, body: body);
  static Future<dynamic> patch(String path, [Object? body]) => _send('PATCH', path, body: body);
  static Future<dynamic> delete(String path) => _send('DELETE', path);

  /// Fayl yuklash (multipart): maydon nomi "file"
  static Future<dynamic> upload(String path, List<int> bytes, String filename, {bool retried = false}) async {
    final req = http.MultipartRequest('POST', _uri(path))
      ..headers.addAll({..._headers()}..remove('Content-Type'))
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    http.Response r;
    try {
      r = await http.Response.fromStream(await req.send().timeout(const Duration(seconds: 120)));
    } on TimeoutException {
      throw ApiError(t("Server javob bermayapti. Internetni tekshirib, qayta urinib ko'ring."), network: true);
    } on SocketException {
      throw ApiError(t("Serverga ulanib bo'lmadi. Internetni tekshiring."), network: true);
    } on http.ClientException {
      throw ApiError(t("Serverga ulanib bo'lmadi. Internetni tekshiring."), network: true);
    }
    if (r.statusCode == 401 && !retried && refresh != null && await _refresh()) return upload(path, bytes, filename, retried: true);
    final text = utf8.decode(r.bodyBytes);
    dynamic data;
    try {
      data = text.isEmpty ? null : jsonDecode(text);
    } catch (_) {
      data = text;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return data;
    throw ApiError(_errorText(data, r.statusCode), status: r.statusCode);
  }

  static Future<dynamic> _send(String method, String path, {Map<String, dynamic>? query, Object? body, bool retried = false}) async {
    final req = http.Request(method, _uri(path, query))..headers.addAll(_headers());
    if (body != null) req.body = jsonEncode(body);
    http.Response r;
    try {
      r = await http.Response.fromStream(await req.send().timeout(const Duration(seconds: 25)));
    } on TimeoutException {
      throw ApiError(t('Server javob bermayapti. Internetni tekshirib, qayta urinib ko\'ring.'), network: true);
    } on SocketException {
      throw ApiError(t('Serverga ulanib bo\'lmadi. Internetni tekshiring.'), network: true);
    } on http.ClientException {
      throw ApiError(t('Serverga ulanib bo\'lmadi. Internetni tekshiring.'), network: true);
    }
    if (r.statusCode == 401 && !retried && refresh != null && path != '/auth/refresh/' && path != '/auth/login/') {
      if (await _refresh()) return _send(method, path, query: query, body: body, retried: true);
      await onUnauthorized?.call();
      throw ApiError(t('Sessiya tugadi — qayta kiring'), status: 401);
    }
    final text = utf8.decode(r.bodyBytes);
    dynamic data;
    try {
      data = text.isEmpty ? null : jsonDecode(text);
    } catch (_) {
      data = text;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return data;
    throw ApiError(_errorText(data, r.statusCode), status: r.statusCode);
  }

  // Bir vaqtda bir nechta so'rov 401 olsa (ekran ochilganda parallel so'rovlar) token bir marta yangilanadi
  static Future<bool>? _refreshing;
  static Future<bool> _refresh() => _refreshing ??= _doRefresh().whenComplete(() => _refreshing = null);

  static Future<bool> _doRefresh() async {
    try {
      final r = await http
          .post(_uri('/auth/refresh/'), headers: {'Content-Type': 'application/json'}, body: jsonEncode({'refresh': refresh}))
          .timeout(const Duration(seconds: 15));
      if (r.statusCode != 200) return false;
      final j = jsonDecode(r.body) as Map<String, dynamic>;
      access = j['access'] as String?;
      if (j['refresh'] != null) refresh = j['refresh'] as String; // ROTATE_REFRESH_TOKENS
      await onTokens?.call(access!, refresh);
      return access != null;
    } catch (_) {
      return false;
    }
  }

  /// Saytdagi errorText bilan bir xil: detail, maydon xatolari, ro'yxat — bitta qatorga.
  static String _errorText(dynamic data, int status) {
    final out = <String>[];
    void walk(dynamic v) {
      if (v == null) return;
      if (v is String) {
        out.add(t(v));
      } else if (v is List) {
        v.forEach(walk);
      } else if (v is Map) {
        v.forEach((k, x) => walk(x));
      }
    }

    if (data is String && data.trimLeft().startsWith('<')) {
      return status >= 500 ? t('Serverda xatolik. Birozdan keyin qayta urinib ko\'ring.') : '${t('Xatolik')} ($status)';
    }
    walk(data);
    if (out.isEmpty) return status >= 500 ? t('Serverda xatolik. Birozdan keyin qayta urinib ko\'ring.') : '${t('Xatolik')} ($status)';
    return out.join('; ');
  }
}
