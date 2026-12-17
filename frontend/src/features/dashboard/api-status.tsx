"use client";

import { useApiHealth } from "@/hooks/use-api-health";

export function ApiStatus() {
  const health = useApiHealth();
  const label = health.status === "online" ? "API conectada" : health.status === "offline" ? "API indisponível" : "Conectando à API";
  const color = health.status === "online" ? "bg-emerald-500" : health.status === "offline" ? "bg-rose-400" : "bg-amber-400";
  return <div className="flex items-center gap-2 text-[11px] text-slate-500" aria-live="polite"><span className={`h-1.5 w-1.5 rounded-full ${color}`} />{label}{health.data && <span className="text-slate-400">&middot; v{health.data.version}</span>}</div>;
}
