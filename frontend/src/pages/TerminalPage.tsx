import React, { useEffect, useRef, useState } from "react";
import { Terminal as XTerm } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import { Plus, RotateCw, Trash2, Terminal as TerminalIcon, X, Server } from "lucide-react";
import { apiFetch, buildWsUrl, requestWsTicket } from "../lib/api";
import { ConfirmModal } from "../components/ConfirmModal";
import type { SshProfile } from "../types";

interface TermSession {
  id: string;
  label: string;
  profileId: string;
  reconnectNonce: number;
}

const QUICK_COMMANDS = [
  { label: "docker ps", cmd: "docker ps\r" },
  { label: "df -h", cmd: "df -h\r" },
  { label: "free -h", cmd: "free -h\r" },
  { label: "ollama list", cmd: "ollama list\r" },
  { label: "ls /srv/projects", cmd: "ls /srv/projects\r" },
  { label: "neofetch", cmd: "neofetch\r" },
];

function safeFit(fitAddon: FitAddon | null, el: HTMLDivElement | null) {
  if (!fitAddon || !el) return;
  if (el.clientWidth > 0 && el.clientHeight > 0) {
    try {
      fitAddon.fit();
    } catch {
      // ignore layout timing error
    }
  }
}

function TerminalPane({
  session,
  active,
  onStatusChange,
  quickCmdRef,
}: {
  session: TermSession;
  active: boolean;
  onStatusChange: (id: string, connected: boolean) => void;
  quickCmdRef: React.MutableRefObject<((cmd: string) => void) | null>;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const termRef = useRef<XTerm | null>(null);
  const fitRef = useRef<FitAddon | null>(null);
  const activeRef = useRef(active);
  activeRef.current = active;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    let disposed = false;
    let resizeTimer: number | null = null;
    let ws: WebSocket | null = null;

    const isCompact = typeof window !== "undefined" && window.innerWidth < 480;
    const term = new XTerm({
      cursorBlink: true,
      fontFamily:
        '"JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace',
      fontSize: isCompact ? 11 : 13,
      lineHeight: isCompact ? 1.25 : 1.35,
      theme: {
        background: "#07090f",
        foreground: "#e4e4e7",
        cursor: "#38bdf8",
        selectionBackground: "rgba(56, 189, 248, 0.28)",
      },
    });
    const fitAddon = new FitAddon();
    term.loadAddon(fitAddon);
    term.open(el);
    safeFit(fitAddon, el);
    termRef.current = term;
    fitRef.current = fitAddon;

    if (document.fonts && document.fonts.ready) {
      void document.fonts.ready.then(() => {
        if (disposed) return;
        safeFit(fitAddon, el);
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        }
      });
    }

    const disp = term.onData((data) => {
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(data);
    });

    const ro = new ResizeObserver(() => {
      if (resizeTimer) window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(() => {
        if (disposed) return;
        safeFit(fitAddon, el);
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        }
      }, 100);
    });
    ro.observe(el);

    void (async () => {
      try {
        const ticket = await requestWsTicket("terminal");
        if (disposed) return;
        const params = new URLSearchParams({ ticket });
        if (session.profileId) params.set("profile_id", session.profileId);
        ws = new WebSocket(buildWsUrl(`/ws/terminal?${params.toString()}`));
        wsRef.current = ws;

        ws.onopen = () => {
          if (disposed || !ws) return;
          onStatusChange(session.id, true);
          safeFit(fitAddon, el);
          ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
          if (activeRef.current) term.focus();
        };
        ws.onmessage = (ev) => {
          if (disposed) return;
          term.write(typeof ev.data === "string" ? ev.data : "");
        };
        ws.onclose = () => {
          if (disposed) return;
          onStatusChange(session.id, false);
          term.writeln("\r\n\x1b[33m[Sessione terminale chiusa]\x1b[0m");
        };
        ws.onerror = () => {
          if (!disposed) onStatusChange(session.id, false);
        };
      } catch (err) {
        if (!disposed) {
          onStatusChange(session.id, false);
          const msg = err instanceof Error ? err.message : "Errore ticket WS";
          term.writeln(`\r\n\x1b[31m[Errore connessione terminale: ${msg}]\x1b[0m`);
        }
      }
    })();

    return () => {
      disposed = true;
      if (resizeTimer) window.clearTimeout(resizeTimer);
      ro.disconnect();
      disp.dispose();
      ws?.close();
      term.dispose();
      wsRef.current = null;
      termRef.current = null;
      fitRef.current = null;
      quickCmdRef.current = null;
    };
  }, [session.id, session.profileId, session.reconnectNonce, onStatusChange, quickCmdRef]);

  useEffect(() => {
    if (active) {
      window.requestAnimationFrame(() => {
        safeFit(fitRef.current, containerRef.current);
        const term = termRef.current;
        const ws = wsRef.current;
        if (term && ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "resize", cols: term.cols, rows: term.rows }));
        }
        term?.focus();
      });
      quickCmdRef.current = (cmd: string) => {
        if (cmd === "__CLEAR__") {
          termRef.current?.clear();
          return;
        }
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(cmd);
          termRef.current?.focus();
        }
      };
    }
  }, [active, quickCmdRef]);

  return (
    <div
      className={`h-[calc(100dvh-420px)] sm:h-[520px] lg:h-[calc(100vh-290px)] min-h-[210px] max-h-[760px] w-full p-2 sm:p-3 bg-[#07090f] ${active ? "block" : "hidden"}`}
    >
      <div ref={containerRef} className="h-full w-full overflow-hidden" />
    </div>
  );
}

