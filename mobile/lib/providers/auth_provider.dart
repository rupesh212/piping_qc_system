import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../services/api_service.dart';

class AuthProvider extends ChangeNotifier {
  static const _tokenKey = 'auth_token';
  static const _refreshTokenKey = 'auth_refresh_token';
  static const _userKey = 'auth_user';
  static const _defaultBaseUrl = 'http://10.0.2.2:8000';

  final _storage = const FlutterSecureStorage();

  bool _isAuthenticated = false;
  Map<String, dynamic>? _user;
  String? _token;
  String? _refreshToken;
  ApiService? _apiService;

  bool get isAuthenticated => _isAuthenticated;
  Map<String, dynamic>? get user => _user;
  String? get token => _token;

  ApiService get apiService {
    _apiService ??= _createApiService(_defaultBaseUrl);
    return _apiService!;
  }

  ApiService _createApiService(String url) {
    return ApiService(
      baseUrl: url,
      onTokensRefreshed: (access, refresh) async {
        _token = access;
        _refreshToken = refresh;
        await _storage.write(key: _tokenKey, value: access);
        if (refresh != null && refresh.isNotEmpty) {
          await _storage.write(key: _refreshTokenKey, value: refresh);
        }
      },
    );
  }

  /// Called once at app start to restore persisted session.
  Future<void> init() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final savedUrl = prefs.getString('api_url') ?? _defaultBaseUrl;
      _apiService = _createApiService(savedUrl);

      final storedToken = await _storage.read(key: _tokenKey);
      final storedRefresh = await _storage.read(key: _refreshTokenKey);
      final storedUserJson = await _storage.read(key: _userKey);

      if (storedToken != null && storedToken.isNotEmpty) {
        _token = storedToken;
        _refreshToken = storedRefresh;
        _apiService!.setToken(storedToken, refreshToken: storedRefresh);

        if (storedUserJson != null) {
          _user = jsonDecode(storedUserJson) as Map<String, dynamic>;
        }

        try {
          final profile = await _apiService!.getMe();
          _user = profile;
          await _storage.write(key: _userKey, value: jsonEncode(_user));
          _isAuthenticated = true;
        } on ApiException catch (e) {
          if (e.statusCode == 401) {
            await _clearStoredSession();
          } else {
            _isAuthenticated = true;
          }
        } catch (_) {
          _isAuthenticated = true;
        }
      }
    } catch (_) {
      // Silently fail; app starts unauthenticated.
    }
    notifyListeners();
  }

  /// Persist and immediately apply a new backend base URL without restarting.
  Future<void> updateBaseUrl(String url) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('api_url', url);
    final updated = _createApiService(url);
    if (_token != null) {
      updated.setToken(_token!, refreshToken: _refreshToken);
    }
    _apiService = updated;
    notifyListeners();
  }

  /// Authenticate with username / password.
  Future<bool> login(String username, String password, {String? baseUrl}) async {
    final url = baseUrl ?? _defaultBaseUrl;
    _apiService = _createApiService(url);

    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('api_url', url);

    final success = await _apiService!.login(username, password);
    if (success) {
      _token = _apiService!.token;
      _refreshToken = _apiService!.refreshToken;
      try {
        _user = await _apiService!.getMe();
      } catch (_) {
        _user = {'username': username, 'role': 'user'};
      }
      _isAuthenticated = true;

      if (_token != null) {
        await _storage.write(key: _tokenKey, value: _token);
        if (_refreshToken != null) {
          await _storage.write(key: _refreshTokenKey, value: _refreshToken);
        }
        await _storage.write(key: _userKey, value: jsonEncode(_user));
      }
      notifyListeners();
    }
    return success;
  }

  /// Revoke server refresh token and clear local secure storage.
  Future<void> logout() async {
    await _apiService?.logoutServer();
    _apiService?.clearToken();
    await _clearStoredSession();
    _isAuthenticated = false;
    _user = null;
    _token = null;
    _refreshToken = null;
    notifyListeners();
  }

  Future<void> _clearStoredSession() async {
    await _storage.delete(key: _tokenKey);
    await _storage.delete(key: _refreshTokenKey);
    await _storage.delete(key: _userKey);
  }
}
