import { useMemo, useState } from "react";
import {
  RefreshCw,
  Search,
  Terminal,
  Play,
  Square,
  RotateCw,
  ExternalLink,
  AlertTriangle,
  Clock,
  Layers,
} from "lucide-react";
import { apiFetch, formatUptime, safeHref } from "../lib/api";
import { HealthBadge, GlassOrbIcon } from "../components/GlassPrimitives";
import { ConfirmModal } from "../components/ConfirmModal";
import type {
  DiscoveredService,
  ServiceHealthState,
  ServiceInventoryResponse,
} from "../types";

const SOURCE_LABELS: Record<string, string> = {
  docker: "Docker",
  systemd_user: "User Unit",
  systemd_system: "Systemd",
  process: "Processo",
  project: "Compose/Repo",
};

export function ServicesCenterPage({
  inventory,
  loading,
  onRefresh,
  onToast,
  onOpenDrawer,
}: {
  inventory: ServiceInventoryResponse | null;
  loading: boolean;
  onRefresh: (force?: boolean) => Promise<void>;
  onToast: (msg: string) => void;
  onOpenDrawer: (title: string, lines: string[], refresh?: () => void) => void;
}) {
  const [category, setCategory] = useState<string>("");
  const [stateFilter, setStateFilter] = useState<"" | ServiceHealthState>("");
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<{
    svc: DiscoveredService;
    action: "stop" | "restart";
  } | null>(null);

  const categories = inventory?.categories ?? [];
  const categoryMap = useMemo(() => {
    const m: Record<string, string> = {};
    for (const c of categories) m[c.id] = c.label;
    return m;
  }, [categories]);

  const filtered = useMemo(() => {
    const list = inventory?.services ?? [];
    const q = search.trim().toLowerCase();
    return list.filter((s) => {
      if (category && s.category !== category) return false;
      if (stateFilter && s.state !== stateFilter) return false;
      if (
        q &&
        !s.name.toLowerCase().includes(q) &&
        !s.display_name.toLowerCase().includes(q) &&
        !s.description.toLowerCase().includes(q) &&
        !s.health_reason.toLowerCase().includes(q) &&
        !s.ports.some((p) => p.toLowerCase().includes(q))
      ) {
        return false;
      }
      return true;
    });
  }, [inventory, category, stateFilter, search]);

  async function openLogs(svc: DiscoveredService) {
    try {
      const res = await apiFetch<{ id: string; lines: string[] }>(
        `/api/services/inventory/${encodeURIComponent(svc.id)}/logs?lines=120`
      );
      onOpenDrawer(`Log · ${svc.display_name}`, res.lines, () => void openLogs(svc));
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Log non disponibili");
    }
  }

  async function runAction(
    svc: DiscoveredService,
    action: "start" | "stop" | "restart",
    stepUpToken?: string
  ) {
    setBusyId(svc.id);
    try {
      await apiFetch(`/api/services/inventory/${encodeURIComponent(svc.id)}/${action}`, {
        method: "POST",
        stepUpToken,
      });
      onToast(`${svc.display_name}: ${action} completato`);
      setConfirmTarget(null);
      await onRefresh(true);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Azione fallita");
    } finally {
      setBusyId(null);
    }
  }

  const sum = inventory?.summary ?? {
    total: 0,
    healthy: 0,
    error: 0,
    inactive: 0,
    degraded: 0,
    experiment: 0,
  };

  return (
    <div className="space-y-4">
      {/* Summary Header & 5-state KPI Pills */}
      <div className="glass-panel rounded-[22px] p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <GlassOrbIcon accent="#38bdf8">
              <Layers className="w-4 h-4" />
            </GlassOrbIcon>
            <div>
              <h2 className="text-base font-semibold tracking-tight">
                Centro di Controllo Servizi &amp; Auto-Discovery
              </h2>
              <p className="text-xs text-zinc-400">
                Docker, systemd (user &amp; system), bot, script autonomi, timer, cron e Tailscale ({sum.total} rilevati)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void onRefresh(true)}
            disabled={loading}
            className="glass-pill px-4 py-2 rounded-full text-xs font-medium inline-flex items-center gap-1.5 min-h-[44px] sm:min-h-[36px]"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Aggiorna</span>
          </button>
        </div>

        {/* 5-state KPI strip */}
        <div className="grid grid-cols-3 lg:grid-cols-6 gap-2 sm:gap-2.5">
          {[
            { id: "" as const, label: "Totale", val: sum.total, color: "#e4e4e7" },
            { id: "healthy" as const, label: "Attivi", val: sum.healthy, color: "#34d399" },
            { id: "error" as const, label: "Errori", val: sum.error, color: "#f87171" },
            { id: "degraded" as const, label: "Degradati", val: sum.degraded, color: "#fbbf24" },
            { id: "experiment" as const, label: "Esperimenti", val: sum.experiment, color: "#38bdf8" },
            { id: "inactive" as const, label: "Inattivi", val: sum.inactive, color: "#94a3b8" },
          ].map((k) => {
            const active = stateFilter === k.id;
            return (
              <button
                key={k.label}
                type="button"
                aria-pressed={active}
                onClick={() => setStateFilter(active && k.id !== "" ? "" : k.id)}
                className={`text-left rounded-2xl px-2.5 sm:px-3.5 py-2 sm:py-2.5 border transition min-h-[54px] ${
                  active ? "glass-nav-active border-white/25" : "glass-inner border-white/10 hover:border-white/20"
                }`}
              >
                <div className="text-[10px] sm:text-[11px] text-zinc-400 truncate">{k.label}</div>
                <div className="text-lg sm:text-xl font-semibold tabular-nums mt-0.5" style={{ color: k.color }}>
                  {k.val}
                </div>
              </button>
            );
          })}
        </div>

        {/* Anomalies Banner */}
        {(inventory?.anomalies.length ?? 0) > 0 && (
          <div className="rounded-2xl border border-amber-400/25 bg-amber-400/10 px-4 py-3 space-y-1.5">
            <div className="flex items-center gap-2 text-xs font-semibold text-amber-200">
              <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
              <span>Anomalie e verifiche rilevate ({inventory?.anomalies.length})</span>
            </div>
            <ul className="space-y-1 text-xs text-zinc-200">
              {inventory?.anomalies.map((a) => (
                <li key={a.id} className="flex flex-wrap gap-x-2">
                  <span className="font-medium text-amber-100">{a.title}:</span>
                  <span className="text-zinc-300">{a.detail}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Search + Single-row horizontally scrollable categories */}
        <div className="flex flex-col md:flex-row gap-3 md:items-center justify-between">
          <div className="tablist-scroll pb-1" role="group" aria-label="Filtra per categoria">
            <button
              type="button"
              aria-pressed={category === ""}
              onClick={() => setCategory("")}
              className={`shrink-0 px-3.5 py-2 sm:py-1.5 rounded-full text-xs font-medium border transition min-h-[44px] sm:min-h-[32px] ${
                category === "" ? "glass-nav-active text-white" : "glass-pill text-zinc-300"
              }`}
            >
              Tutte
            </button>
            {categories.map((c) => {
              const selected = category === c.id;
              return (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setCategory(selected ? "" : c.id)}
                  className={`shrink-0 px-3.5 py-2 sm:py-1.5 rounded-full text-xs font-medium border transition min-h-[44px] sm:min-h-[32px] ${
                    selected ? "glass-nav-active text-white" : "glass-pill text-zinc-300"
                  }`}
                >
                  {c.label}
                </button>
              );
            })}
          </div>

          <div className="relative w-full md:w-64 shrink-0">
            <Search className="w-4 h-4 sm:w-3.5 sm:h-3.5 text-zinc-400 absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Cerca servizio, porta, PID..."
              aria-label="Cerca servizio, porta o PID"
              className="w-full glass-input rounded-full pl-10 sm:pl-8 pr-3 py-2.5 sm:py-1.5 text-xs min-h-[44px] sm:min-h-0"
            />
          </div>
        </div>
      </div>

      {/* Unified Responsive Services Table */}
      <div className="glass-panel rounded-[22px] p-3 sm:p-4">
        <div
          tabIndex={0}
          role="region"
          aria-label="Inventario unificato dei servizi del server"
          className="responsive-table-wrap"
        >
          <table className="responsive-services-table w-full text-left border-collapse text-xs">
            <caption className="sr-only">
              Servizi attivi, inattivi, degradati ed esperimenti rilevati sul server
            </caption>
            <thead>
              <tr className="border-b border-white/10 text-zinc-400">
                <th scope="col" className="py-3 px-3 font-medium">Servizio</th>
                <th scope="col" className="py-3 px-3 font-medium">Categoria</th>
                <th scope="col" className="py-3 px-3 font-medium">Stato</th>
                <th scope="col" className="py-3 px-3 font-medium">Risorse</th>
                <th scope="col" className="py-3 px-3 font-medium">Attività</th>
                <th scope="col" className="py-3 px-3 font-medium">Porte &amp; Accesso</th>
                <th scope="col" className="py-3 px-3 font-medium text-right">Azioni</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-zinc-500">
                    Nessun servizio corrisponde ai filtri selezionati.
                  </td>
                </tr>
              ) : (
                filtered.map((svc) => {
                  const isBusy = busyId === svc.id;
                  return (
                    <tr key={svc.id} className="hover:bg-white/[0.03] align-top">
                      <td data-label="Servizio" className="py-3 px-3">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="font-semibold text-zinc-100">{svc.display_name}</span>
                          <span className="px-2 py-0.5 rounded-full text-[10px] bg-white/10 text-zinc-300 border border-white/10">
                            {SOURCE_LABELS[svc.source] || svc.source}
                          </span>
                        </div>
                        <div className="text-[11px] text-zinc-400 mt-0.5 break-all">
                          {svc.health_reason}
                        </div>
                      </td>

                      <td data-label="Categoria" className="py-3 px-3 text-zinc-300 whitespace-nowrap">
                        {categoryMap[svc.category] || svc.category}
                      </td>

                      <td data-label="Stato" className="py-3 px-3">
                        <HealthBadge state={svc.state} label={svc.state_label} />
                      </td>

                      <td data-label="Risorse" className="py-3 px-3 font-mono text-[11px] text-zinc-300 whitespace-nowrap">
                        <div>CPU {svc.cpu_percent.toFixed(1)}% · RAM {svc.mem_mb.toFixed(0)} MB</div>
                        {svc.pid ? <div className="text-zinc-500">PID {svc.pid}</div> : null}
                      </td>

                      <td data-label="Attività" className="py-3 px-3 text-[11px] text-zinc-400 whitespace-nowrap">
                        {svc.uptime_seconds != null ? (
                          <span>Up {formatUptime(svc.uptime_seconds)}</span>
                        ) : svc.last_activity ? (
                          <span>{svc.last_activity}</span>
                        ) : (
                          <span>—</span>
                        )}
                      </td>

                      <td data-label="Accesso" className="py-3 px-3 text-[11px]">
                        <div className="flex flex-col gap-1">
                          {svc.ports.slice(0, 3).map((p) => (
                            <span key={p} className="font-mono text-zinc-300">
                              {p}
                            </span>
                          ))}
                          {svc.access_urls.map((rawUrl) => {
                            const clean = rawUrl.replace(" (Funnel)", "");
                            const href = safeHref(clean);
                            if (!href) return null;
                            return (
                              <a
                                key={rawUrl}
                                href={href}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 text-sky-300 hover:text-sky-200 underline-offset-2 hover:underline"
                              >
                                <ExternalLink className="w-3 h-3 shrink-0" />
                                <span className="truncate max-w-[190px]">{rawUrl}</span>
                              </a>
                            );
                          })}
                          {svc.ports.length === 0 && svc.access_urls.length === 0 && (
                            <span className="text-zinc-500">—</span>
                          )}
                        </div>
                      </td>

                      <td data-card-actions="" className="py-3 px-3 text-right whitespace-nowrap">
                        <div className="flex flex-wrap sm:inline-flex justify-start sm:justify-end gap-1.5">
                          {(svc.source === "docker" ||
                            svc.source === "systemd_user" ||
                            svc.source === "systemd_system") && (
                            <button
                              type="button"
                              aria-label={`Apri log di ${svc.display_name}`}
                              onClick={() => void openLogs(svc)}
                              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[36px] sm:min-h-[30px]"
                            >
                              <Terminal className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                              <span>Log</span>
                            </button>
                          )}
                          {svc.manageable && svc.allowed_actions.includes("start") && (
                            <button
                              type="button"
                              disabled={isBusy}
                              aria-label={`Avvia ${svc.display_name}`}
                              onClick={() => void runAction(svc, "start")}
                              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[36px] sm:min-h-[30px]"
                            >
                              <Play className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                              <span>Avvia</span>
                            </button>
                          )}
                          {svc.manageable && svc.allowed_actions.includes("restart") && (
                            <button
                              type="button"
                              disabled={isBusy}
                              aria-label={`Riavvia ${svc.display_name}`}
                              onClick={() => setConfirmTarget({ svc, action: "restart" })}
                              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[36px] sm:min-h-[30px]"
                            >
                              <RotateCw className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                              <span>Riavvia</span>
                            </button>
                          )}
                          {svc.manageable && svc.allowed_actions.includes("stop") && (
                            <button
                              type="button"
                              disabled={isBusy}
                              aria-label={`Ferma ${svc.display_name}`}
                              onClick={() => setConfirmTarget({ svc, action: "stop" })}
                              className="inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[36px] sm:min-h-[30px]"
                            >
                              <Square className="w-3.5 h-3.5 sm:w-3 sm:h-3" />
                              <span>Ferma</span>
                            </button>
                          )}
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

      {/* Scheduled Tasks & Timers */}
      <div className="glass-panel rounded-[22px] p-4 sm:p-5 space-y-3">
        <div className="flex items-center gap-2.5">
          <Clock className="w-4 h-4 text-sky-400" />
          <h3 className="text-sm font-semibold">Attività Pianificate (Timer Systemd &amp; Cron)</h3>
        </div>
        <div tabIndex={0} role="region" aria-label="Attività pianificate" className="responsive-table-wrap">
          <table className="responsive-services-table w-full text-left border-collapse text-xs">
            <caption className="sr-only">Timer systemd e cron job configurati</caption>
            <thead>
              <tr className="border-b border-white/10 text-zinc-400">
                <th scope="col" className="py-2.5 px-3 font-medium">Attività</th>
                <th scope="col" className="py-2.5 px-3 font-medium">Tipo</th>
                <th scope="col" className="py-2.5 px-3 font-medium">Target / Pianificazione</th>
                <th scope="col" className="py-2.5 px-3 font-medium">Prossima esecuzione</th>
                <th scope="col" className="py-2.5 px-3 font-medium">Ultima / Stato</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10">
              {(inventory?.scheduled_tasks ?? []).map((t) => (
                <tr key={t.id} className="hover:bg-white/[0.03]">
                  <td data-label="Attività" className="py-2.5 px-3 font-medium text-zinc-100">
                    {t.name}
                  </td>
                  <td data-label="Tipo" className="py-2.5 px-3 text-zinc-400">
                    {t.kind}
                  </td>
                  <td data-label="Target" className="py-2.5 px-3 font-mono text-[11px] text-zinc-300">
                    {t.schedule}
                  </td>
                  <td data-label="Prossima" className="py-2.5 px-3 text-[11px] text-zinc-300">
                    {t.next_run}
                  </td>
                  <td data-label="Stato" className="py-2.5 px-3">
                    <div className="flex items-center gap-2 flex-wrap">
                      <HealthBadge state={t.state} label={t.state_label} />
                      <span className="text-[11px] text-zinc-400">{t.last_run}</span>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmModal
        open={Boolean(confirmTarget)}
        title={`Conferma ${confirmTarget?.action === "stop" ? "Arresto" : "Riavvio"}`}
        message={`Confermi di voler eseguire '${confirmTarget?.action}' su '${confirmTarget?.svc.display_name}'?`}
        confirmLabel={confirmTarget?.action === "stop" ? "Ferma" : "Riavvia"}
        requireStepUp
        stepUpAction="service_control"
        stepUpResource={confirmTarget?.svc.id || "*"}
        onCancel={() => setConfirmTarget(null)}
        onConfirm={(tok) =>
          confirmTarget ? runAction(confirmTarget.svc, confirmTarget.action, tok) : undefined
        }
      />
    </div>
  );
}
