import { useEffect, useState } from "react";

interface BeforeInstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

let deferredPrompt: BeforeInstallPromptEvent | null = null;
const listeners = new Set<() => void>();

function notify() {
  listeners.forEach((cb) => cb());
}

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e as BeforeInstallPromptEvent;
    notify();
  });

  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    notify();
  });
}

export function isStandaloneMode(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia?.("(display-mode: standalone)").matches === true ||
    (window.navigator as { standalone?: boolean }).standalone === true
  );
}

export function isIosBrowser(): boolean {
  if (typeof navigator === "undefined") return false;
  const ua = navigator.userAgent || "";
  const isIos = /iPad|iPhone|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  return isIos && !isStandaloneMode();
}

export function usePwaInstall() {
  const [canInstall, setCanInstall] = useState(() => Boolean(deferredPrompt) && !isStandaloneMode());
  const [installed, setInstalled] = useState(() => isStandaloneMode());
  const [showIosHint] = useState(() => isIosBrowser());

  useEffect(() => {
    const sync = () => {
      setInstalled(isStandaloneMode());
      setCanInstall(Boolean(deferredPrompt) && !isStandaloneMode());
    };
    listeners.add(sync);
    sync();

    const mq = window.matchMedia?.("(display-mode: standalone)");
    mq?.addEventListener?.("change", sync);
    return () => {
      listeners.delete(sync);
      mq?.removeEventListener?.("change", sync);
    };
  }, []);

  async function install(): Promise<"accepted" | "dismissed" | "unavailable"> {
    if (!deferredPrompt) return "unavailable";
    const ev = deferredPrompt;
    deferredPrompt = null;
    notify();
    await ev.prompt();
    const { outcome } = await ev.userChoice;
    if (outcome === "accepted") setInstalled(true);
    return outcome;
  }

  return { canInstall, installed, showIosHint, install };
}

export function registerServiceWorker(onUpdateReady?: (apply: () => void) => void) {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return;
  if (!window.isSecureContext) return;

  window.addEventListener("load", () => {
    navigator.serviceWorker
      .register("/sw.js", { scope: "/", updateViaCache: "none" })
      .then((reg) => {
        const checkWaiting = () => {
          if (reg.waiting && navigator.serviceWorker.controller) {
            onUpdateReady?.(() => {
              reg.waiting?.postMessage({ type: "SKIP_WAITING" });
            });
          }
        };

        reg.addEventListener("updatefound", () => {
          const worker = reg.installing;
          if (!worker) return;
          worker.addEventListener("statechange", () => {
            if (worker.state === "installed") checkWaiting();
          });
        });

        checkWaiting();
        // Periodically check for new deployments while the app stays open
        window.setInterval(() => {
          if (!document.hidden) void reg.update();
        }, 30 * 60 * 1000);
      })
      .catch(() => {
        // Silently ignore registration errors on unsupported environments
      });

    let refreshing = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (refreshing) return;
      refreshing = true;
      window.location.reload();
    });
  });
}
