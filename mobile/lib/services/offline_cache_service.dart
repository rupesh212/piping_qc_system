import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';

/// Lightweight offline read cache and pending-mutation queue backed by SharedPreferences.
/// Keeps field inspections usable on low-connectivity sites without adding native DB plugins.
class OfflineCacheService {
  static const String _isoListKey = 'cache_iso_list';
  static const String _isoListUpdatedAtKey = 'cache_iso_list_updated_at';
  static const String _isoDetailPrefix = 'cache_iso_detail_';
  static const String _pendingQueueKey = 'pending_offline_updates';

  Future<void> saveIsoList(List<Map<String, dynamic>> items) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_isoListKey, jsonEncode(items));
    await prefs.setString(
      _isoListUpdatedAtKey,
      DateTime.now().toUtc().toIso8601String(),
    );
  }

  Future<List<Map<String, dynamic>>> loadIsoList() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_isoListKey);
    if (raw == null || raw.isEmpty) return [];
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded.cast<Map<String, dynamic>>();
  }

  Future<String?> lastIsoListSync() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString(_isoListUpdatedAtKey);
  }

  Future<void> saveIsoDetail(String isoId, Map<String, dynamic> detail) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('$_isoDetailPrefix$isoId', jsonEncode(detail));
  }

  Future<Map<String, dynamic>?> loadIsoDetail(String isoId) async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString('$_isoDetailPrefix$isoId');
    if (raw == null || raw.isEmpty) return null;
    return jsonDecode(raw) as Map<String, dynamic>;
  }

  Future<void> enqueuePendingUpdate(
    String isoId,
    Map<String, dynamic> payload,
  ) async {
    final prefs = await SharedPreferences.getInstance();
    final queue = await loadPendingUpdates();
    queue.add({
      'iso_id': isoId,
      'payload': payload,
      'queued_at': DateTime.now().toUtc().toIso8601String(),
    });
    await prefs.setString(_pendingQueueKey, jsonEncode(queue));
  }

  Future<List<Map<String, dynamic>>> loadPendingUpdates() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_pendingQueueKey);
    if (raw == null || raw.isEmpty) return [];
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded.cast<Map<String, dynamic>>();
  }

  Future<void> clearPendingUpdates() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_pendingQueueKey);
  }
}
