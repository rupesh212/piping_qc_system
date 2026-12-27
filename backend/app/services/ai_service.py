"""
AI Anomaly Detection Service: uses rule-based heuristics to detect anomalies
in piping QA/QC data without requiring external ML libraries.
"""
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.iso import ISODrawing
from app.models.line_list import LineListEntry
from app.models.pms import PMSEntry


class AnomalyDetector:
    """
    Detects anomalies in piping ISO, Line List, and PMS data using
    deterministic heuristic rules.
    """

    _SEVERITY_WEIGHTS = {"high": 30, "medium": 15, "low": 5}
    _HARD_WELD_CEILING = 100

    @classmethod
    def _score_and_recommend(cls, anomalies: list[dict[str, str]]) -> tuple[float, str]:
        raw_score = sum(cls._SEVERITY_WEIGHTS.get(a["severity"], 5) for a in anomalies)
        risk_score = min(100.0, float(raw_score))
        if risk_score >= 60:
            recommendation = (
                "High risk detected. Immediately review all flagged anomalies before "
                "proceeding with fabrication or installation."
            )
        elif risk_score >= 30:
            recommendation = (
                "Moderate risk detected. Investigate flagged items and resolve spec or "
                "field discrepancies prior to sign-off."
            )
        elif risk_score > 0:
            recommendation = (
                "Low risk. Minor issues detected — verify and document resolutions."
            )
        else:
            recommendation = "No anomalies detected. ISO data appears consistent."
        return risk_score, recommendation

    def analyze_iso(
        self,
        iso_drawing: ISODrawing,
        line_list_entries: list,
        pms_entries: list,
        peer_avg_weld: Optional[float] = None,
    ) -> dict:
        """
        Detect anomalies for a single ISO drawing.

        Heuristics applied:
        1. Weld count anomaly    — weld_count > 2x peer average (when provided) or hard ceiling
        2. Spec mismatch pattern — same line_number appears with different specs across line list entries
        3. Missing critical fields — spec or pipe_size is empty/None on the ISO
        4. PMS coverage gap      — spec from ISO not found in any provided PMS entry

        Returns:
            {
                "anomalies": [{"type": str, "severity": "high/medium/low", "message": str}],
                "risk_score": float (0-100),
                "recommendation": str,
            }
        """
        anomalies: list[dict[str, str]] = []

        # --- Heuristic 1: Weld count anomaly ---
        if iso_drawing.weld_count is not None:
            if iso_drawing.weld_count > self._HARD_WELD_CEILING:
                anomalies.append({
                    "type": "weld_count_anomaly",
                    "severity": "high",
                    "message": (
                        f"ISO '{iso_drawing.file_name}' has {iso_drawing.weld_count} welds, "
                        f"which exceeds the high-complexity threshold of {self._HARD_WELD_CEILING}."
                    ),
                })
            elif peer_avg_weld is not None and iso_drawing.weld_count > 2 * peer_avg_weld:
                anomalies.append({
                    "type": "weld_count_anomaly",
                    "severity": "high",
                    "message": (
                        f"ISO '{iso_drawing.file_name}' weld count {iso_drawing.weld_count} is more than "
                        f"2x the average ({peer_avg_weld:.1f}) for spec '{iso_drawing.spec}'."
                    ),
                })
            elif iso_drawing.weld_count > self._HARD_WELD_CEILING * 0.5:
                anomalies.append({
                    "type": "weld_count_anomaly",
                    "severity": "medium",
                    "message": (
                        f"ISO '{iso_drawing.file_name}' has {iso_drawing.weld_count} welds, "
                        f"which is elevated (>{self._HARD_WELD_CEILING * 0.5})."
                    ),
                })

        # --- Heuristic 2: Spec mismatch pattern ---
        # Check whether the same line_number appears with different specs in line_list_entries
        if iso_drawing.line_number and line_list_entries:
            matching_ll = [
                ll for ll in line_list_entries
                if ll.line_number == iso_drawing.line_number
            ]
            specs_seen = {ll.spec.strip().upper() for ll in matching_ll if ll.spec}
            if len(specs_seen) > 1:
                anomalies.append({
                    "type": "spec_mismatch_pattern",
                    "severity": "high",
                    "message": (
                        f"Line number '{iso_drawing.line_number}' appears with multiple "
                        f"different specs across batches: {sorted(specs_seen)}."
                    ),
                })
            elif specs_seen and iso_drawing.spec:
                iso_spec_norm = iso_drawing.spec.strip().upper()
                if iso_spec_norm not in specs_seen:
                    anomalies.append({
                        "type": "spec_mismatch_pattern",
                        "severity": "high",
                        "message": (
                            f"ISO spec '{iso_drawing.spec}' does not match any Line List spec "
                            f"for line number '{iso_drawing.line_number}': {sorted(specs_seen)}."
                        ),
                    })

        # --- Heuristic 3: Missing critical fields ---
        missing: list[str] = []
        if not iso_drawing.spec or not iso_drawing.spec.strip():
            missing.append("spec")
        if not iso_drawing.pipe_size or not iso_drawing.pipe_size.strip():
            missing.append("pipe_size")
        if missing:
            severity = "high" if len(missing) > 1 else "medium"
            anomalies.append({
                "type": "missing_critical_fields",
                "severity": severity,
                "message": (
                    f"ISO '{iso_drawing.file_name}' is missing critical field(s): "
                    f"{', '.join(missing)}."
                ),
            })

        # --- Heuristic 4: PMS coverage gap ---
        iso_spec = iso_drawing.spec.strip().upper() if iso_drawing.spec else None
        if iso_spec:
            pms_spec_codes = {
                e.spec_code.strip().upper() for e in pms_entries if e.spec_code
            }
            if iso_spec not in pms_spec_codes:
                anomalies.append({
                    "type": "pms_coverage_gap",
                    "severity": "high",
                    "message": (
                        f"Spec '{iso_drawing.spec}' from ISO '{iso_drawing.file_name}' "
                        f"is not covered by any PMS entry."
                    ),
                })

        risk_score, recommendation = self._score_and_recommend(anomalies)
        return {
            "anomalies": anomalies,
            "risk_score": risk_score,
            "recommendation": recommendation,
        }

    def analyze_all(
        self,
        isos: list,
        line_list_entries: list,
        pms_entries: list,
    ) -> dict:
        """
        Run anomaly detection across a collection of ISO drawings, passing each
        spec's peer average weld count into analyze_iso so weld outliers are
        scored and recommended consistently.

        Returns:
            {
                "total_isos_analysed": int,
                "total_anomalies": int,
                "high_risk_isos": int,
                "results": [per-ISO result dicts with iso_id and file_name added],
                "overall_risk_score": float,
                "summary": str,
            }
        """
        spec_weld_map: dict[str, list[int]] = {}
        for iso in isos:
            if iso.spec and iso.weld_count is not None:
                key = iso.spec.strip().upper()
                spec_weld_map.setdefault(key, []).append(iso.weld_count)

        results = []
        for iso in isos:
            peer_avg: Optional[float] = None
            if iso.spec and iso.weld_count is not None:
                peers = spec_weld_map.get(iso.spec.strip().upper(), [])
                if len(peers) > 1:
                    peer_avg = sum(peers) / len(peers)

            per_iso = self.analyze_iso(
                iso, line_list_entries, pms_entries, peer_avg_weld=peer_avg
            )
            per_iso["iso_id"] = str(iso.id)
            per_iso["file_name"] = iso.file_name
            results.append(per_iso)

        total_anomalies = sum(len(r["anomalies"]) for r in results)
        high_risk_count = sum(1 for r in results if r["risk_score"] >= 60)
        overall_risk = (
            sum(r["risk_score"] for r in results) / len(results) if results else 0.0
        )

        if overall_risk >= 60:
            summary = "System-wide high risk. Immediate review required across multiple ISOs."
        elif overall_risk >= 30:
            summary = "Moderate system risk. Several ISOs require attention before sign-off."
        elif overall_risk > 0:
            summary = "Low system risk. Spot-check flagged ISOs."
        else:
            summary = "No anomalies detected across all ISOs."

        return {
            "total_isos_analysed": len(isos),
            "total_anomalies": total_anomalies,
            "high_risk_isos": high_risk_count,
            "results": results,
            "overall_risk_score": round(overall_risk, 2),
            "summary": summary,
        }
