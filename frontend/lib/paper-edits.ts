"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Paper } from "../types/paper";
import { supabase, useAuthUser } from "./supabase";

/**
 * Group edits layered over the AI output: method, topic tags, a shared note and 精读,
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
  reading: boolean | null;
  reading_rank: number | null;
  reading_by: string | null;
  reading_at: string | null;
}

export type EditPatch = Partial<Pick<PaperEdit, "method" | "tags" | "note" | "reading" | "reading_rank">>;

/** A paper as displayed: AI values with group edits applied. `rank` is its position in the journal's 精读 list, set by the journal page. */
export type EditedPaper = Paper & { note?: string; reading: boolean; aiReading: boolean; rank: number | null; source: Paper; edit?: PaperEdit };

export function paperKey(paper: Paper): string {
  return (paper.doi || "").toLowerCase();
}

/** `aiReading`: the paper is in the AI-selected list (papers.json), the default for 精读. */
export function applyEdit(paper: Paper, edit: PaperEdit | undefined, aiReading: boolean): EditedPaper {
  return {
    ...paper,
    method: edit?.method ?? paper.method,
    tags: edit?.tags ?? paper.tags,
    note: edit?.note || undefined,
    reading: edit?.reading ?? aiReading,
    aiReading,
    rank: null,
    source: paper,
    edit,
  };
}

function blankEdit(doi: string): PaperEdit {
  return { doi, method: null, method_by: null, method_at: null, tags: null, tags_by: null, tags_at: null, note: null, note_by: null, note_at: null, reading: null, reading_rank: null, reading_by: null, reading_at: null };
}

const PAGE_SIZE = 1000;

/** Connections to Supabase from some networks drop requests now and then; retry before giving up. */
async function withRetry<T>(task: () => Promise<T>, attempts = 3): Promise<T> {
  for (let attempt = 1; ; attempt += 1) {
    try {
      return await task();
    } catch (error) {
      if (attempt >= attempts) throw error;
      await new Promise((resolve) => setTimeout(resolve, attempt * 1000));
    }
  }
}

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
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!ready) return;
    setEdits({});
    const client = supabase;
    if (!client || !userId) { setStatus("visitor"); return; }
    let alive = true;
    setStatus("loading");
    withRetry(async () => {
      const { data: isMember, error } = await client.rpc("is_member");
      if (error) throw error;
      return isMember ? await loadAll() : null;
    }).then((rows) => {
      if (!alive) return;
      if (!rows) { setStatus("outsider"); return; }
      setEdits(Object.fromEntries(rows.map((row) => [row.doi, row])));
      setStatus("member");
    }).catch((error) => {
      console.error("读取组内修改失败", error);
      if (alive) setStatus("unavailable");
    });
    return () => { alive = false; };
  }, [ready, userId, attempt]);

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

  // Order numbers are applied locally at once, so the list reorders on click; the
  // writes run one after another so rapid moves reach the database in order.
  const rankWrites = useRef(Promise.resolve());
  const saveRanks = useCallback((rows: Array<{ doi: string; reading_rank: number }>) => {
    const client = supabase;
    if (!client || !rows.length) return;
    setEdits((current) => ({ ...current, ...Object.fromEntries(rows.map((row) => [row.doi, { ...(current[row.doi] ?? blankEdit(row.doi)), reading_rank: row.reading_rank }])) }));
    rankWrites.current = rankWrites.current.then(async () => {
      const { error } = await client.from("paper_edits").upsert(rows, { onConflict: "doi" });
      setSaveFailed(Boolean(error));
      // Reload on failure, so the list shows what is actually stored.
      if (error) setAttempt((current) => current + 1);
    });
  }, []);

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

  const retry = useCallback(() => setAttempt((current) => current + 1), []);

  return { status, edits, canEdit: status === "member", saveFailed, save, saveRanks, saveNote, retry };
}
