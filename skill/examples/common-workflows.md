# Common Workflows

## 1. Audit first

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/audit_codex_history.py
```

Use this when:

- old conversations disappeared
- only the current project is visible
- archived conversations fail to reopen
- you want to understand the current local state before changing anything

## 2. Repair the current local Codex store

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py --apply --clear-app-cache
```

Use this when:

- conversations exist on disk but do not show in the UI
- project groups are incomplete
- provider metadata drift causes old threads not to load

## 3. Merge an old `.codex` directory into the current one

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py \
  --source /path/to/old/.codex \
  --apply \
  --clear-app-cache
```

Use this when:

- you migrated to a new machine
- you restored from a backup
- you have an older `.codex` snapshot with missing historical threads

## 4. Fix one archived thread that reports `mismatched path`

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/fix_thread_archive_conflict.py \
  --thread-id 019ddc00-1a2a-7482-8987-97c70e826b72
```

Use this when:

- a single thread fails to resume
- `requested ~/.codex/sessions/...` and `active ~/.codex/archived_sessions/...` disagree
