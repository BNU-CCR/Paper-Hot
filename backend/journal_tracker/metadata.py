"""Fill missing paper fields from work records, without running AI or author matching."""

import time
from collections import Counter
from typing import Dict, List, Optional

import requests

from .coverage import CrossrefClient, normalize_doi
from .discovery import DiscoveredPaper, OpenAlexDiscovery
from .storage import Paper, PaperStorage


def fill_from_openalex(storage: PaperStorage, paper: Paper, work: DiscoveredPaper) -> List[str]:
    """The weekly feed and historical refresh use the same gap-only merge."""
    return storage.fill_work_metadata(
        paper, volume=work.volume, issue=work.issue, abstract=work.abstract,
        openalex_id=work.openalex_id, institutions=work.institutions,
    )


def _crossref_fields(record: dict) -> dict:
    names: Dict[str, str] = {}
    for author in record.get("author") or []:
        for affiliation in author.get("affiliation") or []:
            name = str(affiliation.get("name") or "").strip()
            if name:
                names.setdefault(name.casefold(), name)
    return {
        "volume": str(record.get("volume") or "").strip(),
        "issue": str(record.get("issue") or "").strip(),
        "institutions": list(names.values()),
    }


def refresh_metadata(
    storage: PaperStorage, limit: int, retry_days: int = 30,
    openalex: Optional[OpenAlexDiscovery] = None, crossref: Optional[CrossrefClient] = None,
) -> dict:
    """Look up incomplete papers by DOI in small batches, independent of publication date."""
    if limit < 1 or retry_days < 0:
        raise ValueError("limit must be positive and retry_days must be nonnegative")
    papers = storage.metadata_candidates(limit, retry_days)
    openalex = openalex or OpenAlexDiscovery()
    crossref = crossref or CrossrefClient()
    counts = Counter(
        selected=len(papers), changed=0, volume=0, issue=0, abstract=0,
        openalex_failures=0, crossref_failures=0, retry=0, openalex_hits=0, crossref_hits=0,
    )
    # Keep GET URLs small. Never treat a provider's result order as paper order.
    for start in range(0, len(papers), 25):
        if start:
            time.sleep(1)
        batch = papers[start:start + 25]
        dois = [normalize_doi(p.doi) for p in batch]
        changed = {p.id: set() for p in batch}
        failed = set()
        try:
            works = openalex.metadata_by_doi(dois)
            by_doi = {normalize_doi(w.doi): w for w in works}
        except (requests.RequestException, ValueError, KeyError) as exc:
            print(f"OpenAlex metadata batch {start}: {type(exc).__name__}")
            counts["openalex_failures"] += len(batch)
            failed.update(dois)
            by_doi = {}

        remaining = []
        for p, doi in zip(batch, dois):
            work = by_doi.get(doi)
            if work:
                counts["openalex_hits"] += 1
                changed[p.id].update(fill_from_openalex(storage, p, work))
            current = storage.get_paper_by_id(p.id)
            if not current.issue or not current.volume or not storage.get_paper_institutions([p.id]).get(p.id):
                remaining.append(doi)

        records = {}
        if remaining:
            try:
                records = crossref.work_metadata(remaining)
            except (requests.RequestException, ValueError, KeyError) as exc:
                print(f"Crossref metadata batch {start}: {type(exc).__name__}")
                counts["crossref_failures"] += len(remaining)
                failed.update(remaining)

        for p, doi in zip(batch, dois):
            counts["crossref_hits"] += int(doi in records)
            fields = _crossref_fields(records[doi]) if doi in records else {}
            changed[p.id].update(storage.fill_work_metadata(
                storage.get_paper_by_id(p.id), checked=doi not in failed, **fields,
            ))
            if changed[p.id]:
                counts["changed"] += 1
                counts.update(changed[p.id])
            counts["retry"] += int(doi in failed)
        print(f"Metadata checked: {start + len(batch)}/{len(papers)}, changed={counts['changed']}", flush=True)

    counts["institutions"] = counts.pop("work_institutions_json", 0)
    return dict(counts)
