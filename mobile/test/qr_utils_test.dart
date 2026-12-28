import 'package:flutter_test/flutter_test.dart';
import 'package:piping_qc_mobile/services/qr_utils.dart';

void main() {
  const sampleId = '123e4567-e89b-12d3-a456-426614174000';

  group('parseIsoIdFromQr', () {
    test('parses backend piping-qc:// deep link with query params', () {
      const payload =
          'piping-qc://iso/$sampleId?line=4-PW-100&rev=A&src=http://localhost:8000';
      expect(parseIsoIdFromQr(payload), sampleId);
    });

    test('parses web URL containing /iso/<uuid>', () {
      expect(
        parseIsoIdFromQr('https://qc.example.com/iso/$sampleId?tab=bom'),
        sampleId,
      );
    });

    test('parses raw UUID string with surrounding whitespace', () {
      expect(parseIsoIdFromQr('  $sampleId \n'), sampleId);
    });

    test('rejects invalid or unsafe payloads', () {
      expect(parseIsoIdFromQr(''), isNull);
      expect(parseIsoIdFromQr('https://example.com/not-an-iso'), isNull);
      expect(parseIsoIdFromQr('piping-qc://iso/../../etc/passwd'), isNull);
      expect(parseIsoIdFromQr('piping-qc://other/$sampleId'), isNull);
    });
  });
}
