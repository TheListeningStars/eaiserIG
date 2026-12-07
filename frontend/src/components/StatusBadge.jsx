const STYLES = {
  submitted: "bg-green-100 text-green-800",
  awaiting_confirmation: "bg-blue-100 text-blue-800",
  awaiting_location: "bg-blue-100 text-blue-800",
  analyzing: "bg-slate-100 text-slate-700",
  received: "bg-slate-100 text-slate-700",
  pending_review: "bg-amber-100 text-amber-800",
  needs_location: "bg-amber-100 text-amber-800",
  unsupported_area: "bg-orange-100 text-orange-800",
  failed: "bg-red-100 text-red-800",
  cancelled: "bg-slate-100 text-slate-500",
  abandoned: "bg-slate-100 text-slate-500",
};

export function StatusBadge({ status }) {
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${STYLES[status] || STYLES.received}`}>
      {status?.replaceAll("_", " ")}
    </span>
  );
}

const SEVERITY = {
  high: "bg-red-100 text-red-800",
  medium: "bg-amber-100 text-amber-800",
  low: "bg-slate-100 text-slate-700",
};

export function SeverityBadge({ severity }) {
  if (!severity) return <span className="text-slate-400">—</span>;
  return <span className={`inline-block rounded px-2 py-0.5 text-xs font-medium ${SEVERITY[severity]}`}>{severity}</span>;
}