export function TerminalPage({
  onToast,
  visible = true,
}: {
  onToast: (msg: string) => void;
  visible?: boolean;
}) {
  const [profiles, setProfiles] = useState<SshProfile[]>([]);
  const [selectedProfile, setSelectedProfile] = useState("");
  const [sessions, setSessions] = useState<TermSession[]>([
    { id: "tab-1", label: "Sessione 1", profileId: "", reconnectNonce: 0 },
  ]);
  const [activeId, setActiveId] = useState("tab-1");
  const [statusMap, setStatusMap] = useState<Record<string, boolean>>({});
  const [modalOpen, setModalOpen] = useState(false);
  const [deleteTargetId, setDeleteTargetId] = useState<string | null>(null);

  const [pName, setPName] = useState("");
  const [pHost, setPHost] = useState("");
  const [pPort, setPPort] = useState("22");
  const [pUser, setPUser] = useState("ubuntu");
  const [pAuth, setPAuth] = useState<"key_path" | "private_key" | "password">("key_path");
  const [pSecret, setPSecret] = useState("");
  const [pPassphrase, setPPassphrase] = useState("");
  const [pKnownHosts, setPKnownHosts] = useState<"tofu" | "strict">("tofu");
  const [testingSsh, setTestingSsh] = useState(false);

  const quickCmdRef = useRef<((cmd: string) => void) | null>(null);

  const handleStatusChange = useRef((id: string, ok: boolean) => {
    setStatusMap((prev) => ({ ...prev, [id]: ok }));
  }).current;

  async function loadProfiles(preferredId?: string) {
    try {
      const res = await apiFetch<{ profiles: SshProfile[] }>("/api/ssh/profiles");
      setProfiles(res.profiles);
      setSelectedProfile((cur) => {
        if (preferredId !== undefined) return preferredId;
        if (cur && res.profiles.some((p) => p.id === cur)) return cur;
        return res.profiles.length > 0 ? res.profiles[0].id : "";
      });
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore caricamento profili SSH");
    }
  }

  useEffect(() => {
    void loadProfiles();
  }, []);

  useEffect(() => {
    if (!modalOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setModalOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [modalOpen]);

  function addSession() {
    const idx = sessions.length + 1;
    const id = `tab-${Date.now()}`;
    const prof = profiles.find((p) => p.id === selectedProfile);
    setSessions((prev) => [
      ...prev,
      {
        id,
        label: prof ? `${prof.username}@${prof.host}` : `Sessione ${idx}`,
        profileId: selectedProfile,
        reconnectNonce: 0,
      },
    ]);
    setActiveId(id);
  }

  function closeSession(id: string) {
    if (sessions.length <= 1) return;
    const next = sessions.filter((s) => s.id !== id);
    setSessions(next);
    setStatusMap((prev) => {
      const copy = { ...prev };
      delete copy[id];
      return copy;
    });
    if (activeId === id) setActiveId(next[0].id);
  }

  function reconnectActive() {
    setSessions((prev) =>
      prev.map((s) =>
        s.id === activeId ? { ...s, reconnectNonce: s.reconnectNonce + 1 } : s
      )
    );
  }

  async function createProfile(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res = await apiFetch<{ profile: SshProfile }>("/api/ssh/profiles", {
        method: "POST",
        body: JSON.stringify({
          name: pName,
          host: pHost,
          port: Number(pPort) || 22,
          username: pUser,
          auth_type: pAuth,
          secret: pSecret,
          passphrase: pPassphrase,
          known_hosts_policy: pKnownHosts,
        }),
      });
      onToast(`Profilo SSH '${res.profile.name}' salvato`);
      setModalOpen(false);
      setPName("");
      setPHost("");
      setPSecret("");
      setPPassphrase("");
      await loadProfiles(res.profile.id);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Errore salvataggio profilo SSH");
    }
  }

  async function confirmDeleteProfile(stepUpToken?: string) {
    if (!deleteTargetId) return;
    await apiFetch(`/api/ssh/profiles/${encodeURIComponent(deleteTargetId)}`, {
      method: "DELETE",
      stepUpToken,
    });
    onToast("Profilo SSH rimosso");
    setDeleteTargetId(null);
    await loadProfiles("");
  }

  async function testSelectedSsh() {
    if (!selectedProfile || testingSsh) return;
    setTestingSsh(true);
    try {
      const res = await apiFetch<{ ok: boolean; output: string }>(
        `/api/ssh/profiles/${encodeURIComponent(selectedProfile)}/test`,
        { method: "POST" }
      );
      onToast(`SSH OK: ${res.output}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Test SSH fallito");
    } finally {
      setTestingSsh(false);
    }
  }

  const activeConnected = Boolean(statusMap[activeId]);
  const selectedObj = profiles.find((p) => p.id === selectedProfile);

  return (
    <div className="space-y-3 sm:space-y-4 min-w-0">
      {/* SSH Profile & Quick Commands Bar */}
      <div className="glass-panel rounded-[22px] p-3 sm:p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-2.5 sm:gap-3 min-w-0">
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2 text-xs min-w-0 w-full lg:w-auto">
          <div className="flex items-center gap-2 px-3 py-2 sm:py-1.5 rounded-full glass-inner w-full sm:w-auto min-w-0 max-w-full min-h-[44px] sm:min-h-0">
            <Server className="w-3.5 h-3.5 text-sky-400 shrink-0" />
            <select
              aria-label="Profilo SSH"
              value={selectedProfile}
              onChange={(e) => setSelectedProfile(e.target.value)}
              className="bg-transparent text-xs text-zinc-100 focus:outline-none w-full min-w-0 max-w-full truncate min-h-[36px] sm:min-h-0"
            >
              <option value="" className="bg-zinc-900">
                Shell Locale / Preview
              </option>
              {profiles.map((p) => (
                <option key={p.id} value={p.id} className="bg-zinc-900">
                  {p.name} ({p.username}@{p.host})
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              data-testid="new-terminal-session-btn"
              onClick={addSession}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 sm:py-1.5 rounded-full glass-cta font-medium min-h-[38px] sm:min-h-0"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Nuova Sessione</span>
            </button>
            <button
              type="button"
              onClick={() => setModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[38px] sm:min-h-0"
            >
              <span>+ Profilo</span>
            </button>
            {selectedObj && (
              <button
                type="button"
                disabled={testingSsh}
                onClick={() => void testSelectedSsh()}
                className="inline-flex items-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill disabled:opacity-50 min-h-[38px] sm:min-h-0"
              >
                <span>{testingSsh ? "Test..." : "Testa SSH"}</span>
              </button>
            )}
            {selectedObj && selectedObj.source !== "env" && (
              <button
                type="button"
                aria-label="Elimina profilo SSH selezionato"
                onClick={() => setDeleteTargetId(selectedObj.id)}
                className="w-9 h-9 sm:w-auto sm:h-auto sm:p-1.5 rounded-full glass-pill text-zinc-400 hover:text-rose-300 flex items-center justify-center"
                title="Elimina profilo selezionato"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs shrink-0">
          <button
            type="button"
            onClick={() => quickCmdRef.current?.("__CLEAR__")}
            className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[38px] sm:min-h-0"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>Pulisci</span>
          </button>
          <button
            type="button"
            onClick={reconnectActive}
            className="flex-1 sm:flex-initial inline-flex items-center justify-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-full glass-pill min-h-[38px] sm:min-h-0"
          >
            <RotateCw className="w-3.5 h-3.5" />
            <span>Riconnetti</span>
          </button>
        </div>
      </div>

      {/* Quick Command Pills (Single-row scroll on mobile) */}
      <div className="tablist-scroll pb-0.5">
        {QUICK_COMMANDS.map((q) => (
          <button
            key={q.label}
            type="button"
            onClick={() => quickCmdRef.current?.(q.cmd)}
            className="shrink-0 px-3.5 py-2 sm:py-1 rounded-full glass-pill text-xs font-mono text-zinc-300 min-h-[44px] sm:min-h-0"
          >
            {q.label}
          </button>
        ))}
      </div>

      {/* Multi-Tab Frosted Glass Terminal Window */}
      <div className="glass-panel rounded-[22px] sm:rounded-[24px] overflow-hidden min-w-0">
        <div className="px-3 sm:px-4 py-2 sm:py-2.5 border-b border-white/10 bg-white/[0.03] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 sm:gap-3 overflow-x-auto max-w-full min-w-0">
            <div className="hidden sm:flex items-center gap-1.5 shrink-0">
              <span className="w-3 h-3 rounded-full bg-rose-400/80" />
              <span className="w-3 h-3 rounded-full bg-amber-400/80" />
              <span className="w-3 h-3 rounded-full bg-emerald-400/80" />
            </div>
            <div className="flex items-center gap-1.5" role="tablist" aria-label="Sessioni terminale">
              {sessions.map((s) => {
                const isAct = s.id === activeId;
                return (
                  <div
                    key={s.id}
                    className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border shrink-0 ${
                      isAct
                        ? "glass-nav-active text-white"
                        : "border-transparent text-zinc-400 hover:text-zinc-200"
                    }`}
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={isAct}
                      onClick={() => setActiveId(s.id)}
                      className="inline-flex items-center gap-1.5"
                    >
                      <TerminalIcon className="w-3 h-3 text-sky-400" />
                      <span>{s.label}</span>
                    </button>
                    {sessions.length > 1 && (
                      <button
                        type="button"
                        aria-label={`Chiudi ${s.label}`}
                        onClick={() => closeSession(s.id)}
                        className="text-zinc-400 hover:text-white"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <span
            data-testid="terminal-status"
            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] sm:text-xs font-mono shrink-0 ${
              activeConnected
                ? "bg-emerald-500/15 text-emerald-300"
                : "bg-zinc-500/20 text-zinc-400"
            }`}
          >
            <span
              className={`w-1.5 h-1.5 rounded-full ${
                activeConnected ? "bg-emerald-400" : "bg-zinc-400"
              }`}
            />
            {activeConnected ? "Connesso" : "Disconnesso"}
          </span>
        </div>

        {sessions.map((s) => (
          <TerminalPane
            key={s.id}
            session={s}
            active={visible && s.id === activeId}
            onStatusChange={handleStatusChange}
            quickCmdRef={quickCmdRef}
          />
        ))}

        {/* Touch Shortcut Keys Bar (mobile only — essential for SSH on phones) */}
        <div
          className="md:hidden px-2 py-2 border-t border-white/10 bg-black/40 grid grid-cols-6 gap-1.5 text-[11px] font-mono"
          role="group"
          aria-label="Tasti rapidi terminale touch"
        >
          {[
            { label: "Ctrl+C", seq: "\x03" },
            { label: "Tab", seq: "\t" },
            { label: "Esc", seq: "\x1b" },
            { label: "↑", seq: "\x1b[A" },
            { label: "↓", seq: "\x1b[B" },
            { label: "↵", seq: "\r" },
          ].map((k) => (
            <button
              key={k.label}
              type="button"
              onClick={() => quickCmdRef.current?.(k.seq)}
              className="py-2 rounded-xl glass-pill text-zinc-200 font-semibold min-h-[38px] active:bg-white/20"
            >
              {k.label}
            </button>
          ))}
        </div>
      </div>

      {/* Add SSH Profile Modal */}
      {modalOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Nuovo Profilo SSH"
        >
          <div className="fixed inset-0 bg-black/60 backdrop-blur-md" onClick={() => setModalOpen(false)} />
          <form onSubmit={createProfile} className="relative z-10 w-full max-w-md rounded-[26px] glass-modal p-5 sm:p-6 space-y-4 max-h-[90dvh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold">Nuovo Profilo SSH (cifrato a riposo)</h3>
              <button
                type="button"
                aria-label="Chiudi modale SSH"
                onClick={() => setModalOpen(false)}
                className="p-1.5 rounded-full glass-pill"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="space-y-3 text-xs">
              <input
                required
                placeholder="Nome profilo (es. Ubuntu Server LAN)"
                value={pName}
                onChange={(e) => setPName(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400/60"
              />
              <div className="grid grid-cols-3 gap-2">
                <input
                  required
                  placeholder="Host / IP"
                  value={pHost}
                  onChange={(e) => setPHost(e.target.value)}
                  className="col-span-2 px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
                <input
                  required
                  placeholder="Porta"
                  value={pPort}
                  onChange={(e) => setPPort(e.target.value)}
                  className="px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  required
                  placeholder="Username"
                  value={pUser}
                  onChange={(e) => setPUser(e.target.value)}
                  className="px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
                <select
                  aria-label="Metodo autenticazione SSH"
                  value={pAuth}
                  onChange={(e) => setPAuth(e.target.value as typeof pAuth)}
                  className="px-3 py-2.5 rounded-2xl glass-inner text-zinc-100 focus:outline-none"
                >
                  <option value="key_path" className="bg-zinc-900">Percorso chiave</option>
                  <option value="private_key" className="bg-zinc-900">Chiave privata PEM</option>
                  <option value="password" className="bg-zinc-900">Password</option>
                </select>
              </div>
              {pAuth === "password" ? (
                <input
                  type="password"
                  autoComplete="new-password"
                  placeholder="Password SSH"
                  value={pSecret}
                  onChange={(e) => setPSecret(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
              ) : (
                <textarea
                  rows={3}
                  placeholder={
                    pAuth === "key_path"
                      ? "/app/ssh/mi9_ed25519"
                      : "-----BEGIN OPENSSH PRIVATE KEY-----"
                  }
                  value={pSecret}
                  onChange={(e) => setPSecret(e.target.value)}
                  className="w-full px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
              )}
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="password"
                  autoComplete="new-password"
                  placeholder="Passphrase chiave (opzionale)"
                  value={pPassphrase}
                  onChange={(e) => setPPassphrase(e.target.value)}
                  className="px-3.5 py-2.5 rounded-2xl glass-inner text-zinc-100 font-mono focus:outline-none"
                />
                <select
                  aria-label="Politica known_hosts"
                  value={pKnownHosts}
                  onChange={(e) => setPKnownHosts(e.target.value as typeof pKnownHosts)}
                  className="px-3 py-2.5 rounded-2xl glass-inner text-zinc-100 focus:outline-none"
                >
                  <option value="tofu" className="bg-zinc-900">Host key: TOFU</option>
                  <option value="strict" className="bg-zinc-900">Host key: Strict</option>
                </select>
              </div>
            </div>
            <button type="submit" className="w-full py-2.5 rounded-full glass-cta text-xs font-medium">
              Salva Profilo SSH
            </button>
          </form>
        </div>
      )}

      <ConfirmModal
        open={Boolean(deleteTargetId)}
        title="Elimina Profilo SSH"
        message="Rimuovere definitivamente questo profilo SSH e le relative credenziali cifrate?"
        confirmLabel="Elimina profilo"
        requireStepUp
        stepUpAction="ssh_profile_delete"
        stepUpResource={deleteTargetId || "*"}
        onCancel={() => setDeleteTargetId(null)}
        onConfirm={confirmDeleteProfile}
      />
    </div>
  );
}
