import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, Search, Play, Square, RotateCw, Terminal, RefreshCw, Skull } from "lucide-react";
import { apiFetch } from "../lib/api";
import { StatusPill } from "../components/GlassPrimitives";
import { ConfirmModal } from "../components/ConfirmModal";
import type { OsProcess, SystemdService } from "../types";

export function ProcessesPage({
  onToast,
  onOpenDrawer,
}: {
  onToast: (msg: string) => void;
  onOpenDrawer: (title: string, lines: string[], refresh?: () => void) => void;
}) {
  const [tab, setTab] = useState<"processes" | "systemd">("processes");
  const [search, setSearch] = useState("");
  const [procs, setProcs] = useState<OsProcess[]>([]);
  const [services, setServices] = useState<SystemdService[]>([]);
  const [systemdError, setSystemdError] = useState("");
  const [killTarget, setKillTarget] = useState<OsProcess | null>(null);
  const [unitConfirm, setUnitConfirm] = useState<{
    unit: string;
    scope: "system" | "user";
    action: "stop" | "restart";
  } | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadProcesses = useCallback(
    async (q: string) => {
      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const res = await apiFetch<{ processes: OsProcess[] }>(
          `/api/processes?search=${encodeURIComponent(q)}`,
          { signal: ctrl.signal }
        );
        setProcs(res.processes);
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        onToast(err instanceof Error ? err.message : "Errore lettura processi");
      }
    },
    [onToast]
  );

  const loadSystemd = useCallback(async () => {
    try {
      const res = await apiFetch<{ available: boolean; error?: string; services: SystemdService[] }>(
        "/api/services/systemd"
      );
      setServices(res.services);
      setSystemdError(res.available ? "" : res.error || "Systemd non disponibile");
    } catch (err) {
      setSystemdError(err instanceof Error ? err.message : "Errore systemd");
    }
  }, []);

  useEffect(() => {
    void loadSystemd();
    return () => abortRef.current?.abort();
  }, [loadSystemd]);

  useEffect(() => {
    const t = window.setTimeout(() => {
      void loadProcesses(search);
    }, 250);
    return () => window.clearTimeout(t);
  }, [search, loadProcesses]);

  async function confirmSignal(stepUpToken?: string) {
    if (!killTarget) return;
    await apiFetch(`/api/processes/${killTarget.pid}/signal`, {
      method: "POST",
      stepUpToken,
      body: JSON.stringify({ signal: "SIGTERM" }),
    });
    onToast(`Segnale SIGTERM inviato a PID ${killTarget.pid}`);
    setKillTarget(null);
    await loadProcesses(search);
  }

  async function controlUnit(unit: string, action: "start" | "stop" | "restart", stepUpToken?: string, scope: "system" | "user" = "system") {
    try {
      await apiFetch(`/api/services/systemd/${encodeURIComponent(unit)}/${action}?scope=${scope}`, {
        method: "POST",
        stepUpToken,
      });
      onToast(`Systemd '${unit}': ${action}`);
      setUnitConfirm(null);
      await loadSystemd();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore controllo servizio");
      if (stepUpToken) throw err;
    }
  }

  async function openUnitLogs(unit: string, scope: "system" | "user" = "system") {
    const fetchLogs = async () => {
      try {
        const data = await apiFetch<{ lines: string[] }>(
          `/api/services/systemd/${encodeURIComponent(unit)}/logs?scope=${scope}`
        );
        onOpenDrawer(`journalctl: ${unit}`, data.lines, () => void fetchLogs());
      } catch (err) {
        onToast(err instanceof Error ? err.message : "Errore lettura journalctl");
      }
    };
    await fetchLogs();
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-full glass-inner p-1 text-xs">
          <button
            type="button"
            onClick={() => setTab("processes")}
            className={`px-4 py-2 sm:py-1.5 rounded-full transition-all min-h-[40px] sm:min-h-0 ${
              tab === "processes" ? "glass-pill text-white" : "text-zinc-400"
            }`}
          >
            Processi OS
          </button>
          <button
            type="button"
            onClick={() => setTab("systemd")}
            className={`px-4 py-2 sm:py-1.5 rounded-full transition-all min-h-[40px] sm:min-h-0 ${
              tab === "systemd" ? "glass-pill text-white" : "text-zinc-400"
            }`}
          >
            Servizi Systemd
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
          {tab === "processes" && (
            <div className="relative flex items-center flex-1 sm:flex-initial">
              <Search className="w-4 h-4 sm:w-3.5 sm:h-3.5 text-zinc-400 absolute left-3.5 pointer-events-none" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filtra processo..."
                className="pl-10 sm:pl-9 pr-4 py-2.5 sm:py-1.5 text-xs rounded-full glass-input text-zinc-100 w-full sm:w-56 min-h-[44px] sm:min-h-0"
              />
            </div>
          )}
          <button
            type="button"
            onClick={() => (tab === "processes" ? void loadProcesses(search) : void loadSystemd())}
            className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-1.5 rounded-full glass-pill text-xs min-h-[44px] sm:min-h-0"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Aggiorna</span>
          </button>
        </div>
      </div>

      {tab === "processes" ? (
        <div className="glass-panel rounded-[22px] p-2.5 sm:p-0 overflow-hidden">
          <div className="responsive-table-wrap">
            <table className="responsive-card-table w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-white/10 text-zinc-400">
                  <th className="py-3 px-5 font-medium">PID</th>
                  <th className="py-3 px-4 font-medium">Nome / Comando</th>
                  <th className="py-3 px-4 font-medium">Utente</th>
                  <th className="py-3 px-4 font-medium">CPU / RAM</th>
                  <th className="py-3 px-5 font-medium text-right">Azione</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10">
                {procs.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-8 text-center text-zinc-500">
                      Nessun processo corrispondente al filtro.
                    </td>
                  </tr>
                ) : (
                  procs.map((p) => (
                    <tr key={p.pid} className="hover:bg-white/[0.03]">
                      <td data-label="PID" className="py-2.5 px-5 font-mono text-sky-300">{p.pid}</td>
                      <td data-label="Comando" className="py-2.5 px-4">
                        <div className="font-mono font-medium">{p.name}</div>
                        <div className="text-zinc-500 font-mono truncate max-w-full sm:max-w-md">{p.command}</div>
                      </td>
                      <td data-label="Utente" className="py-2.5 px-4 font-mono text-zinc-400">{p.user}</td>
                      <td data-label="Risorse" className="py-2.5 px-4 font-mono tabular-nums">
                        {p.cpu_percent.toFixed(1)}% CPU · {p.mem_mb.toFixed(1)} MB
                      </td>
                      <td data-card-actions="" className="py-2.5 px-5 text-right">
                        <button
                          type="button"
                          onClick={() => setKillTarget(p)}
                          className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1 rounded-full glass-pill text-rose-200 min-h-[36px] sm:min-h-0"
                        >
                          <Skull className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                          <span>Termina</span>
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="glass-panel rounded-[22px] p-2.5 sm:p-0 overflow-hidden">
          {systemdError ? (
            <div className="p-6 text-xs text-zinc-400 flex items-center gap-2">
              <Activity className="w-4 h-4 text-amber-300" />
              <span>{systemdError}</span>
            </div>
          ) : (
            <div className="responsive-table-wrap">
              <table className="responsive-card-table w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-white/10 text-zinc-400">
                    <th className="py-3 px-5 font-medium">Unità Systemd</th>
                    <th className="py-3 px-4 font-medium">Stato</th>
                    <th className="py-3 px-4 font-medium">Descrizione</th>
                    <th className="py-3 px-5 font-medium text-right">Controlli</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/10">
                  {services.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="py-8 text-center text-zinc-500">
                        Nessun servizio systemd rilevato.
                      </td>
                    </tr>
                  ) : (
                    services.map((s) => {
                      const isActive = s.active === "active";
                      return (
                        <tr key={s.unit} className="hover:bg-white/[0.03]">
                          <td data-label="Unità" className="py-3 px-5 font-mono font-medium"><div className="flex flex-wrap items-center gap-2"><span className="break-all">{s.unit}</span><span className="px-1.5 py-0.5 rounded text-[10px] bg-white/10 text-zinc-300">{s.scope || "system"}</span></div></td>
                          <td data-label="Stato" className="py-3 px-4">
                            <StatusPill status={isActive ? "running" : "stopped"} />
                          </td>
                          <td data-label="Descrizione" className="py-3 px-4 text-zinc-400">{s.description}</td>
                          <td data-card-actions="" className="py-3 px-5 text-right whitespace-nowrap">
                            <div className="flex flex-wrap sm:inline-flex items-center gap-1.5">
                              {isActive ? (
                                <>
                                  <button
                                    type="button"
                                    onClick={() => setUnitConfirm({ unit: s.unit, scope: s.scope || "system", action: "restart" })}
                                    className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1 rounded-full glass-pill min-h-[36px] sm:min-h-0"
                                  >
                                    <RotateCw className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                                    <span>Riavvia</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setUnitConfirm({ unit: s.unit, scope: s.scope || "system", action: "stop" })}
                                    className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1 rounded-full glass-pill min-h-[36px] sm:min-h-0"
                                  >
                                    <Square className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                                    <span>Ferma</span>
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => void controlUnit(s.unit, "start", undefined, s.scope || "system")}
                                  className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1 rounded-full glass-pill min-h-[36px] sm:min-h-0"
                                >
                                  <Play className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                                  <span>Avvia</span>
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => void openUnitLogs(s.unit, s.scope || "system")}
                                className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1 rounded-full glass-pill min-h-[36px] sm:min-h-0"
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
          )}
        </div>
      )}

      <ConfirmModal
        open={Boolean(killTarget)}
        title="Termina Processo"
        message={`Confermi l'invio di SIGTERM al processo '${killTarget?.name}' (PID ${killTarget?.pid})?`}
        confirmLabel="Invia SIGTERM"
        requireStepUp
        stepUpAction="process_signal"
        stepUpResource={killTarget ? String(killTarget.pid) : "*"}
        onCancel={() => setKillTarget(null)}
        onConfirm={confirmSignal}
      />

      <ConfirmModal
        open={Boolean(unitConfirm)}
        title={`Servizio Systemd (${unitConfirm?.action})`}
        message={`Confermi di voler eseguire '${unitConfirm?.action}' sull'unità ${unitConfirm?.unit}?`}
        confirmLabel="Conferma"
        requireStepUp
        stepUpAction="systemd_control"
        stepUpResource={unitConfirm?.unit || "*"}
        onCancel={() => setUnitConfirm(null)}
        onConfirm={(tok) =>
          unitConfirm ? controlUnit(unitConfirm.unit, unitConfirm.action, tok, unitConfirm.scope) : undefined
        }
      />
    </div>
  );
}
