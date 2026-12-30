# -*- coding: utf-8 -*-
"""Self-contained tests for the open-source Triad Live Dashboard."""
from pathlib import Path
import tempfile
import parser_core as pc
from triad_dashboard import UnreadTracker, build_copy_message


def _sample_agents():
    return [
        pc.AgentSpec("agent_a", "待 Agent A", ["Agent A", "Claude"], "#F7C95B", "#342B15", "#806623", "A:{prefix}#{id}:{topic}"),
        pc.AgentSpec("agent_b", "待 Agent B", ["Agent B", "GPT"], "#C38FFF", "#281D3D", "#6645A3", "B:{prefix}#{id}:{topic}"),
        pc.AgentSpec("agent_c", "待 Agent C", ["Agent C", "DeepSeek"], "#5BC0FF", "#162A3E", "#2F6C9B", "C:{prefix}#{id}:{topic}"),
    ]


def test_synthetic_parsing():
    agents = _sample_agents()
    sample = """# Log

| 编号 | 主题 | 状态 | 提出 | 更新时间 | 归档 |
|---|---|---|---|---|---|
| 001 | core/init 初始化 | 闭环 | Agent A | 2026-12-20T10:00+08:00 | [a](a.md) |

```markdown
## 999 ｜ fake/in-fence 假单不应识别 ｜ 状态：待Agent C ｜ 提出：Agent C ｜ 更新：2026-12-25T12:00+08:00
```

## 002 ｜ api/cache 缓存竞态 ｜ 状态：待DeepSeek ｜ 提出：Agent B ｜ 更新：2026-12-30T14:20+08:00
正文内容不应进入看板。

## 003 ｜ ui/nav 菜单方案 ｜ 状态：待拍板 ｜ 提出：Agent B ｜ 更新：2026-12-30T14:30+08:00

## 004 ｜ infra/ci 等待外部环境 ｜ 状态：HOLD ｜ 提出：Agent A ｜ 更新：2026-12-30T14:40+08:00

## 005 ｜ docs/readme 已完结 ｜ 状态：CLOSED ｜ 提出：Agent A ｜ 更新：2026-12-30T14:50+08:00
"""
    active, closed, latest = pc.parse_log_text(sample, "alpha", agents)
    assert closed == 1, closed
    assert latest == "#005 已完结", latest
    assert [x.ticket_id for x in active] == ["003", "004", "002"], [x.ticket_id for x in active]
    assert [x.status for x in active] == ["needs_owner", "hold", "agent_c"]
    assert active[2].topic == "缓存竞态"
    assert all(x.ticket_id != "999" for x in active)


def test_loose_header_and_missing_file():
    agents = _sample_agents()
    loose = "## 010 ｜ test/demo 格式容错 ｜ 状态：待Claude$22026-12-30T01:00+08:00\n"
    active, _, _ = pc.parse_log_text(loose, "alpha", agents)
    assert len(active) == 1 and active[0].status == "agent_a"

    with tempfile.TemporaryDirectory() as td:
        snap = pc.scan_workspace(
            pc.WorkspaceConfig("missing", "Missing", "", "#FFFFFF", "", Path(td) / "nope.md", Path(td), "*.md"),
            agents,
        )
        assert snap.error and not snap.active


def test_example_config_and_unread_tracker():
    cfg = pc.load_config(Path(__file__).resolve().parent / "config.example.json")
    snaps, totals = pc.scan_all(cfg)
    assert len(snaps) == 2
    assert all(not s.error for s in snaps), [s.error for s in snaps]
    assert totals == {"needs_owner": 1, "hold": 0, "agent_a": 1, "agent_b": 1, "agent_c": 1}, totals
    assert all(s.closed_total == 1 for s in snaps), [s.closed_total for s in snaps]

    # Copy message uses configured template
    msg = build_copy_message(cfg, snaps[0], snaps[0].active[0])
    assert "#" in msg and snaps[0].active[0].topic in msg

    # Unread tracker lights up only on new/status-changed tickets, scoped by workspace
    with tempfile.TemporaryDirectory() as td:
        tracker = UnreadTracker(Path(td) / "state.json", persist=True)
        assert tracker.sync(snaps) is False  # initial baseline has no false alarm
        assert not any(tracker.is_unread("alpha", x.ticket_id) for x in snaps[0].active)

        # Updating timestamp alone must not re-light unread
        snaps[0].active[0].updated = "2026-12-30T23:59+08:00"
        assert tracker.sync(snaps) is False

        # Status handoff lights up ONLY that workspace's ticket
        snaps[0].active[0].status = "agent_b"
        assert tracker.sync(snaps) is True
        assert tracker.workspace_unread_count(snaps[0]) == 1
        assert tracker.workspace_unread_count(snaps[1]) == 0
        assert tracker.mark_read("alpha", snaps[0].active[0].ticket_id) is True
        assert tracker.workspace_unread_count(snaps[0]) == 0


if __name__ == "__main__":
    test_synthetic_parsing()
    test_loose_header_and_missing_file()
    test_example_config_and_unread_tracker()
    print("ALL_OPEN_SOURCE_DASHBOARD_TESTS_PASS")
