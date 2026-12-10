"use client";

import { createClient, type User } from "@supabase/supabase-js";
import { useEffect, useState } from "react";
import { SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "./supabase-config";

export const supabase = SUPABASE_URL && SUPABASE_PUBLISHABLE_KEY
  ? createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, { auth: { flowType: "pkce" } })
  : null;

export interface AuthUser {
  id: string;
  login: string;
  avatarUrl?: string;
}

function toAuthUser(user: User | undefined): AuthUser | null {
  if (!user) return null;
  const meta = user.user_metadata as { user_name?: string; avatar_url?: string };
  return { id: user.id, login: meta.user_name || user.email || "GitHub 用户", avatarUrl: meta.avatar_url };
}

/** Current signed-in GitHub user; `ready` turns true once the stored session has been read. */
export function useAuthUser() {
  const [state, setState] = useState<{ ready: boolean; user: AuthUser | null }>({ ready: !supabase, user: null });
  useEffect(() => {
    if (!supabase) return;
    const { data } = supabase.auth.onAuthStateChange((_event, session) => setState({ ready: true, user: toAuthUser(session?.user) }));
    return () => data.subscription.unsubscribe();
  }, []);
  return state;
}

export function signInWithGitHub() {
  return supabase?.auth.signInWithOAuth({ provider: "github", options: { redirectTo: window.location.href } });
}

export function signOut() {
  return supabase?.auth.signOut();
}
