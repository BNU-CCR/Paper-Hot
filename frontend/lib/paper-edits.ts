"use client";

import { useCallback, useEffect, useState } from "react";
import type { Paper } from "../types/paper";
import { supabase, useAuthUser } from "./supabase";

/**
 * Group edits layered over the AI output: method, topic tags and a shared note,
 * stored in Supabase (see supabase/schema.sql). Edits are user data, so unlike
 * the static paper snapshots they are loaded in the browser at runtime. Rows are
 * keyed by lowercased DOI, which survives a rebuild of the backend database
 * (paper ids do not).
 */

/** A null value means "use the AI value". *_by / *_at are stamped by the database. */
export interface PaperEdit {
  doi: string;
  method: string | null;
  method_by: string | null;
  method_at: string | null;
  tags: string[] | null;
  tags_by: string | null;
  tags_at: string | null;
  note: string | null;
  note_by: string | null;
  note_at: string | null;
}

export type EditPatch = Partial<Pick<PaperEdit, "method" | "tags" | "note">>;

/** A paper as displayed: AI values with group edits applied. */
export type EditedPaper = Paper & { note?: string; source: Paper; edit?: PaperEdit };

export function paperKey(paper: Paper): string {
  return (paper.doi || "").toLowerCase();
}

export function applyEdit(paper: Paper, edit: PaperEdit | undefined): EditedPaper {
  return {
    ...paper,
    method: edit?.method ?? paper.method,
    tags: edit?.tags ?? paper.tags,
    note: edit?.note || undefined,
    source: paper,
    edit,
  };
}

const PAGE_SIZE = 1000;

async function loadAll(): Promise<PaperEdit[]> {
  const rows: PaperEdit[] = [];
  for (let from = 0; supabase; from += PAGE_SIZE) {
    const { data, error } = await supabase.from("paper_edits").select("*").order("doi").range(from, from + PAGE_SIZE - 1);
    if (error) throw error;
    rows.push(...(data as PaperEdit[]));
    if (data.length < PAGE_SIZE) break;
  }
  return rows;
}

/**
 * - visitor: not signed in (or Supabase not configured); edits are not readable.
 * - outsider: signed in, but not in the BNU-CCR member list.
 * - member: can read and edit.
 * - unavailable: the database did not answer (e.g. a paused free project).
 */
export type EditsStatus = "loading" | "visitor" | "outsider" | "member" | "unavailable";
export type NoteSaveResult = { conflict: PaperEdit | null } | { saved: PaperEdit } | { failed: true };

export function usePaperEdits() {
  const { ready, user } = useAuthUser();
  const userId = user?.id;
  const [status, setStatus] = useState<EditsStatus>("loading");
  const [edits, setEdits] = useState<Record<string, PaperEdit>>({});
  const [saveFailed, setSaveFailed] = useState(false);

  useEffect(() => {
    if (!ready) return;
    setEdits({});
    if (!supabase || !userId) { setStatus("visitor"); return; }
    let alive = true;
    setStatus("loading");
    (async () => {
      const { data: isMember, error } = await supabase.rpc("is_member");
      if (error) throw error;
      if (!alive) return;
      if (!isMember) { setStatus("outsider"); return; }
      const rows = await loadAll();
      if (!alive) return;
      setEdits(Object.fromEntries(rows.map((row) => [row.doi, row])));
      setStatus("member");
    })().catch(() => alive && setStatus("unavailable"));
    return () => { alive = false; };
  }, [ready, userId]);

  const store = useCallback((row: PaperEdit) => setEdits((current) => ({ ...current, [row.doi]: row })), []);

  const save = useCallback(async (doi: string, patch: EditPatch): Promise<PaperEdit | null> => {
    if (!supabase) return null;
    const { data, error } = await supabase.from("paper_edits").upsert({ doi, ...patch }, { onConflict: "doi" }).select().single();
    if (error) {
      setSaveFailed(true);
      return null;
    }
    store(data as PaperEdit);
    setSaveFailed(false);
    return data as PaperEdit;
  }, [store]);

  /** Saves a note unless someone else saved it after `baseAt`; `force` overwrites anyway. */
  const saveNote = useCallback(async (doi: string, note: string, baseAt: string | null, force = false): Promise<NoteSaveResult> => {
    if (!supabase) return { failed: true };
    if (!force) {
      const { data, error } = await supabase.from("paper_edits").select("*").eq("doi", doi).maybeSingle();
      if (error) {
        setSaveFailed(true);
        return { failed: true };
      }
      const latest = data as PaperEdit | null;
      if ((latest?.note_at ?? null) !== baseAt) {
        if (latest) store(latest);
        return { conflict: latest };
      }
    }
    const row = await save(doi, { note: note.trim() ? note : null });
    return row ? { saved: row } : { failed: true };
  }, [save, store]);

  return { status, edits, canEdit: status === "member", saveFailed, save, saveNote };
}
