# AI Extensions (experimental)

Optional add-on for Claude analysis. Kept separate from the core `app/ai/` pipeline.

**Enable:** set `AI_EXTENSIONS_ENABLED=true` in `.env` and restart the AI worker.

## What it does

1. **Ticket case files** — append-only `.txt` timeline per email thread (`what_is_wrong`, `what_has_been_done`, `what_will_be_done`, `open_questions`).
2. **Learning candidates** — generalized rules Claude suggests for future prompts; stored in `candidates.jsonl`.
3. **Approved memory** — human-curated rules in `approved.txt` are injected into later Claude calls.

## Edit prompts without touching core code

- `prompts/system_overlay.txt` — extra instructions appended to the base system prompt.
- `prompts/schema_extension.txt` — extra JSON fields (`ticket`, `learning_candidates`).
- `prompt-memory/approved.txt` — one rule per line; lines starting with `#` are ignored.

## Data locations (default: `data/ai-extensions/`)

```
data/ai-extensions/
  case-files/          one .txt per conversation (or email if no thread id)
  prompt-memory/
    candidates.jsonl   raw learning suggestions (append-only)
    approved.txt       curated rules injected into prompts
```

## Workflow

1. Email analyzed → case file updated + candidates appended.
2. Review `candidates.jsonl`, copy good rules into `approved.txt`.
3. Next analysis automatically includes approved rules.

This module is intentionally provisional. Remove or disable by setting `AI_EXTENSIONS_ENABLED=false`.
