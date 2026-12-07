import { useState } from "react";
import Reports from "./pages/Reports";
import Simulator from "./pages/Simulator";

const TABS = { reports: "Reports", simulator: "Simulator" };

export default function App() {
  const [tab, setTab] = useState(() => (window.location.hash === "#simulator" ? "simulator" : "reports"));

  function go(next) {
    setTab(next);
    window.location.hash = next;
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
          <h1 className="text-base font-semibold">Eaiser · Instagram Reports</h1>
          <nav className="flex gap-1">
            {Object.entries(TABS).map(([key, label]) => (
              <button
                key={key}
                onClick={() => go(key)}
                className={`rounded px-3 py-1.5 text-sm ${tab === key ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"}`}
              >
                {label}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">{tab === "reports" ? <Reports /> : <Simulator />}</main>
    </div>
  );
}
