import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import LoadingSpinner from "../components/LoadingSpinner";
import Navbar from "../components/Navbar";
import StatusBadge from "../components/StatusBadge";
import { useAuth } from "../contexts/AuthContext";
import { useToast } from "../contexts/ToastContext";
import api from "../services/api";

function ConfidenceBadge({ score }) {
  if (score === undefined || score === null || score === 0) return null;
  const tone =
    score >= 85
      ? "bg-green-100 text-green-700"
      : score >= 60
      ? "bg-amber-100 text-amber-700"
      : "bg-red-100 text-red-700";
  return (
    <span className={`ml-2 text-[10px] font-semibold px-1.5 py-0.5 rounded ${tone}`}>
      {Math.round(score)}% conf
    </span>
  );
}

const EDITABLE_FIELDS = [
  { key: "project_name", label: "Project Name", type: "text" },
  { key: "line_number", label: "Line Number", type: "text" },
  { key: "pipe_size", label: "Pipe Size", type: "text" },
  { key: "spec", label: "Spec / Piping Class", type: "text" },
  { key: "weld_count", label: "Weld Count", type: "number" },
  { key: "revision", label: "Revision", type: "text" },
  { key: "schedule", label: "Schedule", type: "text" },
  { key: "design_pressure", label: "Design Pressure", type: "text" },
  { key: "design_temperature", label: "Design Temperature", type: "text" },
  { key: "from_equipment", label: "From Equipment", type: "text" },
  { key: "to_equipment", label: "To Equipment", type: "text" },
];

