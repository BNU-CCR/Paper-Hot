"""论文发现模块

支持两种方式：
1. asta-skill (MCP) - Claude Code中直接使用
2. Semantic Scholar API - Python脚本直接调用
"""

import json
import requests
import time
import re
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field

from .config import get_config


@dataclass
class DiscoveredPaper:
    """发现的论文"""
    title: str
    abstract: str
    authors: str
    journal: str
    published_date: str
    link: str
    doi: str
    citation_count: int = 0
    openalex_id: str = ""
    volume: str = ""
    issue: str = ""
    openalex_topics: str = "[]"
    openalex_keywords: str = "[]"
    referenced_works: str = "[]"
    is_retracted: bool = False
    institutions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "abstract": self.abstract,
            "authors": self.authors,
            "journal": self.journal,
            "published_date": self.published_date,
            "link": self.link,
            "doi": self.doi,
            "citation_count": self.citation_count,
            "openalex_id": self.openalex_id,
            "volume": self.volume,
            "issue": self.issue,
            "openalex_topics": self.openalex_topics,
            "openalex_keywords": self.openalex_keywords,
            "referenced_works": self.referenced_works,
            "is_retracted": self.is_retracted,
            "institutions": self.institutions,
        }


class PaperDiscovery:
    """
    论文发现模块

    优先级：
    1. 如果在Claude Code环境中，直接使用 asta-skill MCP工具
    2. 否则使用Semantic Scholar API
    """

    SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1"

    # 计算传播相关关键词
    DEFAULT_KEYWORDS = [
        "computational communication",
        "social media computation",
        "digital communication",
        "network analysis communication",
        "natural language processing social media",
        "machine learning communication",
        "AI social communication",
        "algorithm media",
        "social network analysis",
        "big data communication",
    ]

    # 目标期刊
    TARGET_JOURNALS = [
        "Human Communication Research",
        "Communication Research",
        "Information, Communication & Society",
        "New Media & Society",
        "Journal of Computer-Mediated Communication",
        "Political Communication",
        "Science Communication",
    ]

    MAX_RETRIES = 3
    RETRY_BACKOFF_SECONDS = 1.0
    SEARCH_PAUSE_SECONDS = 0.8
    MAX_RECENT_SEARCH_QUERIES = 3

    def __init__(self, api_key: Optional[str] = None):
        """
        初始化论文发现模块

        Args:
            api_key: Semantic Scholar API Key (可选，用于提高请求限制)
        """
        config = get_config()
        self.api_key = api_key or config.semantic_scholar_api_key
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json"
        })
        if self.api_key:
            self.session.headers["x-api-key"] = self.api_key
        self.last_run_report: Dict[str, Any] = self._empty_run_report()
        self.last_query_error: Optional[str] = None

    def search_papers(
        self,
        query: str,
        year: Optional[int] = None,
        limit: int = 10
    ) -> List[DiscoveredPaper]:
        """
        搜索论文

        Args:
            query: 搜索关键词
            year: 发表年份 (可选)
            limit: 返回数量限制

        Returns:
            List[DiscoveredPaper]: 发现的论文列表
        """
        search_query = query
        if year:
            search_query = f"{query} {year}"

        params = {
            "query": search_query,
            "limit": limit,
            "fields": "title,abstract,authors,year,journal,venue,externalIds,url,citationCount"
        }

        self.last_query_error = None
        try:
            data = self._get_json("/paper/search", params)

            papers = []
            for item in data.get("data", []):
                # 提取期刊名
                journal = ""
                if item.get("journal"):
                    journal = item["journal"].get("name", "")
                elif item.get("venue"):
                    journal = item.get("venue", "")

                # 提取DOI
                doi = ""
                external_ids = item.get("externalIds", {})
                if external_ids:
                    doi = external_ids.get("DOI", "")

                # 提取作者
                authors = ""
                authors_list = item.get("authors", [])
                if authors_list:
                    authors = ", ".join([a.get("name", "") for a in authors_list[:5]])
                    if len(authors_list) > 5:
                        authors += " et al."

                # 构建链接
                link = item.get("url", "")
                if doi and not link:
                    link = f"https://doi.org/{doi}"

                papers.append(DiscoveredPaper(
                    title=item.get("title", ""),
                    abstract=item.get("abstract", "") or "",
                    authors=authors,
                    journal=journal,
                    published_date=str(item.get("year", "")),
                    link=link,
                    doi=doi,
                    citation_count=item.get("citationCount", 0)
                ))

            return papers

        except requests.RequestException as e:
            self.last_query_error = str(e)
            print(f"搜索论文时出错: {e}")
            return []

    def search_by_journal(
        self,
        journal: str,
        year: Optional[int] = None,
        limit: int = 10
    ) -> List[DiscoveredPaper]:
        """
        按期刊搜索论文

        Args:
            journal: 期刊名称
            year: 发表年份
            limit: 返回数量限制

        Returns:
            List[DiscoveredPaper]: 发现的论文列表
        """
        papers = self.search_papers(journal, year, limit)
        expected_journal = self._normalize_journal_name(journal)
        return [
            paper for paper in papers
            if self._normalize_journal_name(paper.journal) == expected_journal
        ]

    def search_journal_updates(
        self,
        journals: Optional[List[Dict[str, Any]]] = None,
        from_year: int = 2026,
        limit_per_journal: int = 10,
    ) -> List[DiscoveredPaper]:
        """按红榜期刊逐个抓取更新，并记录期刊覆盖报告。"""
        if journals is None:
            journals = get_config().get_tracked_journals()
        if not journals or limit_per_journal <= 0:
            self.last_run_report = self._empty_run_report()
            return []

        all_papers = []
        report = self._empty_run_report()
        report["requested_queries"] = len(journals)

        for index, journal_config in enumerate(journals):
            journal_name = journal_config.get("name", "")
            if not journal_name:
                continue
            year = int(journal_config.get("track_from_year", from_year) or from_year)
            report["query_limits"][journal_name] = limit_per_journal
            self.last_query_error = None
            query_error: Optional[str] = None
            try:
                papers = self.search_by_journal(
                    journal_name,
                    year=year,
                    limit=limit_per_journal,
                )
            except requests.RequestException as error:
                query_error = str(error)
                papers = []

            query_error = query_error or getattr(self, "last_query_error", None)
            if query_error:
                report["failed_queries"] += 1
                report["errors"].append(f"{journal_name}: {query_error}")
            elif papers:
                report["successful_queries"] += 1
            else:
                report["empty_queries"] += 1

            all_papers.extend(papers)
            if index < len(journals) - 1:
                time.sleep(self.SEARCH_PAUSE_SECONDS)

        unique_papers = self._dedupe_papers(all_papers)
        report["raw_papers"] = len(all_papers)
        report["returned_papers"] = len(unique_papers)
        report["duplicate_papers"] = max(0, len(all_papers) - len(unique_papers))
        self.last_run_report = report
        return unique_papers

    def search_recent_papers(
        self,
        keywords: Optional[List[str]] = None,
        days: int = 7,
        limit: int = 20
    ) -> List[DiscoveredPaper]:
        """
        搜索最近发表的论文

        Args:
            keywords: 关键词列表 (默认使用DEFAULT_KEYWORDS)
            days: 最近天数
            limit: 返回数量限制

        Returns:
            List[DiscoveredPaper]: 发现的论文列表
        """
        if keywords is None:
            keywords = get_config().get_discovery_keywords() or self.DEFAULT_KEYWORDS
        if not keywords or limit <= 0:
            return []

        query_count = min(len(keywords), limit, self.MAX_RECENT_SEARCH_QUERIES)
        selected_keywords = keywords[:query_count]
        request_limits = self._allocate_limits(limit, query_count)

        all_papers = []
        report = self._empty_run_report()
        report["requested_queries"] = len(selected_keywords)
        report["query_limits"] = dict(zip(selected_keywords, request_limits))
        for index, keyword in enumerate(selected_keywords):
            self.last_query_error = None
            query_error: Optional[str] = None
            try:
                papers = self.search_papers(keyword, limit=request_limits[index])
            except requests.RequestException as error:
                query_error = str(error)
                papers = []
            query_error = query_error or getattr(self, "last_query_error", None)
            if query_error:
                report["failed_queries"] += 1
                report["errors"].append(f"{keyword}: {query_error}")
            elif papers:
                report["successful_queries"] += 1
            else:
                report["empty_queries"] += 1
            all_papers.extend(papers)
            if index < len(selected_keywords) - 1:
                time.sleep(self.SEARCH_PAUSE_SECONDS)

        unique_papers = self._dedupe_papers(all_papers)

        result = unique_papers[:limit]
        report["raw_papers"] = len(all_papers)
        report["returned_papers"] = len(result)
        report["duplicate_papers"] = max(0, len(all_papers) - len(unique_papers))
        self.last_run_report = report
        return result

    def _dedupe_papers(self, papers: List[DiscoveredPaper]) -> List[DiscoveredPaper]:
        """按 DOI 去重；没有 DOI 的记录保留，避免误删新论文。"""
        seen_dois = set()
        unique_papers = []
        for paper in papers:
            if paper.doi and paper.doi not in seen_dois:
                seen_dois.add(paper.doi)
                unique_papers.append(paper)
            elif not paper.doi:
                unique_papers.append(paper)
        return unique_papers

    def _normalize_journal_name(self, name: str) -> str:
        """Normalize journal names for exact venue matching."""
        normalized = name.lower().replace("&", " and ")
        normalized = re.sub(r"[^a-z0-9]+", " ", normalized)
        return " ".join(normalized.split())

    def _allocate_limits(self, total_limit: int, query_count: int) -> List[int]:
        """把总数量分配到有限关键词请求中，避免大量 limit=1 请求。"""
        base = total_limit // query_count
        remainder = total_limit % query_count
        return [
            max(1, base + (1 if index < remainder else 0))
            for index in range(query_count)
        ]

    def _empty_run_report(self) -> Dict[str, Any]:
        """构造最近一次发现运行的轻量报告。"""
        return {
            "requested_queries": 0,
            "successful_queries": 0,
            "empty_queries": 0,
            "failed_queries": 0,
            "raw_papers": 0,
            "duplicate_papers": 0,
            "returned_papers": 0,
            "query_limits": {},
            "errors": [],
        }

    def get_paper_by_doi(self, doi: str) -> Optional[DiscoveredPaper]:
        """
        通过DOI获取论文详情

        Args:
            doi: DOI标识符

        Returns:
            DiscoveredPaper 或 None
        """
        params = {
            "fields": "title,abstract,authors,year,journal,venue,externalIds,url,citationCount"
        }

        try:
            item = self._get_json(f"/paper/DOI:{doi}", params)

            journal = ""
            if item.get("journal"):
                journal = item["journal"].get("name", "")
            elif item.get("venue"):
                journal = item.get("venue", "")

            doi = ""
            external_ids = item.get("externalIds", {})
            if external_ids:
                doi = external_ids.get("DOI", "")

            authors = ""
            authors_list = item.get("authors", [])
            if authors_list:
                authors = ", ".join([a.get("name", "") for a in authors_list[:5]])

            link = item.get("url", "")
            if doi and not link:
                link = f"https://doi.org/{doi}"

            return DiscoveredPaper(
                title=item.get("title", ""),
                abstract=item.get("abstract", "") or "",
                authors=authors,
                journal=journal,
                published_date=str(item.get("year", "")),
                link=link,
                doi=doi,
                citation_count=item.get("citationCount", 0)
            )

        except requests.RequestException as e:
            print(f"获取论文详情时出错: {e}")
            return None

    def get_paper_citations(self, paper_id: str, limit: int = 20) -> List[DiscoveredPaper]:
        """
        获取论文的引用列表

        Args:
            paper_id: 论文ID (DOI或Semantic Scholar ID)
            limit: 返回数量限制

        Returns:
            List[DiscoveredPaper]: 引用论文列表
        """
        params = {
            "limit": limit,
            "fields": "title,abstract,authors,year,journal,venue,externalIds,url"
        }

        try:
            # 自动添加前缀
            if not paper_id.startswith("DOI:"):
                paper_id = f"DOI:{paper_id}"

            data = self._get_json(f"/paper/{paper_id}/citations", params)

            papers = []
            for item in data.get("data", []):
                citing_paper = item.get("citingPaper", {})
                if not citing_paper:
                    continue

                journal = citing_paper.get("journal", {})
                if isinstance(journal, dict):
                    journal = journal.get("name", "")

                papers.append(DiscoveredPaper(
                    title=citing_paper.get("title", ""),
                    abstract=citing_paper.get("abstract", "") or "",
                    authors="",
                    journal=journal,
                    published_date=str(citing_paper.get("year", "")),
                    link=citing_paper.get("url", ""),
                    doi=""
                ))

            return papers

        except requests.RequestException as e:
            print(f"获取引用列表时出错: {e}")
            return []

    def _get_json(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """执行带有限流重试的 JSON 请求"""
        last_error: Optional[requests.RequestException] = None

        for attempt in range(self.MAX_RETRIES):
            try:
                response = self.session.get(
                    f"{self.SEMANTIC_SCHOLAR_API}{path}",
                    params=params,
                    timeout=30,
                )
                response.raise_for_status()
                return response.json()
            except requests.HTTPError as error:
                last_error = error
                if not self._is_retryable_http_error(error) or attempt == self.MAX_RETRIES - 1:
                    raise
                time.sleep(self._retry_delay_seconds(error, attempt))
            except requests.RequestException as error:
                last_error = error
                raise

        if last_error:
            raise last_error
        raise requests.RequestException("未知的请求失败")

    def _is_retryable_http_error(self, error: requests.HTTPError) -> bool:
        """判断错误是否适合短暂退避后重试。"""
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
        if status_code in {429, 500, 502, 503, 504}:
            return True
        error_text = str(error)
        return any(code in error_text for code in ("429", "500", "502", "503", "504"))

    def _retry_delay_seconds(self, error: requests.HTTPError, attempt: int) -> float:
        """优先使用 Retry-After；否则使用指数退避。"""
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", {}) if response is not None else {}
        retry_after = headers.get("Retry-After") if headers else None
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                pass
        return self.RETRY_BACKOFF_SECONDS * (2 ** attempt)


class OpenAlexDiscovery:
    """OpenAlex source/ISSN based journal discovery."""

    OPENALEX_API = "https://api.openalex.org"
    MAX_RETRIES = 3
    RETRY_BACKOFF_SECONDS = 1.0
    SEARCH_PAUSE_SECONDS = 0.2

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "PaperHOT/0.1",
        })
        self.last_run_report: Dict[str, Any] = self._empty_run_report()
        self.last_query_error: Optional[str] = None

    def search_journal_updates(
        self,
        journals: Optional[List[Dict[str, Any]]] = None,
        from_year: int = 2026,
        limit_per_journal: int = 10,
    ) -> List[DiscoveredPaper]:
        """Fetch journal updates by OpenAlex source id or ISSN."""
        if journals is None:
            journals = get_config().get_tracked_journals()
        if not journals or limit_per_journal <= 0:
            self.last_run_report = self._empty_run_report()
            return []

        all_papers = []
        report = self._empty_run_report()
        report["requested_queries"] = len(journals)

        for index, journal_config in enumerate(journals):
            journal_name = journal_config.get("name", "")
            report["query_limits"][journal_name] = limit_per_journal
            self.last_query_error = None
            try:
                papers = self.search_by_journal_config(
                    journal_config,
                    from_year=from_year,
                    limit=limit_per_journal,
                )
                query_error = None
            except requests.RequestException as error:
                papers = []
                query_error = str(error)
            except ValueError as error:
                papers = []
                query_error = str(error)

            if query_error:
                report["failed_queries"] += 1
                report["errors"].append(f"{journal_name}: {query_error}")
            elif papers:
                report["successful_queries"] += 1
            else:
                report["empty_queries"] += 1

            all_papers.extend(papers)
            if index < len(journals) - 1:
                time.sleep(self.SEARCH_PAUSE_SECONDS)

        unique_papers = self._dedupe_papers(all_papers)
        report["raw_papers"] = len(all_papers)
        report["returned_papers"] = len(unique_papers)
        report["duplicate_papers"] = max(0, len(all_papers) - len(unique_papers))
        self.last_run_report = report
        return unique_papers

    # Fields selected from the /works endpoint (kept in one place so the
    # weekly one-page fetch and the year-range backfill page identically).
    _WORK_SELECT_FIELDS = ",".join([
        "id",
        "title",
        "doi",
        "publication_date",
        "authorships",
        "primary_location",
        "abstract_inverted_index",
        "cited_by_count",
        "biblio",
        "topics",
        "primary_topic",
        "keywords",
        "referenced_works",
        "is_retracted",
    ])

    def search_by_journal_config(
        self,
        journal_config: Dict[str, Any],
        from_year: int = 2026,
        limit: int = 10,
    ) -> List[DiscoveredPaper]:
        """Fetch the most recent works for one configured journal (weekly update)."""
        journal_name = journal_config.get("name", "")
        source_filter = self._source_filter(journal_config)
        if not source_filter:
            raise ValueError("missing openalex_source_id or ISSN")

        track_from_year = int(journal_config.get("track_from_year", from_year) or from_year)
        params = self._work_params(
            self._works_filters(source_filter, track_from_year),
            per_page=min(max(1, limit), 100),
        )
        data = self._get_json("/works", params)
        return [
            self._work_to_paper(item, fallback_journal=journal_name)
            for item in data.get("results", [])
        ]

    def search_all_by_journal_config(
        self,
        journal_config: Dict[str, Any],
        from_year: int,
        to_year: int,
        max_per_journal: int = 1000,
    ) -> List[DiscoveredPaper]:
        """Fetch ALL works published within [from_year, to_year] for one journal.

        Paginates through OpenAlex (page-based) and ignores each journal's
        ``track_from_year`` so historical content can be backfilled once.
        """
        journal_name = journal_config.get("name", "")
        source_filter = self._source_filter(journal_config)
        if not source_filter:
            raise ValueError("missing openalex_source_id or ISSN")

        filters = self._works_filters(source_filter, from_year, to_year)
        papers: List[DiscoveredPaper] = []
        page = 1
        while True:
            params = self._work_params(filters, per_page=100)
            params["page"] = page
            data = self._get_json("/works", params)
            results = data.get("results", [])
            papers.extend(
                self._work_to_paper(item, fallback_journal=journal_name)
                for item in results
            )
            count = (data.get("meta") or {}).get("count", 0)
            if not results or len(papers) >= count or len(papers) >= max_per_journal:
                break
            page += 1
            time.sleep(self.SEARCH_PAUSE_SECONDS)
        return papers[:max_per_journal]

    def backfill_journal_updates(
        self,
        journals: Optional[List[Dict[str, Any]]] = None,
        from_year: int = 2025,
        to_year: int = 2026,
        max_per_journal: int = 1000,
    ) -> List[DiscoveredPaper]:
        """Fetch all works in [from_year, to_year] for every tracked journal.

        One-time catch-up used to import historical content that the weekly
        update (which filters by each journal's ``track_from_year``) never sees.
        """
        if journals is None:
            journals = get_config().get_tracked_journals()
        if not journals or max_per_journal <= 0:
            self.last_run_report = self._empty_run_report()
            return []

        all_papers = []
        report = self._empty_run_report()
        report["requested_queries"] = len(journals)

        for index, journal_config in enumerate(journals):
            journal_name = journal_config.get("name", "")
            report["query_limits"][journal_name] = max_per_journal
            self.last_query_error = None
            try:
                papers = self.search_all_by_journal_config(
                    journal_config,
                    from_year=from_year,
                    to_year=to_year,
                    max_per_journal=max_per_journal,
                )
                query_error = None
            except requests.RequestException as error:
                papers = []
                query_error = str(error)
            except ValueError as error:
                papers = []
                query_error = str(error)

            if query_error:
                report["failed_queries"] += 1
                report["errors"].append(f"{journal_name}: {query_error}")
            elif papers:
                report["successful_queries"] += 1
            else:
                report["empty_queries"] += 1

            all_papers.extend(papers)
            if index < len(journals) - 1:
                time.sleep(self.SEARCH_PAUSE_SECONDS)

        unique_papers = self._dedupe_papers(all_papers)
        report["raw_papers"] = len(all_papers)
        report["returned_papers"] = len(unique_papers)
        report["duplicate_papers"] = max(0, len(all_papers) - len(unique_papers))
        self.last_run_report = report
        return unique_papers

    @staticmethod
    def _works_filters(
        source_filter: str,
        from_year: int,
        to_year: Optional[int] = None,
    ) -> List[str]:
        """Build the /works filter list for one source and an optional date window."""
        filters = [
            source_filter,
            f"from_publication_date:{from_year}-01-01",
            "type:article",
        ]
        if to_year is not None:
            filters.append(f"to_publication_date:{to_year}-12-31")
        return filters

    def _work_params(self, filters: List[str], per_page: int) -> Dict[str, Any]:
        return {
            "filter": ",".join(filters),
            "sort": "publication_date:desc",
            "per-page": min(max(1, per_page), 100),
            "select": self._WORK_SELECT_FIELDS,
        }

    def _source_filter(self, journal_config: Dict[str, Any]) -> str:
        source_id = str(journal_config.get("openalex_source_id", "")).strip()
        if source_id:
            source_id = source_id.rsplit("/", 1)[-1]
            return f"primary_location.source.id:{source_id}"

        issn = str(journal_config.get("issn_l", "")).strip()
        if not issn:
            issns = journal_config.get("issn") or []
            if issns:
                issn = str(issns[0]).strip()
        if issn:
            return f"primary_location.source.issn:{issn}"
        return ""

    def _work_to_paper(self, item: Dict[str, Any], fallback_journal: str = "") -> DiscoveredPaper:
        location = item.get("primary_location") or {}
        source = location.get("source") or {}
        doi = self._normalize_doi(item.get("doi", ""))
        link = location.get("landing_page_url") or item.get("id", "")
        if doi and not link:
            link = f"https://doi.org/{doi}"
        biblio = item.get("biblio") or {}
        return DiscoveredPaper(
            title=item.get("title", "") or "",
            abstract=self._abstract_from_inverted_index(item.get("abstract_inverted_index")),
            authors=self._authors_from_authorships(item.get("authorships") or []),
            institutions=self._institutions(item.get("authorships") or []),
            journal=source.get("display_name") or fallback_journal,
            published_date=item.get("publication_date", "") or "",
            link=link,
            doi=doi,
            citation_count=item.get("cited_by_count", 0) or 0,
            openalex_id=(item.get("id", "") or "").rsplit("/", 1)[-1],
            volume=str(biblio.get("volume") or ""),
            issue=str(biblio.get("issue") or ""),
            openalex_topics=self._serialize_topics(item.get("topics")),
            openalex_keywords=self._serialize_keywords(item.get("keywords")),
            referenced_works=self._serialize_referenced_works(item.get("referenced_works")),
            is_retracted=bool(item.get("is_retracted", False)),
        )

    @staticmethod
    def _serialize_topics(topics: Any) -> str:
        """Extract id + display_name from OpenAlex topic objects."""
        if not topics or not isinstance(topics, list):
            return "[]"
        compact = []
        for topic in topics:
            if not isinstance(topic, dict):
                continue
            compact.append({
                "id": (topic.get("id") or "").rsplit("/", 1)[-1],
                "name": topic.get("display_name", ""),
            })
        return json.dumps(compact, ensure_ascii=False)

    @staticmethod
    def _serialize_keywords(keywords: Any) -> str:
        """Extract keyword display_name and score."""
        if not keywords or not isinstance(keywords, list):
            return "[]"
        compact = []
        for kw in keywords:
            if not isinstance(kw, dict):
                continue
            compact.append({
                "name": kw.get("display_name", ""),
                "score": kw.get("score"),
            })
        return json.dumps(compact, ensure_ascii=False)

    @staticmethod
    def _serialize_referenced_works(refs: Any) -> str:
        """Extract last path segment of each referenced work URL."""
        if not refs or not isinstance(refs, list):
            return "[]"
        compact = []
        for ref in refs:
            if isinstance(ref, str):
                compact.append(ref.rsplit("/", 1)[-1])
        return json.dumps(compact, ensure_ascii=False)

    def get_bibliography(self, openalex_id: str = "", doi: str = "") -> Dict[str, str]:
        """Return OpenAlex volume and issue metadata for one known work."""
        identifier = (openalex_id or "").strip()
        if not identifier:
            normalized_doi = self._normalize_doi(doi)
            if not normalized_doi:
                return {"openalex_id": "", "volume": "", "issue": ""}
            identifier = f"https://doi.org/{normalized_doi}"

        item = self._get_json(
            f"/works/{identifier}",
            {"select": "id,biblio"},
        )
        biblio = item.get("biblio") or {}
        return {
            "openalex_id": (item.get("id", "") or "").rsplit("/", 1)[-1],
            "volume": str(biblio.get("volume") or ""),
            "issue": str(biblio.get("issue") or ""),
        }

    def get_work_enrichment(self, openalex_id: str = "", doi: str = "") -> Dict[str, Any]:
        """Fetch topics, keywords, referenced_works, and cited_by_count for one work.

        Used by the features backfill to populate paper_features for papers that
        were ingested before enrichment was added or whose OpenAlex topics were
        not yet assigned at discovery time.
        """
        identifier = (openalex_id or "").strip()
        if not identifier:
            normalized_doi = self._normalize_doi(doi)
            if not normalized_doi:
                return {
                    "openalex_id": "",
                    "openalex_topics": "[]",
                    "openalex_keywords": "[]",
                    "referenced_works": "[]",
                    "cited_by_count": 0,
                    "is_retracted": False,
                }
            identifier = f"https://doi.org/{normalized_doi}"

        item = self._get_json(
            f"/works/{identifier}",
            {"select": "id,topics,keywords,referenced_works,cited_by_count,is_retracted"},
        )
        return {
            "openalex_id": (item.get("id", "") or "").rsplit("/", 1)[-1],
            "openalex_topics": self._serialize_topics(item.get("topics")),
            "openalex_keywords": self._serialize_keywords(item.get("keywords")),
            "referenced_works": self._serialize_referenced_works(item.get("referenced_works")),
            "cited_by_count": item.get("cited_by_count", 0) or 0,
            "is_retracted": bool(item.get("is_retracted", False)),
        }

    def _abstract_from_inverted_index(self, inverted_index: Optional[Dict[str, List[int]]]) -> str:
        if not inverted_index:
            return ""
        positioned_words = []
        for word, positions in inverted_index.items():
            for position in positions:
                positioned_words.append((position, word))
        return " ".join(word for _, word in sorted(positioned_words))

    @staticmethod
    def _institutions(authorships: List[dict]) -> List[str]:
        """Paper-level affiliations from every byline, independent of the author preview."""
        names: Dict[str, str] = {}
        for authorship in authorships:
            for institution in authorship.get("institutions") or []:
                name = str(institution.get("display_name") or "").strip()
                if name:
                    names.setdefault(name.casefold(), name)
        return list(names.values())

    def metadata_by_doi(self, dois: List[str]) -> List[DiscoveredPaper]:
        """Return only fields needed for a bounded metadata refresh."""
        data = self._get_json("/works", {
            "filter": "doi:" + "|".join(dois),
            "per-page": 100,
            "select": "id,doi,biblio,authorships,abstract_inverted_index",
        })
        return [self._work_to_paper(item) for item in data["results"]]

    def _authors_from_authorships(self, authorships: List[Dict[str, Any]]) -> str:
        names = [
            (authorship.get("author") or {}).get("display_name", "")
            for authorship in authorships[:5]
        ]
        names = [name for name in names if name]
        authors = ", ".join(names)
        if len(authorships) > 5:
            authors += " et al."
        return authors

    def _normalize_doi(self, doi: str) -> str:
        doi = (doi or "").strip()
        return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.IGNORECASE)

    def _dedupe_papers(self, papers: List[DiscoveredPaper]) -> List[DiscoveredPaper]:
        seen_dois = set()
        unique_papers = []
        for paper in papers:
            if paper.doi and paper.doi not in seen_dois:
                seen_dois.add(paper.doi)
                unique_papers.append(paper)
            elif not paper.doi:
                unique_papers.append(paper)
        return unique_papers

    def _empty_run_report(self) -> Dict[str, Any]:
        return {
            "requested_queries": 0,
            "successful_queries": 0,
            "empty_queries": 0,
            "failed_queries": 0,
            "raw_papers": 0,
            "duplicate_papers": 0,
            "returned_papers": 0,
            "query_limits": {},
            "errors": [],
            "source": "openalex",
        }

    def _get_json(self, path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        last_error: Optional[requests.RequestException] = None
        for attempt in range(self.MAX_RETRIES):
            try:
                response = self.session.get(
                    f"{self.OPENALEX_API}{path}",
                    params=params,
                    timeout=30,
                )
                response.raise_for_status()
                return response.json()
            except requests.HTTPError as error:
                last_error = error
                if not self._is_retryable_http_error(error) or attempt == self.MAX_RETRIES - 1:
                    raise
                time.sleep(self._retry_delay_seconds(error, attempt))
            except requests.RequestException as error:
                last_error = error
                raise

        if last_error:
            raise last_error
        raise requests.RequestException("unknown OpenAlex request failure")

    def _is_retryable_http_error(self, error: requests.HTTPError) -> bool:
        response = getattr(error, "response", None)
        status_code = getattr(response, "status_code", None)
        if status_code in {429, 500, 502, 503, 504}:
            return True
        return any(code in str(error) for code in ("429", "500", "502", "503", "504"))

    def _retry_delay_seconds(self, error: requests.HTTPError, attempt: int) -> float:
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", {}) if response is not None else {}
        retry_after = headers.get("Retry-After") if headers else None
        if retry_after:
            try:
                return max(0.0, float(retry_after))
            except ValueError:
                pass
        return self.RETRY_BACKOFF_SECONDS * (2 ** attempt)
