# Paper HOT / 计算传播期刊追踪

Paper HOT 是一个面向计算传播研究的论文情报站。项目目标是：以团队红榜期刊为稳定数据源，定期抓取 2026 年以来的论文更新，保留期刊全量更新，再用 AI 筛选出计算传播相关论文，生成摘要、标签和推荐理由，并发布到静态网站和后续推送渠道。

<!-- paper-hot:auto-preview:start -->
## 本期精选（自动更新）

> 更新于 2026-12-17 19:30 GMT+8，展示最新 5 篇精选论文。

| 日期 | 论文 | 期刊 | 推荐摘要 |
| --- | --- | --- | --- |
| 2026-12-14 | [From platform governance to national security: political institutions, media translation, and the US regulation of TikTok](<https://doi.org/10.1080/19331681.2026.2777353>) | Journal of Information Technology & Politics | 研究美国政治机构如何将 TikTok 界定为国家安全问题，以及新闻媒体如何转译相关定义。分析官方文本和新闻标题，发现国家安全与外国控制框架传播最直接，治理议题则通过监管事件呈现。 |
| 2026-12-13 | [Democratic and undemocratic discourse in encrypted spaces: analyzing authentic WhatsApp messages and user behavior during the 2024 Sri Lankan presidential election](<https://doi.org/10.1080/19331681.2026.2771964>) | Journal of Information Technology & Politics | 研究斯里兰卡 2024 年总统选举期间 WhatsApp 群组的民主与非民主话语及用户行为，分析群组特征与政治内容之间的关联。 |
| 2026-12-10 | [Political Violence Against Women on X and Democratic Erosion: Mexico’s 2024 Presidential Election](<https://doi.org/10.1080/10584609.2026.2764439>) | Political Communication | 基于墨西哥2024年总统选举期间 X 平台逾142万条回复，分析针对女性候选人的话语暴力，揭示性别、种族与阶级歧视如何削弱政治平等与民主规范。 |
| 2026-12-10 | [Las redes sociales del deporte español: Interacción y compromiso digital con las federaciones deportivas](<https://doi.org/10.7195/ri14.v24i1.2455>) | Revista ICONO14 | 研究西班牙66个国家体育联合会在Facebook、X、Instagram、YouTube和TikTok的234个账号三个月内发布的35,706条信息，自动抓取并进行内容与统计分析，考察组织资源结构与线上互动、参与度指标的关系，发现大型联合会相对参与度反而较低。 |
| 2026-12-08 | [(Re)Assessing Bias in Group Access to the News Media: From Appearances to Voice](<https://doi.org/10.1177/19401612261511091>) | The International Journal of Press/Politics | 论文从200万篇澳大利亚新闻中程序化提取近1600个利益集团的提及与直接发言，比较“出现”与“发声”两类媒体访问，发现发声层面偏差更明显，揭示资源型经济行为体的双重优势。 |

<!-- paper-hot:auto-preview:end -->

## Where To Start

- 文件地图：[`docs/project-map.md`](docs/project-map.md)
- 当前路线：[`docs/roadmap.md`](docs/roadmap.md)
- 文件夹结构复盘：[`docs/workspace-structure-review.md`](docs/workspace-structure-review.md)
- 自动化运行：[`docs/automation.md`](docs/automation.md)
- 早期设计和过程文档：[`docs/archive/`](docs/archive/)

根目录只保留项目入口和必要配置。旧的 `task_plan.md`、`findings.md`、`progress.md` 已归档到 `docs/archive/2026-05-10-architecture-review/`。

## Current State

已完成：

- 红榜期刊配置：`backend/config/journals.yaml`
- OpenAlex source/ISSN 期刊抓取：`fetch-journals`
- 本地 SQLite 存储和去重：`backend/data/papers.db`
- 队列状态：`pending`、`screened`、`quarantined`
- 历史废数据隔离：`repair-queue`
- OpenAI GPT-6 Luna 筛选、翻译、方法标注及热点生成（[云端配置与手动回退](docs/automation.md#github-repository-setup)）
- 精选论文导出：`frontend/public/data/papers.json`
- 红榜期刊全量更新导出：`frontend/public/data/all_papers.json`
- Next.js / React 网站（TypeScript + Tailwind CSS v4 + shadcn/ui，RSC 构建时预渲染数据）：首页论文筛选与独立关于页
- 期刊书库：`/journals/` 提供期刊书封、出版社与追踪等级浏览
- Featured / All Updates 切换
- OpenAlex / Crossref DOI 覆盖验证：`verify-coverage`
- 每周期刊优先工作流：`weekly-run`
- Windows Task Scheduler 本地调度脚本：`backend/scripts/run_weekly.ps1`
- 热点语义地图 `/hotspots/`：论文 embedding 经 UMAP 降维后由 [Cosmograph](https://cosmograph.app/)（WebGL）渲染为主题云团，Leiden 主题按色区分、云团中央显示主题名，点击突出核心论文与主题关系。

## 许可说明

- 前端热点图谱使用 [`@cosmograph/react`](https://www.npmjs.com/package/@cosmograph/react)，其许可为 **CC-BY-NC-4.0（仅限非商业使用）**。本项目为学术研究用途，符合该条款；若将来用于商业发布，需替换或购买相应许可。

<!-- paper-hot:auto-stats:start -->
### 自动更新状态

> 最近更新：2026-12-17 19:30 GMT+8

| 指标 | 数量 |
| --- | ---: |
| 数据库论文 | 2374 |
| 本次新增 | 18 |
| 近七天入库 | 39 |
| High / Medium / Low | 641 / 755 / 978 |
| Pending / Screened / Quarantined / Error | 0 / 2374 / 0 / 0 |
| 已发布精选 | 641 |
| 期刊全量导出 | 2374 |

已核对的期刊中，本地有 1172 个 DOI，Crossref 返回 1205 个，双方匹配 1138 个。Crossref 返回的 DOI 中有 67 个在本地未匹配。

<!-- paper-hot:auto-stats:end -->

## Project Layout

```text
.
├── backend/
│   ├── config/             # journals, prompts, settings
│   ├── data/               # local database and generated local reports
│   ├── journal_tracker/    # Python CLI and workflow modules
│   ├── scripts/            # backend helper scripts
│   └── tests/              # unittest test suite
├── docs/
│   ├── project-map.md      # what each file/folder does
│   ├── roadmap.md          # current TODO and development phases
│   └── archive/            # historical plans/specs
├── frontend/
│   ├── app/                # Next.js App Router pages and components
│   ├── public/data/        # JSON consumed by the website
│   └── package.json        # React / Next.js scripts and dependencies
├── README.md
└── pyproject.toml
```

## Local Setup

Install the package in editable mode:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -e .
```

On Windows, activate with `venv\\Scripts\\activate` and use `py -m pip install -e .`.

Configure `OPENAI_API_KEY` only in [GitHub Actions secrets](https://github.com/BNU-CCR/Paper-Hot/settings/secrets/actions). All text generation defaults to `gpt-6-luna`. Local tests use mocked responses and disposable databases.

OpenAlex and Crossref do not require local API keys.

## Main Commands

Check current state:

```bash
python -m journal_tracker.main workflow-status
```

Fetch red-list journal updates:

```bash
python -m journal_tracker.main fetch-journals --limit-per-journal 100
```

Repair local queue and quarantine dirty legacy rows:

```bash
python -m journal_tracker.main repair-queue
```

Screen pending papers with AI:

```bash
python -m journal_tracker.main screen-pending --limit 20
```

Export website data:

```bash
python -m journal_tracker.main export-public
```

Refresh the README statistics and featured preview:

```bash
python -m journal_tracker.readme_update
```

Verify OpenAlex coverage against Crossref:

```bash
python -m journal_tracker.main verify-coverage
```

Run the journal-first weekly workflow:

```bash
python -m journal_tracker.main weekly-run --limit-per-journal 100 --screen-limit 50 --max-screen-batches 10 --refilter-limit 10
```

Run the same workflow through the Windows automation wrapper:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\backend\scripts\run_weekly.ps1
```

Publish all High papers and refresh website JSON:

```bash
python -m journal_tracker.main update-public
```

Run the website locally:

```bash
pnpm --dir frontend install
pnpm --dir frontend dev
```

Then open the local URL shown by Next.js (normally `http://localhost:3000`).

## Recommended Next Run

The latest deep fetch and bulk screening have completed. For the next routine refresh, run:

```bash
python -m journal_tracker.main weekly-run --limit-per-journal 100 --screen-limit 50 --max-screen-batches 10 --refilter-limit 10
```

Before the next large screening run, improve the AI response parser and prompt because one paper still remains in `screening_status = error` after retries.

## Verification

Python tests:

```bash
python -m unittest discover backend/tests -v
```

Frontend production build:

```bash
pnpm --dir frontend build
```

Frontend type check:

```bash
pnpm --dir frontend typecheck
```

## GitHub Actions

- `CI` runs the Python test suite on Python 3.10 and 3.12, smoke-tests a fresh database, and builds the Next.js frontend on every push and pull request.
- `Weekly paper update` runs every Monday at 13:00 GMT+8 (Asia/Shanghai), refreshes this README preview and statistics, and supports manual runs with smaller limits.
- `Deploy frontend to GitHub Pages` publishes the static website after changes to the frontend or public paper JSON. Once GitHub Pages is enabled for the repository, the site is available at `https://bnu-ccr.github.io/Paper-Hot/`.
- Configure the required `OPENAI_API_KEY` Actions secret before starting the weekly workflow. See [`docs/automation.md`](docs/automation.md) for permissions, optional variables, database caching, and recovery details.

## Git Notes

Committed:

- Backend source code in `backend/journal_tracker/`
- Backend tests in `backend/tests/`
- Config templates and journal metadata in `backend/config/`
- Next.js / React frontend in `frontend/app/`
- Public website JSON snapshots in `frontend/public/data/`
- Current docs in `docs/`

Ignored:

- `.local/key.env`
- `backend/data/papers.db`
- `backend/data/reports/*.json`
- Feishu QR code images
- `.local/` local tool artifacts
- `.agents/`, `.codex/`, `.claude/`
- build/cache artifacts
