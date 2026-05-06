---
name: codex-history-recovery
description: 恢复 Codex Desktop 本地历史对话、项目分组和线程可见性。适用于对话列表丢失、只显示当前项目、session/provider 元数据不一致、归档线程 resume 报 mismatched path、需要把旧 .codex 记录合并到当前环境的场景。
---

# Codex History Recovery

当用户说 Codex 以前的对话看不见了、某个项目的聊天列表空了、归档恢复失败、或者想把另一份 `.codex` 历史记录合并回来时，使用这个 skill。

## 快速判断

- 历史对话文件通常在 `~/.codex/sessions` 和 `~/.codex/archived_sessions`
- 线程元数据通常在 `~/.codex/state_5.sqlite`
- 侧边栏标题索引通常在 `~/.codex/session_index.jsonl`
- 桌面端缓存通常在 `~/Library/Application Support/Codex`

先跑审计脚本，看问题属于哪一类：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/audit_codex_history.py
```

## 常见根因

- `.codex` 里的原始会话文件在，但 `state_5.sqlite` / `session_index.jsonl` 没合并
- `threads.model_provider` 和会话文件第一行 `session_meta.model_provider` 不一致
- 当前 `config.toml` 只启用了 `custom`，旧线程仍写着 `openai`
- `archived_sessions` 里残留了同名文件或软链接，导致 resume 报 `mismatched path`
- `~/Library/Application Support/Codex` 的本地缓存还在吃旧状态

## 标准修复顺序

1. 先审计当前 `~/.codex`
2. 如果有旧备份源，合并 `sessions` / `archived_sessions` / `session_index.jsonl`
3. 合并 `state_5.sqlite` 的关键表
4. 尽量合并 `logs_2.sqlite`
5. 统一数据库里的 `threads.model_provider`
6. 统一每个 `rollout-*.jsonl` 第一行 `session_meta.model_provider`
7. 清理“未归档线程却还挂在 archived_sessions”的残留入口
8. 用线程 `cwd` 回写 `.codex-global-state.json` 里的项目激活状态
9. 必要时清空桌面端缓存，让 Codex 重建 UI 状态

## 修复脚本

先 dry-run：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py
```

正式执行：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py --apply --clear-app-cache
```

如果要把旧目录合并进当前目录：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py \
  --source /path/to/old/.codex \
  --apply \
  --clear-app-cache
```

如果要显式指定 provider：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/repair_codex_history.py \
  --provider custom \
  --apply
```

## 单线程归档冲突快修

如果只是某一条线程报：

```text
annot resume running thread <thread-id> with mismatched path
```

优先用专项脚本，不必整套修复都跑一遍：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/fix_thread_archive_conflict.py \
  --thread-id <thread-id>
```

例如：

```bash
python3 /Users/gjz/.codex/skills/codex-history-recovery/scripts/fix_thread_archive_conflict.py \
  --thread-id 019ddc00-1a2a-7482-8987-97c70e826b72
```

这个脚本会：

- 检查数据库里该线程是否已是未归档
- 检查 `rollout_path` 是否指向 `sessions/...`
- 备份 `archived_sessions` 里的冲突入口
- 删除或移走错误的归档残留
- 输出修复结果

## 归档冲突专项修复

如果报错类似：

```text
annot resume running thread <thread-id> with mismatched path:
requested `~/.codex/sessions/...jsonl`,
active `~/.codex/archived_sessions/...jsonl`
```

重点检查：

- `threads.rollout_path` 是否已经指向 `sessions/...`
- `threads.archived` 是否已经是 `0`
- `archived_sessions` 里是否还留着同名文件或软链接

修法是只保留 `sessions/...` 那一份有效文件，把 `archived_sessions` 的残留入口移走备份。

## 执行注意

- 默认保留当前机器的 `auth.json`、`config.toml`、`installation_id`
- 不要整库覆盖当前 `.codex`
- 修复前一定备份
- 修复后通常需要完全退出再重开 Codex

## 结果验证

至少核对这几项：

- `sessions` / `archived_sessions` 文件数量
- `session_index.jsonl` 条目数
- `state_5.sqlite` 里的 `threads` 数
- `threads.rollout_path` 指向的文件都存在
- `threads.model_provider` 与 `session_meta.model_provider` 一致

如果脚本执行后 UI 仍不对，优先再次审计，并确认 Codex 已完全退出后重开。

## 推荐用法

- 看不见很多旧对话：先跑 `audit_codex_history.py`
- 要把另一台机器的 `.codex` 合并过来：跑 `repair_codex_history.py --source ... --apply`
- 只是单条线程 resume 失败：跑 `fix_thread_archive_conflict.py --thread-id ...`
