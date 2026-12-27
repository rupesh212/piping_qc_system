import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import LoadingSpinner from "../components/LoadingSpinner";
import Navbar from "../components/Navbar";
import StatusBadge from "../components/StatusBadge";
import { useAuth } from "../contexts/AuthContext";
import { useToast } from "../contexts/ToastContext";
import api from "../services/api";

export default function ISODetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const canEdit = user?.role === "admin" || user?.role === "qa";

  const [iso, setIso] = useState(null);
  const [results, setResults] = useState(null);
  const [form, setForm] = useState({
    project_name: "",
    line_number: "",
    pipe_size: "",
    spec: "",
    weld_count: "",
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [showRawOcr, setShowRawOcr] = useState(false);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewType, setPreviewType] = useState("");

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      const [isoRes, resRes] = await Promise.all([
        api.get(`/iso/${id}`),
        api.get(`/iso/${id}/results`),
      ]);
      const d = isoRes.data;
      setIso(d);
      setResults(resRes.data);
      setForm({
        project_name: d.project_name || "",
        line_number: d.line_number || "",
        pipe_size: d.pipe_size || "",
        spec: d.spec || "",
        weld_count: d.weld_count ?? "",
      });
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to load ISO details", "error");
    } finally {
      setLoading(false);
    }
  }, [id, showToast]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  useEffect(() => {
    let active = true;
    let objectUrl = null;
    api
      .get(`/iso/${id}/file`, { responseType: "blob" })
      .then((res) => {
        if (!active) return;
        const mime = res.headers["content-type"] || res.data.type || "";
        objectUrl = window.URL.createObjectURL(res.data);
        setPreviewType(mime);
        setPreviewUrl(objectUrl);
      })
      .catch(() => {
        // Preview is optional (e.g. file missing on disk in seeded/test records)
      });
    return () => {
      active = false;
      if (objectUrl) window.URL.revokeObjectURL(objectUrl);
    };
  }, [id]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        project_name: form.project_name,
        line_number: form.line_number,
        pipe_size: form.pipe_size,
        spec: form.spec,
        weld_count: form.weld_count === "" ? null : Number(form.weld_count),
      };
      const res = await api.patch(`/iso/${id}`, payload);
      setIso(res.data);
      showToast("ISO details updated", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Update failed", "error");
    } finally {
      setSaving(false);
    }
  };

  const handleValidate = async () => {
    setValidating(true);
    try {
      const res = await api.post(`/iso/${id}/validate`);
      setResults(res.data);
      showToast("Validation complete", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Validation failed", "error");
    } finally {
      setValidating(false);
    }
  };

  const handleReprocess = async () => {
    setReprocessing(true);
    try {
      const res = await api.post(`/iso/${id}/reprocess`);
      setIso(res.data);
      setForm({
        project_name: res.data.project_name || "",
        line_number: res.data.line_number || "",
        pipe_size: res.data.pipe_size || "",
        spec: res.data.spec || "",
        weld_count: res.data.weld_count ?? "",
      });
      showToast("OCR reprocessed", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Reprocess failed", "error");
    } finally {
      setReprocessing(false);
    }
  };

  const handleDelete = async () => {
    if (!window.confirm("Delete this ISO drawing and its validation results?")) return;
    try {
      await api.delete(`/iso/${id}`);
      showToast("ISO deleted", "success");
      navigate("/iso");
    } catch (err) {
      showToast(err.response?.data?.detail || "Delete failed", "error");
    }
  };

  const handleDownload = () => {
    if (!previewUrl || !iso) return;
    const link = document.createElement("a");
    link.href = previewUrl;
    link.setAttribute("download", iso.file_name);
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <div className="flex items-center justify-between mb-6 flex-wrap gap-3">
          <div>
            <Link to="/iso" className="text-sm text-brand-600 hover:underline">
              ← Back to ISO Drawings
            </Link>
            <h1 className="text-2xl font-bold text-gray-800 mt-1">
              {iso?.file_name || "ISO Drawing Detail"}
            </h1>
          </div>
          {iso && canEdit && (
            <div className="flex items-center gap-2 flex-wrap">
              <button
                onClick={handleReprocess}
                disabled={reprocessing}
                className="text-sm bg-gray-700 hover:bg-gray-800 text-white px-3 py-2 rounded-lg disabled:opacity-50"
              >
                {reprocessing ? "Reprocessing…" : "Re-run OCR"}
              </button>
              <button
                onClick={handleValidate}
                disabled={validating || iso.status !== "processed"}
                className="text-sm bg-brand-600 hover:bg-brand-700 text-white px-3 py-2 rounded-lg disabled:opacity-50"
              >
                {validating ? "Validating…" : "Validate"}
              </button>
              <button
                onClick={handleDelete}
                className="text-sm bg-red-600 hover:bg-red-700 text-white px-3 py-2 rounded-lg"
              >
                Delete
              </button>
            </div>
          )}
        </div>

        {loading ? (
          <LoadingSpinner message="Loading ISO details…" />
        ) : !iso ? (
          <div className="bg-white rounded-xl shadow p-6 text-gray-500">ISO not found.</div>
        ) : (
          <div className="grid lg:grid-cols-2 gap-6">
            {/* Left: Editable OCR fields & Raw OCR */}
            <div className="space-y-6">
              <div className="bg-white rounded-xl shadow p-6">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="font-semibold text-gray-700">Extracted Fields</h2>
                  <StatusBadge status={iso.status} />
                </div>
                <form onSubmit={handleSave} className="space-y-3">
                  {[
                    { key: "project_name", label: "Project Name", type: "text" },
                    { key: "line_number", label: "Line Number", type: "text" },
                    { key: "pipe_size", label: "Pipe Size", type: "text" },
                    { key: "spec", label: "Spec / Piping Class", type: "text" },
                    { key: "weld_count", label: "Weld Count", type: "number" },
                  ].map((f) => (
                    <div key={f.key}>
                      <label className="block text-xs font-medium text-gray-500 uppercase mb-1">
                        {f.label}
                      </label>
                      <input
                        type={f.type}
                        value={form[f.key]}
                        disabled={!canEdit}
                        onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                        className="w-full border border-gray-300 rounded-lg px-3 py-2 text-sm disabled:bg-gray-100"
                      />
                    </div>
                  ))}
                  {canEdit && (
                    <button
                      type="submit"
                      disabled={saving}
                      className="bg-brand-600 hover:bg-brand-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50"
                    >
                      {saving ? "Saving…" : "Save Corrections"}
                    </button>
                  )}
                </form>
              </div>

              <div className="bg-white rounded-xl shadow p-6">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="font-semibold text-gray-700">Validation Results</h2>
                  {results && (
                    <span className="text-xs text-gray-500">
                      Pass: {results.passed} | Warn: {results.warnings} | Fail: {results.failed}
                    </span>
                  )}
                </div>
                {!results || results.results.length === 0 ? (
                  <p className="text-sm text-gray-400">No validation results yet.</p>
                ) : (
                  <div className="space-y-2">
                    {results.results.map((r, i) => (
                      <div key={i} className="flex items-start gap-2 text-sm border-b pb-2 last:border-b-0">
                        <StatusBadge status={r.result} />
                        <div>
                          <span className="font-mono text-xs text-gray-500 block">{r.rule_name}</span>
                          <span className="text-gray-700">{r.message}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="bg-white rounded-xl shadow p-6">
                <button
                  onClick={() => setShowRawOcr((v) => !v)}
                  className="text-sm font-semibold text-brand-600 hover:underline"
                >
                  {showRawOcr ? "Hide Raw OCR Text" : "Show Raw OCR Text"}
                </button>
                {showRawOcr && (
                  <pre className="mt-3 p-3 bg-gray-100 rounded text-xs overflow-auto max-h-64 whitespace-pre-wrap">
                    {iso.raw_ocr_text || "(empty)"}
                  </pre>
                )}
              </div>
            </div>

            {/* Right: Drawing Preview */}
            <div className="bg-white rounded-xl shadow p-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-semibold text-gray-700">Drawing Preview</h2>
                {previewUrl && (
                  <button
                    onClick={handleDownload}
                    className="text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 px-3 py-1.5 rounded"
                  >
                    Download
                  </button>
                )}
              </div>
              {!previewUrl ? (
                <p className="text-sm text-gray-400">Preview not available.</p>
              ) : previewType.includes("pdf") ? (
                <iframe
                  src={previewUrl}
                  title="ISO PDF Preview"
                  className="w-full h-[640px] border rounded"
                />
              ) : (
                <img
                  src={previewUrl}
                  alt={iso.file_name}
                  className="w-full h-auto rounded border object-contain max-h-[640px]"
                />
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
