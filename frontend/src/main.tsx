import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { registerServiceWorker } from "./lib/pwa";
import "./index.css";

if (typeof window !== "undefined" && window.location.port !== "5173") {
  registerServiceWorker((applyUpdate) => {
    applyUpdate();
  });
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
