import React, { useEffect, useState } from "react";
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
  MoreHorizontal,
  Download,
  Share,
} from "lucide-react";
import type { AuthSession, TabId } from "../types";
import { formatUptime } from "../lib/api";
import { usePwaInstall } from "../lib/pwa";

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

const BOTTOM_NAV_IDS: TabId[] = ["overview", "services", "docker", "terminal"];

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
  const { canInstall, showIosHint, install } = usePwaInstall();
  const currentTitle = ALL_NAV_ITEMS.find((n) => n.id === activeTab)?.label ?? "Panoramica";
  const isMoreActive = !BOTTOM_NAV_IDS.includes(activeTab);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [mobileMenuOpen]);

  return (
    <div className="relative min-h-[100dvh] flex flex-col lg:flex-row">
      {/* Mobile / Tablet Sticky Header (Single compact bar, >= 40px touch targets) */}
      <header className="lg:hidden sticky top-0 pt-[max(0.5rem,env(safe-area-inset-top))] px-2.5 sm:px-3 z-30">
        <div className="glass-topbar rounded-2xl flex items-center justify-between gap-2 px-3 py-1.5 min-h-[52px]">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              aria-label="Apri menu navigazione"
              aria-expanded={mobileMenuOpen}
              onClick={() => setMobileMenuOpen((v) => !v)}
              className="glass-pill w-10 h-10 rounded-full flex items-center justify-center text-zinc-200 shrink-0"
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="font-semibold text-sm tracking-tight truncate leading-tight">
                  {currentTitle}
                </span>
                <span
                  className={`shrink-0 w-1.5 h-1.5 rounded-full ${
                    session.mode === "live" ? "bg-emerald-400" : "bg-sky-400"
                  }`}
                  title={session.mode === "live" ? "Live" : "Preview"}
                />
              </div>
              <div className="text-[10px] font-mono text-zinc-400 truncate leading-tight mt-0.5">
                {session.server_name} · {formatUptime(uptimeSeconds)}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            <button
              type="button"
              aria-label={`Notifiche: ${alertCount} alert`}
              onClick={onOpenAlerts}
              className={`relative glass-pill w-10 h-10 rounded-full flex items-center justify-center ${
                alertCount > 0 ? "text-rose-200 border-rose-400/35" : "text-zinc-300"
              }`}
            >
              <Bell className="w-4 h-4" />
              {alertCount > 0 && (
                <span className="absolute -top-0.5 -right-0.5 min-w-[16px] h-4 px-1 rounded-full bg-rose-500 text-white text-[9px] font-mono font-semibold flex items-center justify-center">
                  {alertCount > 9 ? "9+" : alertCount}
                </span>
              )}
            </button>
            <button
              type="button"
              aria-label="Apri ricerca rapida"
              onClick={onOpenCmd}
              className="glass-pill w-10 h-10 rounded-full flex items-center justify-center text-zinc-300"
            >
              <Search className="w-4 h-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Mobile Drawer Backdrop */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/65 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileMenuOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Floating Sidebar (Desktop persistent / Mobile collapsible drawer) */}
      <aside
        aria-label="Menu laterale"
        role={mobileMenuOpen ? "dialog" : undefined}
        aria-modal={mobileMenuOpen ? true : undefined}
        className={`${
          mobileMenuOpen
            ? "fixed inset-y-0 left-0 w-[min(19rem,86vw)] flex z-50 rounded-r-[26px] pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]"
            : "hidden"
        } lg:flex lg:static lg:w-64 lg:shrink-0 lg:m-3.5 lg:rounded-[24px] glass-sidebar flex-col justify-between p-4 lg:sticky lg:top-3.5 lg:h-[calc(100vh-1.75rem)] lg:z-20 overflow-y-auto overscroll-contain`}
      >
        <div className="space-y-4">
          <div className="flex items-center justify-between px-1.5 pt-0.5">
            <div className="flex items-center gap-3 min-w-0">
              <div
                className="w-9 h-9 rounded-2xl flex items-center justify-center font-mono text-xs font-semibold border border-white/20 shrink-0"
                style={{
                  background:
                    "linear-gradient(145deg, rgba(56,189,248,0.42), rgba(167,139,250,0.26))",
                  boxShadow: "inset 0 1px 0 rgba(255,255,255,0.32)",
                }}
              >
                OD
              </div>
              <div className="min-w-0">
                <div className="text-sm font-semibold tracking-tight leading-none truncate">
                  {session.server_name}
                </div>
                <div className="text-xs text-zinc-400 mt-1.5 flex items-center gap-1.5">
                  <span className="relative flex h-2 w-2 shrink-0">
                    <span className="beacon-ring absolute inline-flex h-full w-full rounded-full bg-emerald-400" />
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-400" />
                  </span>
                  <span>Ubuntu Server · {session.mode === "live" ? "Live" : "Preview"}</span>
                </div>
              </div>
            </div>
            <button
              type="button"
              aria-label="Chiudi menu"
              onClick={() => setMobileMenuOpen(false)}
              className="lg:hidden w-9 h-9 rounded-full glass-pill flex items-center justify-center text-zinc-300 shrink-0"
            >
              <X className="w-4 h-4" />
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
                        className={`w-full flex items-center justify-between px-3 py-2.5 lg:py-2 rounded-2xl text-sm lg:text-xs font-medium border transition-all min-h-[42px] lg:min-h-0 ${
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
          {session.default_password_warning && (
            <div className="lg:hidden flex items-center gap-2 text-xs px-3 py-2 rounded-2xl bg-amber-500/15 border border-amber-400/30 text-amber-200">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              <span>Segreti default in .env</span>
            </div>
          )}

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

          {canInstall && (
            <button
              type="button"
              data-testid="pwa-install-btn"
              onClick={() => {
                void install();
                setMobileMenuOpen(false);
              }}
              className="w-full px-3.5 py-2.5 lg:py-2 rounded-2xl glass-cta text-xs font-semibold flex items-center justify-center gap-2 min-h-[44px] lg:min-h-0"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Installa App</span>
            </button>
          )}

          {!canInstall && showIosHint && (
            <div className="lg:hidden px-3 py-2.5 rounded-2xl glass-inner text-[11px] text-zinc-300 flex items-center gap-2 leading-snug">
              <Share className="w-3.5 h-3.5 text-sky-400 shrink-0" />
              <span>Per installare su iPhone: Condividi → Aggiungi a Home</span>
            </div>
          )}

          <button
            type="button"
            data-testid="logout-btn"
            onClick={() => {
              setMobileMenuOpen(false);
              onLogout();
            }}
            className="w-full px-3.5 py-2.5 lg:py-2 rounded-2xl glass-pill text-xs flex items-center justify-between text-zinc-300 min-h-[42px] lg:min-h-0"
          >
            <span className="inline-flex items-center gap-2">
              <LogOut className="w-3.5 h-3.5 text-zinc-400" />
              <span>Esci ({session.username})</span>
            </span>
          </button>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Desktop Sticky Topbar (Hidden on mobile to avoid duplicate header & save vertical space) */}
        <div className="hidden lg:flex lg:sticky lg:top-3.5 z-20 mx-5 mt-3.5 glass-topbar rounded-2xl px-5 py-2.5 flex-wrap items-center justify-between gap-3">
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
                className="inline-flex items-center gap-1 text-xs px-2.5 py-0.5 rounded-full bg-amber-500/15 border border-amber-400/30 text-amber-200"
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
              <span>Alert</span>
              <span
                className={`px-1.5 py-0.2 rounded-full font-mono text-[11px] ${
                  alertCount > 0 ? "bg-rose-500/25 text-rose-200" : "bg-white/10 text-zinc-400"
                }`}
              >
                {alertCount}
              </span>
            </button>

            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full glass-inner text-zinc-300 font-mono tabular-nums">
              <Clock className="w-3.5 h-3.5 text-zinc-400" />
              <span>{formatUptime(uptimeSeconds)}</span>
            </div>

            <button
              type="button"
              data-testid="cmd-trigger"
              onClick={onOpenCmd}
              aria-label="Ricerca rapida comandi (Ctrl+K)"
              className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full glass-pill text-zinc-300"
            >
              <Search className="w-3.5 h-3.5" />
              <span>Cerca</span>
              <kbd className="px-1.5 py-0.2 rounded bg-white/10 font-mono text-[10px] text-zinc-400">
                Ctrl+K
              </kbd>
            </button>
          </div>
        </div>

        <main
          id="main-content"
          className="mobile-main-pad flex-1 px-2.5 sm:px-4 lg:px-5 pt-2.5 sm:pt-3.5 lg:pt-5 pb-24 lg:pb-5 space-y-4 lg:space-y-5 min-w-0"
        >
          {children}
        </main>
      </div>

      {/* Mobile Bottom Navigation Bar (Thumb-zone one-hand access) */}
      <nav
        aria-label="Navigazione rapida mobile"
        className="mobile-bottom-nav lg:hidden fixed bottom-0 inset-x-0 z-30 px-2.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-1 pointer-events-none"
      >
        <div className="pointer-events-auto glass-bottom-nav rounded-[22px] px-1.5 py-1.5 grid grid-cols-5 gap-0.5 max-w-md mx-auto">
          {BOTTOM_NAV_IDS.map((id) => {
            const item = ALL_NAV_ITEMS.find((n) => n.id === id)!;
            const Icon = item.icon;
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  onSelectTab(id);
                  setMobileMenuOpen(false);
                }}
                className={`relative flex flex-col items-center justify-center gap-0.5 py-1.5 px-1 rounded-2xl text-[10px] font-medium transition-colors min-h-[46px] ${
                  active
                    ? "bg-white/12 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.2)]"
                    : "text-zinc-400 active:bg-white/10"
                }`}
              >
                <span className="relative">
                  <Icon className={`w-[18px] h-[18px] ${active ? "text-sky-400" : "text-zinc-400"}`} />
                  {id === "services" && typeof activeServicesCount === "number" && (
                    <span className="absolute -top-1.5 -right-2.5 px-1 rounded-full bg-emerald-500/25 border border-emerald-400/40 text-emerald-200 font-mono text-[8px] leading-[12px]">
                      {activeServicesCount}
                    </span>
                  )}
                </span>
                <span className="truncate max-w-full">{item.short}</span>
                {active && (
                  <span className="absolute bottom-1 w-4 h-0.5 rounded-full bg-sky-400" />
                )}
              </button>
            );
          })}
          <button
            type="button"
            aria-label="Altre sezioni"
            aria-expanded={mobileMenuOpen}
            onClick={() => setMobileMenuOpen((v) => !v)}
            className={`relative flex flex-col items-center justify-center gap-0.5 py-1.5 px-1 rounded-2xl text-[10px] font-medium transition-colors min-h-[46px] ${
              isMoreActive || mobileMenuOpen
                ? "bg-white/12 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.2)]"
                : "text-zinc-400 active:bg-white/10"
            }`}
          >
            <MoreHorizontal
              className={`w-[18px] h-[18px] ${
                isMoreActive || mobileMenuOpen ? "text-sky-400" : "text-zinc-400"
              }`}
            />
            <span>Altro</span>
            {isMoreActive && (
              <span className="absolute bottom-1 w-4 h-0.5 rounded-full bg-sky-400" />
            )}
          </button>
        </div>
      </nav>
    </div>
  );
}
