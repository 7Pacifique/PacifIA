/*
 * Logique front-end de PacifIA.
 * Communique avec le backend Python via window.pywebview.api (expose() de
 * pywebview) : chaque fonction Python exposee est appelee comme une
 * promesse JS (pywebview.api.nom_fonction(args)).
 *
 * Le statut et le journal sont mis a jour par polling (setInterval), car
 * pywebview ne pousse pas d'evenements natifs du Python vers le JS : c'est
 * le JS qui interroge regulierement get_status()/get_log_updates().
 *
 * Ecrans : login -> home -> history. L'accueil reste concentre sur la voix
 * et la saisie ; le journal complet est visible uniquement dans l'historique.
 */

const POLL_INTERVAL_MS = 500;

// Index de la prochaine entree non encore lue depuis le serveur.
let logRenderedCount = 0;
let commandErrorMessage = "";

function showScreen(name) {
  for (const id of ["screen-login", "screen-home", "screen-history", "screen-widget"]) {
    document.getElementById(id).classList.add("hidden");
  }
  document.getElementById(`screen-${name}`).classList.remove("hidden");
}

function setLoginStatus(message, kind) {
  const el = document.getElementById("login-status");
  el.textContent = message;
  el.className = "login-status" + (kind ? ` ${kind}` : "");
}

function waitForApi() {
  return new Promise((resolve) => {
    if (window.pywebview && window.pywebview.api) {
      resolve();
      return;
    }
    window.addEventListener("pywebviewready", () => resolve());
  });
}

async function attemptFaceLogin() {
  setLoginStatus("Reconnaissance en cours...", "");
  try {
    const result = await window.pywebview.api.try_face_login();
    if (result.success) {
      setLoginStatus("Authentifie.", "success");
      setTimeout(onLoginSuccess, 400);
    } else if (result.no_face_registered) {
      document.getElementById("register-section").classList.remove("hidden");
      setLoginStatus("Aucun visage enregistre pour l'instant.", "");
    } else {
      setLoginStatus(result.message || "Visage non reconnu.", "error");
    }
  } catch (err) {
    setLoginStatus("Erreur lors de la reconnaissance faciale.", "error");
  }
}

async function attemptPasswordLogin() {
  const password = document.getElementById("input-password").value;
  if (!password) {
    setLoginStatus("Entrez un mot de passe.", "error");
    return;
  }
  setLoginStatus("Verification...", "");
  try {
    const result = await window.pywebview.api.try_password_login(password);
    if (result.success) {
      setLoginStatus("Authentifie.", "success");
      setTimeout(onLoginSuccess, 300);
    } else {
      setLoginStatus(result.message || "Mot de passe incorrect.", "error");
    }
  } catch (err) {
    setLoginStatus("Erreur lors de la verification.", "error");
  }
}

async function registerFace() {
  const name = document.getElementById("input-register-name").value.trim();
  if (!name) {
    setLoginStatus("Entrez votre nom.", "error");
    return;
  }
  setLoginStatus("Enregistrement du visage...", "");
  try {
    const result = await window.pywebview.api.register_face(name);
    setLoginStatus(result.message, result.success ? "success" : "error");
    if (result.success) {
      setTimeout(onLoginSuccess, 500);
    }
  } catch (err) {
    setLoginStatus("Erreur lors de l'enregistrement.", "error");
  }
}

function onLoginSuccess() {
  showScreen("home");
  startPolling();
}

function appendLogEntry(entry, container = document.getElementById("log-container")) {
  if (!container) return;
  const placeholder = container.querySelector(".log-empty");
  if (placeholder) placeholder.remove();

  const div = document.createElement("div");
  div.className = `log-entry ${entry.role}`;
  div.textContent = entry.text;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return div;
}

function renderHistoryScreen(allEntries) {
  const container = document.getElementById("log-container");
  container.innerHTML = "";
  if (allEntries.length === 0) {
    const empty = document.createElement("div");
    empty.className = "log-empty";
    empty.textContent = "Aucun echange pour le moment.";
    container.appendChild(empty);
    return;
  }
  for (const entry of allEntries) {
    appendLogEntry(entry);
  }
}

