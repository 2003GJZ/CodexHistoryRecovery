#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
from collections import Counter, OrderedDict
from datetime import datetime
from pathlib import Path
from typing import Any


STATE_TABLES = [
    "threads",
    "thread_dynamic_tools",
    "stage1_outputs",
    "thread_spawn_edges",
    "agent_jobs",
    "agent_job_items",
    "jobs",
    "remote_control_enrollments",
]


def now_stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def read_first_jsonl(path: Path) -> tuple[list[str], dict[str, Any] | None]:
    if not path.exists():
        return [], None
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    if not lines:
        return lines, None
    try:
        return lines, json.loads(lines[0])
    except Exception:
        return lines, None


def detect_provider(codex_home: Path, explicit: str | None) -> str:
    if explicit:
        return explicit
    config_path = codex_home / "config.toml"
    if config_path.exists():
        for line in config_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("model_provider = "):
                return line.split("=", 1)[1].strip().strip('"')
    return "custom"


def count_jsonl(root: Path) -> int:
    return sum(1 for _ in root.rglob("rollout-*.jsonl")) if root.exists() else 0


def backup_codex(codex_home: Path) -> Path:
    backup_root = codex_home.parent / f".codex-recovery-backup-{now_stamp()}"
    backup_root.mkdir(parents=True, exist_ok=True)
    for name in [
        "sessions",
        "archived_sessions",
        "session_index.jsonl",
        "state_5.sqlite",
        "logs_2.sqlite",
        ".codex-global-state.json",
    ]:
        src = codex_home / name
        if not src.exists():
            continue
        dst = backup_root / name
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    return backup_root


def merge_session_files(src: Path, dst: Path) -> int:
    copied = 0
    for sub in ["sessions", "archived_sessions"]:
        sdir = src / sub
        ddir = dst / sub
        if not sdir.exists():
            continue
        for source_file in sdir.rglob("rollout-*.jsonl"):
            rel = source_file.relative_to(sdir)
            dest_file = ddir / rel
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            if not dest_file.exists():
                shutil.copy2(source_file, dest_file)
                copied += 1
    return copied


def merge_session_index(src: Path, dst: Path) -> int:
    merged: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for path in [src / "session_index.jsonl", dst / "session_index.jsonl"]:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                current = merged.get(row["id"])
                if current is None or row.get("updated_at", "") >= current.get("updated_at", ""):
                    merged[row["id"]] = row
    out_path = dst / "session_index.jsonl"
    with out_path.open("w", encoding="utf-8") as handle:
        for row in sorted(merged.values(), key=lambda item: item.get("updated_at", "")):
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(merged)


