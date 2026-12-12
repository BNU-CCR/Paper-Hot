# Automation

Core GitHub Actions workflows include

- `.github/workflows/ci.yml` runs Python tests on 3.10 and 3.12, exercises a fresh SQLite database, and runs the frontend logic tests for every push and pull request.
- `.github/workflows/weekly-update.yml` runs every Monday and Thursday at 13:00 GMT+8 (Asia/Shanghai) and can also be started manually from the Actions page.

- `.github/workflows/backfill-issue-metadata.yml` checks incomplete papers against OpenAlex and Crossref without running AI. Disable `commit_public_data` for a read-only trial. Publication requires the existing database and rejects changes to IDs, curation, translations or any populated field.

## Metadata refresh

For each new article the journal feed stores affiliations from all OpenAlex bylines. Matching DOIs can fill missing volume, issue, abstract and paper-level institutions. Each weekly run also checks up to 100 incomplete works by DOI, starting with unchecked papers. A successful check waits 30 days before retrying. Failed lookups remain eligible. A new English abstract is eligible for translation in the regular weekly workflow.

## GitHub Repository Setup

Save an [OpenAI project API key](https://platform.openai.com/api-keys) as the repository secret `OPENAI_API_KEY` under **Settings → Secrets and variables → Actions → Secrets**. The key needs permission to create Responses with [GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna). No model or URL variable is required. The weekly preflight checks presence only. Without this secret the default AI workflows stop before making requests.

Screening, method labels, translation, monthly highlights and network topic labels call the official Responses endpoint. Each request uses standard processing, low verbosity and `store: false`. Translation uses no reasoning, analysis uses low effort. A provider change preserves the current paper library, complete translations, method labels and cached topic descriptions. To resume pending translations immediately, run **Translate paper library** from main. The next weekly update also processes up to 100 pending translations.

To switch all text tasks back, set the Actions **variable** `PAPER_HOT_AI_PROVIDER` to `legacy`. This requires `ANTHROPIC_API_KEY` for DeepSeek and `SILICONFLOW_API_KEY` for Hunyuan translation. Only this mode uses `AI_MODEL` and `ANTHROPIC_BASE_URL`. Delete the variable or set it to `openai` to restore Luna. No automatic switching occurs after a failed request. Optional `SEMANTIC_SCHOLAR_API_KEY` remains independent of the AI provider.

The workflow requests `contents: write` so its repository-scoped `GITHUB_TOKEN` can commit refreshed `frontend/public/data/*.json` files. If the push is denied, check organization or repository policy under **Settings → Actions → General → Workflow permissions**.

Do not place the real key in `weekly-update.yml`, `settings.yaml`, `.env.example`, a commit, or a workflow input. Only AI and preflight steps receive the selected provider credentials. Checkout, cache, build, deployment and commit steps receive none of these credentials. GitHub masks registered secret values in normal logs, but the workflow still avoids printing or transforming the key.

The working SQLite database is restored from the latest Actions cache and saved under a run-specific cache key. Public JSON and run reports are also retained as a 30-day workflow artifact. The cache is operational state rather than a permanent backup; on a cache miss the weekly job seeds SQLite from the two public JSON files. This preserves complete translations and paper-level affiliations. Author mappings, internal history and analysis features require separate recovery.

The scheduled run performs the existing journal-first workflow, refreshes the README statistics and featured preview, commits public JSON and README only when they changed, and never commits the SQLite database or API keys.

The weekly workflow can publish Pages and save a database even if `commit_public_data` is disabled. That switch controls the Git commit. Use mocked tests for offline validation.

GitHub runs schedules from the latest default-branch commit. For public repositories, GitHub may disable scheduled workflows after 60 days without repository activity; re-enable the workflow from the Actions page if that happens.

Paper HOT currently uses local runtime state:

- `backend/data/papers.db` stores the working SQLite database.
- `backend/data/reports/` stores coverage and weekly workflow JSON reports.
- `backend/data/logs/` stores scheduled task console transcripts.

Windows Task Scheduler remains available for a machine that must own its database permanently. GitHub Actions is now suitable for the shared weekly public feed, with the cache limitation described above.

## Weekly Command

The canonical weekly workflow is:

```bash
python -m journal_tracker.main weekly-run --limit-per-journal 100 --screen-limit 50 --max-screen-batches 10 --refilter-limit 10
```

It runs:

1. OpenAlex red-list journal fetch.
2. Queue repair.
3. Pending paper screening in bounded batches.
4. Error retry, High-paper publication, and website JSON export.
5. Crossref coverage verification.
6. JSON report export to `backend/data/reports/weekly_run_*.json`.
7. README statistics and latest featured-paper preview refresh.

## Manual Windows Run

From the project root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\run_weekly.ps1
```

Optional parameters:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\run_weekly.ps1 `
  -LimitPerJournal 100 `
  -ScreenLimit 50 `
  -MaxScreenBatches 10 `
  -RefilterLimit 10
```

To skip Crossref coverage verification during a quick local run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\run_weekly.ps1 -SkipCoverage
```

To commit and push updated public JSON after the run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\run_weekly.ps1 -PushPublicData
```

Only use `-PushPublicData` on a machine where GitHub authentication is already configured.

## Register Windows Task

Register a weekly local scheduled task:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\register_weekly_task.ps1 `
  -TaskName "Paper HOT Weekly Run" `
  -DayOfWeek Monday `
  -At "09:00"
```

With automatic public JSON push:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\register_weekly_task.ps1 `
  -TaskName "Paper HOT Weekly Run" `
  -DayOfWeek Monday `
  -At "09:00" `
  -PushPublicData
```

The registration script is committed for reuse, but it should be run manually when the schedule is confirmed.

## Longer-Term Production Option

For stronger durability and concurrent editorial use, move SQLite state to a hosted database. The current cache-backed Action is intentionally simple and recoverable, but GitHub does not guarantee Actions cache as permanent storage.

## Download a working database snapshot

Run `python backend/scripts/pull_cloud_database.py` from the repository root with OpenSSL 3 and a recent authenticated GitHub CLI that returns the workflow URL. This manually starts `export-database.yml` on main. It needs workflow dispatch access and an existing database cache. No API keys are needed locally.

The workflow receives a temporary public certificate. It verifies the SQLite database, compresses and encrypts it, then uploads only the encrypted file with one-day retention. The script waits for the run, decrypts locally, checks SQLite integrity and saves a private copy plus SHA-256 in `.local/cloud-db/`. It leaves `backend/data/papers.db` untouched. Keep the local database private. If the command is interrupted, run it again because the temporary private key is discarded on exit.