function applyStatus(status) {
  const haloHome = document.getElementById("halo-home");
  const haloWidget = document.getElementById("halo-widget");
  const waveform = document.getElementById("waveform");
  const label = document.getElementById("status-label");
  const sublabel = document.getElementById("status-sublabel");

  const labels = {
    idle: "En veille",
    listening: "À l'écoute",
    thinking: "Réflexion…",
    speaking: "Fia parle…",
    error: "Micro indisponible",
  };
  const sublabels = {
    idle: "Micro en veille · dites « Fia »",
    listening: "Dites votre demande",
    thinking: "Je prépare une réponse",
    speaking: "Réponse vocale en cours",
    error: "Vérifiez le micro et relancez PacifIA",
  };

  const isActive = status !== "idle" && status !== "error";
  const waveformActive = ["listening", "thinking", "speaking"].includes(status);
  const isFast = status === "listening" || status === "speaking";

  for (const halo of [haloHome, haloWidget]) {
    if (!halo) continue;
    halo.classList.toggle("active", isActive);
    halo.classList.toggle("fast", isFast);
    for (const state of ["listening", "thinking", "speaking"]) {
      halo.classList.toggle(state, status === state);
    }
  }
  if (label) {
    for (const state of ["standby", "listening", "thinking", "speaking", "error"]) {
      label.classList.toggle(state, status === (state === "standby" ? "idle" : state));
    }
  }
  if (haloWidget) {
    haloWidget.setAttribute("aria-label", `Fia, ${labels[status] || status}`);
  }
  if (waveform) {
    waveform.classList.toggle("active", waveformActive);
    for (const state of ["listening", "thinking", "speaking"]) {
      waveform.classList.toggle(state, status === state);
    }
  }
  if (label) {
    label.textContent = commandErrorMessage || labels[status] || status;
    label.classList.toggle("error", Boolean(commandErrorMessage) || status === "error");
  }
  if (sublabel) {
    sublabel.textContent = commandErrorMessage
      ? "Vérifiez la connexion et réessayez"
      : sublabels[status] || "Dites « Fia » pour parler";
  }
}

function bindOrbParallax(screenId, orbId) {
  const screen = document.getElementById(screenId);
  const orb = document.getElementById(orbId);
  if (!screen || !orb) return;

  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  screen.addEventListener("pointermove", (event) => {
    if (reducedMotion.matches || event.pointerType === "touch") return;

    const bounds = orb.getBoundingClientRect();
    const horizontal = (event.clientX - (bounds.left + bounds.width / 2)) / bounds.width;
    const vertical = (event.clientY - (bounds.top + bounds.height / 2)) / bounds.height;
    const clamp = (value) => Math.max(-1, Math.min(1, value));

    orb.style.setProperty("--tilt-x", `${(clamp(horizontal) * 9).toFixed(1)}deg`);
    orb.style.setProperty("--tilt-y", `${(clamp(vertical) * -9).toFixed(1)}deg`);
  });

  screen.addEventListener("pointerleave", () => {
    orb.style.setProperty("--tilt-x", "0deg");
    orb.style.setProperty("--tilt-y", "0deg");
  });
}

async function pollLoop() {
  try {
    const status = await window.pywebview.api.get_status();
    applyStatus(status);

    const requestedSinceIndex = logRenderedCount;
    const newEntries = await window.pywebview.api.get_log_updates(requestedSinceIndex);
    if (requestedSinceIndex !== logRenderedCount) return;
    if (newEntries.length > 0) {
      logRenderedCount += newEntries.length;

      const historyVisible = !document.getElementById("screen-history").classList.contains("hidden");
      if (historyVisible) {
        for (const entry of newEntries) {
          appendLogEntry(entry);
        }
      }
    }
  } catch (err) {
    // L'API peut etre momentanement indisponible pendant un redemarrage ;
    // on ignore silencieusement et on reessaie au prochain intervalle.
  }
}

function startPolling() {
  pollLoop();
  setInterval(pollLoop, POLL_INTERVAL_MS);
}

async function sendTypedCommand() {
  const input = document.getElementById("input-command");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  commandErrorMessage = "";
  try {
    await window.pywebview.api.submit_text_command(text);
  } catch (err) {
    commandErrorMessage = "Commande non envoyée";
    const label = document.getElementById("status-label");
    label.textContent = commandErrorMessage;
    label.classList.add("error");
    console.error("Erreur lors de l'envoi de la commande.", err);
  }
}

async function openHistory() {
  showScreen("history");
  try {
    const allEntries = await window.pywebview.api.get_log_updates(0);
    renderHistoryScreen(allEntries);
    logRenderedCount = allEntries.length;
  } catch (err) {
    // ignore : le prochain pollLoop reessaiera
  }
}

document.addEventListener("DOMContentLoaded", () => {
  waitForApi().then(() => {
    showScreen("login");
  });

  document.getElementById("btn-face-login").addEventListener("click", attemptFaceLogin);
  document.getElementById("btn-password-login").addEventListener("click", attemptPasswordLogin);
  document.getElementById("btn-register-face").addEventListener("click", registerFace);

  document.getElementById("btn-send").addEventListener("click", sendTypedCommand);
  document.getElementById("input-command").addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendTypedCommand();
  });

  document.getElementById("btn-show-history").addEventListener("click", openHistory);
  document.getElementById("btn-back-home").addEventListener("click", () => showScreen("home"));

  document.getElementById("btn-expand").addEventListener("click", () => showScreen("home"));

  bindOrbParallax("screen-home", "halo-home");
  bindOrbParallax("screen-widget", "halo-widget");
});
