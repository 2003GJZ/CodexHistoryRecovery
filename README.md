# Codex History Recovery

This repository packages a reusable Codex skill for recovering local Codex Desktop history when conversations, projects, or archived threads stop showing up correctly.

## Contents

- `skill/SKILL.md`: skill instructions and workflow
- `skill/agents/openai.yaml`: UI metadata for Codex skill pickers
- `skill/examples/common-workflows.md`: ready-to-run usage examples
- `skill/scripts/audit_codex_history.py`: audit current local Codex history state
- `skill/scripts/repair_codex_history.py`: merge and repair a `.codex` history store
- `skill/scripts/fix_thread_archive_conflict.py`: repair a single archived-thread path conflict
- `LICENSE.txt`: repository license

## Install

Clone this repository, then copy `skill/` into your local Codex skills directory, for example:

```bash
cp -R skill ~/.codex/skills/codex-history-recovery
```

## Typical usage

Audit first:

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/audit_codex_history.py
```

Run a full repair:

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py --apply --clear-app-cache
```

Fix a single thread archive conflict:

```bash
python3 ~/.codex/skills/codex-history-recovery/scripts/fix_thread_archive_conflict.py --thread-id <thread-id>
```
