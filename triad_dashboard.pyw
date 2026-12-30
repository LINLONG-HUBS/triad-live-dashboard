# -*- coding: utf-8 -*-
"""Triad Live Dashboard — strictly read-only desktop monitor for any 3 AI agents.

Zero third-party dependencies (stdlib tkinter only). Configure agents and
workspaces in config.json (falls back to config.example.json out of the box).
"""
from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import json
import os
import sys
import tkinter as tk
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import parser_core as pc  # noqa: E402

if sys.platform == "win32":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

UNREAD_STATE_PATH = HERE / "unread_state.json"
FOOT_HINT = "点击任务行复制提醒并标已读 · 仅本地记未读"

COLORS = {
    "bg": "#0E121C",
    "card": "#161C2B",
    "card_border": "#26314A",
    "row": "#1D2539",
    "row_hover": "#25304A",
    "fg": "#EEF2FA",
    "muted": "#8F9DB8",
    "subtle": "#606E8A",
    "green": "#3EDB8E",
    "green_bg": "#132E27",
    "green_border": "#21594A",
    "btn": "#1F283E",
    "btn_active": "#2D3A58",
    "pin_on_bg": "#3A2E14",
    "pin_on_fg": "#F7C95B",
    "foot_bg": "#0A0D15",
}


def _apply_dark_titlebar(root: tk.Tk) -> None:
    if sys.platform != "win32":
        return
    try:
        root.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        val = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)
            )
    except Exception:
        pass


def _truncate(text: str, max_chars: int) -> str:
    return text if len(text) <= max_chars else text[: max_chars - 1] + "…"


def _flash_taskbar(root: tk.Tk) -> None:
    if sys.platform != "win32":
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id()) or root.winfo_id()

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint),
                ("hwnd", ctypes.c_void_p),
                ("dwFlags", ctypes.c_uint),
                ("uCount", ctypes.c_uint),
                ("dwTimeout", ctypes.c_uint),
            ]

        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 2 | 12, 3, 0)
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass


def build_copy_message(cfg: pc.DashboardConfig, ws: pc.WorkspaceSnapshot, item: pc.TicketItem) -> str:
    prefix = ws.copy_prefix
    tid = item.ticket_id
    topic = item.topic.strip()
    agent = cfg.agent_map().get(item.status)
    if agent is not None:
        return agent.copy_template.format(
            prefix=prefix,
            id=tid,
            topic=topic,
            label=agent.label,
            workspace=ws.name,
        )
    if item.status == "needs_owner":
        return f"{prefix}#{tid} 等待拍板：{topic}"
    if item.status == "hold":
        return f"{prefix}#{tid} 当前挂起：{topic}"
    return f"{prefix}#{tid}（{item.status}）：{topic}"


def _ticket_key(workspace_id: str, ticket_id: str) -> str:
    return f"{workspace_id}:{ticket_id}"


