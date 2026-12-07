export function Media({ report, className = "" }) {
  const url = report.media_public_url;
  if (!url) {
    return <div className={`flex items-center justify-center bg-slate-100 text-xs text-slate-400 ${className}`}>no media</div>;
  }
  if (report.media_type === "video") {
    return <video src={url} controls className={`bg-black object-contain ${className}`} />;
  }
  return <img src={url} alt={report.issue_type || "report"} className={`object-cover ${className}`} />;
}
