import React, { useState } from "react";
import {
  LayoutGrid,
  Layers,
  Rocket,
  Box,
  Terminal,
  FolderOpen,
  Activity,
  Database,
  ShieldCheck,
  Cpu,
  Search,
  Clock,
  LogOut,
  Menu,
  X,
  AlertTriangle,
  Bell,
} from "lucide-react";
import type { AuthSession, TabId } from "../types";
import { formatUptime } from "../lib/api";

const NAV_GROUPS: {
  group: string;
  items: { id: TabId; label: string; short: string; icon: React.ComponentType<{ className?: string }> }[];
}[] = [
  {
    group: "Controllo",
    items: [
      { id: "overview", label: "Panoramica", short: "Home", icon: LayoutGrid },
      { id: "services", label: "Centro Servizi", short: "Servizi", icon: Layers },
      { id: "gocker", label: "Deploy & Gocker", short: "Gocker", icon: Rocket },
      { id: "docker", label: "Docker", short: "Docker", icon: Box },
    ],
  },
  {
    group: "Sistema",
    items: [
      { id: "processes", label: "Processi & Servizi", short: "Proc", icon: Activity },
      { id: "terminal", label: "Terminale SSH", short: "SSH", icon: Terminal },
      { id: "files", label: "File Manager", short: "File", icon: FolderOpen },
      { id: "hardware", label: "Hardware", short: "HW", icon: Cpu },
    ],
  },
  {
    group: "Gestione",
    items: [
      { id: "ops", label: "Storage & Backup", short: "Backup", icon: Database },
      { id: "security", label: "Sicurezza & Agenti", short: "Sicurezza", icon: ShieldCheck },
    ],
  },
];

const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

