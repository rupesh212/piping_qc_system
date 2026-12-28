import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import DataTable from "../components/DataTable";
import FileUpload from "../components/FileUpload";
import LoadingSpinner from "../components/LoadingSpinner";
import Navbar from "../components/Navbar";
import Pagination from "../components/Pagination";
import SearchFilter from "../components/SearchFilter";
import StatusBadge from "../components/StatusBadge";
import { useToast } from "../contexts/ToastContext";
import api from "../services/api";

const LIMIT = 20;

const STATUS_FILTER_OPTIONS = [
  { value: "queued", label: "Queued" },
  { value: "processing", label: "Processing" },
  { value: "pending", label: "Pending" },
  { value: "processed", label: "Processed" },
  { value: "error", label: "Error" },
];

export default function ISOUpload() {
  const { showToast } = useToast();

  const [isos, setIsos] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [tableLoading, setTableLoading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [projectName, setProjectName] = useState("");
  const [revision, setRevision] = useState("");
  const [supersedesId, setSupersedesId] = useState("");
  const [exportResult, setExportResult] = useState("");
  const [exportFromDate, setExportFromDate] = useState("");
  const [exportToDate, setExportToDate] = useState("");
  const [validating, setValidating] = useState({});
  const [validationResults, setValidationResults] = useState({});
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [skip, setSkip] = useState(0);
  const [exporting, setExporting] = useState(false);
  const [exportingXlsx, setExportingXlsx] = useState(false);
  const [selectedIds, setSelectedIds] = useState([]);
  const [batchValidating, setBatchValidating] = useState(false);

  const fetchIsos = useCallback(
    (searchVal, statusVal, skipVal, silent = false) => {
      if (!silent) setTableLoading(true);
      const params = new URLSearchParams();
      if (searchVal) params.set("search", searchVal);
      if (statusVal) params.set("status", statusVal);
      params.set("skip", String(skipVal));
      params.set("limit", String(LIMIT));

      api
        .get(`/iso/?${params.toString()}`)
        .then((res) => {
          setIsos(res.data.items);
          setTotal(res.data.total);
        })
        .catch((err) => {
          if (!silent) {
            showToast(err.response?.data?.detail || "Failed to load ISO list", "error");
          }
        })
        .finally(() => {
          if (!silent) setTableLoading(false);
        });
    },
    [showToast]
  );

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams();
    if (search) params.set("search", search);
    if (statusFilter) params.set("status", statusFilter);
    params.set("skip", String(skip));
    params.set("limit", String(LIMIT));

    api
      .get(`/iso/?${params.toString()}`)
      .then((res) => {
        if (!active) return;
        setIsos(res.data.items);
        setTotal(res.data.total);
      })
      .catch((err) => {
        if (!active) return;
        showToast(err.response?.data?.detail || "Failed to load ISO list", "error");
      })
      .finally(() => {
        if (active) setTableLoading(false);
      });

    return () => {
      active = false;
    };
  }, [search, statusFilter, skip, showToast]);

  // Poll while any visible ISO is queued or actively processing OCR
  useEffect(() => {
    const hasInFlight = isos.some(
      (item) => item.status === "queued" || item.status === "processing"
    );
    if (!hasInFlight) return undefined;
    const timer = setInterval(() => {
      fetchIsos(search, statusFilter, skip, true);
    }, 3000);
    return () => clearInterval(timer);
  }, [isos, search, statusFilter, skip, fetchIsos]);

  const handleSearch = useCallback(
    (val) => {
      setSearch(val);
      setSkip(0);
    },
    []
  );

  const handleFilter = useCallback(
    (val) => {
      setStatusFilter(val);
      setSkip(0);
    },
    []
  );

  const handlePageChange = useCallback((newSkip) => {
    setSkip(newSkip);
  }, []);

  const handleUpload = async (file) => {
    setLoading(true);
    setUploadError("");
    const form = new FormData();
    form.append("file", file);
    form.append("project_name", projectName);
    if (revision.trim()) form.append("revision", revision.trim());
    if (supersedesId) form.append("supersedes_id", supersedesId);
    try {
      const res = await api.post("/iso/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const queuedMsg =
        res.data?.status === "queued"
          ? "ISO uploaded — OCR queued in background"
          : "ISO uploaded successfully";
      showToast(queuedMsg, "success");
      setSupersedesId("");
      setSkip(0);
      fetchIsos(search, statusFilter, 0);
    } catch (err) {
      const msg = err.response?.data?.detail || "Upload failed";
      setUploadError(msg);
      showToast(msg, "error");
    } finally {
      setLoading(false);
    }
  };

  const handleValidate = async (isoId) => {
    setValidating((v) => ({ ...v, [isoId]: true }));
    try {
      const res = await api.post(`/iso/${isoId}/validate`);
      setValidationResults((r) => ({ ...r, [isoId]: res.data }));
      showToast("Validation complete", "success");
      fetchIsos(search, statusFilter, skip);
    } catch (err) {
      showToast(err.response?.data?.detail || "Validation failed", "error");
    } finally {
      setValidating((v) => ({ ...v, [isoId]: false }));
    }
  };

  const buildExportParams = (includeSummaryFilters = true) => {
    const params = new URLSearchParams();
    if (projectName.trim()) params.set("project_name", projectName.trim());
    if (includeSummaryFilters) {
      if (exportResult) params.set("result", exportResult);
      if (exportFromDate) params.set("from_date", exportFromDate);
      if (exportToDate) params.set("to_date", exportToDate);
    }
    const qs = params.toString();
    return qs ? `?${qs}` : "";
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      const res = await api.get(`/reports/validation-summary${buildExportParams(true)}`, {
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement("a");
      link.href = url;
      const disposition = res.headers["content-disposition"];
      let filename = "validation-summary.csv";
      if (disposition) {
        const match = disposition.match(/filename="?([^"]+)"?/);
        if (match) filename = match[1];
      }
      link.setAttribute("download", filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      showToast("Export downloaded successfully", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Export failed", "error");
    } finally {
      setExporting(false);
    }
  };

  const toggleSelected = (id) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleBatchValidate = async (useSelected) => {
    setBatchValidating(true);
    try {
      const payload = useSelected ? { iso_ids: selectedIds } : {};
      const res = await api.post("/iso/validate-batch", payload);
      showToast(
        `Validated ${res.data.validated_count} ISO(s): ${res.data.total_passed} pass, ${res.data.total_failed} fail, ${res.data.total_warnings} warn`,
        "success"
      );
      setSelectedIds([]);
      fetchIsos(search, statusFilter, skip);
    } catch (err) {
      showToast(err.response?.data?.detail || "Batch validation failed", "error");
    } finally {
      setBatchValidating(false);
    }
  };

  const handleExportXlsx = async () => {
    setExportingXlsx(true);
    try {
      const res = await api.get(`/reports/qc-report${buildExportParams(false)}`, {
        responseType: "blob",
      });
      const url = window.URL.createObjectURL(new Blob([res.data]));
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", "piping_qc_report.xlsx");
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
      showToast("Excel QC report downloaded", "success");
    } catch (err) {
      showToast(err.response?.data?.detail || "Excel export failed", "error");
    } finally {
      setExportingXlsx(false);
    }
  };

  const columns = [
    {
      key: "id",
      label: "",
      render: (id, row) =>
        row.status === "processed" ? (
          <input
            type="checkbox"
            aria-label={`Select ${row.file_name}`}
            checked={selectedIds.includes(id)}
            onChange={() => toggleSelected(id)}
          />
        ) : null,
    },
    {
      key: "file_name",
      label: "File",
      render: (val, row) => (
        <div className="flex items-center gap-1.5 flex-wrap">
          <Link to={`/iso/${row.id}`} className="text-brand-600 hover:underline font-medium">
            {val}
          </Link>
          {row.revision && (
            <span className="text-[10px] font-semibold bg-gray-100 text-gray-700 px-1.5 py-0.5 rounded">
              Rev {row.revision}
            </span>
          )}
          {row.is_superseded && (
            <span className="text-[10px] font-semibold bg-amber-100 text-amber-800 px-1.5 py-0.5 rounded">
              Superseded
            </span>
          )}
        </div>
      ),
    },
    { key: "project_name", label: "Project" },
    { key: "line_number", label: "Line No." },
    { key: "pipe_size", label: "Size" },
    { key: "spec", label: "Spec" },
    { key: "weld_count", label: "Welds" },
    {
      key: "status",
      label: "Status",
      render: (val) => <StatusBadge status={val} />,
    },
    {
      key: "id",
      label: "Actions",
      render: (id, row) => (
        <div className="flex items-center gap-2">
          <Link
            to={`/iso/${id}`}
            className="text-xs bg-gray-100 hover:bg-gray-200 text-gray-700 px-2 py-1 rounded"
          >
            Details
          </Link>
          {row.status === "processed" && (
            <button
              onClick={() => handleValidate(id)}
              disabled={validating[id]}
              className="text-xs bg-brand-600 hover:bg-brand-700 text-white px-2 py-1 rounded disabled:opacity-50"
            >
              {validating[id] ? "…" : "Validate"}
            </button>
          )}
        </div>
      ),
    },
  ];

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <h1 className="text-2xl font-bold text-gray-800 mb-6">ISO Upload</h1>

        <div className="bg-white rounded-xl shadow p-6 mb-6">
          <div className="mb-4 flex flex-wrap gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Project Name</label>
              <input
                type="text"
                value={projectName}
                onChange={(e) => setProjectName(e.target.value)}
                placeholder="e.g. Plant-A Unit-2"
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm w-64 focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Revision (optional)</label>
              <input
                type="text"
                value={revision}
                onChange={(e) => setRevision(e.target.value)}
                placeholder="e.g. 0 or A"
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm w-36 focus:outline-none focus:ring-2 focus:ring-brand-500"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Supersedes (optional)</label>
              <select
                value={supersedesId}
                onChange={(e) => setSupersedesId(e.target.value)}
                className="border border-gray-300 rounded-lg px-3 py-2 text-sm w-64 bg-white focus:outline-none focus:ring-2 focus:ring-brand-500"
              >
                <option value="">None (new drawing)</option>
                {isos.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.file_name}
                    {item.revision ? ` (Rev ${item.revision})` : ""}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <FileUpload
            onUpload={handleUpload}
            accept=".pdf,.jpg,.jpeg,.png,.tiff"
            label="Upload ISO Drawing (PDF or Image)"
            loading={loading}
          />
          {uploadError && <p className="mt-2 text-red-600 text-sm">{uploadError}</p>}
        </div>

        {/* Validation result panel */}
        {Object.keys(validationResults).length > 0 && (
          <div className="bg-white rounded-xl shadow p-6 mb-6">
            <h2 className="font-semibold text-gray-700 mb-3">Validation Results</h2>
            {Object.entries(validationResults).map(([isoId, res]) => (
              <div key={isoId} className="mb-4 border rounded-lg p-4">
                <p className="text-sm font-medium mb-2">
                  ISO {isoId.slice(0, 8)}… — Passed: {res.passed} | Failed: {res.failed} | Warnings:{" "}
                  {res.warnings}
                </p>
                <div className="space-y-1">
                  {res.results.map((r, i) => (
                    <div key={i} className="flex gap-3 text-sm">
                      <StatusBadge status={r.result === "pass" ? "pass" : r.result} />
                      <span className="font-mono text-gray-500">{r.rule_name}</span>
                      <span className="text-gray-700">{r.message}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}

        <div className="bg-white rounded-xl shadow p-6">
          <div className="flex items-center justify-between mb-4 flex-wrap gap-3">
            <h2 className="font-semibold text-gray-700">
              All ISO Drawings <span className="text-gray-400 text-sm">({total})</span>
            </h2>
            <div className="flex items-center gap-2 flex-wrap">
              {selectedIds.length > 0 && (
                <button
                  onClick={() => handleBatchValidate(true)}
                  disabled={batchValidating}
                  className="text-sm bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white px-3 py-2 rounded-lg"
                >
                  {batchValidating ? "Validating…" : `Validate Selected (${selectedIds.length})`}
                </button>
              )}
              <button
                onClick={() => handleBatchValidate(false)}
                disabled={batchValidating}
                className="text-sm bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white px-3 py-2 rounded-lg"
              >
                {batchValidating ? "Validating…" : "Validate All Processed"}
              </button>
              <button
                onClick={handleExportXlsx}
                disabled={exportingXlsx}
                className="text-sm bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-3 py-2 rounded-lg"
              >
                {exportingXlsx ? "Exporting…" : "Export XLSX"}
              </button>
              <button
                onClick={handleExport}
                disabled={exporting}
                className="flex items-center gap-2 text-sm bg-green-600 hover:bg-green-700 disabled:opacity-50 text-white px-4 py-2 rounded-lg transition-colors"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                </svg>
                {exporting ? "Exporting…" : "Export CSV"}
              </button>
            </div>
          </div>

          <div className="mb-4 flex flex-wrap items-end gap-3 text-xs bg-gray-50 p-3 rounded-lg border">
            <div>
              <label className="block text-gray-500 uppercase mb-1">CSV Result Filter</label>
              <select
                value={exportResult}
                onChange={(e) => setExportResult(e.target.value)}
                className="border border-gray-300 rounded px-2 py-1.5 bg-white"
              >
                <option value="">All results</option>
                <option value="pass">Pass</option>
                <option value="warning">Warning</option>
                <option value="fail">Fail</option>
              </select>
            </div>
            <div>
              <label className="block text-gray-500 uppercase mb-1">From Date</label>
              <input
                type="date"
                value={exportFromDate}
                onChange={(e) => setExportFromDate(e.target.value)}
                className="border border-gray-300 rounded px-2 py-1.5 bg-white"
              />
            </div>
            <div>
              <label className="block text-gray-500 uppercase mb-1">To Date</label>
              <input
                type="date"
                value={exportToDate}
                onChange={(e) => setExportToDate(e.target.value)}
                className="border border-gray-300 rounded px-2 py-1.5 bg-white"
              />
            </div>
            {(exportResult || exportFromDate || exportToDate) && (
              <button
                type="button"
                onClick={() => {
                  setExportResult("");
                  setExportFromDate("");
                  setExportToDate("");
                }}
                className="text-brand-600 hover:underline py-1.5"
              >
                Clear export filters
              </button>
            )}
          </div>

          <SearchFilter
            onSearch={handleSearch}
            filterOptions={STATUS_FILTER_OPTIONS}
            onFilter={handleFilter}
            placeholder="Search by file, project, line no…"
          />

          {tableLoading ? (
            <LoadingSpinner message="Loading ISO drawings…" />
          ) : (
            <>
              <DataTable columns={columns} data={isos} />
              <Pagination total={total} skip={skip} limit={LIMIT} onPageChange={handlePageChange} />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
