# -*- coding: utf-8 -*-
"""Config-driven, strictly read-only Markdown log parser for Triad Live Dashboard.

Extracts ONLY active/pending/held ticket headers (never log body content)
and supports any three AI agents via config.json.
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent

# Standard header:
# ## 001 ｜ topic ｜ 状态：待Agent A ｜ 提出：Agent B ｜ 更新：2026-12-30T14:20+08:00
_HDR_RE = re.compile(
    r"^##\s+(\d{2,})\s*[｜|]\s*(.+?)\s*[｜|]\s*(?:状态|status)[：:]\s*([^\s｜|]+(?:\s+[^\s｜|]+)?)"
    r"(?:\s*[｜|]\s*(?:提出|author)[：:]\s*([^｜|]+?))?"
    r"(?:\s*[｜|]\s*(?:更新|updated)[：:]\s*([^\s｜|]+))?\s*$",
    re.IGNORECASE,
)

# Fallback for compact/malformed headers missing a separator before the timestamp
_HDR_LOOSE_RE = re.compile(
    r"^##\s+(\d{2,})\s*[｜|]\s*(.+?)\s*[｜|]\s*(?:状态|status)[：:]\s*([^\s｜|$]+)",
    re.IGNORECASE,
)

# Archive index row:
# | 001 | topic | 闭环 | Agent A | 2026-12-20T10:00+08:00 | [link](...) |
_INDEX_ROW_RE = re.compile(
    r"^\|\s*(\d{2,}(?:[–-]\d{2,})?)\s*\|\s*(.+?)\s*\|\s*(?:闭环|DONE|CLOSED)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|",
    re.IGNORECASE,
)

_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")

FIXED_STATUS_KEYS = ("needs_owner", "hold")
CLOSED_KEYWORDS = ("闭环", "已完成", "已归档", "DONE", "CLOSED")
OWNER_KEYWORDS = ("拍板", "决策", "人类", "OWNER", "HUMAN", "DECISION")
HOLD_KEYWORDS = ("挂起", "暂停", "阻塞", "搁置", "卡点", "HOLD", "BLOCK", "PAUSE", "STALLED")


@dataclass
class AgentSpec:
    key: str
    label: str
    keywords: List[str]
    fg: str
    bg: str
    border: str
    copy_template: str


@dataclass
class WorkspaceConfig:
    workspace_id: str
    name: str
    subtitle: str
    accent: str
    copy_prefix: str
    log_path: Path
    archive_dir: Path
    archive_glob: str


@dataclass
class DashboardConfig:
    title: str
    header_title: str
    refresh_ms: int
    font_family: str
    agents: List[AgentSpec]
    workspaces: List[WorkspaceConfig]
    config_path: Path
    is_example_fallback: bool = False

    @property
    def status_order(self) -> List[str]:
        return ["needs_owner", "hold"] + [a.key for a in self.agents]

    @property
    def status_style(self) -> Dict[str, Tuple[str, str, str, str]]:
        style: Dict[str, Tuple[str, str, str, str]] = {
            "needs_owner": ("待拍板", "#FF6B8A", "#381824", "#852F4A"),
            "hold": ("挂起", "#FF9AD5", "#381B2E", "#8A3F6D"),
        }
        for a in self.agents:
            style[a.key] = (a.label, a.fg, a.bg, a.border)
        return style

    def agent_map(self) -> Dict[str, AgentSpec]:
        return {a.key: a for a in self.agents}


@dataclass
class TicketItem:
    workspace_id: str
    ticket_id: str
    topic: str
    status: str  # needs_owner / hold / <agent.key>
    raw_status: str
    author: str
    updated: str


@dataclass
class WorkspaceSnapshot:
    workspace_id: str
    name: str
    subtitle: str
    accent: str
    copy_prefix: str
    log_path: Path
    archive_dir: Path
    archive_glob: str
    active: List[TicketItem] = field(default_factory=list)
    counts: Dict[str, int] = field(default_factory=dict)
    closed_total: int = 0
    latest_closed_summary: str = ""
    log_mtime: str = ""
    error: str = ""


def resolve_config_path(explicit: Optional[Path] = None) -> Tuple[Path, bool]:
    if explicit is not None:
        return Path(explicit).expanduser().resolve(), False
    local_cfg = HERE / "config.json"
    if local_cfg.is_file():
        return local_cfg, False
    return HERE / "config.example.json", True


def _resolve_rel(base_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path).expanduser()
    return p if p.is_absolute() else (base_dir / p).resolve()


def load_config(path: Optional[Path] = None) -> DashboardConfig:
    cfg_path, is_example = resolve_config_path(path)
    data = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    base_dir = cfg_path.parent

    agents: List[AgentSpec] = []
    for raw in data.get("agents", []):
        agents.append(
            AgentSpec(
                key=str(raw["key"]).strip(),
                label=str(raw["label"]).strip(),
                keywords=[str(k).strip() for k in raw.get("keywords", []) if str(k).strip()],
                fg=str(raw.get("fg", "#EEF2FA")),
                bg=str(raw.get("bg", "#1D2539")),
                border=str(raw.get("border", "#3E5078")),
                copy_template=str(raw.get("copy_template", "{label}，{prefix}#{id}：{topic}")),
            )
        )

    workspaces: List[WorkspaceConfig] = []
    for raw in data.get("workspaces", []):
        workspaces.append(
            WorkspaceConfig(
                workspace_id=str(raw["id"]).strip(),
                name=str(raw["name"]).strip(),
                subtitle=str(raw.get("subtitle", "")).strip(),
                accent=str(raw.get("accent", "#F7C95B")),
                copy_prefix=str(raw.get("copy_prefix", "")),
                log_path=_resolve_rel(base_dir, str(raw["log_path"])),
                archive_dir=_resolve_rel(base_dir, str(raw.get("archive_dir", "."))),
                archive_glob=str(raw.get("archive_glob", "*.md")),
            )
        )

    return DashboardConfig(
        title=str(data.get("title", "Triad Live Dashboard")),
        header_title=str(data.get("header_title", "三端实时调度看板")),
        refresh_ms=max(1000, int(data.get("refresh_ms", 3000))),
        font_family=str(data.get("font_family", "Microsoft YaHei UI")),
        agents=agents,
        workspaces=workspaces,
        config_path=cfg_path,
        is_example_fallback=is_example,
    )


def normalize_status(raw: str, agents: List[AgentSpec]) -> str:
    s = raw.strip()
    su = s.upper()
    if any(su.startswith(k.upper()) or su == k.upper() for k in CLOSED_KEYWORDS):
        return "closed"
    if any(k.upper() in su for k in OWNER_KEYWORDS):
        return "needs_owner"
    if any(k.upper() in su for k in HOLD_KEYWORDS):
        return "hold"
    # Longest-keyword-first match prevents short aliases from shadowing longer agent names.
    pairs = sorted(
        ((kw.upper(), agent.key) for agent in agents for kw in agent.keywords if kw),
        key=lambda item: -len(item[0]),
    )
    for kw_u, agent_key in pairs:
        if kw_u in su:
            return agent_key
    return "hold"


def clean_topic(topic: str) -> str:
    t = topic.strip()
    t = re.sub(r"^[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\s+", "", t)
    return t.replace("`", "").strip()


def format_relative_time(ts_str: str, now: Optional[dt.datetime] = None) -> str:
    if not ts_str:
        return ""
    now = now or dt.datetime.now().astimezone()
    parsed = None
    for candidate in (ts_str.strip(), ts_str.strip().replace("Z", "+00:00")):
        try:
            parsed = dt.datetime.fromisoformat(candidate)
            break
        except ValueError:
            pass
    if parsed is None:
        return ts_str[:16]
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=now.tzinfo)
    delta = now - parsed
    mins = int(delta.total_seconds() // 60)
    short_dt = parsed.strftime("%m-%d %H:%M")
    if mins < 1:
        return f"{short_dt} · 刚刚"
    if mins < 60:
        return f"{short_dt} · {mins}分钟前"
    hours = mins // 60
    if hours < 24:
        return f"{short_dt} · {hours}小时前"
    days = hours // 24
    return f"{short_dt} · {days}天前"


def parse_log_text(
    text: str, workspace_id: str, agents: List[AgentSpec]
) -> Tuple[List[TicketItem], int, str]:
    """Parse Markdown text ignoring fenced code blocks.

    Returns (active_items, inline_closed_count, latest_closed_summary).
    """
    order_keys = ["needs_owner", "hold"] + [a.key for a in agents]
    order_map = {k: i for i, k in enumerate(order_keys)}

    active: List[TicketItem] = []
    inline_closed = 0
    latest_closed_id = ""
    latest_closed_topic = ""
    fence = ""

    for raw_line in text.splitlines():
        ln = raw_line.rstrip()
        fm = _FENCE_RE.match(ln)
        if fm:
            marker = fm.group(1)
            if not fence:
                fence = marker
            elif ln.strip() == marker and marker.startswith(fence):
                fence = ""
            continue
        if fence:
            continue

        im = _INDEX_ROW_RE.match(ln)
        if im:
            row_id, row_topic = im.group(1).strip(), clean_topic(im.group(2))
            if row_id.isdigit():
                latest_closed_id = row_id
                latest_closed_topic = row_topic
            continue

        m = _HDR_RE.match(ln)
        if m:
            tid, topic, raw_st, author, updated = (
                m.group(1).strip(),
                clean_topic(m.group(2)),
                m.group(3).strip(),
                (m.group(4) or "").strip(),
                (m.group(5) or "").strip(),
            )
        else:
            ml = _HDR_LOOSE_RE.match(ln)
            if not ml:
                continue
            tid, topic, raw_st = (
                ml.group(1).strip(),
                clean_topic(ml.group(2)),
                ml.group(3).strip(),
            )
            author, updated = "", ""

        norm = normalize_status(raw_st, agents)
        if norm == "closed":
            inline_closed += 1
            latest_closed_id = tid
            latest_closed_topic = topic
        else:
            active.append(
                TicketItem(
                    workspace_id=workspace_id,
                    ticket_id=tid,
                    topic=topic,
                    status=norm,
                    raw_status=raw_st,
                    author=author,
                    updated=updated,
                )
            )

    active.sort(key=lambda x: (order_map.get(x.status, 99), -int(x.ticket_id)))
    latest_summary = f"#{latest_closed_id} {latest_closed_topic}" if latest_closed_id else ""
    return active, inline_closed, latest_summary


def _count_archived_closed(archive_dir: Path, pattern: str, agents: List[AgentSpec]) -> int:
    if not archive_dir.is_dir():
        return 0
    total = 0
    for fp_str in glob.glob(str(archive_dir / pattern)):
        try:
            txt = Path(fp_str).read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            continue
        fence = ""
        for raw_line in txt.splitlines():
            ln = raw_line.rstrip()
            fm = _FENCE_RE.match(ln)
            if fm:
                marker = fm.group(1)
                if not fence:
                    fence = marker
                elif ln.strip() == marker and marker.startswith(fence):
                    fence = ""
                continue
            if fence:
                continue
            m = _HDR_RE.match(ln) or _HDR_LOOSE_RE.match(ln)
            if m and normalize_status(m.group(3), agents) == "closed":
                total += 1
    return total


def scan_workspace(ws: WorkspaceConfig, agents: List[AgentSpec]) -> WorkspaceSnapshot:
    status_keys = ["needs_owner", "hold"] + [a.key for a in agents]
    snap = WorkspaceSnapshot(
        workspace_id=ws.workspace_id,
        name=ws.name,
        subtitle=ws.subtitle,
        accent=ws.accent,
        copy_prefix=ws.copy_prefix,
        log_path=ws.log_path,
        archive_dir=ws.archive_dir,
        archive_glob=ws.archive_glob,
        counts={k: 0 for k in status_keys},
    )
    if not snap.log_path.is_file():
        snap.error = f"未找到日志：{snap.log_path}"
        return snap
    try:
        st = snap.log_path.stat()
        snap.log_mtime = dt.datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M")
        text = snap.log_path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as exc:
        snap.error = f"读取重试中：{exc}"
        return snap

    active, inline_closed, latest_summary = parse_log_text(text, snap.workspace_id, agents)
    snap.active = active
    for item in active:
        snap.counts[item.status] = snap.counts.get(item.status, 0) + 1
    archived_closed = _count_archived_closed(snap.archive_dir, snap.archive_glob, agents)
    snap.closed_total = inline_closed + archived_closed
    snap.latest_closed_summary = latest_summary
    return snap


def scan_all(cfg: DashboardConfig) -> Tuple[List[WorkspaceSnapshot], Dict[str, int]]:
    snaps = [scan_workspace(ws, cfg.agents) for ws in cfg.workspaces]
    totals = {k: 0 for k in cfg.status_order}
    for s in snaps:
        for k in totals:
            totals[k] += s.counts.get(k, 0)
    return snaps, totals
