import { useEffect, useState } from "react";
import { api, ISSUE_TYPES } from "../api";
import { Media } from "./Media";
import { SeverityBadge, StatusBadge } from "./StatusBadge";

function Field({ label, children }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-900">{children || <span className="text-slate-400">—</span>}</dd>
    </div>
  );
}

function Section({ title, children }) {
  return (
    <section className="border-t border-slate-200 pt-4">
      <h3 className="mb-3 text-sm font-semibold text-slate-700">{title}</h3>
      {children}
    </section>
  );
}

export default function ReportDetail({ reportId, onClose, onChanged }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [address, setAddress] = useState("");

  useEffect(() => {
    setReport(null);
    api.getReport(reportId).then(setReport).catch((e) => setError(e.message));
  }, [reportId]);

  async function run(fn) {
    setBusy(true);
    setError(null);
    try {
      setReport(await fn());
      onChanged?.();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const canSubmit = report && report.status !== "submitted" && report.latitude != null && report.agency;
  const mapUrl = report?.latitude != null && `https://www.google.com/maps?q=${report.latitude},${report.longitude}`;

  return (
    <div className="fixed inset-0 z-20 flex justify-end bg-black/30" onClick={onClose}>
      <aside
        className="h-full w-full max-w-xl overflow-y-auto bg-white p-6 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-4 flex items-start justify-between">
          <div>
            <h2 className="text-lg font-semibold">Report #{reportId}</h2>
            {report && <p className="text-xs text-slate-500">{new Date(report.created_at).toLocaleString()} · IG user {report.instagram_user_id}</p>}
          </div>
          <button onClick={onClose} className="rounded p-1 text-slate-500 hover:bg-slate-100" aria-label="Close">✕</button>
        </div>

        {error && <div className="mb-4 rounded bg-red-50 p-3 text-sm text-red-700">{error}</div>}
        {!report ? (
          <p className="text-sm text-slate-500">Loading…</p>
        ) : (
          <div className="space-y-5">
            <Media report={report} className="max-h-80 w-full rounded-lg" />

            <div className="flex items-center gap-2">
              <StatusBadge status={report.status} />
              {report.tracking_id && <span className="font-mono text-xs text-slate-600">{report.tracking_id}</span>}
            </div>
            {report.error && <p className="text-sm text-red-600">{report.error}</p>}

            <Section title="AI classification">
              <dl className="grid grid-cols-2 gap-4">
                <Field label="Issue">
                  <select
                    disabled={busy}
                    value={report.issue_type || "other"}
                    onChange={(e) => run(() => api.updateReport(report.id, { issue_type: e.target.value }))}
                    className="rounded border border-slate-300 px-2 py-1 text-sm"
                  >
                    {ISSUE_TYPES.map((t) => <option key={t}>{t}</option>)}
                  </select>
                </Field>
                <Field label="Severity"><SeverityBadge severity={report.severity} /></Field>
                <Field label="Confidence">
                  {report.confidence != null && `${Math.round(report.confidence * 100)}%`}
                  {report.ai_needs_confirmation && <span className="ml-2 text-xs text-amber-700">low confidence</span>}
                </Field>
                <Field label="Caption">{report.caption}</Field>
                <div className="col-span-2"><Field label="Description">{report.description}</Field></div>
              </dl>
            </Section>

            <Section title="Location">
              <dl className="grid grid-cols-2 gap-4">
                <div className="col-span-2">
                  <Field label="Address">
                    {report.address}
                    {mapUrl && <a href={mapUrl} target="_blank" rel="noreferrer" className="ml-2 text-xs text-blue-600 hover:underline">map ↗</a>}
                  </Field>
                </div>
                <Field label="City">{report.city}</Field>
                <Field label="Source">{report.location_source && `${report.location_source}${report.location_text ? `: "${report.location_text}"` : ""}`}</Field>
              </dl>
              <form
                className="mt-3 flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (address.trim()) run(() => api.updateReport(report.id, { address })).then(() => setAddress(""));
                }}
              >
                <input
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="Correct address…"
                  className="flex-1 rounded border border-slate-300 px-2 py-1 text-sm"
                />
                <button disabled={busy} className="rounded bg-slate-800 px-3 py-1 text-sm text-white disabled:opacity-50">Update</button>
              </form>
            </Section>

            <Section title="Agency routing">
              <dl className="grid grid-cols-2 gap-4">
                <Field label="Agency">{report.agency}</Field>
                <Field label="Department">{report.department}</Field>
                <Field label="Method">{report.submission_method}</Field>
              </dl>
              {canSubmit && (
                <button
                  disabled={busy}
                  onClick={() => run(() => api.submitReport(report.id))}
                  className="mt-4 rounded bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  Submit to Eaiser
                </button>
              )}
            </Section>

            <Section title="Conversation">
              <div className="space-y-2">
                {report.messages.length === 0 && <p className="text-sm text-slate-400">No messages</p>}
                {report.messages.map((m) => (
                  <div key={m.id} className={`flex ${m.direction === "out" ? "justify-start" : "justify-end"}`}>
                    <div className={`max-w-[85%] whitespace-pre-wrap rounded-lg px-3 py-2 text-sm ${m.direction === "out" ? "bg-slate-100" : "bg-blue-600 text-white"}`}>
                      {m.text}
                    </div>
                  </div>
                ))}
              </div>
            </Section>
          </div>
        )}
      </aside>
    </div>
  );
}
