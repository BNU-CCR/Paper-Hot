# Paper HOT · GPT-6 Luna migration

The maintainer chose implementation for translation, screening, methods and both hotspot outputs in one reviewed change. The maintainer will add the Actions secret separately. Use the official Responses API with standard processing, low verbosity, no reasoning for translation and low reasoning for analysis. Retain the older services for explicit rollback. No automatic provider failover. No local credentials or changes to public records.

## Coverage and verification plan

| Workload | Selected route | Manual rollback | Checks |
|---|---|---|---|
| Title and abstract, manual and weekly | Luna text | Hunyuan via SiliconFlow | Resume, unchanged titles, source hashes, authorization and partial outputs |
| Initial screening, pending and failed queues | Luna structured result | DeepSeek via Anthropic Messages | Relevance enum, tags, status, fail before queue changes on access errors |
| Method backfill | Luna structured method | DeepSeek | Single existing label or blank |
| Monthly highlights | Luna structured topics | DeepSeek | Candidate IDs and topic constraints |
| Network topic labels | Luna structured topics | DeepSeek | Topic indexes, cached labels, overrides and fallback |
| Actions and CLI | Selected provider per process | Explicit legacy setting | Six workflows, doctor and mocked HTTP requests |

## Decisions

| Capability | Applicability and choice |
|---|---|
| Model selection | [gpt-6-luna](https://developers.openai.com/api/docs/models/gpt-6-luna) for the requested short and repeated workloads. Keep existing feature embeddings out of the text migration. |
| Instruction files | Keep project instructions and update only service configuration references. |
| Transport | [Responses](https://developers.openai.com/api/reference/resources/responses/methods/create) via existing HTTPS library. Fixed origin. [DeepSeek Messages](https://api-docs.deepseek.com/guides/anthropic_api/) and [SiliconFlow Chat Completions](https://docs.siliconflow.cn/docs/api/chat-completions-post) have different payloads and credentials. Retain separately. |
| Streaming, WebSockets | No interactive display, partial publishing or tool loops. Buffer and validate the final message. |
| Privacy, retention and residency | [Data controls](https://developers.openai.com/api/docs/guides/your-data). Set store=false. No organization-level zero-retention or regional guarantee assumed. No request text, credentials or provider response bodies in error messages. |
| Processing tiers | Standard synchronous requests preserve checkpoints and same-run publication. Priority, Flex, reserved and asynchronous Batch processing are outside the selected workflow. |
| Prompt caching | No prior keys, cache diagnostics, extended retention or explicit breakpoints. Independent records, short shared instructions and no response ID history. Keep implicit provider behavior. |
| State, instruction persistence and compaction | SQLite checkpoints per paper, send instructions each time. No server conversation, replay, chaining or growing context. |
| Reasoning, verbosity and budgets | Separate effort by task, low verbosity. Bound output including reasoning. No cross-turn reasoning, summaries, encrypted items or preambles. |
| Assistant phases | Consume completed final text only. No assistant history to replay. |
| Structured outputs | Validate the four analysis payloads, keep translation free text. Preserve the project's postprocessing rules. |
| Tools | The model returns data only. Tool choice, search, parallel calls, programmatic calls and tool interface changes do not apply. |

## Verification

All routes are implemented in one change. Local `python -m unittest discover backend/tests -v` passed 156 tests including eight focused tests with mocked HTTP. A temporary copy of the working database selected only pending translations and preserved all existing translated titles. GitHub CI checks the same suite on Python 3.10 and 3.12. Live model access and output quality require the maintainer's Actions secret.
