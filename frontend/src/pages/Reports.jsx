import { useCallback, useEffect, useState } from "react";
import { api, ISSUE_TYPES, STATUSES } from "../api";
import { Media } from "../components/Media";
import ReportDetail from "../components/ReportDetail";
import { SeverityBadge, StatusBadge } from "../components/StatusBadge";

function StatCard({ label, value }) {
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{value ?? 0}</div>
    </div>
  );
}

export default function Reports() {
  const [filters, setFilters] = useState({ status: "", issue_type: "", city: "" });
  const [data, setData] = useState({ items: [], total: 0 });
  const [stats, setStats] = useState(null);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    Promise.all([api.listReports(filters), api.stats()])
      .then(([list, s]) => {
        setData(list);
        setStats(s);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, [filters]);

  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, [load]);

  const pendingReview = ["pending_review", "needs_location", "failed"].reduce((n, s) => n + (stats?.by_status[s] || 0), 0);
  const inProgress = ["analyzing", "awaiting_location", "awaiting_confirmation"].reduce((n, s) => n + (stats?.by_status[s] || 0), 0);
  const cities = Object.keys(stats?.by_city || {}).filter((c) => c !== "unknown");

  const select = (key, options) => (
    <select
      value={filters[key]}
      onChange={(e) => setFilters({ ...filters, [key]: e.target.value })}
      className="rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
    >
      <option value="">All {key.replace("_", " ")}s</option>
      {options.map((o) => <option key={o} value={o}>{o.replaceAll("_", " ")}</option>)}
    </select>
  );

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <StatCard label="Total reports" value={stats?.total} />
        <StatCard label="Submitted" value={stats?.by_status.submitted} />
        <StatCard label="In conversation" value={inProgress} />
        <StatCard label="Needs review" value={pendingReview} />
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {select("status", STATUSES)}
        {select("issue_type", ISSUE_TYPES)}
        {select("city", cities)}
        <span className="ml-auto text-sm text-slate-500">{data.total} reports</span>
      </div>

      {error && <div className="rounded bg-red-50 p-3 text-sm text-red-700">Couldn't load reports: {error}</div>}

      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Media</th>
              <th className="px-4 py-3">Issue</th>
              <th className="px-4 py-3">Severity</th>
              <th className="px-4 py-3">Location</th>
              <th className="px-4 py-3">Agency</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Created</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.items.length === 0 && (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-slate-400">No reports yet. Try the Simulator tab.</td></tr>
            )}
            {data.items.map((r) => (
              <tr key={r.id} onClick={() => setSelected(r.id)} className="cursor-pointer hover:bg-slate-50">
                <td className="px-4 py-2"><Media report={r} className="h-12 w-16 rounded" /></td>
                <td className="px-4 py-2">
                  <div className="font-medium">{r.issue_type || "—"}</div>
                  {r.confidence != null && <div className="text-xs text-slate-500">{Math.round(r.confidence * 100)}% confidence</div>}
                </td>
                <td className="px-4 py-2"><SeverityBadge severity={r.severity} /></td>
                <td className="max-w-xs px-4 py-2">
                  <div className="truncate">{r.address?.split(",").slice(0, 2).join(",") || "—"}</div>
                  <div className="text-xs text-slate-500">{r.city}</div>
                </td>
                <td className="max-w-xs px-4 py-2">
                  <div className="truncate">{r.agency || "—"}</div>
                  <div className="truncate text-xs text-slate-500">{r.department}</div>
                </td>
                <td className="px-4 py-2"><StatusBadge status={r.status} /></td>
                <td className="whitespace-nowrap px-4 py-2 text-slate-500">{new Date(r.created_at).toLocaleString()}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {selected && <ReportDetail reportId={selected} onClose={() => setSelected(null)} onChanged={load} />}
    </div>
  );
}
