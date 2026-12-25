import { useState } from "react";
import {
  Cpu,
  HardDrive,
  MemoryStick,
  Activity,
  Terminal,
  Rocket,
  Box,
  Database,
  Globe,
  ExternalLink,
  ChevronRight,
  Zap,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  Sparkles,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from "recharts";
import { GlassOrbIcon, MiniSparkline, StatusPill } from "../components/GlassPrimitives";
import { formatUptime, safeHref } from "../lib/api";
import type {
  AlertItem,
  DockerContainer,
  GockerOverview,
  OpsOverview,
  ServiceInventoryResponse,
  SystemSnapshot,
  TabId,
  TelemetryPoint,
} from "../types";

export function OverviewPage({
  snapshot,
  history,
  containers,
  ops,
  gocker,
  inventory,
  alerts = [],
  onNavigate,
  onOpenAlerts,
  onRunQuickBackup,
}: {
  snapshot: SystemSnapshot | null;
  history: TelemetryPoint[];
  containers: DockerContainer[];
  ops: OpsOverview | null;
  gocker: GockerOverview | null;
  inventory?: ServiceInventoryResponse | null;
  alerts?: AlertItem[];
  onNavigate: (tab: TabId) => void;
  onOpenAlerts?: () => void;
  onRunQuickBackup: () => void;
}) {
  const [showCpu, setShowCpu] = useState(true);
  const [showRam, setShowRam] = useState(true);

  if (!snapshot) {
    return (
      <div className="glass-panel rounded-[22px] p-8 text-center text-xs text-zinc-400">
        Caricamento telemetria di sistema in corso...
      </div>
    );
  }

  const runningC = containers.filter((c) => c.status === "running").length;
  const totalDockerRamMb = containers
    .filter((c) => c.status === "running")
    .reduce((acc, c) => acc + (c.mem_mb || 0), 0);

  const aiServices = (inventory?.services || []).filter(
    (s) => s.category === "intelligenza_artificiale" || s.name.includes("opencode")
  );
  const aiActive = aiServices.filter((s) => s.state === "healthy" || s.state === "experiment");
  const aiRamMb = aiActive.reduce((acc, s) => acc + (s.mem_mb || 0), 0);

  const experimentServices = (inventory?.services || []).filter((s) => s.state === "experiment");
  const problemServices = (inventory?.services || []).filter(
    (s) => s.state === "error" || s.state === "degraded"
  );

  const lastBackup = ops?.backups?.[0];
  const allBackupsOk = (ops?.backups || []).every((b) => b.last_status === "success");
  const gockerOnline = Boolean(gocker?.connected);

  return (
    <div className="space-y-5">
      {/* 1. Hero Server Summary */}
      <section className="glass-panel rounded-[22px] p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3.5 min-w-0">
          <GlassOrbIcon accent="#38bdf8">
            <Cpu className="w-4 h-4" />
          </GlassOrbIcon>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold tracking-tight">{snapshot.server_name}</span>
              <span className="text-xs px-2.5 py-0.5 rounded-full font-mono bg-emerald-500/15 text-emerald-300">
                Online · {formatUptime(snapshot.uptime_seconds)}
              </span>
              {inventory?.tailscale?.running && (
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-200 border border-indigo-400/30">
                  Tailscale: {inventory.tailscale.dns_name || inventory.tailscale.tailnet_ip}
                </span>
              )}
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-1 truncate">
              {snapshot.os} · {snapshot.cpu.model} · {snapshot.cpu.freq_ghz.toFixed(2)} GHz
              {snapshot.cpu.temp_c !== null ? ` · ${snapshot.cpu.temp_c.toFixed(1)}°C` : ""}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={() => onNavigate("services")}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full glass-cta font-medium"
          >
            <Activity className="w-3.5 h-3.5" />
            <span>Centro Servizi</span>
          </button>
          <button
            type="button"
            onClick={() => onNavigate("terminal")}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full glass-pill"
          >
            <Terminal className="w-3.5 h-3.5" />
            <span>Terminale SSH</span>
          </button>
          <button
            type="button"
            onClick={onRunQuickBackup}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full glass-pill"
          >
            <Zap className="w-3.5 h-3.5" />
            <span>Backup Rapido</span>
          </button>
        </div>
      </section>

      {/* 2. 4 KPI Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="glass-panel glass-panel-interactive rounded-[22px] p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5 text-xs text-zinc-400">
              <GlassOrbIcon accent="#38bdf8">
                <Cpu className="w-4 h-4" />
              </GlassOrbIcon>
              <span>CPU</span>
            </div>
            <span className="text-xs font-mono px-2.5 py-0.5 rounded-full glass-inner tabular-nums">
              {snapshot.cpu.temp_c !== null ? `${snapshot.cpu.temp_c.toFixed(1)}°C` : "N/D"}
            </span>
          </div>
          <div>
            <div className="text-2xl font-semibold font-mono tabular-nums tracking-tight">
              {snapshot.cpu.usage_percent.toFixed(1)}%
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-0.5">
              Load {snapshot.cpu.load_avg.map((l) => l.toFixed(2)).join(" / ")} · {snapshot.cpu.cores}C/{snapshot.cpu.threads}T
            </div>
          </div>
          <MiniSparkline values={history.map((p) => p.cpu)} color="#38bdf8" id="cpu" />
        </div>

        <div className="glass-panel glass-panel-interactive rounded-[22px] p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5 text-xs text-zinc-400">
              <GlassOrbIcon accent="#818cf8">
                <MemoryStick className="w-4 h-4" />
              </GlassOrbIcon>
              <span>RAM {snapshot.memory.total_gb.toFixed(0)} GB</span>
            </div>
            <span className="text-xs font-mono px-2.5 py-0.5 rounded-full glass-inner tabular-nums">
              {snapshot.memory.percent.toFixed(1)}%
            </span>
          </div>
          <div>
            <div className="text-2xl font-semibold font-mono tabular-nums tracking-tight">
              {snapshot.memory.used_gb.toFixed(2)}{" "}
              <span className="text-xs font-normal text-zinc-400">GB</span>
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-0.5">
              {snapshot.memory.available_gb.toFixed(2)} GB liberi
              {snapshot.memory.swap_total_gb
                ? ` · Swap ${(snapshot.memory.swap_used_gb || 0).toFixed(1)}/${snapshot.memory.swap_total_gb.toFixed(0)} GB`
                : ""}
            </div>
          </div>
          <MiniSparkline values={history.map((p) => p.ram)} color="#818cf8" id="ram" />
        </div>

        <div className="glass-panel glass-panel-interactive rounded-[22px] p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5 text-xs text-zinc-400">
              <GlassOrbIcon accent={snapshot.storage.warning ? "#fbbf24" : "#34d399"}>
                <HardDrive className="w-4 h-4" />
              </GlassOrbIcon>
              <span>SSD {snapshot.storage.total_gb.toFixed(0)} GB</span>
            </div>
            <span
              className={`text-xs font-mono px-2.5 py-0.5 rounded-full ${
                snapshot.storage.warning
                  ? "bg-amber-500/15 text-amber-300"
                  : "bg-emerald-500/15 text-emerald-300"
              }`}
            >
              {snapshot.storage.percent.toFixed(1)}%
            </span>
          </div>
          <div>
            <div className="text-2xl font-semibold font-mono tabular-nums tracking-tight">
              {snapshot.storage.used_gb.toFixed(1)}{" "}
              <span className="text-xs font-normal text-zinc-400">GB</span>
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-0.5">
              {snapshot.storage.free_gb.toFixed(1)} GB disponibili
            </div>
          </div>
          <MiniSparkline
            values={history.map(() => snapshot.storage.percent)}
            color={snapshot.storage.warning ? "#fbbf24" : "#34d399"}
            id="ssd"
          />
        </div>

        <div className="glass-panel glass-panel-interactive rounded-[22px] p-4 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5 text-xs text-zinc-400">
              <GlassOrbIcon accent="#c084fc">
                <Globe className="w-4 h-4" />
              </GlassOrbIcon>
              <span>Rete</span>
            </div>
            <span className="text-xs font-mono px-2.5 py-0.5 rounded-full glass-inner">
              ↓↑ Live
            </span>
          </div>
          <div>
            <div className="text-lg font-semibold font-mono tabular-nums tracking-tight">
              ↓ {snapshot.network.rx_kbps.toFixed(1)} KB/s
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-0.5">
              ↑ {snapshot.network.tx_kbps.toFixed(1)} KB/s · Tot {snapshot.network.total_rx_gb.toFixed(1)} GB RX
            </div>
          </div>
          <MiniSparkline values={history.map((p) => p.net_rx)} color="#c084fc" id="net" />
        </div>
      </section>

      {/* 3. Live Service Health Strip & Active Signals */}
      {inventory && (
        <section className="glass-panel rounded-[22px] p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-zinc-200 mr-1">
                Servizi rilevati ({inventory.summary.total}):
              </span>
              <button
                type="button"
                onClick={() => onNavigate("services")}
                className="px-2.5 py-1 rounded-full text-xs bg-emerald-500/15 text-emerald-300 border border-emerald-400/30 hover:bg-emerald-500/25 transition-colors"
              >
                {inventory.summary.healthy} Attivi
              </button>
              {inventory.summary.experiment > 0 && (
                <button
                  type="button"
                  onClick={() => onNavigate("services")}
                  className="px-2.5 py-1 rounded-full text-xs bg-sky-500/15 text-sky-300 border border-sky-400/30 hover:bg-sky-500/25 transition-colors"
                >
                  {inventory.summary.experiment} Esperimenti
                </button>
              )}
              {inventory.summary.degraded > 0 && (
                <button
                  type="button"
                  onClick={() => onNavigate("services")}
                  className="px-2.5 py-1 rounded-full text-xs bg-amber-500/15 text-amber-300 border border-amber-400/30 hover:bg-amber-500/25 transition-colors"
                >
                  {inventory.summary.degraded} Da verificare
                </button>
              )}
              {inventory.summary.error > 0 && (
                <button
                  type="button"
                  onClick={() => onNavigate("services")}
                  className="px-2.5 py-1 rounded-full text-xs bg-rose-500/15 text-rose-300 border border-rose-400/30 hover:bg-rose-500/25 transition-colors"
                >
                  {inventory.summary.error} Errori
                </button>
              )}
              <button
                type="button"
                onClick={() => onNavigate("services")}
                className="px-2.5 py-1 rounded-full text-xs bg-zinc-500/15 text-zinc-300 border border-zinc-400/25 hover:bg-zinc-500/25 transition-colors"
              >
                {inventory.summary.inactive} Inattivi
              </button>
            </div>
            <button
              type="button"
              onClick={() => onNavigate("services")}
              className="glass-pill px-3.5 py-1.5 rounded-full text-xs font-medium inline-flex items-center gap-1.5"
            >
              <span>Esplora tutti</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>

          {problemServices.length === 0 && alerts.length === 0 ? (
            <div className="glass-inner rounded-2xl px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-2 text-emerald-300">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Tutti i servizi essenziali sono operativi · nessuna anomalia rilevata.</span>
              </span>
              {experimentServices.length > 0 && (
                <span className="inline-flex items-center gap-1.5 text-sky-300 font-mono">
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>
                    In corso: {experimentServices.map((e) => e.display_name).join(", ")}
                  </span>
                </span>
              )}
            </div>
          ) : (
            <div className="space-y-2">
              {alerts.slice(0, 3).map((al) => (
                <div
                  key={al.id}
                  className="glass-inner rounded-2xl px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs border border-amber-400/25"
                >
                  <span className="inline-flex items-center gap-2 text-amber-200">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>{al.title}</span>
                  </span>
                  {onOpenAlerts && (
                    <button
                      type="button"
                      onClick={onOpenAlerts}
                      className="px-2.5 py-1 rounded-full glass-pill text-zinc-200"
                    >
                      Gestisci
                    </button>
                  )}
                </div>
              ))}
              {problemServices.slice(0, 3).map((ps) => (
                <div
                  key={ps.id}
                  className="glass-inner rounded-2xl px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs border border-rose-400/25"
                >
                  <span className="inline-flex items-center gap-2 text-rose-200">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>
                      <strong>{ps.display_name}</strong>: {ps.health_reason}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => onNavigate("services")}
                    className="px-2.5 py-1 rounded-full glass-pill text-zinc-200"
                  >
                    Verifica
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* 4. Accesso Rapido Web UI (All Tailscale Links) */}
      {(ops?.quick_links || []).length > 0 && (
        <section className="glass-panel rounded-[22px] p-5 space-y-3.5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold tracking-tight">
              Interfacce Web & Servizi Tailscale
            </h2>
            <button
              type="button"
              onClick={() => onNavigate("ops")}
              className="text-xs text-zinc-400 hover:text-zinc-200 inline-flex items-center gap-1"
            >
              <span>Gestisci link</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {(ops?.quick_links || []).map((link) => {
              const href = safeHref(link.url);
              return (
                <a
                  key={link.id}
                  href={href}
                  target="_blank"
                  rel="noreferrer noopener"
                  className="glass-inner rounded-2xl p-3.5 flex items-center justify-between gap-3 hover:bg-white/10 transition-colors"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold truncate text-zinc-100">
                        {link.name}
                      </span>
                      <span className="text-[10px] px-2 py-0.5 rounded-full glass-pill text-zinc-400 shrink-0">
                        {link.category}
                      </span>
                    </div>
                    <div className="text-[11px] text-zinc-400 truncate mt-1">
                      {link.description || link.url}
                    </div>
                  </div>
                  <ExternalLink className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                </a>
              );
            })}
          </div>
        </section>
      )}

      {/* 5. Stato Infrastruttura (4 Live Cards — Zero Coolify/Ollama/Fake Postgres) */}
      <section className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="glass-panel glass-panel-interactive rounded-[22px] p-4 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs text-zinc-300 font-medium">
              <Rocket className="w-4 h-4 text-sky-400" />
              <span>Gocker PaaS</span>
            </div>
            <StatusPill status={gockerOnline ? "running" : "stopped"} />
          </div>
          <div className="text-xs text-zinc-400 truncate">
            {gockerOnline
              ? `v${gocker?.version || "0.3.5"} · ${gocker?.apps.length || 0} app · ${(gocker?.drivers || []).filter((d) => d.available).map((d) => d.name).join(", ") || "Docker"}`
              : gocker?.error || "Pannello deploy container"}
          </div>
          <div className="flex items-center gap-3 pt-1">
            {safeHref(gocker?.public_url) && (
              <a
                href={safeHref(gocker?.public_url)}
                target="_blank"
                rel="noreferrer noopener"
                className="text-xs text-sky-300 hover:text-sky-200 inline-flex items-center gap-1"
              >
                <span>Apri UI</span>
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
            <button
              type="button"
              onClick={() => onNavigate("gocker")}
              className="text-xs text-zinc-300 hover:text-white inline-flex items-center gap-1"
            >
              <span>Gestisci</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        <button
          type="button"
          onClick={() => onNavigate("docker")}
          className="glass-panel glass-panel-interactive rounded-[22px] p-4 text-left space-y-2.5"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs text-zinc-300 font-medium">
              <Box className="w-4 h-4 text-indigo-400" />
              <span>Container Docker</span>
            </div>
            <span className="text-xs font-mono px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300">
              {runningC} / {containers.length}
            </span>
          </div>
          <div className="text-xs text-zinc-400 font-mono tabular-nums">
            RAM container: {totalDockerRamMb.toFixed(0)} MB
          </div>
          <div className="text-xs text-sky-300 inline-flex items-center gap-1 pt-1">
            <span>Apri Docker</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate("services")}
          className="glass-panel glass-panel-interactive rounded-[22px] p-4 text-left space-y-2.5"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs text-zinc-300 font-medium">
              <ShieldCheck className="w-4 h-4 text-purple-400" />
              <span>Stack AI & Agenti</span>
            </div>
            <span className="text-xs font-mono px-2.5 py-0.5 rounded-full bg-purple-500/15 text-purple-300">
              {aiActive.length} attivi
            </span>
          </div>
          <div className="text-xs text-zinc-400 font-mono tabular-nums truncate">
            OpenCode Server + Orchestrator · {aiRamMb.toFixed(0)} MB
          </div>
          <div className="text-xs text-sky-300 inline-flex items-center gap-1 pt-1">
            <span>Ispeziona servizi</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </div>
        </button>

        <button
          type="button"
          onClick={() => onNavigate("ops")}
          className="glass-panel glass-panel-interactive rounded-[22px] p-4 text-left space-y-2.5"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs text-zinc-300 font-medium">
              <Database className="w-4 h-4 text-emerald-400" />
              <span>Database & Backup</span>
            </div>
            <StatusPill status={allBackupsOk ? "running" : "idle"} />
          </div>
          <div className="text-xs text-zinc-400 truncate">
            {lastBackup
              ? `${lastBackup.name} (${lastBackup.last_status})`
              : "SQLite OpsDeck Online"}
          </div>
          <div className="text-xs text-sky-300 inline-flex items-center gap-1 pt-1">
            <span>Storage & Backup</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </div>
        </button>
      </section>

      {/* 6. Live Telemetry Chart */}
      <section className="glass-panel rounded-[22px] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">
              Andamento CPU & RAM in Tempo Reale
            </h2>
            <div className="text-xs text-zinc-400 font-mono tabular-nums mt-0.5">
              Aggiornamento live WebSocket ogni 3s
            </div>
          </div>
          <div className="flex items-center gap-1.5 text-xs">
            <button
              type="button"
              aria-pressed={showCpu}
              onClick={() => setShowCpu((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full transition-all ${
                showCpu ? "glass-pill text-white" : "text-zinc-500"
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-sky-400" />
              CPU
            </button>
            <button
              type="button"
              aria-pressed={showRam}
              onClick={() => setShowRam((v) => !v)}
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full transition-all ${
                showRam ? "glass-pill text-white" : "text-zinc-500"
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-indigo-400" />
              RAM
            </button>
          </div>
        </div>

        <div className="h-52 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={history}>
              <defs>
                <linearGradient id="gCpu" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#38bdf8" stopOpacity={0.35} />
                  <stop offset="100%" stopColor="#38bdf8" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="gRam" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#818cf8" stopOpacity={0.3} />
                  <stop offset="100%" stopColor="#818cf8" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
              <XAxis dataKey="time" stroke="#71717a" fontSize={10} tickLine={false} />
              <YAxis domain={[0, 100]} stroke="#71717a" fontSize={10} tickLine={false} unit="%" />
              <Tooltip
                contentStyle={{
                  background: "rgba(18, 22, 34, 0.9)",
                  border: "1px solid rgba(255,255,255,0.16)",
                  borderRadius: "14px",
                  fontSize: "11px",
                }}
              />
              {showCpu && (
                <Area
                  type="monotone"
                  dataKey="cpu"
                  name="CPU %"
                  stroke="#38bdf8"
                  strokeWidth={2}
                  fill="url(#gCpu)"
                  isAnimationActive={false}
                />
              )}
              {showRam && (
                <Area
                  type="monotone"
                  dataKey="ram"
                  name="RAM %"
                  stroke="#818cf8"
                  strokeWidth={2}
                  fill="url(#gRam)"
                  isAnimationActive={false}
                />
              )}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </section>
    </div>
  );
}
