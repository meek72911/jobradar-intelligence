import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let _sb: SupabaseClient | null = null;

/** Lazy client — throws only when actually used, never at build/prerender import time. */
export function supabase(): SupabaseClient {
  if (_sb) return _sb;
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key) throw new Error("Supabase env missing: set NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY");
  _sb = createClient(url, key);
  return _sb;
}

export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** True when the dashboard is pointed at a real Supabase project. */
export function hasSupabaseEnv(): boolean {
  return Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY);
}

/**
 * Authenticated API call. Uses the Supabase session JWT; falls back to the
 * local dev identity (localStorage.user_id -> Bearer dev:<id>) when no session
 * exists — matching the API's dev-bypass. Never sends a request without auth.
 */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) headers.set("Content-Type", "application/json");
  let token: string | null = null;
  try {
    const { data } = await supabase().auth.getSession();
    token = data.session?.access_token ?? null;
  } catch {
    token = null; // no Supabase env (local backend-only dev)
  }
  if (!token && typeof window !== "undefined") {
    const uid = window.localStorage.getItem("user_id");
    if (uid) token = `dev:${uid}`;
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return fetch(`${API}${path}`, { ...init, headers });
}

/** Current bearer token (session JWT or dev fallback), or null. */
export async function authToken(): Promise<string | null> {
  try {
    const { data } = await supabase().auth.getSession();
    if (data.session?.access_token) return data.session.access_token;
  } catch {
    /* no Supabase env */
  }
  if (typeof window !== "undefined") {
    const uid = window.localStorage.getItem("user_id");
    if (uid) return `dev:${uid}`;
  }
  return null;
}
/** Current user id: session first, dev fallback second. Null = must sign in. */
export async function currentUserId(): Promise<string | null> {
  try {
    const { data } = await supabase().auth.getSession();
    const id = data.session?.user?.id;
    if (id) return id;
  } catch {
    /* no Supabase env */
  }
  if (typeof window !== "undefined") return window.localStorage.getItem("user_id");
  return null;
}
