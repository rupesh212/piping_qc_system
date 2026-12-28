final _uuidRegex = RegExp(
  r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$',
);

/// Extracts a valid ISO drawing UUID from a QR tag payload.
///
/// Supports:
/// - Backend deep link: `piping-qc://iso/<uuid>?line=...&rev=...&src=...`
/// - Web URL path: `https://host/iso/<uuid>`
/// - Raw UUID string: `<uuid>`
///
/// Returns `null` if the payload does not contain a valid UUID.
String? parseIsoIdFromQr(String raw) {
  final trimmed = raw.trim();
  if (trimmed.isEmpty) return null;

  if (_uuidRegex.hasMatch(trimmed)) {
    return trimmed;
  }

  final uri = Uri.tryParse(trimmed);
  if (uri == null) return null;

  // piping-qc://iso/<uuid> -> host == 'iso', pathSegments == ['<uuid>']
  if (uri.scheme == 'piping-qc' && uri.host == 'iso') {
    if (uri.pathSegments.isNotEmpty) {
      final candidate = uri.pathSegments.first;
      if (_uuidRegex.hasMatch(candidate)) return candidate;
    }
    return null;
  }

  // https://example.com/iso/<uuid>
  final segments = uri.pathSegments;
  for (var i = 0; i < segments.length - 1; i++) {
    if (segments[i] == 'iso' && _uuidRegex.hasMatch(segments[i + 1])) {
      return segments[i + 1];
    }
  }

  return null;
}