class UnreadTracker:
    """Tracks per-ticket new/handoff events locally in unread_state.json."""

    def __init__(self, path: Path, persist: bool = True) -> None:
        self.path = path
        self.persist = persist
        self.initialized = False
        self.seen: Dict[str, str] = {}
        self.unread: Set[str] = set()
        if persist and path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.seen = dict(data.get("seen", {}))
                self.unread = set(data.get("unread", []))
                self.initialized = True
            except Exception:
                self.seen = {}
                self.unread = set()
                self.initialized = False

    def _save(self) -> None:
        if not self.persist:
            return
        try:
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(
                    {"seen": self.seen, "unread": sorted(self.unread)},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            os.replace(tmp, self.path)
        except Exception:
            pass

    def sync(self, snaps: List[pc.WorkspaceSnapshot]) -> bool:
        live_keys: Dict[str, str] = {}
        for s in snaps:
            for item in s.active:
                live_keys[_ticket_key(s.workspace_id, item.ticket_id)] = item.status

        if not self.initialized:
            self.seen = live_keys
            self.unread = set()
            self.initialized = True
            self._save()
            return False

        changed = False
        got_new_unread = False

        for k in [k for k in self.seen if k not in live_keys]:
            del self.seen[k]
            self.unread.discard(k)
            changed = True
        for k in [k for k in self.unread if k not in live_keys]:
            self.unread.discard(k)
            changed = True

        for k, status in live_keys.items():
            if self.seen.get(k) != status:
                self.seen[k] = status
                if k not in self.unread:
                    self.unread.add(k)
                    got_new_unread = True
                changed = True

        if changed:
            self._save()
        return got_new_unread

    def mark_read(self, workspace_id: str, ticket_id: str) -> bool:
        k = _ticket_key(workspace_id, ticket_id)
        if k in self.unread:
            self.unread.discard(k)
            self._save()
            return True
        return False

    def mark_all_read(self) -> bool:
        if self.unread:
            self.unread.clear()
            self._save()
            return True
        return False

    def is_unread(self, workspace_id: str, ticket_id: str) -> bool:
        return _ticket_key(workspace_id, ticket_id) in self.unread

    def workspace_unread_count(self, snap: pc.WorkspaceSnapshot) -> int:
        return sum(1 for item in snap.active if self.is_unread(snap.workspace_id, item.ticket_id))


class TriadDashboard(tk.Tk):
    def __init__(self, cfg: pc.DashboardConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.status_order = cfg.status_order
        self.status_style = cfg.status_style
        self.font_family = cfg.font_family
        self.pinned = False
        self._last_sig = None
        self._status_flash_after = None
        self.tracker = UnreadTracker(UNREAD_STATE_PATH, persist=(not cfg.is_example_fallback))
        if cfg.is_example_fallback:
            self.tracker.initialized = True
            self.tracker.unread = {"alpha:003", "beta:004"}

        dpi = self.winfo_fpixels("1i")
        self.scale = max(1.0, min(2.5, dpi / 96.0))
        win_w = int(680 * self.scale)
        win_h = int(590 * self.scale)

        self.title(cfg.title)
        self.configure(bg=COLORS["bg"])
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        self.geometry(f"{win_w}x{win_h}+{max(20, (sw - win_w) // 2)}+{max(20, (sh - win_h) // 2)}")
        self.minsize(int(580 * self.scale), int(460 * self.scale))

        ico = HERE / "icon.ico"
        if ico.is_file():
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        self._build_layout()
        _apply_dark_titlebar(self)
        self.refresh_now(force=True)
        self.after(cfg.refresh_ms, self._poll)

    def _px(self, v: int) -> int:
        return max(1, int(round(v * self.scale)))

    def _build_layout(self) -> None:
        p18, p12, p8 = self._px(18), self._px(12), self._px(8)

        hdr = tk.Frame(self, bg=COLORS["bg"], padx=p18, pady=self._px(14))
        hdr.pack(fill="x")

        right = tk.Frame(hdr, bg=COLORS["bg"])
        right.pack(side="right")

        self.ref_btn = tk.Button(
            right, text="↻ 刷新", command=lambda: self.refresh_now(force=True),
            font=(self.font_family, 9), fg=COLORS["fg"], bg=COLORS["btn"],
            activebackground=COLORS["btn_active"], activeforeground=COLORS["fg"],
            relief="flat", bd=0, padx=self._px(10), pady=self._px(4), cursor="hand2",
        )
        self.ref_btn.pack(side="right")

        self.pin_btn = tk.Button(
            right, text="置顶", command=self._toggle_pin,
            font=(self.font_family, 9), fg=COLORS["fg"], bg=COLORS["btn"],
            activebackground=COLORS["btn_active"], activeforeground=COLORS["fg"],
            relief="flat", bd=0, padx=self._px(10), pady=self._px(4), cursor="hand2",
        )
        self.pin_btn.pack(side="right", padx=(0, p8))

        self.read_all_btn = tk.Button(
            right, text="全部已读", command=self._mark_all_read,
            font=(self.font_family, 9), fg=COLORS["muted"], bg=COLORS["btn"],
            activebackground=COLORS["btn_active"], activeforeground=COLORS["fg"],
            relief="flat", bd=0, padx=self._px(9), pady=self._px(4), cursor="hand2",
        )
        self.read_all_btn.pack(side="right", padx=(0, p8))

        left = tk.Frame(hdr, bg=COLORS["bg"])
        left.pack(side="left", fill="x", expand=True)
        tk.Label(
            left, text=self.cfg.header_title,
            font=(self.font_family, 13, "bold"), fg=COLORS["fg"], bg=COLORS["bg"],
        ).pack(side="left")

        mode_tag = "  ● 示例模式" if self.cfg.is_example_fallback else f"  ● 只读 · {self.cfg.refresh_ms // 1000}s 刷新"
        tk.Label(
            left, text=mode_tag,
            font=(self.font_family, 9), fg=COLORS["green"], bg=COLORS["bg"],
        ).pack(side="left", padx=(self._px(6), 0), pady=(self._px(2), 0))

        self.unread_pill = tk.Label(
            left, text="", font=(self.font_family, 8, "bold"),
            fg=COLORS["green"], bg=COLORS["green_bg"],
            highlightthickness=1, highlightbackground=COLORS["green_border"],
            padx=self._px(7), pady=self._px(2),
        )

        kpi_wrap = tk.Frame(self, bg=COLORS["bg"], padx=p18, pady=0)
        kpi_wrap.pack(fill="x")
        self.kpi_cards: Dict[str, Tuple[tk.Frame, tk.Label, tk.Label]] = {}
        for idx, st_key in enumerate(self.status_order):
            lbl_text, _, _, _ = self.status_style[st_key]
            card = tk.Frame(
                kpi_wrap, bg=COLORS["card"], highlightthickness=1,
                highlightbackground=COLORS["card_border"],
                padx=self._px(6), pady=self._px(8),
            )
            card.grid(row=0, column=idx, sticky="nsew", padx=(0 if idx == 0 else p8, 0))
            kpi_wrap.grid_columnconfigure(idx, weight=1, uniform="kpi")
            num_lbl = tk.Label(card, text="0", font=(self.font_family, 16, "bold"), fg=COLORS["subtle"], bg=COLORS["card"])
            num_lbl.pack()
            name_lbl = tk.Label(card, text=lbl_text, font=(self.font_family, 9), fg=COLORS["muted"], bg=COLORS["card"])
            name_lbl.pack(pady=(self._px(2), 0))
            self.kpi_cards[st_key] = (card, num_lbl, name_lbl)

        foot = tk.Frame(self, bg=COLORS["foot_bg"], padx=p18, pady=self._px(7))
        foot.pack(fill="x", side="bottom")
        self.foot_right = tk.Label(
            foot,
            text="未找到 config.json · 复制 config.example.json 即可接入你的工作区" if self.cfg.is_example_fallback else FOOT_HINT,
            font=(self.font_family, 8), fg=COLORS["subtle"], bg=COLORS["foot_bg"],
        )
        self.foot_right.pack(side="right")
        self.foot_left = tk.Label(foot, text="正在扫描工作区日志…", font=(self.font_family, 8), fg=COLORS["muted"], bg=COLORS["foot_bg"])
        self.foot_left.pack(side="left")

        body_outer = tk.Frame(self, bg=COLORS["bg"], padx=p18, pady=p12)
        body_outer.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(body_outer, bg=COLORS["bg"], highlightthickness=0, bd=0)
        self.scrollbar = tk.Scrollbar(body_outer, orient="vertical", command=self.canvas.yview)
        self.cards_frame = tk.Frame(self.canvas, bg=COLORS["bg"])
        self.cards_frame.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas_win = self.canvas.create_window((0, 0), window=self.cards_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.canvas_win, width=e.width))
        self.canvas.pack(side="left", fill="both", expand=True)
        self.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_mousewheel(self, event) -> None:
        bbox = self.canvas.bbox("all")
        if bbox and bbox[3] > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _toggle_pin(self) -> None:
        self.pinned = not self.pinned
        self.attributes("-topmost", self.pinned)
        if self.pinned:
            self.pin_btn.configure(bg=COLORS["pin_on_bg"], fg=COLORS["pin_on_fg"], text="★ 已置顶")
        else:
            self.pin_btn.configure(bg=COLORS["btn"], fg=COLORS["fg"], text="置顶")

    def _open_folder(self, path: Path) -> None:
        try:
            target = str(path.parent)
            if sys.platform == "win32":
                os.startfile(target)  # type: ignore[attr-defined]
            else:
                import subprocess
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.Popen([opener, target])
        except Exception as exc:
            self._flash_status(f"打开目录失败：{exc}")

    def _mark_all_read(self) -> None:
        if self.tracker.mark_all_read():
            self._flash_status("全部光点已标为已读")
            self.refresh_now(force=True)
        else:
            self._flash_status("当前没有未读动态")

    def _copy_ticket_hint(self, ws: pc.WorkspaceSnapshot, item: pc.TicketItem) -> None:
        text = build_copy_message(self.cfg, ws, item)
        cleared = self.tracker.mark_read(ws.workspace_id, item.ticket_id)
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            suffix = "（已读）" if cleared else ""
            self._flash_status(f"已复制 #{item.ticket_id}{suffix}：{text[:24]}…")
        except Exception:
            pass
        if cleared:
            self.refresh_now(force=True)

    def _flash_status(self, msg: str) -> None:
        self.foot_right.configure(text=msg, fg=COLORS["green"])
        if self._status_flash_after is not None:
            self.after_cancel(self._status_flash_after)
        self._status_flash_after = self.after(
            3000,
            lambda: self.foot_right.configure(text=FOOT_HINT, fg=COLORS["subtle"]),
        )

    def _poll(self) -> None:
        self.refresh_now(force=False)
        self.after(self.cfg.refresh_ms, self._poll)

    def refresh_now(self, force: bool = False) -> None:
        snaps, totals = pc.scan_all(self.cfg)
        now_str = dt.datetime.now().strftime("%H:%M:%S")
        self.foot_left.configure(text=f"上次扫描 {now_str} · {len(snaps)} 工作区 / {len(self.cfg.agents)} 端")

        if not self.cfg.is_example_fallback:
            if self.tracker.sync(snaps):
                _flash_taskbar(self)

        total_unread = sum(self.tracker.workspace_unread_count(s) for s in snaps)

        sig = (
            tuple(sorted(totals.items())),
            tuple(sorted(self.tracker.unread)),
            tuple(
                (
                    s.workspace_id, s.error, s.closed_total, s.log_mtime, s.latest_closed_summary,
                    tuple((x.ticket_id, x.status, x.topic, x.author, x.updated) for x in s.active),
                )
                for s in snaps
            ),
        )
        if not force and sig == self._last_sig:
            return
        self._last_sig = sig

        if total_unread > 0:
            self.unread_pill.configure(text=f"● {total_unread} 未读")
            self.unread_pill.pack(side="left", padx=(self._px(10), 0))
            self.read_all_btn.configure(fg=COLORS["green"], bg=COLORS["green_bg"])
        else:
            self.unread_pill.pack_forget()
            self.read_all_btn.configure(fg=COLORS["muted"], bg=COLORS["btn"])

        for st_key in self.status_order:
            card, num_lbl, name_lbl = self.kpi_cards[st_key]
            val = totals.get(st_key, 0)
            _, fg_col, bg_tint, border_col = self.status_style[st_key]
            num_lbl.configure(text=str(val))
            if val > 0:
                card.configure(bg=bg_tint, highlightbackground=border_col)
                num_lbl.configure(fg=fg_col, bg=bg_tint)
                name_lbl.configure(fg=COLORS["fg"], bg=bg_tint)
            else:
                card.configure(bg=COLORS["card"], highlightbackground=COLORS["card_border"])
                num_lbl.configure(fg=COLORS["subtle"], bg=COLORS["card"])
                name_lbl.configure(fg=COLORS["muted"], bg=COLORS["card"])

        for child in self.cards_frame.winfo_children():
            child.destroy()

        for idx, snap in enumerate(snaps):
            self._render_workspace_card(snap, pad_top=(0 if idx == 0 else self._px(12)))

        self.update_idletasks()
        bbox = self.canvas.bbox("all")
        if bbox and bbox[3] > self.canvas.winfo_height():
            self.scrollbar.pack(side="right", fill="y")
        else:
            self.scrollbar.pack_forget()

    def _render_workspace_card(self, snap: pc.WorkspaceSnapshot, pad_top: int) -> None:
        has_active = len(snap.active) > 0
        border = "#3E5078" if has_active else COLORS["card_border"]
        outer = tk.Frame(
            self.cards_frame, bg=COLORS["card"], highlightthickness=1,
            highlightbackground=border, padx=self._px(14), pady=self._px(12),
        )
        outer.pack(fill="x", pady=(pad_top, 0))

        row1 = tk.Frame(outer, bg=COLORS["card"])
        row1.pack(fill="x")
        tk.Button(
            row1, text="日志目录", command=lambda p=snap.log_path: self._open_folder(p),
            font=(self.font_family, 8), fg=COLORS["muted"], bg=COLORS["btn"],
            activebackground=COLORS["btn_active"], activeforeground=COLORS["fg"],
            relief="flat", bd=0, padx=self._px(8), pady=self._px(2), cursor="hand2",
        ).pack(side="right")

        tk.Label(row1, text="◆", font=(self.font_family, 10), fg=snap.accent, bg=COLORS["card"]).pack(side="left", padx=(0, self._px(6)))
        tk.Label(row1, text=snap.name, font=(self.font_family, 11, "bold"), fg=COLORS["fg"], bg=COLORS["card"]).pack(side="left")

        if snap.error:
            pill_txt, pill_fg, pill_bg = "读取异常", "#FF6B8A", "#381824"
        elif has_active:
            pill_txt, pill_fg, pill_bg = f"{len(snap.active)} 条进行中", "#F7C95B", "#342B15"
        else:
            pill_txt, pill_fg, pill_bg = "全线清零", COLORS["green"], COLORS["green_bg"]

        tk.Label(row1, text=pill_txt, font=(self.font_family, 8, "bold"), fg=pill_fg, bg=pill_bg, padx=self._px(7), pady=self._px(2)).pack(side="left", padx=(self._px(10), 0))

        ws_unread = self.tracker.workspace_unread_count(snap)
        if ws_unread > 0:
            tk.Label(
                row1, text=f"● {ws_unread} 条新动态", font=(self.font_family, 8, "bold"),
                fg=COLORS["green"], bg=COLORS["green_bg"],
                highlightthickness=1, highlightbackground=COLORS["green_border"],
                padx=self._px(7), pady=self._px(2),
            ).pack(side="left", padx=(self._px(6), 0))

        meta = f"{snap.subtitle}   ·   已闭环 {snap.closed_total}   ·   更新 {snap.log_mtime or '-'}"
        tk.Label(outer, text=meta, font=(self.font_family, 8), fg=COLORS["muted"], bg=COLORS["card"], anchor="w").pack(fill="x", pady=(self._px(4), 0))
        tk.Frame(outer, bg=COLORS["card_border"], height=1).pack(fill="x", pady=(self._px(8), self._px(9)))

        if snap.error:
            tk.Label(outer, text=f"！ {snap.error}", font=(self.font_family, 9), fg="#FF6B8A", bg=COLORS["card"], anchor="w").pack(fill="x")
            return

        if not snap.active:
            idle_row = tk.Frame(
                outer, bg=COLORS["green_bg"], highlightthickness=1,
                highlightbackground=COLORS["green_border"], padx=self._px(12), pady=self._px(9),
            )
            idle_row.pack(fill="x")
            tk.Label(idle_row, text="✓  当前无待办或挂起 · 三端待命中", font=(self.font_family, 9, "bold"), fg=COLORS["green"], bg=COLORS["green_bg"], anchor="w").pack(fill="x")
            if snap.latest_closed_summary:
                tk.Label(outer, text=f"最近闭环：{_truncate(snap.latest_closed_summary, 38)}", font=(self.font_family, 8), fg=COLORS["muted"], bg=COLORS["card"], anchor="w").pack(fill="x", pady=(self._px(6), 0))
            return

        for idx, item in enumerate(snap.active):
            self._render_ticket_row(outer, snap, item, pad_top=(0 if idx == 0 else self._px(7)))

    def _render_ticket_row(self, parent: tk.Frame, ws: pc.WorkspaceSnapshot, item: pc.TicketItem, pad_top: int) -> None:
        lbl_text, fg_col, bg_tint, border_col = self.status_style.get(
            item.status, (item.status, "#EEF2FA", "#263047", "#3E5078")
        )
        is_unread = self.tracker.is_unread(ws.workspace_id, item.ticket_id)
        row = tk.Frame(
            parent, bg=COLORS["row"], highlightthickness=(2 if is_unread else 1),
            highlightbackground=(fg_col if is_unread else border_col),
            padx=self._px(10), pady=self._px(8), cursor="hand2",
        )
        row.pack(fill="x", pady=(pad_top, 0))

        badge = tk.Label(row, text=lbl_text, font=(self.font_family, 9, "bold"), fg=fg_col, bg=bg_tint, width=10, pady=self._px(3))
        badge.pack(side="left", padx=(0, self._px(10)))

        mid = tk.Frame(row, bg=COLORS["row"])
        mid.pack(side="left", fill="x", expand=True)

        title_row = tk.Frame(mid, bg=COLORS["row"])
        title_row.pack(fill="x")

        dot_lbl = None
        if is_unread:
            dot_lbl = tk.Label(title_row, text="●", font=(self.font_family, 10, "bold"), fg=fg_col, bg=COLORS["row"])
            dot_lbl.pack(side="left", padx=(0, self._px(5)))

        title_lbl = tk.Label(
            title_row, text=f"#{item.ticket_id}  {_truncate(item.topic, 30)}",
            font=(self.font_family, 9, "bold"), fg=COLORS["fg"], bg=COLORS["row"], anchor="w",
        )
        title_lbl.pack(side="left", fill="x", expand=True)

        sub_parts = []
        if is_unread:
            sub_parts.append("新动态 · 点我标已读")
        if item.author:
            sub_parts.append(f"提出：{item.author}")
        if item.raw_status != item.status and item.raw_status != lbl_text:
            sub_parts.append(f"原标：{item.raw_status}")
        if item.updated:
            sub_parts.append(pc.format_relative_time(item.updated))
        sub_lbl = tk.Label(
            mid, text="  ·  ".join(sub_parts) if sub_parts else "进行中",
            font=(self.font_family, 8), fg=(fg_col if is_unread else COLORS["muted"]), bg=COLORS["row"], anchor="w",
        )
        sub_lbl.pack(fill="x", pady=(self._px(2), 0))

        hover_widgets = [row, mid, title_row, title_lbl, sub_lbl]
        if dot_lbl is not None:
            hover_widgets.append(dot_lbl)

        def _on_click(_e=None) -> None:
            self._copy_ticket_hint(ws, item)

        def _on_enter(_e=None) -> None:
            for w in hover_widgets:
                w.configure(bg=COLORS["row_hover"])

        def _on_leave(_e=None) -> None:
            for w in hover_widgets:
                w.configure(bg=COLORS["row"])

        for w in hover_widgets + [badge]:
            w.bind("<Button-1>", _on_click)
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Triad Live Dashboard (read-only)")
    parser.add_argument("--config", type=Path, default=None, help="Path to config.json")
    parser.add_argument("--self-test", action="store_true", help="Validate config and exit")
    args = parser.parse_args(argv)

    cfg = pc.load_config(args.config)
    if args.self_test:
        snaps, totals = pc.scan_all(cfg)
        print(json.dumps({
            "workspaces": len(snaps),
            "agents": [a.key for a in cfg.agents],
            "totals": totals,
            "errors": [s.error for s in snaps if s.error],
        }, ensure_ascii=False))
        return 0 if not any(s.error for s in snaps) else 1

    app = TriadDashboard(cfg)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
