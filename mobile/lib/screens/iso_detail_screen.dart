import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import '../services/api_service.dart';
import '../services/offline_cache_service.dart';
import '../widgets/status_badge.dart';

class IsoDetailScreen extends StatefulWidget {
  final String isoId;

  const IsoDetailScreen({super.key, required this.isoId});

  @override
  State<IsoDetailScreen> createState() => _IsoDetailScreenState();
}

class _IsoDetailScreenState extends State<IsoDetailScreen> {
  final _offlineCache = OfflineCacheService();
  final _lineCtrl = TextEditingController();
  final _sizeCtrl = TextEditingController();
  final _specCtrl = TextEditingController();
  final _weldCtrl = TextEditingController();
  final _revCtrl = TextEditingController();
  final _scheduleCtrl = TextEditingController();
  final _fromCtrl = TextEditingController();
  final _toCtrl = TextEditingController();

  Map<String, dynamic>? _iso;
  Map<String, dynamic>? _results;
  Map<String, dynamic>? _welds;
  int _bomCount = 0;
  bool _loading = true;
  bool _saving = false;
  bool _validating = false;
  String? _error;
  Timer? _pollTimer;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _lineCtrl.dispose();
    _sizeCtrl.dispose();
    _specCtrl.dispose();
    _weldCtrl.dispose();
    _revCtrl.dispose();
    _scheduleCtrl.dispose();
    _fromCtrl.dispose();
    _toCtrl.dispose();
    super.dispose();
  }

  void _syncPolling(String status) {
    _pollTimer?.cancel();
    if (status == 'queued' || status == 'processing') {
      _pollTimer = Timer.periodic(const Duration(seconds: 3), (_) async {
        if (!mounted) return;
        final api = context.read<AuthProvider>().apiService;
        try {
          final st = await api.getISOStatus(widget.isoId);
          final nextStatus = st['status']?.toString() ?? status;
          if (nextStatus != status) {
            _pollTimer?.cancel();
            _load();
          }
        } catch (_) {
          // Ignore transient polling failures
        }
      });
    }
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    final api = context.read<AuthProvider>().apiService;
    try {
      final iso = await api.getISODetail(widget.isoId);
      final results = await api.getISOResults(widget.isoId);
      await _offlineCache.saveIsoDetail(widget.isoId, iso);
      Map<String, dynamic>? welds;
      int bomCount = 0;
      try {
        welds = await api.getISOWelds(widget.isoId);
      } catch (_) {}
      try {
        final bom = await api.getISOBom(widget.isoId);
        bomCount = bom.length;
      } catch (_) {}

      if (mounted) {
        final status = iso['status']?.toString() ?? 'pending';
        setState(() {
          _iso = iso;
          _results = results;
          _welds = welds;
          _bomCount = bomCount;
          _lineCtrl.text = iso['line_number']?.toString() ?? '';
          _sizeCtrl.text = iso['pipe_size']?.toString() ?? '';
          _specCtrl.text = iso['spec']?.toString() ?? '';
          _weldCtrl.text = iso['weld_count']?.toString() ?? '';
          _revCtrl.text = iso['revision']?.toString() ?? '';
          _scheduleCtrl.text = iso['schedule']?.toString() ?? '';
          _fromCtrl.text = iso['from_equipment']?.toString() ?? '';
          _toCtrl.text = iso['to_equipment']?.toString() ?? '';
        });
        _syncPolling(status);
      }
    } on ApiException catch (e) {
      final cached = await _offlineCache.loadIsoDetail(widget.isoId);
      if (cached != null && mounted) {
        setState(() {
          _iso = cached;
          _lineCtrl.text = cached['line_number']?.toString() ?? '';
          _sizeCtrl.text = cached['pipe_size']?.toString() ?? '';
          _specCtrl.text = cached['spec']?.toString() ?? '';
          _weldCtrl.text = cached['weld_count']?.toString() ?? '';
          _revCtrl.text = cached['revision']?.toString() ?? '';
          _scheduleCtrl.text = cached['schedule']?.toString() ?? '';
          _fromCtrl.text = cached['from_equipment']?.toString() ?? '';
          _toCtrl.text = cached['to_equipment']?.toString() ?? '';
        });
      } else if (mounted) {
        setState(() => _error = e.message);
      }
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    final api = context.read<AuthProvider>().apiService;
    final weldText = _weldCtrl.text.trim();
    final payload = <String, dynamic>{
      'line_number': _lineCtrl.text.trim(),
      'pipe_size': _sizeCtrl.text.trim(),
      'spec': _specCtrl.text.trim(),
      'revision': _revCtrl.text.trim(),
      'schedule': _scheduleCtrl.text.trim(),
      'from_equipment': _fromCtrl.text.trim(),
      'to_equipment': _toCtrl.text.trim(),
      if (weldText.isNotEmpty) 'weld_count': int.tryParse(weldText),
    };
    try {
      final updated = await api.updateISO(widget.isoId, payload);
      await _offlineCache.saveIsoDetail(widget.isoId, updated);
      if (mounted) {
        setState(() => _iso = updated);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('ISO fields updated')),
        );
      }
    } on ApiException catch (e) {
      if (e.statusCode == null) {
        await _offlineCache.enqueuePendingUpdate(widget.isoId, payload);
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Offline: edit queued and will sync when online'),
            ),
          );
        }
      } else if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Update failed: ${e.message}')),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _validate() async {
    setState(() => _validating = true);
    final api = context.read<AuthProvider>().apiService;
    try {
      final res = await api.validateISO(widget.isoId);
      if (mounted) {
        setState(() => _results = res);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Validation complete')),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Validation failed: ${e.message}')),
        );
      }
    } finally {
      if (mounted) setState(() => _validating = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final resultsList = (_results?['results'] as List<dynamic>?) ?? [];
    final errorMsg = _iso?['error_message']?.toString();
    final confMap = _iso?['ocr_confidence'] as Map<String, dynamic>?;
    final overallConf = confMap?['overall'];

    return Scaffold(
      appBar: AppBar(
        title: Text(_iso?['file_name']?.toString() ?? 'ISO Detail'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!))
              : ListView(
                  padding: const EdgeInsets.all(16),
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Wrap(
                          spacing: 8,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            StatusBadge(status: _iso?['status']?.toString() ?? 'pending'),
                            if (overallConf is num && overallConf > 0)
                              Chip(
                                label: Text('${overallConf.round()}% OCR conf',
                                    style: const TextStyle(fontSize: 11)),
                                visualDensity: VisualDensity.compact,
                              ),
                          ],
                        ),
                        ElevatedButton(
                          onPressed: _validating || _iso?['status'] != 'processed'
                              ? null
                              : _validate,
                          child: Text(_validating ? 'Validating…' : 'Validate'),
                        ),
                      ],
                    ),
                    if (errorMsg != null && errorMsg.isNotEmpty) ...[
                      const SizedBox(height: 12),
                      Card(
                        color: Colors.red.shade50,
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Text('OCR Error: $errorMsg',
                              style: TextStyle(color: Colors.red.shade900, fontSize: 13)),
                        ),
                      ),
                    ],
                    const SizedBox(height: 16),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            const Text('Extracted Fields',
                                style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16)),
                            const SizedBox(height: 12),
                            TextField(
                              controller: _lineCtrl,
                              decoration: const InputDecoration(labelText: 'Line Number'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _sizeCtrl,
                              decoration: const InputDecoration(labelText: 'Pipe Size'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _specCtrl,
                              decoration: const InputDecoration(labelText: 'Spec'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _weldCtrl,
                              keyboardType: TextInputType.number,
                              decoration: const InputDecoration(labelText: 'Weld Count'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _revCtrl,
                              decoration: const InputDecoration(labelText: 'Revision'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _scheduleCtrl,
                              decoration: const InputDecoration(labelText: 'Schedule'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _fromCtrl,
                              decoration: const InputDecoration(labelText: 'From Equipment'),
                            ),
                            const SizedBox(height: 10),
                            TextField(
                              controller: _toCtrl,
                              decoration: const InputDecoration(labelText: 'To Equipment'),
                            ),
                            const SizedBox(height: 14),
                            ElevatedButton(
                              onPressed: _saving ? null : _save,
                              child: Text(_saving ? 'Saving…' : 'Save Corrections'),
                            ),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceAround,
                          children: [
                            Column(children: [
                              const Text('BOM Items', style: TextStyle(fontSize: 12)),
                              Text('$_bomCount',
                                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 18)),
                            ]),
                            Column(children: [
                              const Text('Welds Logged', style: TextStyle(fontSize: 12)),
                              Text('${_welds?['total'] ?? 0}',
                                  style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 18)),
                            ]),
                            Column(children: [
                              const Text('NDT Accepted', style: TextStyle(fontSize: 12)),
                              Text('${_welds?['accepted'] ?? 0}',
                                  style: const TextStyle(
                                      fontWeight: FontWeight.bold,
                                      fontSize: 18,
                                      color: Colors.green)),
                            ]),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 16),
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Validation Results (Pass: ${_results?['passed'] ?? 0} | Warn: ${_results?['warnings'] ?? 0} | Fail: ${_results?['failed'] ?? 0})',
                              style: const TextStyle(fontWeight: FontWeight.bold),
                            ),
                            const SizedBox(height: 12),
                            if (resultsList.isEmpty)
                              const Text('No validation results yet.')
                            else
                              ...resultsList.map((raw) {
                                final r = raw as Map<String, dynamic>;
                                return Padding(
                                  padding: const EdgeInsets.only(bottom: 8),
                                  child: Row(
                                    crossAxisAlignment: CrossAxisAlignment.start,
                                    children: [
                                      StatusBadge(status: r['result']?.toString() ?? 'pending'),
                                      const SizedBox(width: 8),
                                      Expanded(
                                        child: Text(
                                          '${r['rule_name']}: ${r['message']}',
                                          style: const TextStyle(fontSize: 13),
                                        ),
                                      ),
                                    ],
                                  ),
                                );
                              }),
                          ],
                        ),
                      ),
                    ),
                  ],
                ),
    );
  }
}
