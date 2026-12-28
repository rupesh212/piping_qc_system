import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:piping_qc_mobile/services/api_service.dart';

void main() {
  group('ApiService', () {
    test('login sends JSON body and stores bearer token', () async {
      late http.Request captured;
      final client = MockClient((request) async {
        captured = request;
        return http.Response(
          jsonEncode({'access_token': 'jwt-abc', 'token_type': 'bearer'}),
          200,
          headers: {'content-type': 'application/json'},
        );
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client);
      final ok = await api.login('admin', 'secret123');

      expect(ok, isTrue);
      expect(api.token, 'jwt-abc');
      expect(captured.url.path, '/api/v1/auth/login');
      expect(captured.headers['content-type'], contains('application/json'));
      final body = jsonDecode(captured.body) as Map<String, dynamic>;
      expect(body['username'], 'admin');
      expect(body['password'], 'secret123');
    });

    test('getMe sends Authorization header and parses user profile', () async {
      late http.Request captured;
      final client = MockClient((request) async {
        captured = request;
        return http.Response(
          jsonEncode({'username': 'qa_eng', 'role': 'qa'}),
          200,
        );
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client)
        ..setToken('tok-123');
      final me = await api.getMe();

      expect(captured.url.path, '/api/v1/auth/me');
      expect(captured.headers['Authorization'], 'Bearer tok-123');
      expect(me['role'], 'qa');
    });

    test('getMe throws ApiException(401) on expired token', () async {
      final client = MockClient((_) async {
        return http.Response(jsonEncode({'detail': 'Invalid credentials'}), 401);
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client)
        ..setToken('expired');

      expect(
        () => api.getMe(),
        throwsA(
          isA<ApiException>()
              .having((e) => e.statusCode, 'statusCode', 401)
              .having((e) => e.message, 'message', 'Invalid credentials'),
        ),
      );
    });

    test('getISOList uses trailing slash to avoid 307 redirect', () async {
      late http.Request captured;
      final client = MockClient((request) async {
        captured = request;
        return http.Response(jsonEncode({'total': 0, 'items': []}), 200);
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client)
        ..setToken('tok-123');
      await api.getISOList(skip: 0, limit: 10, search: 'L-1');

      expect(captured.url.path, '/api/v1/iso/');
      expect(captured.url.queryParameters['search'], 'L-1');
    });

    test('getMe refreshes expired token once on 401 and retries', () async {
      int meCalls = 0;
      bool refreshed = false;
      final client = MockClient((request) async {
        if (request.url.path == '/api/v1/auth/refresh') {
          refreshed = true;
          return http.Response(
            jsonEncode({
              'access_token': 'fresh-jwt',
              'refresh_token': 'rt-2',
            }),
            200,
          );
        }
        meCalls++;
        if (meCalls == 1) {
          return http.Response(jsonEncode({'detail': 'Token expired'}), 401);
        }
        expect(request.headers['Authorization'], 'Bearer fresh-jwt');
        return http.Response(
          jsonEncode({'username': 'qa_eng', 'role': 'qa'}),
          200,
        );
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client)
        ..setToken('stale-jwt', refreshToken: 'rt-1');
      final me = await api.getMe();

      expect(refreshed, isTrue);
      expect(meCalls, 2);
      expect(api.token, 'fresh-jwt');
      expect(api.refreshToken, 'rt-2');
      expect(me['username'], 'qa_eng');
    });

    test('createBomEntry posts JSON payload and updateWeld patches ndt_status', () async {
      final client = MockClient((request) async {
        if (request.method == 'POST' && request.url.path == '/api/v1/iso/iso-1/bom') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['component_type'], 'Flange');
          return http.Response(jsonEncode({'id': 'b-1', 'component_type': 'Flange'}), 201);
        }
        if (request.method == 'PATCH' && request.url.path == '/api/v1/iso/iso-1/welds/w-1') {
          final body = jsonDecode(request.body) as Map<String, dynamic>;
          expect(body['ndt_status'], 'accepted');
          return http.Response(jsonEncode({'id': 'w-1', 'ndt_status': 'accepted'}), 200);
        }
        return http.Response('unexpected', 400);
      });

      final api = ApiService(baseUrl: 'http://example.test', client: client)
        ..setToken('jwt');
      final bom = await api.createBomEntry('iso-1', {'component_type': 'Flange', 'quantity': 2});
      expect(bom['id'], 'b-1');
      final weld = await api.updateWeld('iso-1', 'w-1', {'ndt_status': 'accepted'});
      expect(weld['ndt_status'], 'accepted');
    });
  });
}
