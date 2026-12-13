"use client";

import Link from "next/link";
import { ArrowLeft, ArrowUpDown, Check, Columns3, Download, ExternalLink, ListFilter } from "lucide-react";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import * as XLSX from "xlsx";
import { useStoredState } from "../hooks/use-stored-state";
import { METHOD_LABELS } from "../lib/methods";
import { applyEdit, paperKey, usePaperEdits, type EditedPaper, type EditPatch, type NoteSaveResult } from "../lib/paper-edits";
import type { Journal } from "../types/journal";
import type { Paper } from "../types/paper";
import { MethodEditor, NoteEditor, ReadingEditor, TagsEditor } from "./paper-editors";
import { Button } from "./ui/button";
import { Checkbox } from "./ui/checkbox";
import { Input } from "./ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";
import { Tabs, TabsList, TabsTrigger } from "./ui/tabs";

function asText(value: unknown): string { return Array.isArray(value) ? value.join(", ") : String(value || ""); }
function paperTime(paper: EditedPaper): number {
  const time = Date.parse(paper.published_date || "");
  return Number.isFinite(time) ? time : 0;
}
function titleKey(paper: EditedPaper): string { return (paper.title || "").replace(/^[^\p{L}\p{N}]+/u, ""); }

// ── Card fields ──
// Original title, DOI and source link are always shown; every other field can be toggled.

type FieldKey = "title_zh" | "authors" | "institutions" | "published_date" | "volume_issue" | "relevance" | "method" | "tags" | "summary" | "reason" | "abstract" | "abstract_zh" | "note";
type FieldVisibility = Record<FieldKey, boolean>;

const FIELDS: Array<{ key: FieldKey; label: string; visible: boolean }> = [
  { key: "title_zh", label: "中文标题", visible: true },
  { key: "authors", label: "作者", visible: true },
  { key: "institutions", label: "机构", visible: false },
  { key: "published_date", label: "发布日期", visible: true },
  { key: "volume_issue", label: "卷期", visible: false },
  { key: "relevance", label: "相关性", visible: false },
  { key: "method", label: "研究方法", visible: true },
  { key: "tags", label: "主题标签", visible: true },
  { key: "summary", label: "AI 总结", visible: true },
  { key: "reason", label: "推荐理由", visible: false },
  { key: "abstract", label: "原文摘要", visible: false },
  { key: "abstract_zh", label: "中文摘要", visible: false },
  { key: "note", label: "笔记", visible: true },
];
const DEFAULT_FIELDS = Object.fromEntries(FIELDS.map((field) => [field.key, field.visible])) as FieldVisibility;

function exportColumns(paper: EditedPaper, key: FieldKey): Record<string, string> {
  switch (key) {
    case "title_zh": return { "中文标题": paper.title_zh || "" };
    case "authors": return { "作者": asText(paper.authors) };
    case "institutions": return { "作者机构": asText(paper.institutions) };
    case "published_date": return { "发布日期": paper.published_date || "" };
    case "volume_issue": return { "卷": paper.volume || "", "期": paper.issue || "" };
    case "relevance": return { "相关性": paper.relevance || "" };
    case "method": return { "研究方法": paper.method || "" };
    case "tags": return { "主题标签": (paper.tags || []).join("；") };
    case "summary": return { "AI 总结": paper.summary || "" };
    case "reason": return { "推荐理由": paper.reason || "" };
    case "abstract": return { "原文摘要": paper.abstract || "" };
    case "abstract_zh": return { "中文摘要": paper.abstract_zh || "" };
    case "note": return { "笔记": paper.note || "" };
  }
}

const WIDE_COLUMNS = new Set(["英文标题", "中文标题", "AI 总结", "推荐理由", "原文摘要", "中文摘要", "笔记"]);

