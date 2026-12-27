import 'package:flutter_test/flutter_test.dart';
import 'package:piping_qc_mobile/services/offline_cache_service.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('OfflineCacheService saves and loads ISO list and sync timestamp', () async {
    final cache = OfflineCacheService();
    await cache.saveIsoList([
      {'id': 'iso-1', 'file_name': 'a.pdf', 'status': 'processed'},
    ]);

    final loaded = await cache.loadIsoList();
    expect(loaded.length, 1);
    expect(loaded.first['id'], 'iso-1');
    expect(await cache.lastIsoListSync(), isNotNull);
  });

  test('OfflineCacheService saves and loads ISO detail', () async {
    final cache = OfflineCacheService();
    await cache.saveIsoDetail('iso-42', {'id': 'iso-42', 'spec': 'A1B'});
    final detail = await cache.loadIsoDetail('iso-42');
    expect(detail?['spec'], 'A1B');
    expect(await cache.loadIsoDetail('missing'), isNull);
  });

  test('OfflineCacheService queues and clears pending updates', () async {
    final cache = OfflineCacheService();
    await cache.enqueuePendingUpdate('iso-1', {'spec': 'B2C'});
    await cache.enqueuePendingUpdate('iso-2', {'weld_count': 8});

    final queued = await cache.loadPendingUpdates();
    expect(queued.length, 2);
    expect(queued.first['iso_id'], 'iso-1');

    await cache.clearPendingUpdates();
    expect(await cache.loadPendingUpdates(), isEmpty);
  });
}
