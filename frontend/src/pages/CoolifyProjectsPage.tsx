import { useCallback, useEffect, useRef, useState } from "react";
import {
  Rocket,
  ExternalLink,
  Sparkles,
  Trash2,
  Copy,
  Check,
  FolderGit2,
  History,
  X,
  RotateCw,
} from "lucide-react";
import { apiFetch, copyToClipboard, safeHref } from "../lib/api";
import { GlassOrbIcon, StatusPill } from "../components/GlassPrimitives";
import { ConfirmModal } from "../components/ConfirmModal";
import type { AgentKitInfo, GockerOverview, ManagedProject } from "../types";

export function CoolifyProjectsPage({
  onToast,
  onOpenDrawer,
}: {
  onToast: (msg: string) => void;
  onOpenDrawer: (title: string, lines: string[], refresh?: () => void) => void;
}) {
  const [gocker, setGocker] = useState<GockerOverview | null>(null);
  const [projects, setProjects] = useState<ManagedProject[]>([]);
  const [kit, setKit] = useState<AgentKitInfo | null>(null);
  const [kitOpen, setKitOpen] = useState(false);
  const [copiedKey, setCopiedKey] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [loadError, setLoadError] = useState("");

  const [rollbackConfirm, setRollbackConfirm] = useState<ManagedProject | null>(null);
  const [deleteConfirm, setDeleteConfirm] = useState<ManagedProject | null>(null);
  const copyTimerRef = useRef<number | null>(null);

  const loadAll = useCallback(async () => {
    setLoadError("");
    try {
      const [gockerData, projData] = await Promise.all([
        apiFetch<GockerOverview>("/api/gocker/overview"),
        apiFetch<{ projects: ManagedProject[] }>("/api/projects"),
      ]);
      setGocker(gockerData);
      setProjects(projData.projects);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Errore caricamento Gocker/progetti");
    }
  }, []);

  useEffect(() => {
    void loadAll();
    return () => {
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
    };
  }, [loadAll]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setKitOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function handleCopy(key: string, text: string) {
    const ok = await copyToClipboard(text);
    if (!ok) {
      onToast("Copia manuale richiesta");
      return;
    }
    setCopiedKey(key);
    onToast("Copiato negli appunti");
    if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current);
    copyTimerRef.current = window.setTimeout(() => setCopiedKey(""), 2000);
  }

  async function openAgentKit() {
    try {
      const res = await apiFetch<AgentKitInfo>("/api/agent-kit");
      setKit(res);
      setKitOpen(true);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore caricamento Agent Kit");
    }
  }

  async function handleRollbackProject(proj: ManagedProject) {
    setBusyKey(`p:${proj.id}`);
    try {
      await apiFetch(`/api/projects/${encodeURIComponent(proj.id)}/rollback`, { method: "POST" });
      onToast(`Rollback completato su '${proj.name}'`);
      await loadAll();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore rollback");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeleteProject(proj: ManagedProject, stepUpToken?: string) {
    setBusyKey(`p:${proj.id}`);
    try {
      await apiFetch(`/api/projects/${encodeURIComponent(proj.id)}`, {
        method: "DELETE",
        stepUpToken,
      });
      onToast(`Progetto '${proj.name}' rimosso`);
      await loadAll();
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore rimozione progetto");
      throw err;
    } finally {
      setBusyKey(null);
    }
  }

  async function handleGockerLogs() {
    try {
      const res = await apiFetch<{ id: string; lines: string[] }>(
        `/api/services/inventory/${encodeURIComponent("systemd_user:gocker.service")}/logs?lines=120`
      );
      onOpenDrawer("Log · Gocker PaaS", res.lines, () => void handleGockerLogs());
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Log Gocker non disponibili");
    }
  }

  const gockerUrl = safeHref(gocker?.public_url || gocker?.endpoint);

  return (
    <div className="space-y-5">
      {loadError && (
        <div className="glass-panel rounded-2xl px-4 py-3 text-xs border border-amber-400/30 bg-amber-500/10 text-amber-200 flex items-center justify-between gap-3">
          <span>{loadError}</span>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="px-3 py-1 rounded-full glass-pill text-zinc-100"
          >
            Riprova
          </button>
        </div>
      )}

      {/* Gocker PaaS Hero */}
      <section className="glass-panel rounded-[22px] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <GlassOrbIcon accent="#38bdf8">
              <Rocket className="w-4 h-4" />
            </GlassOrbIcon>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold tracking-tight">Gocker PaaS</h2>
                <StatusPill status={gocker?.connected ? "running" : "stopped"} />
              </div>
              <p className="text-xs text-zinc-400 mt-0.5">
                Pannello leggero per deploy Docker/Compose, domini ed environment delle applicazioni.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2 text-xs w-full lg:w-auto">
            <button
              type="button"
              onClick={() => void loadAll()}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-2 rounded-full glass-pill min-h-[40px] sm:min-h-0"
            >
              <RotateCw className="w-3.5 h-3.5" />
              <span>Aggiorna</span>
            </button>
            <button
              type="button"
              onClick={() => void handleGockerLogs()}
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-2 rounded-full glass-pill min-h-[40px] sm:min-h-0"
            >
              <span>Log Gocker</span>
            </button>
            {gockerUrl && (
              <>
                <button
                  type="button"
                  onClick={() => void handleCopy("gocker-url", gockerUrl)}
                  className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-2 rounded-full glass-pill min-h-[40px] sm:min-h-0"
                >
                  {copiedKey === "gocker-url" ? (
                    <Check className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  <span>Copia URL</span>
                </button>
                <a
                  href={gockerUrl}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 sm:py-2 rounded-full glass-cta font-medium min-h-[40px] sm:min-h-0"
                >
                  <span>Apri Gocker</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </>
            )}
          </div>
        </div>

        {/* Drivers & Info */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="glass-inner rounded-2xl p-3.5">
            <div className="text-zinc-400">Endpoint Locale</div>
            <div className="font-mono text-zinc-100 mt-1 truncate">
              {gocker?.endpoint || "http://127.0.0.1:8000"}
            </div>
          </div>
          <div className="glass-inner rounded-2xl p-3.5">
            <div className="text-zinc-400">Endpoint Tailscale</div>
            <div className="font-mono text-sky-300 mt-1 truncate">
              {gocker?.public_url || "Non configurato"}
            </div>
          </div>
          <div className="glass-inner rounded-2xl p-3.5">
            <div className="text-zinc-400">Driver Rilevati</div>
            <div className="font-mono text-zinc-100 mt-1 truncate">
              {(gocker?.drivers || [])
                .map((d) => `${d.name}${d.available ? " (OK)" : ""}`)
                .join(" · ") || "docker"}
            </div>
          </div>
        </div>

        {/* Gocker Apps */}
        <div className="space-y-2.5">
          <h3 className="text-xs font-semibold text-zinc-300 uppercase tracking-wider">
            Applicazioni gestite in Gocker ({gocker?.apps.length || 0})
          </h3>
          {(gocker?.apps || []).length === 0 ? (
            <div className="glass-inner rounded-2xl p-4 text-xs text-zinc-400">
              Nessuna app creata direttamente in Gocker al momento. I servizi Docker esistenti (AIOStreams, Jackett, Torrentio, OpsDeck) continuano a funzionare normalmente e puoi gestirli da Docker o Centro Servizi.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(gocker?.apps || []).map((app) => (
                <div
                  key={app.id}
                  className="glass-inner rounded-2xl p-3.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-zinc-100 truncate">{app.name}</div>
                    <div className="text-zinc-400 font-mono mt-0.5 truncate">
                      {app.driver || "docker"} {app.port ? `· :${app.port}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <StatusPill status={app.status === "running" ? "running" : "idle"} />
                    {safeHref(app.url) && (
                      <a
                        href={safeHref(app.url)}
                        target="_blank"
                        rel="noreferrer noopener"
                        className="p-1.5 rounded-full glass-pill text-sky-300"
                        aria-label={`Apri ${app.name}`}
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Managed Projects + Agent Kit */}
      <section className="glass-panel rounded-[22px] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <GlassOrbIcon accent="#a78bfa">
              <FolderGit2 className="w-4 h-4" />
            </GlassOrbIcon>
            <div>
              <h2 className="text-sm font-semibold tracking-tight">Progetti Registrati</h2>
              <p className="text-xs text-zinc-400">
                Progetti locali e deploy automatizzati via Agent Kit ({projects.length} registrati)
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void openAgentKit()}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 sm:py-2 rounded-full glass-pill text-xs min-h-[44px] sm:min-h-0"
          >
            <Sparkles className="w-3.5 h-3.5 text-purple-300" />
            <span>Agent Deploy Kit</span>
          </button>
        </div>

        {projects.length === 0 ? (
          <div className="glass-inner rounded-2xl p-4 text-xs text-zinc-400">
            Nessun progetto registrato in <span className="font-mono">/srv/projects</span>. Puoi usare Gocker per nuovi deploy oppure l&apos;Agent Deploy Kit per registrare progetti da CLI/agenti.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {projects.map((p) => (
              <div
                key={p.id}
                className="glass-inner rounded-2xl p-4 flex flex-col justify-between gap-3 text-xs"
              >
                <div className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-zinc-100">{p.name}</span>
                    <StatusPill status={p.status === "running" ? "running" : "idle"} />
                  </div>
                  <div className="text-zinc-400 font-mono truncate">{p.path}</div>
                  {p.description && <div className="text-zinc-400">{p.description}</div>}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-white/10">
                  <span className="font-mono text-zinc-500">v{p.version}</span>
                  <div className="flex items-center gap-1.5">
                    {p.previous_version && (
                      <button
                        type="button"
                        disabled={busyKey === `p:${p.id}`}
                        onClick={() => setRollbackConfirm(p)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full glass-pill"
                      >
                        <History className="w-3 h-3" />
                        <span>Rollback</span>
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyKey === `p:${p.id}`}
                      onClick={() => setDeleteConfirm(p)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full glass-pill text-rose-300"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>Elimina</span>
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Agent Kit Modal */}
      {kitOpen && kit && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Agent Deploy Kit"
        >
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setKitOpen(false)} />
          <div className="relative z-10 w-full max-w-2xl rounded-[24px] glass-modal p-5 space-y-4 max-h-[85vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Agent Deploy Kit</h3>
              <button
                type="button"
                aria-label="Chiudi Agent Kit"
                onClick={() => setKitOpen(false)}
                className="p-1.5 rounded-full glass-pill text-zinc-300"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="text-xs text-zinc-300 space-y-2">
              <p>
                Endpoint registrazione: <span className="font-mono text-sky-300">{kit.register_endpoint}</span>
              </p>
              <pre className="glass-inner rounded-2xl p-3 text-[11px] font-mono overflow-x-auto whitespace-pre-wrap">
                {kit.agent_prompt}
              </pre>
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => void handleCopy("agent-prompt", kit.agent_prompt)}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full glass-cta text-xs font-medium"
              >
                <Copy className="w-3.5 h-3.5" />
                <span>Copia Prompt Agente</span>
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        open={Boolean(rollbackConfirm)}
        title="Conferma Rollback"
        message={`Ripristinare la versione precedente di '${rollbackConfirm?.name}'?`}
        confirmLabel="Esegui Rollback"
        onCancel={() => setRollbackConfirm(null)}
        onConfirm={() => {
          const target = rollbackConfirm;
          setRollbackConfirm(null);
          if (target) void handleRollbackProject(target);
        }}
      />

      <ConfirmModal
        open={Boolean(deleteConfirm)}
        title="Elimina Progetto"
        message={`Rimuovere '${deleteConfirm?.name}' dai progetti gestiti?`}
        confirmLabel="Elimina Progetto"
        requireStepUp={true}
        stepUpAction="project_delete"
        stepUpResource={deleteConfirm?.id || "*"}
        onCancel={() => setDeleteConfirm(null)}
        onConfirm={(stepUpToken) => {
          const target = deleteConfirm;
          setDeleteConfirm(null);
          if (target) return handleDeleteProject(target, stepUpToken);
        }}
      />
    </div>
  );
}