export function Layout({
  activeTab,
  onSelectTab,
  session,
  uptimeSeconds,
  alertCount,
  activeServicesCount,
  cpuModel,
  ramTotalGb,
  onOpenAlerts,
  onOpenCmd,
  onLogout,
  children,
}: {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
  session: AuthSession;
  uptimeSeconds: number;
  alertCount: number;
  activeServicesCount?: number;
  cpuModel?: string;
  ramTotalGb?: number;
  onOpenAlerts: () => void;
  onOpenCmd: () => void;
  onLogout: () => void;
  children: React.ReactNode;
}) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const currentTitle = ALL_NAV_ITEMS.find((n) => n.id === activeTab)?.label ?? "Panoramica";

  return (
    <div className="relative min-h-screen flex flex-col lg:flex-row">
      {/* Mobile / Tablet Sticky Header */}
      <header className="lg:hidden sticky top-2 mx-3 mt-2 z-30 glass-topbar rounded-2xl flex items-center justify-between px-4 py-2.5">
        <div className="flex items-center gap-2.5">
          <div className="w-7 h-7 rounded-full glass-inner flex items-center justify-center font-mono text-xs font-semibold">
            OD
          </div>
          <span className="font-semibold text-sm tracking-tight">OpsDeck</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            aria-label="Notifiche e alert"
            onClick={onOpenAlerts}
            className="relative glass-pill p-2 rounded-full text-zinc-300"
          >
            <Bell className="w-3.5 h-3.5" />
            {alertCount > 0 && (
              <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-rose-400" />
            )}
          </button>
          <button
            type="button"
            aria-label="Apri ricerca rapida"
            onClick={onOpenCmd}
            className="glass-pill p-2 rounded-full text-zinc-300"
          >
            <Search className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Esci"
            onClick={onLogout}
            className="glass-pill p-2 rounded-full text-zinc-300"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            aria-label="Apri menu navigazione"
            aria-expanded={mobileMenuOpen}
            onClick={() => setMobileMenuOpen((v) => !v)}
            className="glass-pill p-2 rounded-full text-zinc-300"
          >
            {mobileMenuOpen ? <X className="w-3.5 h-3.5" /> : <Menu className="w-3.5 h-3.5" />}
          </button>
        </div>
      </header>

      {/* Mobile Drawer Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Floating Sidebar */}
      <aside
        aria-label="Menu laterale"
        className={`${
          mobileMenuOpen ? "fixed inset-y-3 left-3 w-72 flex z-40" : "hidden"
        } lg:flex lg:static lg:w-64 lg:shrink-0 lg:m-3.5 rounded-[24px] glass-sidebar flex-col justify-between p-4 lg:sticky lg:top-3.5 lg:h-[calc(100vh-1.75rem)] z-20 overflow-y-auto`}
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between px-2 pt-1">
            <div className="flex items-center gap-3">
              <div
                className="w-9 h-9 rounded-2xl flex items-center justify-center font-mono text-xs font-semibold border border-white/20"
                style={{
                  background:
                    "linear-gradient(145deg, rgba(56,189,248,0.42), rgba(167,139,250,0.26))",
                  boxShadow: "inset 0 1px 0 rgba(255,255,255,0.32)",
                }}
              >
                OD
              </div>
              <div>
                <div className="text-sm font-semibold tracking-tight leading-none">
                  {session.server_name}
                </div>
                <div className="text-xs text-zinc-400 mt-1.5 flex items-center gap-1.5">
                  <span className="relative flex h-2 w-2">
                    <span className="beacon-ring absolute inline-flex h-full w-full rounded-full bg-emerald-400" />
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-400" />
                  </span>
                  <span>Ubuntu Server</span>
                </div>
              </div>
            </div>
            <button
              type="button"
              aria-label="Chiudi menu"
              onClick={() => setMobileMenuOpen(false)}
              className="lg:hidden p-1.5 rounded-full glass-pill text-zinc-300"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          <nav aria-label="Principale" className="space-y-4">
            {NAV_GROUPS.map((grp) => (
              <div key={grp.group} className="space-y-1">
                <div className="px-3 text-[11px] font-medium text-zinc-500 uppercase tracking-wider">
                  {grp.group}
                </div>
                <div className="space-y-0.5">
                  {grp.items.map((item) => {
                    const Icon = item.icon;
                    const active = activeTab === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        data-testid={`nav-${item.id}`}
                        aria-current={active ? "page" : undefined}
                        onClick={() => {
                          onSelectTab(item.id);
                          setMobileMenuOpen(false);
                        }}
                        className={`w-full flex items-center justify-between px-3 py-2 rounded-2xl text-xs font-medium border transition-all ${
                          active
                            ? "glass-nav-active text-white"
                            : "border-transparent text-zinc-400 hover:text-zinc-100 hover:bg-white/5"
                        }`}
                      >
                        <span className="inline-flex items-center gap-2.5">
                          <Icon className={`w-4 h-4 ${active ? "text-sky-400" : "text-zinc-400"}`} />
                          <span>{item.label}</span>
                        </span>
                        <span className="inline-flex items-center gap-1.5">
                          {item.id === "services" && typeof activeServicesCount === "number" && (
                            <span className="px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 font-mono text-[10px]">
                              {activeServicesCount}
                            </span>
                          )}
                          {active && <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </div>

        <div className="space-y-2.5 pt-4 border-t border-white/10 mt-4">
          <div className="glass-inner rounded-2xl p-3 space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold tracking-tight truncate">
                {cpuModel || "Ubuntu / Linux Host"}
              </span>
              <span className="text-xs px-2 py-0.5 rounded-full font-mono bg-emerald-500/15 text-emerald-300 shrink-0">
                24/7
              </span>
            </div>
            <div className="text-xs text-zinc-400 font-mono tabular-nums">
              RAM totale: {ramTotalGb ? `${ramTotalGb.toFixed(0)} GB` : "n/d"}
            </div>
          </div>

          <button
            type="button"
            data-testid="logout-btn"
            onClick={onLogout}
            className="w-full px-3.5 py-2 rounded-2xl glass-pill text-xs flex items-center justify-between text-zinc-300"
          >
            <span className="inline-flex items-center gap-2">
              <LogOut className="w-3.5 h-3.5 text-zinc-400" />
              <span>Esci ({session.username})</span>
            </span>
          </button>
        </div>
      </aside>

      {/* Mobile / Tablet Nav Strip */}
      <nav
        aria-label="Navigazione rapida mobile"
        className="lg:hidden flex items-center gap-1.5 overflow-x-auto whitespace-nowrap px-4 py-2"
      >
        {ALL_NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              aria-current={active ? "page" : undefined}
              onClick={() => onSelectTab(item.id)}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border ${
                active ? "glass-nav-active text-white" : "glass-pill text-zinc-400"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{item.short}</span>
            </button>
          );
        })}
      </nav>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        <div className="lg:sticky lg:top-3.5 z-20 mx-3 sm:mx-4 lg:mx-5 mt-2 lg:mt-3.5 glass-topbar rounded-2xl px-4 lg:px-5 py-2.5 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="text-xs font-mono text-zinc-400">opsdeck</span>
            <span className="text-zinc-500">/</span>
            <h1 className="text-sm font-semibold tracking-tight truncate">{currentTitle}</h1>
            <span
              className={`text-xs px-2.5 py-0.5 rounded-full glass-inner ${
                session.mode === "live" ? "text-emerald-300" : "text-sky-300"
              }`}
            >
              {session.mode === "live" ? "Live" : "Preview"}
            </span>
            {session.default_password_warning && (
              <span
                title="Cambia credenziali default in .env prima della produzione"
                className="hidden sm:inline-flex items-center gap-1 text-xs px-2.5 py-0.5 rounded-full bg-amber-500/15 border border-amber-400/30 text-amber-200"
              >
                <AlertTriangle className="w-3 h-3" />
                <span>Segreti default</span>
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              data-testid="alerts-btn"
              onClick={onOpenAlerts}
              aria-label={`Notifiche: ${alertCount} alert`}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full glass-pill ${
                alertCount > 0 ? "text-rose-200 border-rose-400/30" : "text-zinc-300"
              }`}
            >
              <Bell className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Alert</span>
              <span
                className={`px-1.5 py-0.2 rounded-full font-mono text-[11px] ${
                  alertCount > 0 ? "bg-rose-500/25 text-rose-200" : "bg-white/10 text-zinc-400"
                }`}
              >
                {alertCount}
              </span>
            </button>

            <div className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-full glass-inner text-zinc-300 font-mono tabular-nums">
              <Clock className="w-3.5 h-3.5 text-zinc-400" />
              <span>{formatUptime(uptimeSeconds)}</span>
            </div>

            <button
              type="button"
              data-testid="cmd-trigger"
              onClick={onOpenCmd}
              aria-label="Ricerca rapida comandi (Ctrl+K)"
              className="hidden sm:inline-flex items-center gap-2 px-3 py-1.5 rounded-full glass-pill text-zinc-300"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Cerca</span>
              <kbd className="px-1.5 py-0.2 rounded bg-white/10 font-mono text-[10px] text-zinc-400">
                Ctrl+K
              </kbd>
            </button>
          </div>
        </div>

        <main id="main-content" className="flex-1 p-3 sm:p-4 lg:p-5 space-y-5 min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
