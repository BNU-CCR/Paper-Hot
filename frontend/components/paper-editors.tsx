"use client";

import { Check, ChevronDown, ChevronUp, PencilLine, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { METHOD_LABELS } from "../lib/methods";
import type { EditPatch, NoteSaveResult, PaperEdit } from "../lib/paper-edits";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover";
import { Textarea } from "./ui/textarea";

function editedAt(at: string | null): string {
  return at ? new Date(at).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
}

function EditedMeta({ by, at }: { by: string | null; at: string | null }) {
  return <span className="edit-meta">{by} 修改于 {editedAt(at)}</span>;
}

// ── Method ──

interface MethodEditorProps {
  method?: string;
  aiMethod?: string;
  edit?: PaperEdit;
  canEdit: boolean;
  onSave: (method: string | null) => void;
}

export function MethodEditor({ method, aiMethod, edit, canEdit, onSave }: MethodEditorProps) {
  const [open, setOpen] = useState(false);
  const edited = edit?.method != null;
  const label = method || "未分类";
  if (!canEdit) return <span className="tag method-tag" title="研究方法">{label}</span>;
  const choose = (value: string | null) => { setOpen(false); onSave(value); };
  return <Popover open={open} onOpenChange={setOpen}>
    <PopoverTrigger asChild>
      <button type="button" className="tag method-tag method-tag-button" title={edited ? `研究方法（${edit.method_by} 已修改）` : "研究方法"}>{label}{edited && <PencilLine size={11} aria-label="已修改" />}</button>
    </PopoverTrigger>
    <PopoverContent align="start" className="reading-menu w-60">
      {METHOD_LABELS.map((option) => <button type="button" role="menuitemradio" aria-checked={method === option} className="reading-option" key={option} onClick={() => choose(option)}>{option}{method === option && <Check size={14} aria-hidden="true" />}</button>)}
      {edited && <div className="edit-restore">
        <EditedMeta by={edit.method_by} at={edit.method_at} />
        <Button variant="ghost" size="sm" className="w-full" onClick={() => choose(null)}>恢复 AI 原值（{aiMethod || "未分类"}）</Button>
      </div>}
    </PopoverContent>
  </Popover>;
}

// ── 精读 ──

interface ReadingEditorProps {
  reading: boolean;
  aiReading: boolean;
  /** Position in the journal's 精读 list. */
  rank: number | null;
  count: number;
  edit?: PaperEdit;
  canEdit: boolean;
  /** Arrows and the number box work only in the full, unfiltered 精读 list. */
  canReorder: boolean;
  onSave: (patch: EditPatch) => void;
  onMove: (position: number, from?: HTMLElement) => void;
}

/** 精读 toggle plus the paper's position in the journal's 精读 list. Turning 精读 off drops the position. */
export function ReadingEditor({ reading, aiReading, rank, count, edit, canEdit, canReorder, onSave, onMove }: ReadingEditorProps) {
  const stored = rank ? String(rank) : "";
  const [draft, setDraft] = useState(stored);
  useEffect(() => { setDraft(stored); }, [stored]);
  if (!canEdit) return reading ? <span className="badge">精读{rank ? ` #${rank}` : ""}</span> : null;
  const edited = edit?.reading != null;
  const toggle = () => onSave({ reading: !reading === aiReading ? null : !reading, reading_rank: null });
  const commit = () => {
    const value = Number(draft);
    setDraft(stored);
    if (!rank || !draft.trim() || !Number.isInteger(value) || value < 1) return;
    const target = Math.min(value, count);
    if (target !== rank) onMove(target);
  };
  return <span className="reading-editor">
    <Button type="button" size="xs" variant={reading ? "default" : "outline"} aria-pressed={reading} onClick={toggle}
      title={edited ? `${edit.reading_by} 修改于 ${editedAt(edit.reading_at)}，AI 默认${aiReading ? "" : "不"}精读` : "精读"}>
      精读{edited && <PencilLine aria-label="已修改" />}
    </Button>
    {reading && rank && (canReorder ? <>
      <label className="rank-field">#<Input type="number" min={1} max={count} step={1} inputMode="numeric" className="rank-input" value={draft} onChange={(event) => setDraft(event.target.value)} onBlur={commit} onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); if (event.key === "Escape") setDraft(stored); }} aria-label="精读序号" /></label>
      <Button type="button" variant="ghost" size="icon-xs" aria-label="上移" disabled={rank <= 1} onClick={(event) => onMove(rank - 1, event.currentTarget)}><ChevronUp className="size-3.5" aria-hidden="true" /></Button>
      <Button type="button" variant="ghost" size="icon-xs" aria-label="下移" disabled={rank >= count} onClick={(event) => onMove(rank + 1, event.currentTarget)}><ChevronDown className="size-3.5" aria-hidden="true" /></Button>
    </> : <span className="rank-field">#{rank}</span>)}
  </span>;
}

// ── Topic tags ──

interface TagsEditorProps {
  tags: string[];
  edit?: PaperEdit;
  canEdit: boolean;
  onSave: (tags: string[] | null) => void;
}

export function TagsEditor({ tags, edit, canEdit, onSave }: TagsEditorProps) {
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState("");
  const edited = edit?.tags != null;
  if (!canEdit) return tags.length ? <div className="paper-tags">{tags.map((tag) => <span className="tag" key={tag}>{tag}</span>)}</div> : null;
  const commit = () => {
    const tag = draft.trim();
    setDraft("");
    setAdding(false);
    if (tag && !tags.includes(tag)) onSave([...tags, tag]);
  };
  return <div className="paper-tags">
    {tags.map((tag) => <span className="tag tag-editable" key={tag}>{tag}<button type="button" aria-label={`删除标签 ${tag}`} onClick={() => onSave(tags.filter((item) => item !== tag))}><X size={12} aria-hidden="true" /></button></span>)}
    {adding
      ? <Input autoFocus className="tag-input" value={draft} onChange={(event) => setDraft(event.target.value)} onBlur={commit} onKeyDown={(event) => { if (event.key === "Enter") commit(); if (event.key === "Escape") { setDraft(""); setAdding(false); } }} aria-label="新标签" />
      : <Button variant="ghost" size="xs" onClick={() => setAdding(true)}><Plus aria-hidden="true" />标签</Button>}
    {edited && <span className="edit-restore-inline"><EditedMeta by={edit.tags_by} at={edit.tags_at} /><Button variant="link" size="xs" onClick={() => onSave(null)}>恢复 AI 原值</Button></span>}
  </div>;
}

// ── Note ──

interface NoteEditorProps {
  doi: string;
  edit?: PaperEdit;
  canEdit: boolean;
  onSave: (doi: string, note: string, baseAt: string | null, force?: boolean) => Promise<NoteSaveResult>;
}

export function NoteEditor({ doi, edit, canEdit, onSave }: NoteEditorProps) {
  const saved = edit?.note ?? "";
  const [draft, setDraft] = useState(saved);
  const [conflict, setConflict] = useState<PaperEdit | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  // The note version this draft was started from; a save is refused if the stored note moved on.
  const baseAt = useRef<string | null>(edit?.note_at ?? null);
  const dirty = draft !== saved;

  // Follow the stored note (initial load, saves elsewhere) while the draft is untouched.
  const syncedTo = useRef(saved);
  useEffect(() => {
    if (conflict === undefined && draft === syncedTo.current) {
      setDraft(saved);
      baseAt.current = edit?.note_at ?? null;
    }
    syncedTo.current = saved;
    // Only stored-note changes should trigger a sync, not typing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [saved, edit?.note_at]);

  if (!canEdit) return saved ? <div className="paper-field"><span className="paper-field-label">笔记</span><p className="paper-note-text">{saved}</p></div> : null;

  const save = async (force = false) => {
    if (!force && !dirty) return;
    const result = await onSave(doi, draft, baseAt.current, force);
    if ("conflict" in result) { setConflict(result.conflict); return; }
    setFailed("failed" in result);
    if ("saved" in result) { baseAt.current = result.saved.note_at; setConflict(undefined); }
  };
  const loadLatest = () => {
    setDraft(conflict?.note ?? "");
    baseAt.current = conflict?.note_at ?? null;
    setConflict(undefined);
  };

  return <div className="paper-field paper-note">
    <span className="paper-field-label">笔记</span>
    <Textarea value={draft} onChange={(event) => setDraft(event.target.value)} onBlur={() => void save()} placeholder="写笔记…" aria-label="笔记" />
    {conflict !== undefined
      ? <div className="note-status note-conflict" role="alert">这条笔记已被{conflict?.note_by ? ` ${conflict.note_by} ` : "他人"}更新<Button variant="link" size="xs" onClick={loadLatest}>载入最新</Button><Button variant="link" size="xs" onClick={() => void save(true)}>覆盖保存</Button></div>
      : failed ? <div className="note-status note-conflict" role="alert">保存失败<Button variant="link" size="xs" onClick={() => void save(true)}>重试</Button></div>
      : edit?.note_at && !dirty ? <div className="note-status"><EditedMeta by={edit.note_by} at={edit.note_at} /></div>
      : null}
  </div>;
}
