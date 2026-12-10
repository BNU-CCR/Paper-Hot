"use client";

import { useCallback, useEffect, useState } from "react";
import type { Paper } from "../types/paper";

/**
 * Group edits layered over the AI output: method, topic tags and a shared note.
 * Edits are user data, so unlike the static paper snapshots they are loaded in
 * the browser at runtime. Rows are keyed by lowercased DOI, which survives a
 * rebuild of the backend database (paper ids do not).
 */

export interface EditUser {
  id: string;
  name: string;
  avatarUrl?: string;
}

/** A null value means "use the AI value". */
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

export interface EditsBackend {
  currentUser(): Promise<EditUser | null>;
  loadAll(): Promise<PaperEdit[]>;
  fetchOne(doi: string): Promise<PaperEdit | null>;
  save(doi: string, patch: EditPatch, user: EditUser): Promise<PaperEdit>;
}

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

// ── Local development backend (browser storage, fixed test user) ──

const LOCAL_KEY = "paper-hot-local-edits";

function readLocal(): Record<string, PaperEdit> {
  try {
    return JSON.parse(window.localStorage.getItem(LOCAL_KEY) || "{}") as Record<string, PaperEdit>;
  } catch {
    return {};
  }
}

const localBackend: EditsBackend = {
  async currentUser() {
    return { id: "local", name: "本地测试" };
  },
  async loadAll() {
    return Object.values(readLocal());
  },
  async fetchOne(doi) {
    return readLocal()[doi] ?? null;
  },
  async save(doi, patch, user) {
    const all = readLocal();
    const now = new Date().toISOString();
    const row: PaperEdit = all[doi] ?? { doi, method: null, method_by: null, method_at: null, tags: null, tags_by: null, tags_at: null, note: null, note_by: null, note_at: null };
    if ("method" in patch) Object.assign(row, { method: patch.method ?? null, method_by: user.name, method_at: now });
    if ("tags" in patch) Object.assign(row, { tags: patch.tags ?? null, tags_by: user.name, tags_at: now });
    if ("note" in patch) Object.assign(row, { note: patch.note ?? null, note_by: user.name, note_at: now });
    all[doi] = row;
    window.localStorage.setItem(LOCAL_KEY, JSON.stringify(all));
    return row;
  },
};

const backend: EditsBackend = localBackend;

// ── Hook ──

export type EditsStatus = "loading" | "ready" | "unavailable";
export type NoteSaveResult = { conflict: PaperEdit | null } | { saved: PaperEdit } | { failed: true };

export function usePaperEdits() {
  const [status, setStatus] = useState<EditsStatus>("loading");
  const [user, setUser] = useState<EditUser | null>(null);
  const [edits, setEdits] = useState<Record<string, PaperEdit>>({});
  const [saveFailed, setSaveFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    Promise.all([backend.currentUser(), backend.loadAll()])
      .then(([currentUser, rows]) => {
        if (!alive) return;
        setUser(currentUser);
        setEdits(Object.fromEntries(rows.map((row) => [row.doi, row])));
        setStatus("ready");
      })
      .catch(() => alive && setStatus("unavailable"));
    return () => { alive = false; };
  }, []);

  const store = useCallback((row: PaperEdit) => setEdits((current) => ({ ...current, [row.doi]: row })), []);

  const save = useCallback(async (doi: string, patch: EditPatch): Promise<PaperEdit | null> => {
    if (!user) return null;
    try {
      const row = await backend.save(doi, patch, user);
      store(row);
      setSaveFailed(false);
      return row;
    } catch {
      setSaveFailed(true);
      return null;
    }
  }, [user, store]);

  /** Saves a note unless someone else saved it after `baseAt`; `force` overwrites anyway. */
  const saveNote = useCallback(async (doi: string, note: string, baseAt: string | null, force = false): Promise<NoteSaveResult> => {
    if (!force) {
      try {
        const latest = await backend.fetchOne(doi);
        if ((latest?.note_at ?? null) !== baseAt) {
          if (latest) store(latest);
          return { conflict: latest };
        }
      } catch {
        setSaveFailed(true);
        return { failed: true };
      }
    }
    const row = await save(doi, { note: note.trim() ? note : null });
    return row ? { saved: row } : { failed: true };
  }, [save, store]);

  return { status, user, edits, canEdit: status === "ready" && user !== null, saveFailed, save, saveNote };
}
