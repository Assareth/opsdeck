import { useMemo, useState } from "react";
import { Box, Play, Square, RotateCw, Terminal, Search } from "lucide-react";
import { GlassOrbIcon, StatusPill } from "../components/GlassPrimitives";
import { ConfirmModal } from "../components/ConfirmModal";
import type { DockerContainer } from "../types";

const CRITICAL_CONTAINERS = new Set([
  "mi9-dashboard",
]);

export function DockerPage({
  containers,
  totalRamMb = 16384,
  onAction,
  onOpenLogs,
}: {
  containers: DockerContainer[];
  totalRamMb?: number;
  onAction: (id: string, action: "start" | "stop" | "restart", stepUpToken?: string) => Promise<void>;
  onOpenLogs: (id: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "running" | "exited">("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [stopConfirm, setStopConfirm] = useState<DockerContainer | null>(null);

  const running = containers.filter((c) => c.status === "running");
  const totalMem = running.reduce((acc, c) => acc + (c.mem_mb || 0), 0);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return containers.filter((c) => {
      const okStatus =
        filter === "all" ||
        (filter === "running" ? c.status === "running" : c.status !== "running");
      const okQuery =
        !q || c.name.toLowerCase().includes(q) || c.image.toLowerCase().includes(q);
      return okStatus && okQuery;
    });
  }, [containers, search, filter]);

  async function triggerAction(c: DockerContainer, action: "start" | "stop" | "restart", stepUpToken?: string) {
    setBusyId(c.id);
    try {
      await onAction(c.id, action, stepUpToken);
      setStopConfirm(null);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="glass-panel rounded-[22px] p-3 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 w-full sm:w-auto">
          <div className="relative flex items-center w-full sm:w-64">
            <Search className="w-4 h-4 sm:w-3.5 sm:h-3.5 text-zinc-400 absolute left-3.5 pointer-events-none" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca container o immagine..."
              className="pl-10 sm:pl-9 pr-4 py-2 text-xs rounded-full glass-input w-full min-h-[40px] sm:min-h-0"
            />
          </div>
          <div className="flex items-center justify-between gap-2">
            <div className="inline-flex rounded-full glass-inner p-1 text-xs">
              {(
                [
                  ["all", "Tutti"],
                  ["running", "Attivi"],
                  ["exited", "Fermi"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setFilter(k)}
                  className={`px-4 py-2 sm:py-1 rounded-full transition-all min-h-[40px] sm:min-h-0 ${
                    filter === k ? "glass-pill text-white" : "text-zinc-400"
                  }`}
                >
                  {lbl}
                </button>
              ))}
            </div>
            <div className="sm:hidden px-3 py-1.5 rounded-full glass-inner text-[11px] font-mono tabular-nums text-zinc-400 shrink-0">
              {running.length}/{containers.length} · {(totalMem / 1024).toFixed(1)}G
            </div>
          </div>
        </div>
        <div className="hidden sm:block px-3.5 py-1.5 rounded-full glass-inner text-xs font-mono tabular-nums text-zinc-400 shrink-0">
          {running.length} attivi · {(totalMem / 1024).toFixed(2)} GB RAM
        </div>
      </div>

      <div className="glass-panel rounded-[22px] p-2.5 sm:p-0 overflow-hidden">
        <div className="responsive-table-wrap">
          <table className="responsive-card-table w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-white/10 text-zinc-400">
                <th className="py-3.5 px-5 font-medium">Container</th>
                <th className="py-3.5 px-4 font-medium">Stato</th>
                <th className="py-3.5 px-4 font-medium">Risorse</th>
                <th className="py-3.5 px-4 font-medium">Porte</th>
                <th className="py-3.5 px-5 font-medium text-right">Controlli</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-zinc-500">
                    Nessun container trovato.
                  </td>
                </tr>
              ) : (
                filtered.map((c) => {
                  const pctRam = c.mem_mb ? Math.min(100, (c.mem_mb / Math.max(1024, totalRamMb)) * 100) : 0;
                  const isBusy = busyId === c.id;
                  return (
                    <tr
                      key={c.id}
                      data-testid={`container-row-${c.name}`}
                      className="hover:bg-white/[0.03] transition-colors"
                    >
                      <td data-label="" className="py-3.5 px-5">
                        <div className="flex items-center gap-3 min-w-0">
                          <GlassOrbIcon accent={c.status === "running" ? "#38bdf8" : "#71717a"}>
                            <Box className="w-4 h-4" />
                          </GlassOrbIcon>
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-mono font-semibold text-zinc-100 break-all">{c.name}</span>
                            </div>
                            <div className="text-[11px] sm:text-xs text-zinc-400 font-mono truncate max-w-full sm:max-w-xs mt-0.5">
                              {c.image}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td data-label="Stato" className="py-3.5 px-4">
                        <StatusPill status={c.status} />
                      </td>
                      <td data-label="Risorse" className="py-3.5 px-4 font-mono tabular-nums">
                        {c.cpu_percent !== null && c.mem_mb !== null ? (
                          <>
                            <div title={`${pctRam.toFixed(1)}% di ${(totalRamMb / 1024).toFixed(0)} GB`}>
                              {c.cpu_percent.toFixed(1)}% CPU · {c.mem_mb.toFixed(0)} MB RAM
                            </div>
                            <div className="w-full sm:w-24 h-1.5 rounded-full bg-black/30 mt-1.5 overflow-hidden">
                              <div
                                className="h-full rounded-full bg-sky-400"
                                style={{ width: `${pctRam}%` }}
                              />
                            </div>
                          </>
                        ) : (
                          <span className="text-zinc-500">{c.state_text}</span>
                        )}
                      </td>
                      <td data-label="Porte" className="py-3.5 px-4 font-mono text-zinc-400">
                        {c.ports.length ? c.ports.join(", ") : "—"}
                      </td>
                      <td data-card-actions="" className="py-3.5 px-5 text-right whitespace-nowrap">
                        <div className="flex flex-wrap sm:inline-flex items-center gap-2 sm:gap-1.5">
                          {c.status === "running" ? (
                            <>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => setStopConfirm(c)}
                                className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill disabled:opacity-50 min-h-[38px] sm:min-h-0"
                              >
                                <Square className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                                <span>Ferma</span>
                              </button>
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => void triggerAction(c, "restart")}
                                className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill disabled:opacity-50 min-h-[38px] sm:min-h-0"
                              >
                                <RotateCw className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                                <span>Riavvia</span>
                              </button>
                            </>
                          ) : (
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void triggerAction(c, "start")}
                              className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill disabled:opacity-50 min-h-[38px] sm:min-h-0"
                            >
                              <Play className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                              <span>Avvia</span>
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => onOpenLogs(c.id)}
                            className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[38px] sm:min-h-0"
                          >
                            <Terminal className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                            <span>Log</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmModal
        open={Boolean(stopConfirm)}
        title={`Ferma Container '${stopConfirm?.name}'`}
        message={
          stopConfirm && CRITICAL_CONTAINERS.has(stopConfirm.name)
            ? `Attenzione: '${stopConfirm.name}' è un container critico di sistema. Inserisci la password per confermare l'arresto.`
            : `Vuoi arrestare il container '${stopConfirm?.name}'?`
        }
        confirmLabel="Ferma Container"
        requireStepUp={Boolean(stopConfirm && CRITICAL_CONTAINERS.has(stopConfirm.name))}
        stepUpAction="docker_stop"
        stepUpResource={stopConfirm?.id || "*"}
        onCancel={() => setStopConfirm(null)}
        onConfirm={(tok) => (stopConfirm ? triggerAction(stopConfirm, "stop", tok) : undefined)}
      />
    </div>
  );
}