export default function ISODetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showToast } = useToast();
  const canEdit = user?.role === "admin" || user?.role === "qa";

  const [iso, setIso] = useState(null);
  const [results, setResults] = useState(null);
  const [bomItems, setBomItems] = useState([]);
  const [weldsData, setWeldsData] = useState({ total: 0, pending: 0, accepted: 0, rejected: 0, repair: 0, items: [] });
  const [revisions, setRevisions] = useState([]);
  const [diffResult, setDiffResult] = useState(null);
  const [compareId, setCompareId] = useState("");
  const [activeTab, setActiveTab] = useState("validation");

  const [form, setForm] = useState({
    project_name: "",
    line_number: "",
    pipe_size: "",
    spec: "",
    weld_count: "",
    revision: "",
    schedule: "",
    design_pressure: "",
    design_temperature: "",
    from_equipment: "",
    to_equipment: "",
  });
  const [newBom, setNewBom] = useState({ item_no: "", component_type: "", pipe_size: "", spec: "", material: "", rating: "", quantity: 1 });
  const [newWeld, setNewWeld] = useState({ weld_number: "", weld_type: "BW", pipe_size: "", welder_stamp: "", ndt_method: "RT", ndt_status: "pending" });

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [showRawOcr, setShowRawOcr] = useState(false);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [previewType, setPreviewType] = useState("");
  const [qrUrl, setQrUrl] = useState(null);

  const syncForm = (d) => {
    setForm({
      project_name: d.project_name || "",
      line_number: d.line_number || "",
      pipe_size: d.pipe_size || "",
      spec: d.spec || "",
      weld_count: d.weld_count ?? "",
      revision: d.revision || "",
      schedule: d.schedule || "",
      design_pressure: d.design_pressure || "",
      design_temperature: d.design_temperature || "",
      from_equipment: d.from_equipment || "",
      to_equipment: d.to_equipment || "",
    });
  };

  const fetchAll = useCallback(async () => {
    setLoading(true);
    try {
      const [isoRes, resRes, bomRes, weldRes, revRes] = await Promise.all([
        api.get(`/iso/${id}`),
        api.get(`/iso/${id}/results`),
        api.get(`/iso/${id}/bom`).catch(() => ({ data: [] })),
        api.get(`/iso/${id}/welds`).catch(() => ({ data: { total: 0, pending: 0, accepted: 0, rejected: 0, repair: 0, items: [] } })),
        api.get(`/iso/${id}/revisions`).catch(() => ({ data: [] })),
      ]);
      setIso(isoRes.data);
      setResults(resRes.data);
      setBomItems(bomRes.data);
      setWeldsData(weldRes.data);
      setRevisions(revRes.data);
      syncForm(isoRes.data);
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to load ISO details", "error");
    } finally {
      setLoading(false);
    }
  }, [id, showToast]);

  useEffect(() => {
    let active = true;
    Promise.all([
      api.get(`/iso/${id}`),
      api.get(`/iso/${id}/results`),
      api.get(`/iso/${id}/bom`).catch(() => ({ data: [] })),
      api.get(`/iso/${id}/welds`).catch(() => ({ data: { total: 0, pending: 0, accepted: 0, rejected: 0, repair: 0, items: [] } })),
      api.get(`/iso/${id}/revisions`).catch(() => ({ data: [] })),
    ])
      .then(([isoRes, resRes, bomRes, weldRes, revRes]) => {
        if (!active) return;
        setIso(isoRes.data);
        setResults(resRes.data);
        setBomItems(bomRes.data);
        setWeldsData(weldRes.data);
        setRevisions(revRes.data);
        syncForm(isoRes.data);
      })
      .catch((err) => {
        if (!active) return;
        showToast(err.response?.data?.detail || "Failed to load ISO details", "error");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [id, showToast]);

  // Poll OCR status while queued or processing
  useEffect(() => {
    if (!iso || (iso.status !== "queued" && iso.status !== "processing")) return undefined;
    const timer = setInterval(async () => {
      try {
        const res = await api.get(`/iso/${id}/status`);
        if (res.data.status !== iso.status) {
          fetchAll();
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [iso, id, fetchAll]);

  useEffect(() => {
    let active = true;
    let fileObjUrl = null;
    let qrObjUrl = null;

    api
      .get(`/iso/${id}/file`, { responseType: "blob" })
      .then((res) => {
        if (!active) return;
        const mime = res.headers["content-type"] || res.data.type || "";
        fileObjUrl = window.URL.createObjectURL(res.data);
        setPreviewType(mime);
        setPreviewUrl(fileObjUrl);
      })
      .catch(() => {});

    api
      .get(`/iso/${id}/qr`, { responseType: "blob" })
      .then((res) => {
        if (!active) return;
        qrObjUrl = window.URL.createObjectURL(res.data);
        setQrUrl(qrObjUrl);
      })
      .catch(() => {});

    return () => {
      active = false;
      if (fileObjUrl) window.URL.revokeObjectURL(fileObjUrl);
      if (qrObjUrl) window.URL.revokeObjectURL(qrObjUrl);
    };
  }, [id]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        ...form,
        weld_count: form.weld_count === "" ? null : Number(form.weld_count),
      };
      const res = await api.patch(`/iso/${id}`, payload);
      setIso(res.data);
      syncForm(res.data);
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
      const bomRes = await api.get(`/iso/${id}/bom`).catch(() => ({ data: bomItems }));
      setBomItems(bomRes.data);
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
      syncForm(res.data);
      showToast(res.data.status === "queued" ? "OCR queued in background" : "OCR reprocessed", "success");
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

  const handleAddBom = async (e) => {
    e.preventDefault();
    try {
      const res = await api.post(`/iso/${id}/bom`, {
        ...newBom,
        quantity: Number(newBom.quantity) || 1,
      });
      setBomItems((prev) => [...prev, res.data]);
      setNewBom({ item_no: "", component_type: "", pipe_size: "", spec: "", material: "", rating: "", quantity: 1 });
      showToast("BOM entry added", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to add BOM item", "error");
    }
  };

  const handleValidateBom = async () => {
    try {
      const res = await api.post(`/iso/${id}/bom/validate`);
      const bomRes = await api.get(`/iso/${id}/bom`);
      setBomItems(bomRes.data);
      showToast(`BOM checked: ${res.data.valid} valid, ${res.data.mismatch} mismatch`, "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "BOM validation failed", "error");
    }
  };

  const handleImportBom = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api.post(`/iso/${id}/bom/import`, fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setBomItems((prev) => [...prev, ...(res.data.items || [])]);
      showToast(`Imported ${res.data.imported} BOM item(s)`, "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "BOM import failed", "error");
    }
  };

  const handleDeleteBom = async (entryId) => {
    try {
      await api.delete(`/iso/${id}/bom/${entryId}`);
      setBomItems((prev) => prev.filter((item) => item.id !== entryId));
    } catch (err) {
      showToast(err.response?.data?.detail || "Delete failed", "error");
    }
  };

  const handleAddWeld = async (e) => {
    e.preventDefault();
    try {
      await api.post(`/iso/${id}/welds`, newWeld);
      const res = await api.get(`/iso/${id}/welds`);
      setWeldsData(res.data);
      setNewWeld({ weld_number: "", weld_type: "BW", pipe_size: "", welder_stamp: "", ndt_method: "RT", ndt_status: "pending" });
      showToast("Weld recorded", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to record weld", "error");
    }
  };

  const handleUpdateWeldStatus = async (weldId, ndt_status) => {
    try {
      await api.patch(`/iso/${id}/welds/${weldId}`, { ndt_status });
      const res = await api.get(`/iso/${id}/welds`);
      setWeldsData(res.data);
    } catch (err) {
      showToast(err.response?.data?.detail || "Status update failed", "error");
    }
  };

  const handleDeleteWeld = async (weldId) => {
    try {
      await api.delete(`/iso/${id}/welds/${weldId}`);
      const res = await api.get(`/iso/${id}/welds`);
      setWeldsData(res.data);
    } catch (err) {
      showToast(err.response?.data?.detail || "Delete failed", "error");
    }
  };

  const handleCompare = async () => {
    if (!compareId) return;
    try {
      const res = await api.get(`/iso/${id}/diff/${compareId}`);
      setDiffResult(res.data);
    } catch (err) {
      showToast(err.response?.data?.detail || "Failed to compare revisions", "error");
    }
  };

  const handleDownload = (url, fileName) => {
    if (!url) return;
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", fileName);
    document.body.appendChild(link);
    link.click();
    link.remove();
  };

  const conf = iso?.ocr_confidence || {};

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <div className="flex items-center justify-between mb-6 flex-wrap gap-3">
          <div>
            <Link to="/iso" className="text-sm text-brand-600 hover:underline">
              ← Back to ISO Drawings
            </Link>
            <h1 className="text-2xl font-bold text-gray-800 mt-1 flex items-center gap-2 flex-wrap">
              {iso?.file_name || "ISO Drawing Detail"}
              {iso?.revision && (
                <span className="text-xs font-semibold bg-gray-200 text-gray-700 px-2 py-0.5 rounded">
                  Rev {iso.revision}
                </span>
              )}
              {iso?.is_superseded && (
                <span className="text-xs font-semibold bg-amber-100 text-amber-800 px-2 py-0.5 rounded">
                  SUPERSEDED
                </span>
              )}
            </h1>
          </div>
          {iso && canEdit && (
            <div className="flex items-center gap-2 flex-wrap">
              <button
                onClick={handleReprocess}
                disabled={reprocessing}
                className="text-sm bg-gray-700 hover:bg-gray-800 text-white px-3 py-2 rounded-lg disabled:opacity-50"
              >
                {reprocessing ? "Queueing…" : "Re-run OCR"}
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
          <div className="space-y-6">
            {iso.error_message && (
              <div className="bg-red-50 border border-red-200 text-red-800 rounded-xl p-4 text-sm">
                <strong className="font-semibold">OCR Error:</strong> {iso.error_message}
                {iso.ocr_attempts > 0 && (
                  <span className="ml-2 text-xs text-red-600">(attempts: {iso.ocr_attempts})</span>
                )}
              </div>
            )}

            <div className="grid lg:grid-cols-2 gap-6">
              {/* Left: Editable OCR fields & Raw OCR */}
              <div className="space-y-6">
                <div className="bg-white rounded-xl shadow p-6">
                  <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
                    <h2 className="font-semibold text-gray-700">
                      Extracted Fields
                      {conf.overall > 0 && <ConfidenceBadge score={conf.overall} />}
                    </h2>
                    <div className="flex items-center gap-2">
                      {iso.ocr_provider && (
                        <span className="text-[11px] text-gray-400 uppercase">{iso.ocr_provider}</span>
                      )}
                      <StatusBadge status={iso.status} />
                    </div>
                  </div>
                  <form onSubmit={handleSave} className="grid sm:grid-cols-2 gap-3">
                    {EDITABLE_FIELDS.map((f) => (
                      <div key={f.key} className={f.key === "project_name" ? "sm:col-span-2" : ""}>
                        <label className="block text-xs font-medium text-gray-500 uppercase mb-1">
                          {f.label}
                          <ConfidenceBadge score={conf[f.key]} />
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
                      <div className="sm:col-span-2 pt-1">
                        <button
                          type="submit"
                          disabled={saving}
                          className="bg-brand-600 hover:bg-brand-700 text-white px-4 py-2 rounded-lg text-sm font-medium disabled:opacity-50"
                        >
                          {saving ? "Saving…" : "Save Corrections"}
                        </button>
                      </div>
                    )}
                  </form>
                </div>

                {/* Raw OCR + QR Code */}
                <div className="grid sm:grid-cols-3 gap-4">
                  <div className="sm:col-span-2 bg-white rounded-xl shadow p-6">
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
                  <div className="bg-white rounded-xl shadow p-4 flex flex-col items-center justify-center">
                    <span className="text-xs font-semibold text-gray-500 uppercase mb-2">Spool QR Tag</span>
                    {qrUrl ? (
                      <>
                        <img src={qrUrl} alt="ISO QR Code" className="w-28 h-28" />
                        <button
                          onClick={() => handleDownload(qrUrl, `iso-${id.slice(0, 8)}-qr.svg`)}
                          className="mt-2 text-xs text-brand-600 hover:underline"
                        >
                          Download SVG
                        </button>
                      </>
                    ) : (
                      <span className="text-xs text-gray-400">Unavailable</span>
                    )}
                  </div>
                </div>
              </div>

              {/* Right: Drawing Preview */}
              <div className="bg-white rounded-xl shadow p-6">
                <div className="flex items-center justify-between mb-4">
                  <h2 className="font-semibold text-gray-700">Drawing Preview</h2>
                  {previewUrl && (
                    <button
                      onClick={() => handleDownload(previewUrl, iso.file_name)}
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

            {/* Bottom tabbed panel: Validation / BOM / Welds / Revisions */}
            <div className="bg-white rounded-xl shadow p-6">
              <div className="flex gap-2 border-b mb-4 flex-wrap">
                {[
                  { key: "validation", label: `Validation (${results?.total_rules ?? 0})` },
                  { key: "bom", label: `BOM (${bomItems.length})` },
                  { key: "welds", label: `Welds & NDT (${weldsData.total})` },
                  { key: "revisions", label: `Revisions (${revisions.length})` },
                ].map((tab) => (
                  <button
                    key={tab.key}
                    onClick={() => setActiveTab(tab.key)}
                    className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors ${
                      activeTab === tab.key
                        ? "border-brand-600 text-brand-600"
                        : "border-transparent text-gray-500 hover:text-gray-700"
                    }`}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {activeTab === "validation" && (
                <div>
                  {results && (
                    <p className="text-xs text-gray-500 mb-3">
                      Pass: {results.passed} | Warn: {results.warnings} | Fail: {results.failed}
                    </p>
                  )}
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
              )}

              {activeTab === "bom" && (
                <div className="space-y-4">
                  <div className="flex justify-between items-center flex-wrap gap-2">
                    <h3 className="text-sm font-semibold text-gray-700">Bill of Materials</h3>
                    {canEdit && (
                      <div className="flex items-center gap-2">
                        <label className="cursor-pointer text-xs bg-gray-700 hover:bg-gray-800 text-white px-3 py-1.5 rounded">
                          Import CSV/XLSX
                          <input
                            type="file"
                            accept=".csv,.xlsx,.xls"
                            onChange={handleImportBom}
                            className="hidden"
                          />
                        </label>
                        {bomItems.length > 0 && (
                          <button
                            onClick={handleValidateBom}
                            className="text-xs bg-indigo-600 hover:bg-indigo-700 text-white px-3 py-1.5 rounded"
                          >
                            Validate BOM vs PMS
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                  {canEdit && (
                    <form onSubmit={handleAddBom} className="grid sm:grid-cols-7 gap-2 text-xs">
                      <input placeholder="Item #" value={newBom.item_no} onChange={(e) => setNewBom({ ...newBom, item_no: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input required placeholder="Component*" value={newBom.component_type} onChange={(e) => setNewBom({ ...newBom, component_type: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Size" value={newBom.pipe_size} onChange={(e) => setNewBom({ ...newBom, pipe_size: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Spec" value={newBom.spec} onChange={(e) => setNewBom({ ...newBom, spec: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Material" value={newBom.material} onChange={(e) => setNewBom({ ...newBom, material: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Qty" type="number" min="1" value={newBom.quantity} onChange={(e) => setNewBom({ ...newBom, quantity: e.target.value })} className="border rounded px-2 py-1.5" />
                      <button type="submit" className="bg-brand-600 text-white rounded px-3 py-1.5 font-medium">Add</button>
                    </form>
                  )}
                  {bomItems.length === 0 ? (
                    <p className="text-sm text-gray-400">No BOM entries yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-gray-50 text-gray-500 uppercase">
                          <tr>
                            <th className="px-2 py-2">Item</th>
                            <th className="px-2 py-2">Component</th>
                            <th className="px-2 py-2">Size</th>
                            <th className="px-2 py-2">Spec</th>
                            <th className="px-2 py-2">Material</th>
                            <th className="px-2 py-2">Qty</th>
                            <th className="px-2 py-2">Status</th>
                            <th className="px-2 py-2">Message</th>
                            {canEdit && <th className="px-2 py-2" />}
                          </tr>
                        </thead>
                        <tbody>
                          {bomItems.map((b) => (
                            <tr key={b.id} className="border-t">
                              <td className="px-2 py-2">{b.item_no || "-"}</td>
                              <td className="px-2 py-2 font-medium">{b.component_type}</td>
                              <td className="px-2 py-2">{b.pipe_size || "-"}</td>
                              <td className="px-2 py-2">{b.spec || "-"}</td>
                              <td className="px-2 py-2">{b.material || "-"}</td>
                              <td className="px-2 py-2">{b.quantity}</td>
                              <td className="px-2 py-2"><StatusBadge status={b.validation_status} /></td>
                              <td className="px-2 py-2 text-gray-600">{b.validation_message || "-"}</td>
                              {canEdit && (
                                <td className="px-2 py-2">
                                  <button onClick={() => handleDeleteBom(b.id)} className="text-red-600 hover:underline">Delete</button>
                                </td>
                              )}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "welds" && (
                <div className="space-y-4">
                  <div className="flex gap-4 text-xs text-gray-600 flex-wrap">
                    <span>Total: <strong>{weldsData.total}</strong></span>
                    <span>Pending: <strong>{weldsData.pending}</strong></span>
                    <span>Accepted: <strong className="text-green-700">{weldsData.accepted}</strong></span>
                    <span>Rejected: <strong className="text-red-700">{weldsData.rejected}</strong></span>
                    <span>Repair: <strong className="text-amber-700">{weldsData.repair}</strong></span>
                  </div>
                  {canEdit && (
                    <form onSubmit={handleAddWeld} className="grid sm:grid-cols-6 gap-2 text-xs">
                      <input required placeholder="Weld #*" value={newWeld.weld_number} onChange={(e) => setNewWeld({ ...newWeld, weld_number: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Type (BW/SW)" value={newWeld.weld_type} onChange={(e) => setNewWeld({ ...newWeld, weld_type: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="Welder Stamp" value={newWeld.welder_stamp} onChange={(e) => setNewWeld({ ...newWeld, welder_stamp: e.target.value })} className="border rounded px-2 py-1.5" />
                      <input placeholder="NDT (RT/UT/PT)" value={newWeld.ndt_method} onChange={(e) => setNewWeld({ ...newWeld, ndt_method: e.target.value })} className="border rounded px-2 py-1.5" />
                      <select value={newWeld.ndt_status} onChange={(e) => setNewWeld({ ...newWeld, ndt_status: e.target.value })} className="border rounded px-2 py-1.5">
                        <option value="pending">pending</option>
                        <option value="accepted">accepted</option>
                        <option value="rejected">rejected</option>
                        <option value="repair">repair</option>
                      </select>
                      <button type="submit" className="bg-brand-600 text-white rounded px-3 py-1.5 font-medium">Add Weld</button>
                    </form>
                  )}
                  {weldsData.items.length === 0 ? (
                    <p className="text-sm text-gray-400">No welds logged yet.</p>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="bg-gray-50 text-gray-500 uppercase">
                          <tr>
                            <th className="px-2 py-2">Weld #</th>
                            <th className="px-2 py-2">Type</th>
                            <th className="px-2 py-2">Size</th>
                            <th className="px-2 py-2">Welder</th>
                            <th className="px-2 py-2">NDT</th>
                            <th className="px-2 py-2">Status</th>
                            {canEdit && <th className="px-2 py-2">Actions</th>}
                          </tr>
                        </thead>
                        <tbody>
                          {weldsData.items.map((w) => (
                            <tr key={w.id} className="border-t">
                              <td className="px-2 py-2 font-medium">{w.weld_number}</td>
                              <td className="px-2 py-2">{w.weld_type || "-"}</td>
                              <td className="px-2 py-2">{w.pipe_size || "-"}</td>
                              <td className="px-2 py-2">{w.welder_stamp || "-"}</td>
                              <td className="px-2 py-2">{w.ndt_method || "-"}</td>
                              <td className="px-2 py-2"><StatusBadge status={w.ndt_status} /></td>
                              {canEdit && (
                                <td className="px-2 py-2 flex items-center gap-2">
                                  <select
                                    value={w.ndt_status}
                                    onChange={(e) => handleUpdateWeldStatus(w.id, e.target.value)}
                                    className="border rounded px-1 py-0.5 text-xs"
                                  >
                                    <option value="pending">pending</option>
                                    <option value="accepted">accepted</option>
                                    <option value="rejected">rejected</option>
                                    <option value="repair">repair</option>
                                  </select>
                                  <button onClick={() => handleDeleteWeld(w.id)} className="text-red-600 hover:underline">Delete</button>
                                </td>
                              )}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "revisions" && (
                <div className="space-y-4">
                  <div className="space-y-2">
                    {revisions.map((r) => (
                      <div key={r.id} className="flex items-center justify-between text-sm border rounded p-3">
                        <div className="flex items-center gap-2 flex-wrap">
                          <Link to={`/iso/${r.id}`} className="font-medium text-brand-600 hover:underline">
                            {r.file_name}
                          </Link>
                          {r.revision && <span className="text-xs bg-gray-100 px-2 py-0.5 rounded">Rev {r.revision}</span>}
                          {r.is_superseded && <span className="text-xs bg-amber-100 text-amber-800 px-2 py-0.5 rounded">SUPERSEDED</span>}
                          {r.id === id && <span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded">CURRENT</span>}
                        </div>
                        <StatusBadge status={r.status} />
                      </div>
                    ))}
                  </div>
                  {revisions.length > 1 && (
                    <div className="flex items-center gap-2 flex-wrap pt-2 border-t">
                      <select
                        value={compareId}
                        onChange={(e) => setCompareId(e.target.value)}
                        className="border rounded px-2 py-1.5 text-sm"
                      >
                        <option value="">Select revision to diff…</option>
                        {revisions
                          .filter((r) => r.id !== id)
                          .map((r) => (
                            <option key={r.id} value={r.id}>
                              {r.file_name} {r.revision ? `(Rev ${r.revision})` : ""}
                            </option>
                          ))}
                      </select>
                      <button
                        onClick={handleCompare}
                        disabled={!compareId}
                        className="text-sm bg-gray-800 text-white px-3 py-1.5 rounded disabled:opacity-50"
                      >
                        Compare Diff
                      </button>
                    </div>
                  )}
                  {diffResult && (
                    <div className="bg-gray-50 border rounded p-3 text-xs space-y-2">
                      <p className="font-semibold text-gray-700">
                        Changes ({diffResult.changed_fields.length})
                      </p>
                      {diffResult.changed_fields.length === 0 ? (
                        <p className="text-gray-500">No field differences between selected revisions.</p>
                      ) : (
                        diffResult.changed_fields.map((cf) => (
                          <div key={cf.field} className="flex gap-2">
                            <span className="font-mono w-36">{cf.field}</span>
                            <span className="text-red-600 line-through">{cf.old_value ?? "(empty)"}</span>
                            <span>→</span>
                            <span className="text-green-700 font-medium">{cf.new_value ?? "(empty)"}</span>
                          </div>
                        ))
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
