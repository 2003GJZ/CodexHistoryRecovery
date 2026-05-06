#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path
from typing import Any


def load_first_jsonl_line(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            first = handle.readline()
        return json.loads(first) if first else None
    except Exception:
        return None


def count_jsonl(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(1 for _ in root.rglob("rollout-*.jsonl"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Codex local history state.")
    parser.add_argument("--codex-home", default=str(Path.home() / ".codex"))
    args = parser.parse_args()

    codex_home = Path(args.codex_home).expanduser()
    sessions_dir = codex_home / "sessions"
    archived_dir = codex_home / "archived_sessions"
    index_path = codex_home / "session_index.jsonl"
    state_db = codex_home / "state_5.sqlite"
    global_state = codex_home / ".codex-global-state.json"

    print(f"codex_home={codex_home}")
    print(f"sessions_count={count_jsonl(sessions_dir)}")
    print(f"archived_count={count_jsonl(archived_dir)}")

    index_rows = []
    if index_path.exists():
        with index_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                index_rows.append(json.loads(line))
    print(f"session_index_count={len(index_rows)}")
    dup_ids = [tid for tid, cnt in Counter(row["id"] for row in index_rows).items() if cnt > 1]
    print(f"session_index_duplicate_ids={len(dup_ids)}")
    for tid in dup_ids[:20]:
        print(f"  duplicate_index_id={tid}")

    if not state_db.exists():
        print("state_db_missing=1")
        return 0

    con = sqlite3.connect(state_db)
    con.row_factory = sqlite3.Row
    threads = con.execute(
        "select id, rollout_path, cwd, title, model_provider, archived, archived_at from threads order by updated_at desc"
    ).fetchall()
    print(f"thread_count={len(threads)}")

    provider_counts = Counter(row["model_provider"] for row in threads)
    for provider, cnt in sorted(provider_counts.items()):
        print(f"provider[{provider}]={cnt}")

    cwd_counts = Counter(row["cwd"] for row in threads)
    for cwd, cnt in sorted(cwd_counts.items()):
        print(f"cwd[{cwd}]={cnt}")

    missing_rollouts = [row for row in threads if not Path(row["rollout_path"]).exists()]
    print(f"missing_rollout_count={len(missing_rollouts)}")
    for row in missing_rollouts[:20]:
        print(f"  missing_rollout={row['id']} -> {row['rollout_path']}")

    provider_mismatches = []
    for row in threads:
        meta = load_first_jsonl_line(Path(row["rollout_path"]))
        if not meta:
            continue
        session_provider = meta.get("payload", {}).get("model_provider")
        if session_provider != row["model_provider"]:
            provider_mismatches.append((row["id"], row["model_provider"], session_provider, row["rollout_path"]))
    print(f"provider_mismatch_count={len(provider_mismatches)}")
    for thread_id, db_provider, file_provider, rollout_path in provider_mismatches[:20]:
        print(f"  provider_mismatch={thread_id} db={db_provider} file={file_provider} path={rollout_path}")

    stale_archived = []
    if archived_dir.exists():
        for archived_file in archived_dir.glob("rollout-*.jsonl"):
            thread_id = archived_file.name.rsplit("-", 1)[-1].replace(".jsonl", "")
            row = con.execute(
                "select id, rollout_path, archived from threads where id = ?",
                (thread_id,),
            ).fetchone()
            if row and row["archived"] == 0:
                stale_archived.append((thread_id, str(archived_file), row["rollout_path"]))
    print(f"stale_archived_entry_count={len(stale_archived)}")
    for thread_id, archived_path, rollout_path in stale_archived[:20]:
        print(f"  stale_archived={thread_id} archived_path={archived_path} rollout_path={rollout_path}")

    con.close()

    if global_state.exists():
        data = json.loads(global_state.read_text(encoding="utf-8"))
        roots = data.get("active-workspace-roots", [])
        print(f"active_workspace_root_count={len(roots)}")
        for root in roots:
            print(f"  active_workspace_root={root}")

    print("audit_complete=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
