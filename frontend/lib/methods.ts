/** Fixed research-method taxonomy used by AI screening and manual edits. */
export const METHOD_LABELS = ["质性分析", "量化分析", "理论分析", "综述", "计算传播学"] as const;

/** Labels written by an earlier prompt version, folded into the current taxonomy. */
const LEGACY_METHODS: Record<string, string> = {
  传统量化分析: "量化分析",
  纯质性分析: "质性分析",
  纯理论分析: "理论分析",
};

export function normalizeMethod(method: string | undefined): string | undefined {
  return method && LEGACY_METHODS[method] ? LEGACY_METHODS[method] : method;
}
