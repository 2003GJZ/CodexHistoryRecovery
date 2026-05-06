#!/usr/bin/env python3
from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path


def now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix a single Codex thread archive path mismatch.")
    parser.add_argument("--codex-home", default=str(Path.home() / ".codex"))
    parser.add_argument("--thread-id", required=True)
    args = parser.parse_args()

    codex_home = Path(args.codex_home).expanduser()
    thread_id = args.thread_id
    state_db = codex_home / "state_5.sqlite"
    archived_dir = codex_home / "archived_sessions"

    if not state_db.exists():
        print("state_db_missing=1")
        return 1

    con = sqlite3.connect(state_db)
    con.row_factory = sqlite3.Row
    row = con.execute(
        "select id, rollout_path, archived, archived_at, cwd, title from threads where id = ?",
        (thread_id,),
    ).fetchone()
    con.close()

    if not row:
        print(f"thread_not_found={thread_id}")
        return 1

    print(f"thread_id={row['id']}")
    print(f"rollout_path={row['rollout_path']}")
    print(f"archived={row['archived']}")
    print(f"cwd={row['cwd']}")
    print(f"title={row['title']}")

    rollout_path = Path(row["rollout_path"])
    archived_candidate = archived_dir / rollout_path.name

    print(f"rollout_exists={rollout_path.exists()}")
    print(f"archived_candidate_exists={archived_candidate.exists()}")

    if row["archived"] != 0:
        print("thread_is_still_archived=1")
        print("No automatic cleanup was applied because the DB still says this thread is archived.")
        return 1

    if str(rollout_path).find("/sessions/") == -1:
        print("rollout_path_not_in_sessions=1")
        print("No automatic cleanup was applied because rollout_path is not pointing at sessions/.")
        return 1

    if not archived_candidate.exists():
        print("nothing_to_remove=1")
        return 0

    backup_dir = codex_home / "archived_sessions" / f"conflict-backups-{now_stamp()}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / archived_candidate.name
    shutil.move(str(archived_candidate), str(backup_path))

    print(f"moved_to_backup={backup_path}")
    print(f"archived_candidate_exists_after={archived_candidate.exists()}")
    print("fix_complete=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