function safeFilePart(value: string): string {
  return value.replace(/[\\/:*?"<>|]/g, "-").replace(/\s+/g, " ").trim();
}

function exportPapers(papers: EditedPaper[], fields: FieldVisibility, journalName: string): void {
  const visible = FIELDS.filter((field) => fields[field.key]).map((field) => field.key);
  const rows = papers.map((paper) => ({
    "英文标题": paper.title || "",
    ...Object.assign({}, ...visible.map((key) => exportColumns(paper, key))),
    "DOI": paper.doi || "",
    "原文链接": paper.source_url || "",
  }));
  const worksheet = XLSX.utils.json_to_sheet(rows);
  worksheet["!cols"] = Object.keys(rows[0] || {}).map((column) => ({ wch: WIDE_COLUMNS.has(column) ? 56 : column === "卷" || column === "期" ? 8 : 20 }));
  if (worksheet["!ref"]) worksheet["!autofilter"] = { ref: worksheet["!ref"] };
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, worksheet, "论文列表");
  const date = new Date().toISOString().slice(0, 10);
  const bytes = XLSX.write(workbook, { bookType: "xlsx", type: "array", compression: true });
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${safeFilePart(journalName)}-${date}.xlsx`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ── Filtering and sorting ──

interface ReadingFilters {
  scope: "featured" | "all";
  query: string;
  method: string;
  relevance: string;
  tags: string[];
  dateFrom: string;
  dateTo: string;
  hasNote: boolean;
}
const DEFAULT_FILTERS: ReadingFilters = { scope: "featured", query: "", method: "all", relevance: "all", tags: [], dateFrom: "", dateTo: "", hasNote: false };

type SortKey = "rank" | "date-desc" | "date-asc" | "issue" | "title";
const SORTS: Array<{ key: SortKey; label: string }> = [
  { key: "rank", label: "精读序号" },
  { key: "date-desc", label: "发布日期：新到旧" },
  { key: "date-asc", label: "发布日期：旧到新" },
  { key: "issue", label: "按 Issue 分组" },
  { key: "title", label: "标题首字母 A–Z" },
];

function sortPapers(papers: EditedPaper[], sort: SortKey): EditedPaper[] {
  // Numbered papers first, in order; the rest follow newest first.
  if (sort === "rank") return [...papers].sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity) || paperTime(b) - paperTime(a));
  if (sort === "title") return [...papers].sort((a, b) => titleKey(a).localeCompare(titleKey(b), "en", { sensitivity: "base", numeric: true }));
  if (sort === "date-asc") return [...papers].sort((a, b) => paperTime(a) - paperTime(b));
  return [...papers].sort((a, b) => paperTime(b) - paperTime(a));
}

function matchesFilters(paper: EditedPaper, filters: ReadingFilters): boolean {
  if (filters.method === "none" ? paper.method : filters.method !== "all" && paper.method !== filters.method) return false;
  if (filters.scope === "all" && filters.relevance !== "all" && paper.relevance !== filters.relevance) return false;
  if (filters.hasNote && !paper.note) return false;
  if (filters.tags.length && !(paper.tags || []).some((tag) => filters.tags.includes(tag))) return false;
  const date = (paper.published_date || "").slice(0, 10);
  if (filters.dateFrom && (!date || date < filters.dateFrom)) return false;
  if (filters.dateTo && (!date || date > filters.dateTo)) return false;
  const needle = filters.query.trim().toLowerCase();
  if (!needle) return true;
  return [paper.title, paper.title_zh, asText(paper.authors), asText(paper.institutions), paper.abstract, paper.abstract_zh, paper.summary, paper.reason, asText(paper.tags), paper.method, paper.note]
    .join(" ").toLowerCase().includes(needle);
}

function activeFilterLabels(filters: ReadingFilters): string[] {
  const labels: string[] = [];
  if (filters.query.trim()) labels.push(`关键词“${filters.query.trim()}”`);
  if (filters.method !== "all") labels.push(filters.method === "none" ? "未分类" : filters.method);
  if (filters.scope === "all" && filters.relevance !== "all") labels.push(filters.relevance);
  if (filters.tags.length) labels.push(filters.tags.join("、"));
  if (filters.dateFrom || filters.dateTo) labels.push(`${filters.dateFrom || "…"} 至 ${filters.dateTo || "…"}`);
  if (filters.hasNote) labels.push("有笔记");
  return labels;
}

interface IssueGroup {
  key: string;
  volume: string;
  issue: string;
  papers: EditedPaper[];
}

function issueGroups(papers: EditedPaper[]): IssueGroup[] {
  const groups = new Map<string, IssueGroup>();
  papers.forEach((paper) => {
    const volume = String(paper.volume || "").trim();
    const issue = String(paper.issue || "").trim();
    const key = issue ? `${volume || "no-volume"}-${issue}` : "unassigned";
    if (!groups.has(key)) groups.set(key, { key, volume, issue, papers: [] });
    groups.get(key)!.papers.push(paper);
  });
  groups.forEach((group) => { group.papers = sortPapers(group.papers, "date-desc"); });
  return [...groups.values()].sort((a, b) => {
    const latestDifference = paperTime(b.papers[0]) - paperTime(a.papers[0]);
    if (latestDifference !== 0) return latestDifference;
    if (!a.issue && b.issue) return 1;
    if (!b.issue && a.issue) return -1;
    return `${b.volume}-${b.issue}`.localeCompare(`${a.volume}-${a.issue}`, "en", { numeric: true });
  });
}

function issueLabel(group: IssueGroup): string {
  if (!group.issue) return "未分期";
  return group.volume ? `Vol. ${group.volume} · Issue ${group.issue}` : `Issue ${group.issue}`;
}

// ── Card ──

function PaperField({ label, children, lang }: { label: string; children: string; lang?: string }) {
  return <div className="paper-field"><span className="paper-field-label">{label}</span><p lang={lang}>{children}</p></div>;
}

interface CardEditing {
  canEdit: boolean;
  save: (doi: string, patch: EditPatch) => Promise<unknown>;
  move: (doi: string, position: number, from?: HTMLElement) => void;
  canReorder: boolean;
  readingCount: number;
  saveNote: (doi: string, note: string, baseAt: string | null, force?: boolean) => Promise<NoteSaveResult>;
}

function JournalPaperCard({ paper, fields, editing, showReading }: { paper: EditedPaper; fields: FieldVisibility; editing: CardEditing; showReading: boolean }) {
  const doi = paperKey(paper);
  const showTitleZh = fields.title_zh && paper.title_zh && paper.title_zh !== paper.title;
  const showRelevance = fields.relevance && paper.relevance;
  const showMethod = fields.method;
  const showDate = fields.published_date && paper.published_date;
  const showIssue = fields.volume_issue && paper.issue;
  return <article className="paper-card" data-doi={doi}>
    {(showReading || showRelevance || showMethod || showDate || showIssue) && <div className="paper-topline">
      <span className="paper-topline-badges">
        {showReading && <ReadingEditor reading={paper.reading} aiReading={paper.aiReading} rank={paper.rank} count={editing.readingCount} edit={paper.edit} canEdit={editing.canEdit} canReorder={editing.canReorder} onSave={(patch) => void editing.save(doi, patch)} onMove={(position, from) => editing.move(doi, position, from)} />}
        {showRelevance && <span className={`badge ${String(paper.relevance).toLowerCase()}`}>{paper.relevance}</span>}
        {showMethod && <MethodEditor method={paper.method} aiMethod={paper.source.method} edit={paper.edit} canEdit={editing.canEdit} onSave={(method) => void editing.save(doi, { method })} />}
      </span>
      <span className="paper-topline-badges">
        {showIssue && <span>{paper.volume ? `Vol. ${paper.volume} · ` : ""}Issue {paper.issue}</span>}
        {showDate && <time>{paper.published_date}</time>}
      </span>
    </div>}
    {paper.source_url ? <a className="paper-title" href={paper.source_url} target="_blank" rel="noreferrer">{paper.title}</a> : <h3 className="paper-title">{paper.title}</h3>}
    {showTitleZh && <p className="paper-title-zh" lang="zh-CN">{paper.title_zh}</p>}
    {fields.authors && paper.authors && <p className="paper-meta">{asText(paper.authors)}</p>}
    {fields.institutions && paper.institutions?.length ? <p className="paper-meta">{asText(paper.institutions)}</p> : null}
    {fields.summary && paper.summary && <PaperField label="AI 总结">{paper.summary}</PaperField>}
    {fields.reason && paper.reason && <PaperField label="推荐理由">{paper.reason}</PaperField>}
    {fields.abstract && paper.abstract && <PaperField label="原文摘要" lang="en">{paper.abstract}</PaperField>}
    {fields.abstract_zh && paper.abstract_zh && <PaperField label="中文摘要" lang="zh-CN">{paper.abstract_zh}</PaperField>}
    {fields.tags && <TagsEditor tags={paper.tags || []} edit={paper.edit} canEdit={editing.canEdit} onSave={(tags) => void editing.save(doi, { tags })} />}
    {fields.note && <NoteEditor doi={doi} edit={paper.edit} canEdit={editing.canEdit} onSave={editing.saveNote} />}
    <div className="paper-links">{paper.doi && <a href={`https://doi.org/${encodeURIComponent(paper.doi)}`} target="_blank" rel="noreferrer">DOI <ExternalLink size={13} /></a>}{paper.source_url && <a href={paper.source_url} target="_blank" rel="noreferrer">原文 <ExternalLink size={13} /></a>}</div>
  </article>;
}

// ── Page ──

interface JournalReadingListProps {
  journal: Journal;
  /** Already filtered to this journal on the server. The AI default for 精读. */
  featuredPapers: Paper[];
  allPapers: Paper[];
}

export function JournalReadingList({ journal, featuredPapers, allPapers }: JournalReadingListProps) {
  const [storedFilters, setFilters] = useStoredState<ReadingFilters>(`paper-hot-reading-filters:${journal.slug}`, DEFAULT_FILTERS);
  const [sort, setSort] = useStoredState<SortKey>("paper-hot-reading-sort", "rank");
  const [fields, setFields] = useStoredState<FieldVisibility>("paper-hot-reading-fields", DEFAULT_FIELDS);
  const [exportFailed, setExportFailed] = useState(false);
  const { status, edits, canEdit, saveFailed, save, saveRanks, saveNote, retry } = usePaperEdits();
  // Notes are only readable by members, so a saved "has note" filter is ignored for others.
  const filters = useMemo(() => (canEdit ? storedFilters : { ...storedFilters, hasNote: false }), [canEdit, storedFilters]);
  const updateFilters = (patch: Partial<ReadingFilters>) => setFilters((current) => ({ ...current, ...patch }));

  const featuredKeys = useMemo(() => new Set(featuredPapers.map(paperKey)), [featuredPapers]);
  const edited = useMemo(() => allPapers.map((paper) => applyEdit(paper, edits[paperKey(paper)], featuredKeys.has(paperKey(paper)))), [allPapers, edits, featuredKeys]);
  // The 精读 order: stored numbers first, then papers never ordered, oldest first.
  // A paper's number is its position here, so the list always reads 1…N.
  const readingPapers = useMemo(() => {
    const order = edited.filter((paper) => paper.reading)
      .sort((a, b) => (a.edit?.reading_rank ?? Infinity) - (b.edit?.reading_rank ?? Infinity) || paperTime(a) - paperTime(b));
    order.forEach((paper, index) => { paper.rank = index + 1; });
    return order;
  }, [edited]);
  const scoped = filters.scope === "all" ? edited : readingPapers;
  const tagCounts = useMemo(() => {
    const count = new Map<string, number>();
    scoped.forEach((paper) => (paper.tags || []).forEach((tag) => count.set(tag, (count.get(tag) || 0) + 1)));
    return [...count.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "zh-CN"));
  }, [scoped]);
  const papers = useMemo(() => sortPapers(scoped.filter((paper) => matchesFilters(paper, filters)), sort), [scoped, filters, sort]);
  const groups = useMemo(() => (sort === "issue" ? issueGroups(papers) : []), [papers, sort]);
  const activeLabels = activeFilterLabels(filters);
  const clearFilters = () => setFilters((current) => ({ ...DEFAULT_FILTERS, scope: current.scope }));

  const exportCurrentView = () => {
    setExportFailed(false);
    try {
      exportPapers(sort === "issue" ? groups.flatMap((group) => group.papers) : papers, fields, journal.name);
    } catch (error) {
      console.error("导出期刊论文失败", error);
      setExportFailed(true);
    }
  };

  // Moving rewrites the whole order as 1…N (only rows that change are sent).
  const anchor = useRef<{ doi: string; top: number } | null>(null);
  const move = (doi: string, position: number, from?: HTMLElement) => {
    const order = readingPapers.map(paperKey).filter((key) => key !== doi);
    order.splice(Math.min(Math.max(position, 1), order.length + 1) - 1, 0, doi);
    const card = from?.closest("article");
    if (card) anchor.current = { doi, top: card.getBoundingClientRect().top };
    saveRanks(order.map((key, index) => ({ doi: key, reading_rank: index + 1 })).filter((row) => edits[row.doi]?.reading_rank !== row.reading_rank));
  };
  // After an arrow click, scroll so the moved card stays under the pointer for the next click.
  useLayoutEffect(() => {
    const pending = anchor.current;
    if (!pending) return;
    anchor.current = null;
    const card = document.querySelector(`[data-doi="${CSS.escape(pending.doi)}"]`);
    if (card) window.scrollBy({ top: card.getBoundingClientRect().top - pending.top, behavior: "instant" });
  }, [edits]);
  const canReorder = canEdit && filters.scope === "featured" && sort === "rank" && activeLabels.length === 0;
  const editing: CardEditing = { canEdit, save, move, canReorder, readingCount: readingPapers.length, saveNote };
  // In the 精读 list every card is 精读, so visitors need no badge there; members still get the toggle and number.
  const showReading = canEdit || filters.scope === "all";
  const cards = (list: EditedPaper[]) => list.map((paper) => <JournalPaperCard paper={paper} fields={fields} editing={editing} showReading={showReading} key={paper.id || paper.title} />);

  return <div className="main journal-reading-main">
      <Link className="back-to-library" href="/journals/"><ArrowLeft size={16} /> 返回期刊书库</Link>
      <header className="journal-reading-header"><h1>{journal.name}</h1></header>
      <section className="reading-list" aria-label={`${journal.name} 论文列表`}>
        <div className="section-heading">
          <h2>论文列表 <span className="count">{filters.scope === "all" ? "全部" : "精读"} · {papers.length === scoped.length ? `${scoped.length} 篇` : `${papers.length} / ${scoped.length} 篇`}</span></h2>
          <div className="reading-actions">
            <Popover>
              <PopoverTrigger asChild><Button variant="outline" size="sm"><ListFilter aria-hidden="true" />筛选{activeLabels.length > 0 && <span className="reading-action-count">{activeLabels.length}</span>}</Button></PopoverTrigger>
              <PopoverContent align="end" className="reading-popover w-96">
                <Tabs value={filters.scope} onValueChange={(scope) => updateFilters({ scope: scope as ReadingFilters["scope"] })}>
                  <TabsList aria-label="论文范围" className="w-full"><TabsTrigger value="featured">精读 {readingPapers.length}</TabsTrigger><TabsTrigger value="all">全部论文 {allPapers.length}</TabsTrigger></TabsList>
                </Tabs>
                <label className="reading-popover-field"><span>关键词</span><Input value={filters.query} onChange={(event) => updateFilters({ query: event.target.value })} placeholder="标题、作者、摘要、标签" /></label>
                <div className="reading-popover-row">
                  <label className="reading-popover-field"><span>研究方法</span>
                    <Select value={filters.method} onValueChange={(method) => updateFilters({ method })}>
                      <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                      <SelectContent><SelectItem value="all">全部方法</SelectItem>{METHOD_LABELS.map((label) => <SelectItem value={label} key={label}>{label}</SelectItem>)}<SelectItem value="none">未分类</SelectItem></SelectContent>
                    </Select>
                  </label>
                  {filters.scope === "all" && <label className="reading-popover-field"><span>相关性</span>
                    <Select value={filters.relevance} onValueChange={(relevance) => updateFilters({ relevance })}>
                      <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
                      <SelectContent><SelectItem value="all">全部</SelectItem><SelectItem value="High">High</SelectItem><SelectItem value="Medium">Medium</SelectItem><SelectItem value="Low">Low</SelectItem></SelectContent>
                    </Select>
                  </label>}
                </div>
                <div className="reading-popover-row">
                  <label className="reading-popover-field"><span>起始日期</span><Input type="date" value={filters.dateFrom} onChange={(event) => updateFilters({ dateFrom: event.target.value })} /></label>
                  <label className="reading-popover-field"><span>截止日期</span><Input type="date" value={filters.dateTo} onChange={(event) => updateFilters({ dateTo: event.target.value })} /></label>
                </div>
                {tagCounts.length > 0 && <div className="reading-popover-field"><span>主题标签</span>
                  <div className="reading-tag-options">{tagCounts.map(([tag, count]) => {
                    const selected = filters.tags.includes(tag);
                    return <Button key={tag} type="button" size="xs" variant={selected ? "default" : "outline"} aria-pressed={selected} onClick={() => updateFilters({ tags: selected ? filters.tags.filter((item) => item !== tag) : [...filters.tags, tag] })}>{tag}<small>{count}</small></Button>;
                  })}</div>
                </div>}
                {canEdit && <label className="reading-checkbox"><Checkbox checked={filters.hasNote} onCheckedChange={(checked) => updateFilters({ hasNote: checked === true })} />只看有笔记的论文</label>}
                {activeLabels.length > 0 && <Button variant="ghost" size="sm" className="w-full" onClick={clearFilters}>清除筛选</Button>}
              </PopoverContent>
            </Popover>
            <Popover>
              <PopoverTrigger asChild><Button variant="outline" size="sm"><ArrowUpDown aria-hidden="true" />排序</Button></PopoverTrigger>
              <PopoverContent align="end" className="reading-menu w-56">
                {SORTS.map((option) => <button type="button" role="menuitemradio" aria-checked={sort === option.key} className="reading-option" key={option.key} onClick={() => setSort(option.key)}>{option.label}{sort === option.key && <Check size={14} aria-hidden="true" />}</button>)}
              </PopoverContent>
            </Popover>
            <Popover>
              <PopoverTrigger asChild><Button variant="outline" size="sm"><Columns3 aria-hidden="true" />属性</Button></PopoverTrigger>
              <PopoverContent align="end" className="reading-popover w-72">
                <div className="reading-field-options">{FIELDS.map((field) => <label className="reading-checkbox" key={field.key}><Checkbox checked={fields[field.key]} onCheckedChange={(checked) => setFields((current) => ({ ...current, [field.key]: checked === true }))} />{field.label}</label>)}</div>
                <Button variant="ghost" size="sm" className="w-full" onClick={() => setFields(DEFAULT_FIELDS)}>恢复默认</Button>
              </PopoverContent>
            </Popover>
            <Button variant="outline" size="sm" onClick={exportCurrentView} disabled={!papers.length}><Download aria-hidden="true" />导出表格</Button>
            {exportFailed && <span className="export-error" role="status">导出失败，请重试</span>}
          </div>
        </div>
        {status === "unavailable" && <div className="topic-filter-status" role="status">笔记服务暂不可用，当前为只读<Button variant="link" size="xs" onClick={retry}>重试</Button></div>}
        {status === "outsider" && <div className="topic-filter-status" role="status">当前 GitHub 账号不在 BNU-CCR 成员名单中，只能浏览</div>}
        {saveFailed && <div className="topic-filter-status edit-error" role="alert">修改保存失败，请重试</div>}
        {activeLabels.length > 0 && <div className="topic-filter-status" role="status" aria-live="polite"><span>当前筛选</span><b>{activeLabels.join(" · ")}</b><Button variant="link" size="xs" onClick={clearFilters}>清除</Button></div>}
        {!scoped.length ? <div className="empty-state"><b>{filters.scope === "all" ? "本期刊暂未有公开论文" : "本期刊暂未有精读论文"}</b></div>
          : !papers.length ? <div className="empty-state"><b>没有符合筛选条件的论文</b><Button variant="outline" size="sm" onClick={clearFilters}>清除筛选</Button></div>
          : sort !== "issue" ? <div className="timeline date-feed">{cards(papers)}</div>
          : <div className="issue-reading-layout">
            <nav className="issue-sidebar" aria-label={`${journal.name} Issue 导航`}><div className="issue-sidebar-list">{groups.map((group) => <a className="issue-sidebar-link" href={`#issue-${group.key}`} key={group.key}><span>{issueLabel(group)}</span><small>{group.papers.length}</small></a>)}</div></nav>
            <div className="issue-groups">{groups.map((group) => <section className="issue-group" id={`issue-${group.key}`} key={group.key}><header className="issue-group-heading"><h3>{issueLabel(group)}</h3><span>{group.papers.length} 篇</span></header><div className="timeline">{cards(group.papers)}</div></section>)}</div>
          </div>}
      </section>
  </div>;
}
