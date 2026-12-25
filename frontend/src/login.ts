import "./style.css";
import { ApiError, fetchMe, login } from "./api";

const app = document.getElementById("app")!;

/**
 * Where to go after logging in: the `next` query parameter if it is a path on
 * this site, else the recorder. Anything else (full URLs, "//host" paths) is
 * ignored so the login page can't be used to redirect people off-site.
 */
function nextPath(): string {
  const next = new URLSearchParams(window.location.search).get("next");
  if (next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/\\")) {
    return next;
  }
  return "/";
}

function render() {
  app.innerHTML = `
    <div class="min-h-screen flex items-center justify-center px-4">
      <div class="w-full max-w-sm">
        <div class="text-center mb-8">
          <div class="mx-auto mb-4 h-12 w-12 rounded-2xl bg-accent-500 flex items-center justify-center shadow-lg shadow-accent-200">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2" class="h-6 w-6">
              <path stroke-linecap="round" stroke-linejoin="round" d="M12 18.75a6 6 0 006-6v-1.5m-6 7.5a6 6 0 01-6-6v-1.5m6 7.5v3.75m-3.75 0h7.5M12 15.75a3.75 3.75 0 01-3.75-3.75V4.5a3.75 3.75 0 117.5 0v7.5a3.75 3.75 0 01-3.75 3.75z" />
            </svg>
          </div>
          <h1 class="text-2xl font-semibold tracking-tight text-sand-50">Recording Studio</h1>
          <p class="mt-1.5 text-sm font-medium text-accent-400">Log in with your name and access code.</p>
        </div>
        <form id="login-form" novalidate class="bg-sand-100 rounded-2xl shadow-sm border border-sand-300 p-6">
          <label class="block text-sm font-medium text-ink-700 mb-2" for="speaker">Your name</label>
          <input id="speaker" name="username" type="text" required
            autocomplete="username" autocapitalize="none" spellcheck="false"
            class="w-full rounded-lg border border-sand-300 bg-sand-100 px-3 py-2.5 text-ink-900 shadow-sm focus:border-accent-400 focus:ring-2 focus:ring-accent-400/40 outline-none transition" />
          <p class="mt-1.5 text-xs text-ink-500">Exactly as the project admin gave it to you.</p>

          <label class="block text-sm font-medium text-ink-700 mt-4 mb-2" for="access-code">Access code</label>
          <div class="relative">
            <input id="access-code" name="password" type="password" required
              autocomplete="current-password" autocapitalize="none" autocorrect="off" spellcheck="false"
              class="w-full rounded-lg border border-sand-300 bg-sand-100 pl-3 pr-16 py-2.5 font-mono tracking-widest text-ink-900 shadow-sm focus:border-accent-400 focus:ring-2 focus:ring-accent-400/40 outline-none transition" />
            <button id="toggle-code" type="button" aria-controls="access-code" aria-pressed="false"
              class="absolute inset-y-0 right-0 px-3 text-xs font-medium text-ink-500 hover:text-ink-700">
              Show
            </button>
          </div>

          <p id="login-error" role="alert" class="mt-3 text-sm text-clay-600 hidden"></p>

          <button id="login-btn" type="submit"
            class="mt-5 w-full rounded-lg bg-accent-500 disabled:bg-sand-200 disabled:text-ink-500 text-ink-900 font-semibold py-2.5 shadow-sm transition hover:bg-accent-400 disabled:hover:bg-sand-200">
            Log in
          </button>
        </form>
      </div>
    </div>
  `;

  const form = document.getElementById("login-form") as HTMLFormElement;
  const speakerInput = document.getElementById("speaker") as HTMLInputElement;
  const codeInput = document.getElementById("access-code") as HTMLInputElement;
  const toggle = document.getElementById("toggle-code") as HTMLButtonElement;
  const errorEl = document.getElementById("login-error") as HTMLParagraphElement;
  const submitBtn = document.getElementById("login-btn") as HTMLButtonElement;

  const showError = (message: string | null) => {
    errorEl.textContent = message ?? "";
    errorEl.classList.toggle("hidden", !message);
  };

  toggle.addEventListener("click", () => {
    const show = codeInput.type === "password";
    codeInput.type = show ? "text" : "password";
    toggle.textContent = show ? "Hide" : "Show";
    toggle.setAttribute("aria-pressed", String(show));
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const speaker = speakerInput.value.trim();
    const code = codeInput.value.trim();
    if (!speaker || !code) {
      showError("Enter both your name and your access code.");
      (speaker ? codeInput : speakerInput).focus();
      return;
    }

    showError(null);
    submitBtn.disabled = true;
    submitBtn.textContent = "Logging in…";
    try {
      await login(speaker, code);
      window.location.replace(nextPath());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        showError("That name and access code don't match. Check both and try again.");
        codeInput.select();
      } else if (err instanceof ApiError && err.status === 429) {
        showError(err.message); // "Too many failed attempts. Try again in N minutes."
      } else {
        showError("Couldn't reach the server. Check your connection and try again.");
      }
      submitBtn.disabled = false;
      submitBtn.textContent = "Log in";
    }
  });

  speakerInput.focus();
}

async function boot() {
  // Already logged in (e.g. a bookmarked /login): skip the form.
  try {
    if (await fetchMe()) {
      window.location.replace(nextPath());
      return;
    }
  } catch {
    // Server problem: show the form anyway; submitting will report it.
  }
  render();
}

boot();
