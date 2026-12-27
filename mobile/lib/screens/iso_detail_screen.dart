import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/auth_provider.dart';
import '../services/api_service.dart';
import '../widgets/status_badge.dart';

class IsoDetailScreen extends StatefulWidget {
  final String isoId;

  const IsoDetailScreen({super.key, required this.isoId});

  @override
  State<IsoDetailScreen> createState() => _IsoDetailScreenState();
}

class _IsoDetailScreenState extends State<IsoDetailScreen> {
  final _lineCtrl = TextEditingController();
  final _sizeCtrl = TextEditingController();
  final _specCtrl = TextEditingController();
  final _weldCtrl = TextEditingController();

  Map<String, dynamic>? _iso;
  Map<String, dynamic>? _results;
  bool _loading = true;
  bool _saving = false;
  bool _validating = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _lineCtrl.dispose();
    _sizeCtrl.dispose();
    _specCtrl.dispose();
    _weldCtrl.dispose();
    super.dispose();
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
      if (mounted) {
        setState(() {
          _iso = iso;
          _results = results;
          _lineCtrl.text = iso['line_number']?.toString() ?? '';
          _sizeCtrl.text = iso['pipe_size']?.toString() ?? '';
          _specCtrl.text = iso['spec']?.toString() ?? '';
          _weldCtrl.text = iso['weld_count']?.toString() ?? '';
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _save() async {
    setState(() => _saving = true);
    final api = context.read<AuthProvider>().apiService;
    try {
      final weldText = _weldCtrl.text.trim();
      final updated = await api.updateISO(widget.isoId, {
        'line_number': _lineCtrl.text.trim(),
        'pipe_size': _sizeCtrl.text.trim(),
        'spec': _specCtrl.text.trim(),
        if (weldText.isNotEmpty) 'weld_count': int.tryParse(weldText),
      });
      if (mounted) {
        setState(() => _iso = updated);
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('ISO fields updated')),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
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
                        StatusBadge(status: _iso?['status']?.toString() ?? 'pending'),
                        ElevatedButton(
                          onPressed: _validating || _iso?['status'] != 'processed'
                              ? null
                              : _validate,
                          child: Text(_validating ? 'Validating…' : 'Validate'),
                        ),
                      ],
                    ),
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
