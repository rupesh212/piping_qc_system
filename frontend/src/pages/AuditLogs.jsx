import { useEffect, useState } from "react";
import LoadingSpinner from "../components/LoadingSpinner";
import Navbar from "../components/Navbar";
import Pagination from "../components/Pagination";
import { useToast } from "../contexts/ToastContext";
import api from "../services/api";

const LIMIT = 25;

export default function AuditLogs() {
  const { showToast } = useToast();
  const [logs, setLogs] = useState([]);
  const [total, setTotal] = useState(0);
  const [skip, setSkip] = useState(0);
  const [loading, setLoading] = useState(true);
  const [action, setAction] = useState("");
  const [entityType, setEntityType] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams({ skip: String(skip), limit: String(LIMIT) });
    if (action) params.set("action", action);
    if (entityType) params.set("entity_type", entityType);
    if (fromDate) params.set("from_date", fromDate);
    if (toDate) params.set("to_date", toDate);

    api
      .get(`/audit-logs/?${params.toString()}`)
      .then((res) => {
        if (!active) return;
        setLogs(res.data.items);
        setTotal(res.data.total);
      })
      .catch((err) => {
        if (!active) return;
        showToast(err.response?.data?.detail || "Failed to load audit logs", "error");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [skip, action, entityType, fromDate, toDate, showToast]);

  const applyFilter = (setter) => (e) => {
    setLoading(true);
    setter(e.target.value);
    setSkip(0);
  };

  return (
    <div className="min-h-screen bg-gray-50">
      <Navbar />
      <main className="max-w-7xl mx-auto px-4 py-8">
        <h1 className="text-2xl font-bold text-gray-800 mb-6">Audit Logs</h1>

        <div className="bg-white rounded-xl shadow p-4 mb-6 grid grid-cols-1 md:grid-cols-4 gap-3">
          <input
            type="text"
            placeholder="Filter action (e.g. ISO_VALIDATE)"
            value={action}
            onChange={applyFilter(setAction)}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm"
          />
          <select
            value={entityType}
            onChange={applyFilter(setEntityType)}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm bg-white"
          >
            <option value="">All entities</option>
            <option value="iso">ISO</option>
            <option value="line_list">Line List</option>
            <option value="pms">PMS</option>
            <option value="user">User</option>
          </select>
          <input
            type="date"
            value={fromDate}
            onChange={applyFilter(setFromDate)}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm"
          />
          <input
            type="date"
            value={toDate}
            onChange={applyFilter(setToDate)}
            className="border border-gray-300 rounded-lg px-3 py-2 text-sm"
          />
        </div>

        <div className="bg-white rounded-xl shadow p-6">
          {loading ? (
            <LoadingSpinner message="Loading audit logs…" />
          ) : logs.length === 0 ? (
            <p className="text-gray-400 text-sm">No audit log entries match the current filters.</p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full text-sm">
                  <thead>
                    <tr className="text-left text-gray-500 border-b">
                      <th className="py-2 pr-4">Timestamp</th>
                      <th className="py-2 pr-4">User</th>
                      <th className="py-2 pr-4">Action</th>
                      <th className="py-2 pr-4">Entity</th>
                      <th className="py-2 pr-4">Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {logs.map((log) => (
                      <tr key={log.id} className="border-b last:border-b-0 align-top">
                        <td className="py-2 pr-4 whitespace-nowrap text-xs text-gray-500">
                          {log.created_at ? new Date(log.created_at + "Z").toLocaleString() : "—"}
                        </td>
                        <td className="py-2 pr-4">{log.username || "system"}</td>
                        <td className="py-2 pr-4">
                          <span className="font-mono text-xs bg-blue-50 text-brand-700 px-2 py-0.5 rounded">
                            {log.action}
                          </span>
                        </td>
                        <td className="py-2 pr-4 text-xs text-gray-600">
                          {log.entity_type}
                          {log.entity_id ? ` (${log.entity_id.slice(0, 8)}…)` : ""}
                        </td>
                        <td className="py-2 text-xs font-mono text-gray-600 max-w-md break-all">
                          {log.details ? JSON.stringify(log.details) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination total={total} skip={skip} limit={LIMIT} onPageChange={setSkip} />
            </>
          )}
        </div>
      </main>
    </div>
  );
}
