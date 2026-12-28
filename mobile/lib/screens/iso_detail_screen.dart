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
  List<Map<String, dynamic>> _bomItems = [];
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
      List<Map<String, dynamic>> bomItems = [];
      try {
        welds = await api.getISOWelds(widget.isoId);
      } catch (_) {}
      try {
        final bom = await api.getISOBom(widget.isoId);
        bomItems = bom.cast<Map<String, dynamic>>();
      } catch (_) {}

      if (mounted) {
        final status = iso['status']?.toString() ?? 'pending';
        setState(() {
          _iso = iso;
          _results = results;
          _welds = welds;
          _bomItems = bomItems;
          _bomCount = bomItems.length;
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
                    _buildBomCard(context),
                    const SizedBox(height: 16),
                    _buildWeldsCard(context),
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

  bool get _canEdit {
    final role = context.read<AuthProvider>().user?['role']?.toString();
    return role == 'admin' || role == 'qa';
  }

  Future<void> _showAddBomDialog() async {
    final compCtrl = TextEditingController();
    final sizeCtrl = TextEditingController(text: _iso?['pipe_size']?.toString() ?? '');
    final specCtrl = TextEditingController(text: _iso?['spec']?.toString() ?? '');
    final qtyCtrl = TextEditingController(text: '1');
    final added = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Add BOM Item'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(controller: compCtrl, decoration: const InputDecoration(labelText: 'Component Type*')),
            const SizedBox(height: 8),
            TextField(controller: sizeCtrl, decoration: const InputDecoration(labelText: 'Pipe Size')),
            const SizedBox(height: 8),
            TextField(controller: specCtrl, decoration: const InputDecoration(labelText: 'Spec')),
            const SizedBox(height: 8),
            TextField(
              controller: qtyCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Quantity'),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Add')),
        ],
      ),
    );
    if (added == true && compCtrl.text.trim().isNotEmpty && mounted) {
      final api = context.read<AuthProvider>().apiService;
      try {
        await api.createBomEntry(widget.isoId, {
          'component_type': compCtrl.text.trim(),
          if (sizeCtrl.text.trim().isNotEmpty) 'pipe_size': sizeCtrl.text.trim(),
          if (specCtrl.text.trim().isNotEmpty) 'spec': specCtrl.text.trim().toUpperCase(),
          'quantity': int.tryParse(qtyCtrl.text.trim()) ?? 1,
        });
        await _load();
      } catch (e) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Failed to add BOM item: $e')));
        }
      }
    }
    compCtrl.dispose();
    sizeCtrl.dispose();
    specCtrl.dispose();
    qtyCtrl.dispose();
  }

  Future<void> _validateBomEntries() async {
    final api = context.read<AuthProvider>().apiService;
    try {
      final res = await api.validateBom(widget.isoId);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              'BOM validated — valid: ${res['valid'] ?? 0}, mismatch: ${res['mismatch'] ?? 0}',
            ),
          ),
        );
      }
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('BOM validation failed: $e')));
      }
    }
  }

  Future<void> _showAddWeldDialog() async {
    final numCtrl = TextEditingController();
    final typeCtrl = TextEditingController(text: 'BW');
    final stampCtrl = TextEditingController();
    final ndtCtrl = TextEditingController(text: 'RT');
    final added = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Add Weld Record'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(controller: numCtrl, decoration: const InputDecoration(labelText: 'Weld Number*')),
            const SizedBox(height: 8),
            TextField(controller: typeCtrl, decoration: const InputDecoration(labelText: 'Weld Type (BW/SW)')),
            const SizedBox(height: 8),
            TextField(controller: stampCtrl, decoration: const InputDecoration(labelText: 'Welder Stamp')),
            const SizedBox(height: 8),
            TextField(controller: ndtCtrl, decoration: const InputDecoration(labelText: 'NDT Method (RT/UT/PT)')),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          ElevatedButton(onPressed: () => Navigator.pop(ctx, true), child: const Text('Add')),
        ],
      ),
    );
    if (added == true && numCtrl.text.trim().isNotEmpty && mounted) {
      final api = context.read<AuthProvider>().apiService;
      try {
        await api.createWeld(widget.isoId, {
          'weld_number': numCtrl.text.trim(),
          if (typeCtrl.text.trim().isNotEmpty) 'weld_type': typeCtrl.text.trim(),
          if (stampCtrl.text.trim().isNotEmpty) 'welder_stamp': stampCtrl.text.trim(),
          if (ndtCtrl.text.trim().isNotEmpty) 'ndt_method': ndtCtrl.text.trim(),
        });
        await _load();
      } catch (e) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Failed to add weld: $e')));
        }
      }
    }
    numCtrl.dispose();
    typeCtrl.dispose();
    stampCtrl.dispose();
    ndtCtrl.dispose();
  }

  Widget _buildBomCard(BuildContext context) {
    final canEdit = _canEdit;
    return Card(
      child: ExpansionTile(
        title: Text('Bill of Materials (${_bomItems.length})',
            style: const TextStyle(fontWeight: FontWeight.bold)),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        children: [
          if (canEdit)
            Wrap(
              spacing: 8,
              children: [
                OutlinedButton.icon(
                  onPressed: _showAddBomDialog,
                  icon: const Icon(Icons.add, size: 16),
                  label: const Text('Add Item'),
                ),
                if (_bomItems.isNotEmpty)
                  ElevatedButton.icon(
                    onPressed: _validateBomEntries,
                    icon: const Icon(Icons.verified_outlined, size: 16),
                    label: const Text('Validate vs PMS'),
                  ),
              ],
            ),
          const SizedBox(height: 8),
          if (_bomItems.isEmpty)
            const Text('No BOM items recorded.')
          else
            ..._bomItems.map((item) {
              final id = item['id']?.toString();
              return ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text('${item['component_type'] ?? 'Item'} × ${item['quantity'] ?? 1}'),
                subtitle: Text('${item['pipe_size'] ?? '-'} • ${item['spec'] ?? '-'}'),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    StatusBadge(status: item['validation_status']?.toString() ?? 'pending'),
                    if (canEdit && id != null)
                      IconButton(
                        icon: const Icon(Icons.delete_outline, size: 18),
                        onPressed: () async {
                          final api = context.read<AuthProvider>().apiService;
                          try {
                            await api.deleteBomEntry(widget.isoId, id);
                            await _load();
                          } catch (e) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text('Delete failed: $e')),
                              );
                            }
                          }
                        },
                      ),
                  ],
                ),
              );
            }),
        ],
      ),
    );
  }

  Widget _buildWeldsCard(BuildContext context) {
    final canEdit = _canEdit;
    final items = (_welds?['items'] as List<dynamic>? ?? []).cast<Map<String, dynamic>>();
    return Card(
      child: ExpansionTile(
        title: Text('Welds & NDT (${items.length})',
            style: const TextStyle(fontWeight: FontWeight.bold)),
        childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
        children: [
          if (canEdit)
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton.icon(
                onPressed: _showAddWeldDialog,
                icon: const Icon(Icons.add, size: 16),
                label: const Text('Add Weld'),
              ),
            ),
          const SizedBox(height: 8),
          if (items.isEmpty)
            const Text('No weld records logged.')
          else
            ...items.map((w) {
              final wid = w['id']?.toString();
              final status = w['ndt_status']?.toString() ?? 'pending';
              return ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text('${w['weld_number'] ?? '-'} (${w['weld_type'] ?? 'BW'})'),
                subtitle: Text('Welder: ${w['welder_stamp'] ?? '-'} • NDT: ${w['ndt_method'] ?? '-'}'),
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (canEdit && wid != null)
                      DropdownButton<String>(
                        value: ['pending', 'accepted', 'rejected', 'repair'].contains(status)
                            ? status
                            : 'pending',
                        underline: const SizedBox.shrink(),
                        items: const [
                          DropdownMenuItem(value: 'pending', child: Text('pending')),
                          DropdownMenuItem(value: 'accepted', child: Text('accepted')),
                          DropdownMenuItem(value: 'rejected', child: Text('rejected')),
                          DropdownMenuItem(value: 'repair', child: Text('repair')),
                        ],
                        onChanged: (next) async {
                          if (next == null || next == status) return;
                          final api = context.read<AuthProvider>().apiService;
                          try {
                            await api.updateWeld(widget.isoId, wid, {'ndt_status': next});
                            await _load();
                          } catch (e) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text('NDT update failed: $e')),
                              );
                            }
                          }
                        },
                      )
                    else
                      StatusBadge(status: status),
                    if (canEdit && wid != null)
                      IconButton(
                        icon: const Icon(Icons.delete_outline, size: 18),
                        onPressed: () async {
                          final api = context.read<AuthProvider>().apiService;
                          try {
                            await api.deleteWeld(widget.isoId, wid);
                            await _load();
                          } catch (e) {
                            if (context.mounted) {
                              ScaffoldMessenger.of(context).showSnackBar(
                                SnackBar(content: Text('Delete failed: $e')),
                              );
                            }
                          }
                        },
                      ),
                  ],
                ),
              );
            }),
        ],
      ),
    );
  }
}