def merge_state_db(src: Path, dst: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    dst_db = dst / "state_5.sqlite"
    src_db = src / "state_5.sqlite"
    if not (dst_db.exists() and src_db.exists()):
        return counts
    con = sqlite3.connect(dst_db)
    con.execute("ATTACH DATABASE ? AS srcdb", (str(src_db),))
    for table in STATE_TABLES:
        cols = [row[1] for row in con.execute(f"PRAGMA main.table_info({table})")]
        src_cols = [row[1] for row in con.execute(f"PRAGMA srcdb.table_info({table})")]
        common = [col for col in cols if col in src_cols]
        if not common:
            continue
        before = con.total_changes
        col_csv = ",".join(common)
        con.execute(f"INSERT OR IGNORE INTO main.{table} ({col_csv}) SELECT {col_csv} FROM srcdb.{table}")
        counts[table] = con.total_changes - before
    con.commit()
    con.execute("DETACH DATABASE srcdb")
    con.close()
    return counts


def merge_logs_db(src: Path, dst: Path) -> int:
    dst_db = dst / "logs_2.sqlite"
    src_db = src / "logs_2.sqlite"
    if not (dst_db.exists() and src_db.exists()):
        return 0
    con = sqlite3.connect(dst_db)
    con.execute("ATTACH DATABASE ? AS srcdb", (str(src_db),))
    cols = [row[1] for row in con.execute("PRAGMA main.table_info(logs)") if row[1] != "id"]
    src_cols = [row[1] for row in con.execute("PRAGMA srcdb.table_info(logs)") if row[1] != "id"]
    common = [col for col in cols if col in src_cols]
    if not common:
        con.execute("DETACH DATABASE srcdb")
        con.close()
        return 0
    predicate = " AND ".join(f"d.{col} IS s.{col}" for col in common)
    col_csv = ", ".join(common)
    before = con.total_changes
    con.execute(
        f"""
        INSERT INTO main.logs ({col_csv})
        SELECT {col_csv}
        FROM srcdb.logs s
        WHERE NOT EXISTS (
          SELECT 1 FROM main.logs d
          WHERE {predicate}
        )
        """
    )
    inserted = con.total_changes - before
    con.commit()
    con.execute("DETACH DATABASE srcdb")
    con.close()
    return inserted


def patch_db_provider(codex_home: Path, provider: str) -> int:
    db = codex_home / "state_5.sqlite"
    con = sqlite3.connect(db)
    before = con.total_changes
    con.execute("UPDATE threads SET model_provider = ? WHERE model_provider IS NOT ?", (provider, provider))
    con.commit()
    changed = con.total_changes - before
    con.close()
    return changed


def patch_session_meta_provider(codex_home: Path, provider: str) -> int:
    changed = 0
    for root in [codex_home / "sessions", codex_home / "archived_sessions"]:
        if not root.exists():
            continue
        for rollout in root.rglob("rollout-*.jsonl"):
            lines, first = read_first_jsonl(rollout)
            if not lines or not first:
                continue
            payload = first.get("payload", {})
            if payload.get("model_provider") == provider:
                continue
            payload["model_provider"] = provider
            first["payload"] = payload
            lines[0] = json.dumps(first, ensure_ascii=False) + "\n"
            rollout.write_text("".join(lines), encoding="utf-8")
            changed += 1
    return changed


def remove_stale_archived_entries(codex_home: Path, backup_root: Path) -> int:
    db = codex_home / "state_5.sqlite"
    archived_dir = codex_home / "archived_sessions"
    if not (db.exists() and archived_dir.exists()):
        return 0
    moved = 0
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    stale_dir = backup_root / "stale-archived-entries"
    stale_dir.mkdir(parents=True, exist_ok=True)
    for archived_file in archived_dir.glob("rollout-*.jsonl"):
        thread_id = archived_file.name.rsplit("-", 1)[-1].replace(".jsonl", "")
        row = con.execute("SELECT rollout_path, archived FROM threads WHERE id = ?", (thread_id,)).fetchone()
        if not row:
            continue
        if row["archived"] == 0 and str(archived_file) != row["rollout_path"]:
            shutil.move(str(archived_file), stale_dir / archived_file.name)
            moved += 1
    con.close()
    return moved


def refresh_global_state(codex_home: Path) -> int:
    state_path = codex_home / ".codex-global-state.json"
    db_path = codex_home / "state_5.sqlite"
    if not (state_path.exists() and db_path.exists()):
        return 0
    data = read_json(state_path)
    con = sqlite3.connect(db_path)
    roots = [row[0] for row in con.execute("SELECT DISTINCT cwd FROM threads WHERE cwd IS NOT NULL AND cwd != '' ORDER BY cwd")]
    con.close()
    saved_roots = data.get("electron-saved-workspace-roots", [])
    merged = []
    for root in saved_roots + roots:
        if root not in merged:
            merged.append(root)
    data["active-workspace-roots"] = merged
    eps = data.get("electron-persisted-atom-state", {})
    if isinstance(eps, dict):
        eps["sidebar-collapsed-groups"] = {}
        data["electron-persisted-atom-state"] = eps
    write_json(state_path, data)
    return len(merged)


def clear_app_cache() -> Path | None:
    base = Path.home() / "Library/Application Support/Codex"
    if not base.exists():
        return None
    backup = base / f"cache-reset-backup-{now_stamp()}"
    backup.mkdir(parents=True, exist_ok=True)
    moved_any = False
    for name in ["Local Storage", "Session Storage", "sentry"]:
        src = base / name
        if src.exists():
            shutil.move(str(src), str(backup / name.replace(" ", "_")))
            moved_any = True
    return backup if moved_any else None


def audit_snapshot(codex_home: Path) -> dict[str, Any]:
    db = codex_home / "state_5.sqlite"
    threads = []
    provider_counts: Counter[str] = Counter()
    if db.exists():
        con = sqlite3.connect(db)
        con.row_factory = sqlite3.Row
        threads = con.execute("SELECT id, rollout_path, model_provider, cwd, archived FROM threads").fetchall()
        provider_counts = Counter(row["model_provider"] for row in threads)
        con.close()
    return {
        "sessions_count": count_jsonl(codex_home / "sessions"),
        "archived_count": count_jsonl(codex_home / "archived_sessions"),
        "thread_count": len(threads),
        "provider_counts": dict(sorted(provider_counts.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Repair Codex local history state.")
    parser.add_argument("--codex-home", default=str(Path.home() / ".codex"))
    parser.add_argument("--source", help="Optional old .codex directory to merge from.")
    parser.add_argument("--provider", help="Force the provider value written into DB and session_meta.")
    parser.add_argument("--clear-app-cache", action="store_true")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    codex_home = Path(args.codex_home).expanduser()
    source = Path(args.source).expanduser() if args.source else None
    provider = detect_provider(codex_home, args.provider)

    print(f"codex_home={codex_home}")
    print(f"source={source}")
    print(f"provider={provider}")
    print(f"snapshot_before={json.dumps(audit_snapshot(codex_home), ensure_ascii=False)}")

    if not args.apply:
        print("dry_run=1")
        print("Run again with --apply to mutate files.")
        return 0

    backup_root = backup_codex(codex_home)
    print(f"backup_root={backup_root}")

    if source:
        copied = merge_session_files(source, codex_home)
        index_count = merge_session_index(source, codex_home)
        state_counts = merge_state_db(source, codex_home)
        log_count = merge_logs_db(source, codex_home)
        print(f"merged_session_files={copied}")
        print(f"merged_session_index_count={index_count}")
        print(f"merged_state_rows={json.dumps(state_counts, ensure_ascii=False, sort_keys=True)}")
        print(f"merged_logs_rows={log_count}")

    db_provider_changes = patch_db_provider(codex_home, provider)
    file_provider_changes = patch_session_meta_provider(codex_home, provider)
    stale_removed = remove_stale_archived_entries(codex_home, backup_root)
    active_roots = refresh_global_state(codex_home)
    cache_backup = clear_app_cache() if args.clear_app_cache else None

    print(f"db_provider_changes={db_provider_changes}")
    print(f"file_provider_changes={file_provider_changes}")
    print(f"stale_archived_removed={stale_removed}")
    print(f"active_workspace_roots={active_roots}")
    print(f"cache_backup={cache_backup}")
    print(f"snapshot_after={json.dumps(audit_snapshot(codex_home), ensure_ascii=False)}")
    print("repair_complete=1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
