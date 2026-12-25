export interface Utterance {
  utterance_id: string;
  user: string;
  utterance_text: string;
  status: string;
  drive_file_link: string;
  is_recorded: boolean;
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
    this.name = "ApiError";
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export interface Me {
  speaker: string;
  is_admin: boolean;
}

export async function login(speaker: string, accessCode: string): Promise<Me> {
  const res = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ speaker, access_code: accessCode }),
  });
  return handle<Me>(res);
}

export async function logout(): Promise<void> {
  const res = await fetch("/api/logout", { method: "POST" });
  if (!res.ok) throw new ApiError(res.statusText, res.status);
}

/** The logged-in user, or null when not logged in (401). */
export async function fetchMe(): Promise<Me | null> {
  const res = await fetch("/api/me");
  if (res.status === 401) return null;
  return handle<Me>(res);
}

/** The logged-in speaker's utterances (empty when none are assigned). */
export async function fetchMyUtterances(): Promise<Utterance[]> {
  const res = await fetch("/api/me/utterances");
  return handle<Utterance[]>(res);
}

/** Saves a recording as the logged-in speaker (the server takes the name from the session). */
export async function uploadRecording(utteranceId: string, blob: Blob, filename: string): Promise<Utterance> {
  const form = new FormData();
  form.append("file", blob, filename);
  const res = await fetch(`/api/utterances/${encodeURIComponent(utteranceId)}/recording`, {
    method: "POST",
    body: form,
  });
  return handle<Utterance>(res);
}

/** Send the browser to the login page, returning here afterwards. */
export function redirectToLogin(): void {
  const here = window.location.pathname + window.location.search;
  window.location.replace(`/login?next=${encodeURIComponent(here)}`);
}

/** True for a 401: the session is missing, expired, or the access code changed. */
export function isAuthError(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401;
}
