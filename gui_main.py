from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from contextlib import asynccontextmanager
from pathlib import Path
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from tkinter import filedialog, messagebox, ttk
from typing import Any, Iterable
from urllib.parse import urlsplit

from src.application import TikTokDownloader
from src.application.main_terminal import TikTok
from src.config import Settings
from src.custom import PROJECT_ROOT
from src.downloader import BilibiliDownloader
from src.downloader.download import DownloadOutcome
from src.gui_edition.account_batch import (
    AccountPreview,
    BatchSelection,
    StopReason,
    parse_limit,
    preview_homepage,
)
from src.interface.douyin_session import SessionState, verify_configured_session
from src.interface.search import Search as SearchInterface
from src.tools import ColorfulConsole, GuiConsole, beautify_string


class DouKGuiApp:
    """DouK-Downloader 图形界面。"""

    URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
    COLORS = {
        "background": "#F3F6FB",
        "surface": "#FFFFFF",
        "surface_alt": "#F8FAFD",
        "border": "#DCE4F0",
        "text": "#172033",
        "muted": "#667085",
        "primary": "#2563EB",
        "primary_hover": "#1D4ED8",
        "primary_pressed": "#1E40AF",
        "secondary": "#E8EEF8",
        "secondary_hover": "#DCE6F5",
        "header": "#17233C",
        "success": "#16A34A",
        "warning": "#D97706",
        "selection": "#DBEAFE",
    }

    def __init__(self, root_tk: tk.Tk) -> None:
        self.root = root_tk
        self.root.title("DouK Downloader")
        width = min(1180, self.root.winfo_screenwidth() - 44)
        height = min(780, self.root.winfo_screenheight() - 98)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(670, 500)
        self.busy = False
        self.closing = False
        self.exit_after_login = False
        self.login_generation = 0
        self.login_control = None
        self.preview_cancel = None
        self.notifications = SimpleQueue()
        self.layout_path = PROJECT_ROOT / "gui-layout.json"
        try:
            layout = json.loads(self.layout_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            layout = {}
        self.layout = layout if isinstance(layout, dict) else {}
        self.root.configure(background=self.COLORS["background"])
        self._configure_styles()

        self.settings = Settings(PROJECT_ROOT, console=ColorfulConsole(debug=False))
        self.settings_data = self.settings.read()

        self.search_mode_map = {
            SearchInterface.search_params[i].note: i for i in range(4)
        }
        self.search_sort_map = self._reverse_option_map(SearchInterface.sort_type_help)
        self.search_publish_map = self._reverse_option_map(
            SearchInterface.publish_time_help
        )
        self.search_duration_map = self._reverse_option_map(
            SearchInterface.duration_help
        )
        self.search_range_map = self._reverse_option_map(
            SearchInterface.search_range_help
        )
        self.search_content_type_map = self._reverse_option_map(
            SearchInterface.content_type_help
        )
        self.search_user_fans_map = self._reverse_option_map(
            SearchInterface.douyin_user_fans_help
        )
        self.search_user_type_map = self._reverse_option_map(
            SearchInterface.douyin_user_type_help
        )

        self.accounts_data: list[AccountPreview] = []
        self.selected_accounts: set[int] = set()
        self.preview_signature = None

        self.path_var = tk.StringVar(value=self.settings_data.get("root", ""))
        self.storage_format_var = tk.StringVar(
            value=self.settings_data.get("storage_format") or "xlsx"
        )
        self.login_state_var = tk.StringVar()
        self.status_var = tk.StringVar(value="就绪")

        self.range_var = tk.StringVar(value="前 50 条")
        self.custom_range_var = tk.StringVar(value="1")
        self.accounts_count_var = tk.StringVar(value="账号（0）")
        self.batch_summary = tk.StringVar(value="勾选账号后显示待下载数量")
        self.preview_label = tk.StringVar(value="作品预览")
        self.download_image_var = tk.BooleanVar(value=True)
        self.download_video_var = tk.BooleanVar(value=True)
        self.download_cover_var = tk.BooleanVar(
            value=bool(self.settings_data.get("static_cover", False))
        )
        self.overwrite_var = tk.BooleanVar(value=False)

        self.search_mode_var = tk.StringVar(
            value=next(iter(self.search_mode_map.keys()))
        )
        self.search_keyword_var = tk.StringVar()
        self.search_pages_var = tk.StringVar(value="1")
        self.search_sort_var = tk.StringVar(
            value=next(iter(self.search_sort_map.keys()))
        )
        self.search_publish_var = tk.StringVar(
            value=next(iter(self.search_publish_map.keys()))
        )
        self.search_duration_var = tk.StringVar(
            value=next(iter(self.search_duration_map.keys()))
        )
        self.search_range_var = tk.StringVar(
            value=next(iter(self.search_range_map.keys()))
        )
        self.search_content_type_var = tk.StringVar(
            value=next(iter(self.search_content_type_map.keys()))
        )
        self.search_user_fans_var = tk.StringVar(
            value=next(iter(self.search_user_fans_map.keys()))
        )
        self.search_user_type_var = tk.StringVar(
            value=next(iter(self.search_user_type_map.keys()))
        )

        self.comment_reply_var = tk.BooleanVar(value=True)
        self.comment_pages_var = tk.StringVar(value="")

        self.single_quality_var = tk.StringVar(value="最佳画质")
        self.single_cover_var = tk.BooleanVar(value=False)

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.root.after(45, self._dispatch_notifications)
        self._refresh_login_state()

    @staticmethod
    def _reverse_option_map(options: dict[int, str]) -> dict[str, int]:
        return {str(label): key for key, label in options.items()}

    def _configure_styles(self) -> None:
        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        c = self.COLORS
        base_font = ("Microsoft YaHei UI", 10)
        strong_font = ("Microsoft YaHei UI", 10, "bold")
        self.root.option_add("*Font", base_font)
        self.root.option_add("*TCombobox*Listbox.font", base_font)

        self.style.configure(
            ".",
            font=base_font,
            background=c["background"],
            foreground=c["text"],
        )
        self.style.configure("TFrame", background=c["surface"])
        self.style.configure("Surface.TFrame", background=c["surface"])
        self.style.configure("Header.TFrame", background=c["header"])
        self.style.configure("TLabel", background=c["surface"], foreground=c["text"])
        self.style.configure(
            "HeaderTitle.TLabel",
            background=c["header"],
            foreground="#FFFFFF",
            font=("Microsoft YaHei UI", 18, "bold"),
        )
        self.style.configure(
            "HeaderSubtitle.TLabel",
            background=c["header"],
            foreground="#B9C6DA",
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "HeaderStatus.TLabel",
            background="#223453",
            foreground="#DDE9FA",
            font=strong_font,
            padding=(12, 7),
        )
        self.style.configure(
            "CardTitle.TLabel",
            background=c["surface"],
            foreground=c["text"],
            font=("Microsoft YaHei UI", 12, "bold"),
        )
        self.style.configure(
            "CardSubtitle.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "Muted.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "PageTitle.TLabel",
            background=c["surface"],
            foreground=c["text"],
            font=("Microsoft YaHei UI", 16, "bold"),
        )
        self.style.configure(
            "PageSubtitle.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "SurfaceMuted.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "MetricValue.TLabel",
            background=c["surface"],
            foreground=c["primary"],
            font=("Microsoft YaHei UI", 14, "bold"),
        )

        self.style.configure(
            "TLabelframe",
            background=c["surface"],
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
            borderwidth=1,
            relief="solid",
            padding=(14, 10),
        )
        self.style.configure(
            "TLabelframe.Label",
            background=c["surface"],
            foreground=c["text"],
            font=strong_font,
            padding=(2, 0, 6, 4),
        )
        self.style.configure(
            "TEntry",
            fieldbackground=c["surface_alt"],
            foreground=c["text"],
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
            insertcolor=c["text"],
            padding=(9, 7),
        )
        self.style.map(
            "TEntry",
            bordercolor=[("focus", c["primary"])],
            lightcolor=[("focus", c["primary"])],
            darkcolor=[("focus", c["primary"])],
        )
        self.style.configure(
            "TCombobox",
            fieldbackground=c["surface_alt"],
            background=c["surface_alt"],
            foreground=c["text"],
            arrowcolor=c["muted"],
            bordercolor=c["border"],
            lightcolor=c["border"],
            darkcolor=c["border"],
            padding=(8, 6),
        )
        self.style.map(
            "TCombobox",
            fieldbackground=[("readonly", c["surface_alt"])],
            selectbackground=[("readonly", c["surface_alt"])],
            selectforeground=[("readonly", c["text"])],
            bordercolor=[("focus", c["primary"])],
        )
        self.style.configure(
            "TCheckbutton",
            background=c["surface"],
            foreground=c["text"],
            padding=(2, 3),
        )
        self.style.map(
            "TCheckbutton",
            background=[("active", c["surface"])],
            indicatorcolor=[
                ("selected", c["primary"]),
                ("!selected", c["surface_alt"]),
            ],
        )

        self.style.configure(
            "TButton",
            background=c["secondary"],
            foreground=c["text"],
            borderwidth=0,
            focusthickness=0,
            padding=(14, 8),
            font=strong_font,
        )
        self.style.map(
            "TButton",
            background=[
                ("active", c["secondary_hover"]),
                ("pressed", c["border"]),
                ("disabled", "#EDF1F7"),
            ],
            foreground=[("disabled", "#98A2B3")],
        )
        self.style.configure(
            "Primary.TButton",
            background=c["primary"],
            foreground="#FFFFFF",
            padding=(18, 9),
            font=strong_font,
        )
        self.style.map(
            "Primary.TButton",
            background=[
                ("active", c["primary_hover"]),
                ("pressed", c["primary_pressed"]),
                ("disabled", "#A9BDEB"),
            ],
            foreground=[("disabled", "#F5F7FC")],
        )
        self.style.configure(
            "Ghost.TButton",
            background=c["surface"],
            foreground=c["muted"],
            padding=(10, 6),
        )
        self.style.map(
            "Ghost.TButton",
            background=[("active", c["surface_alt"])],
            foreground=[("active", c["primary"])],
        )
        self.style.configure(
            "Compact.Ghost.TButton",
            background=c["surface"],
            foreground=c["muted"],
            padding=(8, 2),
            font=base_font,
        )
        self.style.map(
            "Compact.Ghost.TButton",
            background=[("active", c["surface_alt"])],
            foreground=[("active", c["primary"])],
        )

        self.style.configure(
            "TNotebook",
            background=c["background"],
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        self.style.configure(
            "TNotebook.Tab",
            background="#E8EDF5",
            foreground=c["muted"],
            borderwidth=0,
            padding=(18, 10),
            font=strong_font,
        )
        self.style.map(
            "TNotebook.Tab",
            background=[
                ("selected", c["surface"]),
                ("active", c["secondary_hover"]),
            ],
            foreground=[
                ("selected", c["primary"]),
                ("active", c["text"]),
            ],
            expand=[("selected", (0, 0, 0, 2))],
        )
        self.style.configure(
            "Status.TFrame",
            background=c["surface"],
            bordercolor=c["border"],
            borderwidth=1,
            relief="solid",
        )
        self.style.configure(
            "Status.TLabel",
            background=c["surface"],
            foreground=c["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.style.configure(
            "StatusDot.TLabel",
            background=c["surface"],
            foreground=c["success"],
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.style.configure(
            "Vertical.TScrollbar",
            background=c["secondary"],
            troughcolor=c["surface_alt"],
            bordercolor=c["surface_alt"],
            arrowcolor=c["muted"],
        )

    def _build_ui(self) -> None:
        toolbar = ttk.Frame(self.root, style="Header.TFrame", padding=(12, 4))
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="DouK Downloader", style="HeaderTitle.TLabel").pack(
            side="left"
        )
        self.login_button = ttk.Button(
            toolbar, text="登录 / 更新抖音", command=self._on_login_clicked
        )
        self.login_button.pack(side="right")
        ttk.Label(
            toolbar, textvariable=self.login_state_var, style="HeaderStatus.TLabel"
        ).pack(side="right", padx=(8, 6))

        path_frame = ttk.Frame(self.root, padding=(8, 4))
        path_frame.pack(fill="x", padx=8, pady=(3, 4))
        self._build_path_frame(path_frame)

        self.login_controls = ttk.Frame(self.root, padding=(8, 2))
        self.login_message = tk.StringVar()
        ttk.Label(
            self.login_controls, textvariable=self.login_message, wraplength=475
        ).pack(side="left", fill="x", expand=True)
        self.login_cancel_button = ttk.Button(
            self.login_controls, text="取消登录", command=self._cancel_login
        )
        self.login_cancel_button.pack(side="right")
        self.login_check_button = ttk.Button(
            self.login_controls, text="我已完成，重新检查", command=self._recheck_login
        )
        self.login_check_button.pack(side="right", padx=5)

        self.workspace = tk.PanedWindow(
            self.root,
            orient=tk.VERTICAL,
            sashwidth=10,
            sashrelief="raised",
            showhandle=True,
            handlesize=9,
            sashcursor="sb_v_double_arrow",
            bg="#8A9BBA",
            bd=0,
            opaqueresize=True,
        )
        self.notebook = ttk.Notebook(self.workspace)
        for label, build in (
            ("单个素材", self._build_single_tab),
            ("主页批量", self._build_account_tab),
            ("搜索采集", self._build_search_tab),
            ("评论采集", self._build_comment_tab),
            ("账号信息", self._build_user_tab),
        ):
            tab = ttk.Frame(self.notebook)
            self.notebook.add(tab, text=label)
            build(tab if label == "主页批量" else self._scrollable_tab(tab))
            if label == "主页批量":
                self.notebook.select(tab)

        self.log_frame = ttk.Frame(self.workspace, padding=(5, 0, 5, 4))
        log_header = ttk.Frame(self.log_frame)
        log_header.pack(fill="x")
        ttk.Label(log_header, text="运行日志", style="CardTitle.TLabel").pack(
            side="left"
        )
        for label, command in (
            ("清空", self._clear_log),
            ("回到最新", lambda: self.log_text.see(tk.END)),
            ("复制日志", self._copy_log),
        ):
            ttk.Button(
                log_header, text=label, command=command, style="Compact.Ghost.TButton"
            ).pack(side="right")
        self.log_text = self._scrolling_text(self.log_frame, height=4, readonly=True)
        self.workspace.add(self.notebook, minsize=290, stretch="always")
        self.workspace.add(self.log_frame, minsize=85, stretch="never")
        self.workspace.bind("<ButtonRelease-1>", self._remember_layout, add="+")

        footer = ttk.Frame(self.root, style="Status.TFrame", padding=(8, 2))
        footer.pack(fill="x", side="bottom")
        self.log_toggle = ttk.Button(
            footer, command=self._toggle_log, style="Compact.Ghost.TButton"
        )
        self.log_toggle.pack(side="right")
        ttk.Button(
            footer,
            text="恢复默认布局",
            command=self._reset_layout,
            style="Compact.Ghost.TButton",
        ).pack(side="right")
        ttk.Label(
            footer, textvariable=self.status_var, style="Status.TLabel", anchor="w"
        ).pack(side="left", fill="x", expand=True, padx=(5, 6))
        self.workspace.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self._style_text_widgets(self.root)
        self.log_text.configure(background="#111827", foreground="#DCE7F7")
        self._set_log_visibility(self.layout.get("log_open", True))
        self.root.after(150, self._restore_layout)

    def _scrollable_tab(self, parent):
        canvas = tk.Canvas(parent, bg=self.COLORS["surface"], highlightthickness=0)
        scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scroll.set)
        body = ttk.Frame(canvas)
        window = canvas.create_window((0, 0), window=body, anchor="nw")

        def fit(_event):
            canvas.itemconfigure(window, width=canvas.winfo_width())
            canvas.configure(scrollregion=canvas.bbox("all"))

        canvas.bind("<Configure>", fit)
        body.bind("<Configure>", fit)
        for widget in (canvas, body):
            widget.bind("<MouseWheel>", lambda event: self._wheel(canvas, event))
        return body

    @staticmethod
    def _wheel(widget, event):
        widget.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _scrolling_text(self, parent, *, height, readonly=False):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        widget = tk.Text(frame, height=height, width=1, wrap="word")
        scroll = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=widget.yview)
        widget.configure(yscrollcommand=scroll.set)
        widget.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        if readonly:
            widget.configure(state="disabled")
        return widget

    def _set_log_visibility(self, visible):
        shown = str(self.log_frame) in {str(pane) for pane in self.workspace.panes()}
        if visible and not shown:
            self.workspace.add(self.log_frame, minsize=85, stretch="never")
        elif not visible and shown:
            self.workspace.forget(self.log_frame)
        self.layout["log_open"] = bool(visible)
        self.log_toggle.configure(text="收起日志" if visible else "展开日志")

    def _toggle_log(self):
        self._set_log_visibility(not self.layout.get("log_open", True))
        self.root.after_idle(self._restore_layout)
        self._save_layout()

    def _remember_layout(self, event):
        pane = event.widget
        if not pane.identify(event.x, event.y) or len(pane.panes()) < 2:
            return
        if pane is self.workspace:
            _, y = pane.sash_coord(0)
            self.layout["log_height"] = pane.winfo_height() - y
        else:
            x, y = pane.sash_coord(0)
            vertical = pane.cget("orient") == tk.VERTICAL
            size = pane.winfo_height() if vertical else pane.winfo_width()
            self.layout["review_vertical" if vertical else "review_horizontal"] = (
                y if vertical else x
            ) / max(size, 1)
        self._save_layout()

    def _restore_layout(self):
        if self.layout.get("log_open", True):
            height = self.workspace.winfo_height()
            log_height = self.layout.get("log_height", 125)
            if (
                isinstance(log_height, (int, float))
                and 85 <= log_height <= 1000
                and height > 390
            ):
                self.workspace.sash_place(0, 0, max(290, height - log_height))
        pane = self.review_pane
        vertical = pane.cget("orient") == tk.VERTICAL
        key = "review_vertical" if vertical else "review_horizontal"
        fraction = self.layout.get(key, 0.38)
        if isinstance(fraction, (int, float)) and 0.15 <= fraction <= 0.85:
            if vertical:
                pane.sash_place(0, 0, int(pane.winfo_height() * fraction))
            else:
                pane.sash_place(0, int(pane.winfo_width() * fraction), 0)

    def _save_layout(self):
        try:
            self.layout_path.write_text(json.dumps(self.layout), encoding="utf-8")
        except OSError:
            pass

    def _reset_layout(self):
        self.layout.clear()
        self._set_log_visibility(True)
        self._save_layout()
        self.root.after_idle(self._restore_layout)

    def _fit_review(self, event):
        pane = self.review_pane
        vertical = event.width < 800 and event.height >= 235
        orient = tk.VERTICAL if vertical else tk.HORIZONTAL
        if pane.cget("orient") == orient:
            return
        pane.configure(
            orient=orient,
            sashcursor="sb_v_double_arrow" if vertical else "sb_h_double_arrow",
        )
        pane.paneconfigure(self.accounts_frame, minsize=75 if vertical else 300)
        pane.paneconfigure(self.preview_frame, minsize=95 if vertical else 290)
        self.root.after_idle(self._restore_layout)

    def _style_text_widgets(self, parent: tk.Misc) -> None:
        c = self.COLORS
        for child in parent.winfo_children():
            if isinstance(child, tk.Text):
                child.configure(
                    background=c["surface_alt"],
                    foreground=c["text"],
                    insertbackground=c["primary"],
                    selectbackground=c["selection"],
                    selectforeground=c["text"],
                    relief="flat",
                    borderwidth=0,
                    highlightthickness=1,
                    highlightbackground=c["border"],
                    highlightcolor=c["primary"],
                    font=("Microsoft YaHei UI", 10),
                    padx=10,
                    pady=8,
                )
            self._style_text_widgets(child)

    @staticmethod
    def _add_page_header(parent: ttk.Frame, title: str, subtitle: str) -> None:
        header = ttk.Frame(parent)
        header.pack(fill="x", padx=12, pady=(8, 3))
        ttk.Label(header, text=title, style="PageTitle.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text=subtitle,
            style="PageSubtitle.TLabel",
        ).pack(anchor="w", pady=(3, 0))

    def _build_path_frame(self, parent: ttk.Frame) -> None:
        ttk.Label(parent, text="下载目录").grid(
            row=0, column=0, sticky="w", padx=(0, 5)
        )
        entry = ttk.Entry(parent, textvariable=self.path_var, width=1)
        entry.grid(row=0, column=1, sticky="ew")
        entry.bind("<FocusIn>", lambda _event: entry.xview_moveto(1))
        ttk.Button(parent, text="选择目录", command=self._select_directory).grid(
            row=0, column=2, padx=(5, 2)
        )
        ttk.Button(parent, text="打开目录", command=self._open_download_root).grid(
            row=0, column=3, padx=2
        )
        ttk.Label(parent, text="导出格式").grid(row=0, column=4, padx=(8, 4))
        combo = ttk.Combobox(
            parent,
            textvariable=self.storage_format_var,
            values=("xlsx", "csv", "sql"),
            state="readonly",
            width=6,
        )
        combo.grid(row=0, column=5)
        combo.bind("<<ComboboxSelected>>", lambda _event: self._save_basic_settings())
        parent.columnconfigure(1, weight=1)

    def _build_single_tab(self, parent: ttk.Frame) -> None:
        padding = {"padx": 10, "pady": 5}
        self._add_page_header(
            parent,
            "单个素材下载",
            "粘贴完整分享口令或链接，自动识别抖音和哔哩哔哩。",
        )

        input_frame = ttk.LabelFrame(
            parent,
            text="素材链接",
        )
        input_frame.pack(fill="x", **padding)
        ttk.Label(
            input_frame,
            text="支持直接粘贴 App 中复制的完整分享文案",
            style="SurfaceMuted.TLabel",
        ).grid(
            row=0,
            column=0,
            columnspan=2,
            sticky="nw",
            pady=(0, 7),
        )
        self.single_url_text = tk.Text(input_frame, height=3, wrap="word")
        self.single_url_text.grid(row=1, column=0, columnspan=2, sticky="nsew")
        input_frame.columnconfigure(0, weight=1)

        option_frame = ttk.LabelFrame(parent, text="下载选项")
        option_frame.pack(fill="x", **padding)
        ttk.Label(option_frame, text="哔哩哔哩画质").grid(
            row=0,
            column=0,
            sticky="w",
        )
        ttk.Combobox(
            option_frame,
            textvariable=self.single_quality_var,
            values=tuple(BilibiliDownloader.QUALITY_FORMATS),
            state="readonly",
            width=14,
        ).grid(row=0, column=1, sticky="w", padx=(5, 20))
        ttk.Checkbutton(
            option_frame,
            text="抖音同时下载封面",
            variable=self.single_cover_var,
        ).grid(row=0, column=2, sticky="w")
        self.single_download_button = ttk.Button(
            option_frame,
            text="开始解析并下载",
            style="Primary.TButton",
            command=self._on_single_download_clicked,
        )
        self.single_download_button.grid(row=0, column=3, sticky="e")
        option_frame.columnconfigure(3, weight=1)

        tip = (
            "抖音支持视频、图集和实况；哔哩哔哩会选择目标画质以内的最佳媒体流，"
            "必要时自动合并为 MP4。每次处理一个链接。"
        )
        ttk.Label(parent, text=tip, style="Muted.TLabel").pack(
            fill="x",
            padx=15,
            pady=(0, 5),
        )

        result_frame = ttk.LabelFrame(parent, text="下载结果")
        result_frame.pack(fill="both", expand=True, **padding)
        self.single_result_text = tk.Text(result_frame, height=6, wrap="word")
        self.single_result_text.pack(fill="both", expand=True)

    def _build_account_tab(self, parent: ttk.Frame) -> None:
        inputs = ttk.Frame(parent, padding=(8, 6, 8, 2))
        inputs.pack(fill="x")
        ttk.Label(inputs, text="抖音主页链接", style="CardTitle.TLabel").pack(
            side="top", anchor="w"
        )
        self.url_text = self._scrolling_text(inputs, height=3)
        self.url_text.bind("<<Modified>>", self._on_homepage_edit)

        filters = ttk.Frame(parent, padding=(8, 1))
        filters.pack(fill="x")
        ttk.Label(filters, text="每个账号采集范围").grid(
            row=0, column=0, sticky="w", padx=(0, 5)
        )
        scope = ttk.Combobox(
            filters,
            textvariable=self.range_var,
            state="readonly",
            width=10,
            values=("前 50 条", "前 100 条", "自定义", "全部"),
        )
        scope.grid(row=0, column=1, sticky="w")
        self.custom_range = ttk.Entry(
            filters, width=7, textvariable=self.custom_range_var
        )
        self.custom_range.grid(row=0, column=2, sticky="w", padx=(5, 8))
        self.custom_range.configure(state="disabled")
        ttk.Label(
            filters, text="支持每行一条或粘贴分享文案", style="Muted.TLabel"
        ).grid(row=0, column=3, columnspan=2, sticky="w")
        choices = ttk.Frame(filters)
        choices.grid(row=1, column=0, columnspan=5, sticky="w")
        for label, var in (
            ("视频（含实况）", self.download_video_var),
            ("图集", self.download_image_var),
            ("封面", self.download_cover_var),
        ):
            ttk.Checkbutton(choices, text=label, variable=var).pack(
                side="left", padx=(0, 5)
            )
        ttk.Label(
            choices, text="仅选封面时采集有封面的作品", style="Muted.TLabel"
        ).pack(side="left")
        self.preview_button = ttk.Button(
            filters,
            text="获取预览",
            command=self._on_preview_clicked,
            style="Primary.TButton",
        )
        self.preview_button.grid(row=0, column=5, rowspan=2, sticky="e", padx=(5, 0))
        self.preview_cancel_button = ttk.Button(
            filters,
            text="取消采集",
            command=self._cancel_preview,
            state="disabled",
            style="Compact.Ghost.TButton",
        )
        self.preview_cancel_button.grid(row=0, column=6, rowspan=2, sticky="e")
        filters.columnconfigure(4, weight=1)

        summary = ttk.Frame(parent, padding=(8, 2))
        summary.pack(fill="x")
        ttk.Label(summary, textvariable=self.batch_summary, style="Muted.TLabel").pack(
            side="left", fill="x", expand=True
        )
        self.download_button = ttk.Button(
            summary,
            text="下载所选内容",
            command=self._on_download_clicked,
            style="Primary.TButton",
            state="disabled",
        )
        self.download_button.pack(side="right")
        ttk.Checkbutton(
            summary, text="清空所选账号发布目录", variable=self.overwrite_var
        ).pack(side="right", padx=(0, 8))

        self.review_pane = tk.PanedWindow(
            parent,
            orient=tk.HORIZONTAL,
            sashwidth=10,
            sashrelief="raised",
            showhandle=True,
            handlesize=9,
            sashcursor="sb_h_double_arrow",
            bg="#8A9BBA",
            bd=0,
        )
        self.review_pane.pack(fill="both", expand=True, padx=8, pady=(2, 6))
        self.review_pane.bind("<Configure>", self._fit_review)
        self.review_pane.bind("<ButtonRelease-1>", self._remember_layout, add="+")

        self.accounts_frame = ttk.Frame(self.review_pane, padding=(3, 2))
        bar = ttk.Frame(self.accounts_frame)
        bar.pack(fill="x")
        ttk.Label(
            bar, textvariable=self.accounts_count_var, style="CardTitle.TLabel"
        ).pack(side="left")
        ttk.Button(
            bar,
            text="全不选",
            command=self._deselect_all_accounts,
            style="Compact.Ghost.TButton",
        ).pack(side="right")
        ttk.Button(
            bar,
            text="全选",
            command=self._select_all_accounts,
            style="Compact.Ghost.TButton",
        ).pack(side="right")
        table = ttk.Frame(self.accounts_frame)
        table.pack(fill="both", expand=True)
        self.account_table = ttk.Treeview(
            table,
            columns=("selected", "name", "works", "status"),
            show="headings",
            selectmode="browse",
        )
        for col, label, width, stretch in (
            ("selected", "勾选", 49, False),
            ("name", "账号", 105, True),
            ("works", "作品", 48, False),
            ("status", "状态", 105, True),
        ):
            self.account_table.heading(col, text=label)
            self.account_table.column(col, width=width, minwidth=35, stretch=stretch)
        scrollbar = ttk.Scrollbar(
            table, orient=tk.VERTICAL, command=self.account_table.yview
        )
        scrollbar.pack(side="right", fill="y")
        self.account_table.configure(yscrollcommand=scrollbar.set)
        self.account_table.pack(fill="both", expand=True)
        self.account_table.bind("<<TreeviewSelect>>", self._show_selected_preview)
        self.account_table.bind("<ButtonRelease-1>", self._on_account_table_click)
        self.account_table.bind("<space>", self._toggle_focused_account)

        self.preview_frame = ttk.Frame(self.review_pane, padding=(5, 2))
        ttk.Label(
            self.preview_frame,
            textvariable=self.preview_label,
            style="CardTitle.TLabel",
        ).pack(anchor="w")
        self.preview_text = self._scrolling_text(
            self.preview_frame, height=4, readonly=True
        )
        self.review_pane.add(
            self.accounts_frame, minsize=300, stretch="never", width=410
        )
        self.review_pane.add(self.preview_frame, minsize=290, stretch="always")
        for var in (
            self.range_var,
            self.custom_range_var,
            self.download_video_var,
            self.download_image_var,
            self.download_cover_var,
        ):
            var.trace_add("write", self._on_batch_filter_change)

    def _build_search_tab(self, parent: ttk.Frame) -> None:
        padding = {"padx": 10, "pady": 5}
        self._add_page_header(
            parent,
            "搜索采集",
            "按关键词、时间和内容类型采集抖音搜索结果。",
        )

        form_frame = ttk.LabelFrame(parent, text="搜索参数")
        form_frame.pack(fill="x", **padding)

        ttk.Label(form_frame, text="搜索模式:").grid(row=0, column=0, sticky="w")
        self.search_mode_combo = ttk.Combobox(
            form_frame,
            textvariable=self.search_mode_var,
            values=tuple(self.search_mode_map.keys()),
            state="readonly",
            width=16,
        )
        self.search_mode_combo.grid(row=0, column=1, sticky="w", padx=5)
        self.search_mode_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._update_search_mode_controls()
        )

        ttk.Label(form_frame, text="关键词:").grid(row=0, column=2, sticky="w")
        ttk.Entry(form_frame, textvariable=self.search_keyword_var, width=32).grid(
            row=0,
            column=3,
            sticky="we",
            padx=5,
        )

        ttk.Label(form_frame, text="页数:").grid(row=0, column=4, sticky="w")
        ttk.Entry(form_frame, textvariable=self.search_pages_var, width=8).grid(
            row=0,
            column=5,
            sticky="w",
            padx=5,
        )

        ttk.Button(
            form_frame,
            text="开始采集",
            style="Primary.TButton",
            command=self._on_search_clicked,
        ).grid(
            row=0,
            column=6,
            sticky="e",
        )

        filter_frame = ttk.LabelFrame(form_frame, text="筛选参数")
        filter_frame.grid(row=1, column=0, columnspan=7, sticky="we", pady=(8, 0))

        ttk.Label(filter_frame, text="排序依据:").grid(row=0, column=0, sticky="w")
        self.search_sort_combo = self._create_search_combo(
            filter_frame,
            self.search_sort_var,
            self.search_sort_map,
            row=0,
            column=1,
        )
        ttk.Label(filter_frame, text="发布时间:").grid(row=0, column=2, sticky="w")
        self.search_publish_combo = self._create_search_combo(
            filter_frame,
            self.search_publish_var,
            self.search_publish_map,
            row=0,
            column=3,
        )
        ttk.Label(filter_frame, text="视频时长:").grid(row=0, column=4, sticky="w")
        self.search_duration_combo = self._create_search_combo(
            filter_frame,
            self.search_duration_var,
            self.search_duration_map,
            row=0,
            column=5,
        )
        ttk.Label(filter_frame, text="搜索范围:").grid(row=1, column=0, sticky="w")
        self.search_range_combo = self._create_search_combo(
            filter_frame,
            self.search_range_var,
            self.search_range_map,
            row=1,
            column=1,
        )
        ttk.Label(filter_frame, text="内容形式:").grid(row=1, column=2, sticky="w")
        self.search_content_type_combo = self._create_search_combo(
            filter_frame,
            self.search_content_type_var,
            self.search_content_type_map,
            row=1,
            column=3,
        )
        ttk.Label(filter_frame, text="粉丝数量:").grid(row=1, column=4, sticky="w")
        self.search_user_fans_combo = self._create_search_combo(
            filter_frame,
            self.search_user_fans_var,
            self.search_user_fans_map,
            row=1,
            column=5,
        )
        ttk.Label(filter_frame, text="用户类型:").grid(row=1, column=6, sticky="w")
        self.search_user_type_combo = self._create_search_combo(
            filter_frame,
            self.search_user_type_var,
            self.search_user_type_map,
            row=1,
            column=7,
        )

        for col in range(7):
            form_frame.columnconfigure(col, weight=1 if col == 3 else 0)
        for col in range(8):
            filter_frame.columnconfigure(col, weight=1)

        result_frame = ttk.LabelFrame(parent, text="搜索采集结果")
        result_frame.pack(fill="both", expand=True, **padding)
        self.search_result_text = tk.Text(result_frame, height=6, wrap="word")
        self.search_result_text.pack(fill="both", expand=True)
        self._update_search_mode_controls()

    def _build_comment_tab(self, parent: ttk.Frame) -> None:
        padding = {"padx": 10, "pady": 5}
        self._add_page_header(
            parent,
            "评论采集",
            "输入一个或多个作品链接，采集评论与回复数据。",
        )

        input_frame = ttk.LabelFrame(
            parent, text="作品链接（可粘贴多条链接，每行一条或用空格分隔）"
        )
        input_frame.pack(fill="x", **padding)
        self.comment_url_text = tk.Text(input_frame, height=3, wrap="none")
        self.comment_url_text.pack(fill="x", expand=True, padx=5, pady=5)

        options_frame = ttk.LabelFrame(parent, text="采集选项")
        options_frame.pack(fill="x", **padding)
        ttk.Checkbutton(
            options_frame,
            text="采集评论回复",
            variable=self.comment_reply_var,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(options_frame, text="最大页数（留空使用配置）:").grid(
            row=0,
            column=1,
            sticky="w",
            padx=(10, 0),
        )
        ttk.Entry(options_frame, textvariable=self.comment_pages_var, width=10).grid(
            row=0,
            column=2,
            sticky="w",
            padx=5,
        )
        ttk.Button(
            options_frame,
            text="开始采集",
            style="Primary.TButton",
            command=self._on_comment_clicked,
        ).grid(row=0, column=3, sticky="e")
        options_frame.columnconfigure(3, weight=1)

        result_frame = ttk.LabelFrame(parent, text="评论采集结果")
        result_frame.pack(fill="both", expand=True, **padding)
        self.comment_result_text = tk.Text(result_frame, height=6, wrap="word")
        self.comment_result_text.pack(fill="both", expand=True)

    def _build_user_tab(self, parent: ttk.Frame) -> None:
        padding = {"padx": 10, "pady": 5}
        self._add_page_header(
            parent,
            "账号信息采集",
            "批量提取抖音账号主页的基础信息与统计数据。",
        )

        input_frame = ttk.LabelFrame(
            parent, text="抖音账号主页（可粘贴多条链接，每行一条或用空格分隔）"
        )
        input_frame.pack(fill="x", **padding)
        self.user_url_text = tk.Text(input_frame, height=3, wrap="none")
        self.user_url_text.pack(fill="x", expand=True, padx=5, pady=5)

        action_frame = ttk.Frame(parent)
        action_frame.pack(fill="x", **padding)
        ttk.Button(
            action_frame,
            text="开始采集",
            style="Primary.TButton",
            command=self._on_user_clicked,
        ).pack(side="right")

        result_frame = ttk.LabelFrame(parent, text="账号信息采集结果")
        result_frame.pack(fill="both", expand=True, **padding)
        self.user_result_text = tk.Text(result_frame, height=6, wrap="word")
        self.user_result_text.pack(fill="both", expand=True)

    def _create_search_combo(
        self,
        parent: ttk.Widget,
        variable: tk.StringVar,
        mapping: dict[str, int],
        *,
        row: int,
        column: int,
    ) -> ttk.Combobox:
        combo = ttk.Combobox(
            parent,
            textvariable=variable,
            values=tuple(mapping.keys()),
            state="readonly",
            width=16,
        )
        combo.grid(row=row, column=column, sticky="we", padx=5, pady=3)
        return combo

    def _refresh_login_state(self) -> None:
        self.login_state_var.set("○  正在核验抖音会话")
        config = self.settings_data.copy()
        generation = self.login_generation

        def checked(result, error):
            if generation != self.login_generation:
                return
            self._display_login_state(
                result.state if result and error is None else SessionState.UNKNOWN
            )

        self._run_coro_in_thread(
            verify_configured_session(config), checked, foreground=False
        )

    def _display_login_state(self, state):
        self.login_state_var.set(
            {
                SessionState.VERIFIED: "●  抖音已登录",
                SessionState.GUEST: "○  抖音未登录",
                SessionState.UNKNOWN: "○  抖音会话待核验",
            }[state]
        )

    def _save_basic_settings(self) -> None:
        if self.busy:
            return
        settings = self.settings.read()
        changed = False

        root_value = self.path_var.get().strip()
        if root_value:
            Path(root_value).mkdir(parents=True, exist_ok=True)
            if settings.get("root") != root_value:
                settings["root"] = root_value
                changed = True

        storage_format = self.storage_format_var.get().strip().lower() or "xlsx"
        if storage_format not in {"csv", "xlsx", "sql"}:
            storage_format = "xlsx"
            self.storage_format_var.set(storage_format)
        if settings.get("storage_format") != storage_format:
            settings["storage_format"] = storage_format
            changed = True

        if changed:
            self.settings.update(settings)
        self.settings_data = settings

    def _select_directory(self) -> None:
        if not self._ensure_idle():
            return
        directory = filedialog.askdirectory(
            title="选择下载根目录",
            initialdir=self.path_var.get() or None,
        )
        if directory:
            self.path_var.set(directory)
            self._save_basic_settings()

    def _open_download_root(self) -> None:
        path = self.path_var.get().strip()
        if not path:
            messagebox.showwarning("提示", "请先设置下载根目录。")
            return
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:  # noqa: BLE001
            self._update_status(f"打开目录失败：{exc}")

    def _log(self, text: str) -> None:
        follow = self.log_text.yview()[1] >= 0.999
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, text + "\n")
        self.log_text.configure(state="disabled")
        if follow:
            self.log_text.see(tk.END)

    def _clear_log(self) -> None:
        self._render_text(self.log_text, "")

    def _copy_log(self):
        ranges = self.log_text.tag_ranges("sel")
        content = (
            self.log_text.get(*ranges) if ranges else self.log_text.get("1.0", "end-1c")
        )
        self.root.clipboard_clear()
        self.root.clipboard_append(content)
        self.status_var.set("已复制运行日志")

    def _console_log(self, text: str) -> None:
        self.notifications.put((self._log, (text,)))

    def _dispatch_notifications(self):
        for _ in range(100):
            try:
                callback, args = self.notifications.get_nowait()
            except Empty:
                break
            callback(*args)
            if self.closing:
                return
        self.root.after(45, self._dispatch_notifications)

    def _update_status(self, text: str) -> None:
        self.status_var.set(text)
        self._log(text)

    def _ensure_idle(self):
        if self.busy:
            self.status_var.set("当前任务进行中，请等候完成或取消")
        return not self.busy

    def _run_coro_in_thread(self, coro, callback, *, foreground=True) -> None:
        if foreground:
            self.busy = True
            self.preview_button.configure(state="disabled")
            self._sync_download_button()

        def finish(result, error):
            if foreground:
                self.busy = False
                self.preview_button.configure(state="normal")
            callback(result, error)
            if not self.closing:
                self._sync_download_button()

        def worker():
            try:
                result, error = asyncio.run(coro), None
            except Exception as exc:
                result, error = None, exc
                self._console_log(f"后台任务异常：{type(exc).__name__}")
            self.notifications.put((finish, (result, error)))

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _extract_urls(raw: str) -> list[str]:
        if not raw:
            return []
        matches = DouKGuiApp.URL_PATTERN.findall(raw)
        if matches:
            seen: set[str] = set()
            urls: list[str] = []
            for match in matches:
                value = match.rstrip(".,;:!?)]}。，；：！？）】》")
                if value and value not in seen:
                    seen.add(value)
                    urls.append(value)
            return urls

        normalized = raw.replace("\r", "\n").replace(" ", "\n")
        seen: set[str] = set()
        urls: list[str] = []
        for item in normalized.splitlines():
            value = item.strip()
            if value and value not in seen:
                seen.add(value)
                urls.append(value)
        return urls

    @staticmethod
    def _parse_text_urls(widget: tk.Text) -> list[str]:
        return DouKGuiApp._extract_urls(widget.get("1.0", tk.END).strip())

    @staticmethod
    def _classify_media_url(url: str) -> str | None:
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            return None
        if host == "douyin.com" or host.endswith(".douyin.com"):
            return "douyin"
        if host == "b23.tv" or host == "bilibili.com" or host.endswith(".bilibili.com"):
            return "bilibili"
        return None

    @staticmethod
    def _parse_positive_int(value: str, *, allow_empty: bool = False) -> int | None:
        text = value.strip()
        if not text and allow_empty:
            return None
        number = int(text)
        if number <= 0:
            raise ValueError
        return number

    @staticmethod
    def _shorten(value: Any, limit: int = 80) -> str:
        if isinstance(value, list):
            value = ", ".join(str(i) for i in value)
        text = str(value).replace("\n", " ").strip()
        return text if len(text) <= limit else f"{text[: limit - 3]}..."

    @staticmethod
    def _flatten_records(data: Iterable[Any]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for item in data:
            if isinstance(item, dict):
                records.append(item)
            elif isinstance(item, list):
                records.extend(i for i in item if isinstance(i, dict))
        return records

    @asynccontextmanager
    async def _douyin_task(self):
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console, desktop_task=True) as app:
            app.check_config()
            await app.check_settings(restart=False)
            yield app

    def _build_download_cli(
        self,
        app: TikTokDownloader,
        *,
        download_main_files: bool,
        download_cover: bool,
    ) -> TikTok:
        app.parameter.music = False
        app.parameter.static_cover = download_cover
        app.parameter.dynamic_cover = False
        app.parameter.download_main_files = download_main_files
        cli = TikTok(app.parameter, app.database)
        cli.downloader.music = False
        cli.downloader.static_cover = download_cover
        cli.downloader.dynamic_cover = False
        cli.downloader.download_main_files = download_main_files
        return cli

    def _on_login_clicked(self) -> None:
        if self.login_control is not None:
            self.login_control.focus.set()
            return
        if not self._ensure_idle():
            return
        try:
            from cookie_extractor import LoginControl, login_in_browser
        except ImportError:
            self._update_status("缺少 Playwright。请安装项目依赖后重试登录。")
            return

        self.login_generation += 1
        self.previous_login_text = self.login_state_var.get()
        self.login_control = LoginControl()
        self.login_state_var.set("○  等待平台验证")
        self.login_message.set("正在打开抖音登录浏览器……")
        self.login_controls.pack(fill="x", before=self.workspace, padx=8)
        self.login_button.configure(text="回到登录浏览器")
        self.login_cancel_button.configure(state="normal")
        self.login_check_button.configure(state="disabled")
        self._update_status("正在启动抖音官方页面。")
        self._run_coro_in_thread(
            login_in_browser(self.settings, self.login_control, self._report_login),
            self._on_login_finished,
        )

    def _report_login(self, text):
        self.notifications.put((self._set_login_message, (text,)))

    def _set_login_message(self, text):
        if self.login_control is None or self.login_control.cancel.is_set():
            return
        self.login_message.set(text)
        self._update_status(text)
        self.login_check_button.configure(
            state="disabled" if text.startswith("正在核验") else "normal"
        )

    def _recheck_login(self):
        if self.login_control is not None:
            self.login_check_button.configure(state="disabled")
            self.login_control.check.set()

    def _cancel_login(self):
        if self.login_control is not None:
            self.login_control.cancel.set()
            self.login_check_button.configure(state="disabled")
            self.login_cancel_button.configure(state="disabled")
            self.login_message.set("正在取消登录……")

    def _on_login_finished(self, result, error) -> None:
        verified_config = self.login_control.verified_config
        self.login_control = None
        self.login_controls.pack_forget()
        self.login_button.configure(text="登录 / 更新抖音")
        if self.exit_after_login:
            self._close()
            return
        if result is not None or error:
            self.login_state_var.set(self.previous_login_text)
            self._update_status(result or "登录流程未完成，原配置仍保留。")
            if "正在核验" in self.previous_login_text:
                self._refresh_login_state()
            return
        self.settings_data = self.settings.read()
        if any(
            self.settings_data.get(key) != (verified_config or {}).get(key)
            for key in ("cookie", "proxy", "browser_info")
        ):
            self._refresh_login_state()
            self._update_status("登录完成后配置发生变更，正在重新核验当前配置。")
            return
        self._display_login_state(SessionState.VERIFIED)
        self._invalidate_preview()
        self._update_status("浏览器与下载器会话已通过核验，抖音已登录。")

    def _close(self):
        if self.login_control is not None:
            self.exit_after_login = True
            self._cancel_login()
        elif self.busy:
            self._update_status("请等候当前任务完成或取消后关闭窗口。")
        else:
            self.closing = True
            self.root.destroy()

    def _on_single_download_clicked(self) -> None:
        if not self._ensure_idle():
            return
        urls = self._parse_text_urls(self.single_url_text)
        supported = [
            (url, platform)
            for url in urls
            if (platform := self._classify_media_url(url))
        ]
        if not supported:
            messagebox.showwarning(
                "提示",
                "未识别到抖音或哔哩哔哩素材链接，请粘贴完整分享文案或链接。",
            )
            return
        if len(supported) > 1:
            messagebox.showwarning("提示", "单个素材下载每次只能处理一个链接。")
            return

        url, platform = supported[0]
        self._save_basic_settings()
        quality = self.single_quality_var.get()
        download_cover = self.single_cover_var.get()
        root_value = self.path_var.get().strip() or str(
            self.settings_data.get("root") or PROJECT_ROOT.joinpath("Download")
        )
        storage_format = self.storage_format_var.get().strip().lower()
        platform_name = "抖音" if platform == "douyin" else "哔哩哔哩"
        self.single_result_text.delete("1.0", tk.END)
        self.single_download_button.configure(state="disabled")
        self._update_status(f"正在解析并下载{platform_name}素材…")
        self._run_coro_in_thread(
            self._single_download_coro(
                url,
                platform,
                quality=quality,
                download_cover=download_cover,
                root_value=root_value,
                storage_format=storage_format,
            ),
            self._on_single_download_finished,
        )

    async def _single_download_coro(
        self,
        url: str,
        platform: str,
        *,
        quality: str,
        download_cover: bool,
        root_value: str,
        storage_format: str,
    ) -> dict[str, Any]:
        root = Path(root_value)
        root.mkdir(parents=True, exist_ok=True)
        if platform == "bilibili":
            downloader = BilibiliDownloader(
                root,
                quality=quality,
                log=self._console_log,
            )
            return await asyncio.to_thread(downloader.download, url)

        async with self._douyin_task() as app:
            app.parameter.root = root
            app.parameter.storage_format = storage_format
            cli = self._build_download_cli(
                app,
                download_main_files=True,
                download_cover=download_cover,
            )
            # 单素材下载只按当前目录中的实际文件去重。全局下载记录可能来自
            # 其他保存目录，不能据此跳过当前目录的下载。
            cli.downloader.recorder.switch = False
            detail_ids = await cli.links.run(url)
            if not detail_ids:
                raise RuntimeError("无法从抖音链接中提取作品 ID。")

            record_root, params, logger = cli.record.run(
                app.parameter,
                blank=True,
            )
            async with logger(
                record_root,
                console=app.console,
                **params,
            ) as record:
                data = await cli._handle_detail(  # type: ignore[attr-defined]
                    detail_ids[:1],
                    False,
                    record,
                    api=True,
                )
            if not data:
                raise RuntimeError("未获取到抖音作品数据，请更新 Cookie 后重试。")

            item = data[0]
            output_dir = app.parameter.root.joinpath(app.parameter.folder_name)
            name_data = dict(item)
            name_data["desc"] = beautify_string(
                name_data.get("desc", ""),
                cli.downloader.desc_length,
            )
            expected_name = cli.downloader.generate_detail_name(name_data)
            if not self._douyin_main_file_exists(
                output_dir,
                expected_name,
                str(item.get("type") or ""),
            ):
                detail_id = str(item.get("id") or "")
                if detail_id and await app.database.has_download_data(detail_id):
                    self._console_log(
                        "当前下载目录未找到对应文件；单素材模式将忽略其他目录的"
                        "历史下载记录并重新下载。"
                    )

            files_before = (
                {path.resolve() for path in output_dir.rglob("*") if path.is_file()}
                if output_dir.is_dir()
                else set()
            )
            await cli.download_detail_batch(
                data,
                type_="detail",
                tiktok=False,
            )
            files_after = (
                {path.resolve() for path in output_dir.rglob("*") if path.is_file()}
                if output_dir.is_dir()
                else set()
            )
            new_files = sorted(files_after - files_before)
            return {
                "platform": "douyin",
                "id": str(item.get("id") or ""),
                "title": str(item.get("desc") or ""),
                "uploader": str(item.get("nickname") or ""),
                "type": str(item.get("type") or ""),
                "filepath": (
                    str(new_files[0])
                    if len(new_files) == 1
                    else str(output_dir.resolve())
                ),
                "skipped": not new_files,
            }

    @staticmethod
    def _douyin_main_file_exists(
        output_dir: Path,
        expected_name: str,
        media_type: str,
    ) -> bool:
        if not output_dir.is_dir():
            return False
        if media_type == "视频":
            expected_files = {f"{expected_name}.mp4"}
        elif media_type == "图集":
            expected_files = None
            expected_suffixes = {".jpeg", ".jpg", ".png", ".webp"}
        elif media_type == "实况":
            expected_files = None
            expected_suffixes = {".mp4"}
        else:
            return False

        for path in output_dir.rglob("*"):
            if not path.is_file():
                continue
            if expected_files is not None:
                if path.name in expected_files:
                    return True
            elif (
                path.stem.startswith(f"{expected_name}_")
                and path.suffix.lower() in expected_suffixes
            ):
                return True
        return False

    def _on_single_download_finished(self, result, error) -> None:
        self.single_download_button.configure(state="normal")
        if error:
            self._render_text(self.single_result_text, f"下载失败：{error}")
            self._update_status(f"单个素材下载失败：{error}")
            return

        result = result or {}
        platform = "抖音" if result.get("platform") == "douyin" else "哔哩哔哩"
        lines = [
            f"平台：{platform}",
            f"素材 ID：{result.get('id') or '-'}",
            f"标题：{result.get('title') or '-'}",
            f"作者：{result.get('uploader') or '-'}",
        ]
        if result.get("type"):
            lines.append(f"素材类型：{result['type']}")
        if result.get("height"):
            resolution = f"{result.get('width') or '?'}×{result['height']}"
            lines.append(f"实际分辨率：{resolution}")
        if result.get("duration"):
            lines.append(f"时长：{result['duration']} 秒")
        if result.get("skipped"):
            lines.append("处理结果：文件或下载记录已存在，本次已跳过重复下载")
        lines.append(f"保存位置：{result.get('filepath') or '-'}")
        self._render_text(self.single_result_text, "\n".join(lines))
        if result.get("skipped"):
            self._update_status(f"{platform}素材已存在，本次未重复下载。")
        else:
            self._update_status(f"{platform}素材下载完成。")

    def _batch_input(self):
        urls = tuple(self._parse_text_urls(self.url_text))
        limit = parse_limit(self.range_var.get(), self.custom_range_var.get())
        types = set()
        if self.download_video_var.get():
            types.update(("视频", "实况"))
        if self.download_image_var.get():
            types.add("图集")
        return urls, BatchSelection(
            limit, frozenset(types), self.download_cover_var.get()
        )

    def _on_homepage_edit(self, _event):
        if self.url_text.edit_modified():
            self.url_text.edit_modified(False)
            self._on_batch_filter_change()

    def _on_batch_filter_change(self, *_args):
        self.custom_range.configure(
            state="normal" if self.range_var.get() == "自定义" else "disabled"
        )
        if self.preview_signature is None:
            return
        try:
            current = self._batch_input()
        except ValueError:
            current = None
        if current != self.preview_signature:
            self._invalidate_preview()
            self.status_var.set("链接或采集条件已变更，请重新获取预览。")

    def _invalidate_preview(self):
        self.preview_signature = None
        self.accounts_data = []
        self.selected_accounts.clear()
        rows = self.account_table.get_children()
        if rows:
            self.account_table.delete(*rows)
        self.accounts_count_var.set("账号（0）")
        self.preview_label.set("作品预览")
        self._render_text(self.preview_text, "")
        self._sync_download_button()

    def _on_preview_clicked(self) -> None:
        if not self._ensure_idle():
            return
        try:
            urls, selection = self._batch_input()
            if not urls:
                raise ValueError("请先输入至少一个抖音账号主页链接。")
            if not selection.media_types and not selection.cover:
                raise ValueError("请选择视频、图集或封面。")
        except ValueError as error:
            messagebox.showwarning("采集设置", str(error), parent=self.root)
            return
        self._save_basic_settings()
        self._invalidate_preview()
        self.preview_cancel = threading.Event()
        self.preview_cancel_button.configure(state="normal")
        self._update_status("正在获取账号作品预览……")
        self._run_coro_in_thread(
            self._preview_coro(urls, selection, self.preview_cancel),
            lambda result, error: self._on_preview_finished(
                (urls, selection), result, error
            ),
        )

    def _cancel_preview(self):
        if self.preview_cancel is not None:
            self.preview_cancel.set()
            self.preview_cancel_button.configure(state="disabled")
            self._update_status("正在取消采集，已取得的作品会保留。")

    async def _preview_coro(self, urls, selection, cancelled):
        accounts = []
        errors = []
        async with self._douyin_task() as app:
            cli = TikTok(app.parameter, app.database)
            seen_accounts = set()
            for index, url in enumerate(urls, start=1):
                if cancelled.is_set():
                    errors.append("采集已取消，后续账号未开始。")
                    break
                try:
                    account = await preview_homepage(cli, url, selection, cancelled)
                except Exception as exc:
                    errors.append(
                        f"第 {index} 个链接获取失败（{type(exc).__name__}）。"
                    )
                    continue
                if account.stop is StopReason.UNCONFIRMED_ACCOUNT:
                    errors.append(f"第 {index} 个链接：{account.stop.value}。")
                    continue
                if account.uid not in seen_accounts:
                    seen_accounts.add(account.uid)
                    accounts.append(account)
        return accounts, errors

    def _on_preview_finished(self, signature, result, error) -> None:
        self.preview_cancel = None
        self.preview_cancel_button.configure(state="disabled")
        if error:
            self._update_status(f"获取预览失败（{type(error).__name__}）。")
            return
        try:
            same_input = self._batch_input() == signature
        except ValueError:
            same_input = False
        if not same_input:
            self._update_status("预览期间采集条件已变更，请重新获取预览。")
            return
        self.preview_signature = signature
        self.accounts_data, errors = result
        self.selected_accounts = {
            index for index, account in enumerate(self.accounts_data) if account.works
        }
        for index, account in enumerate(self.accounts_data):
            self.account_table.insert(
                "", "end", iid=str(index), values=self._account_row(index)
            )
            self._log(f"{account.name or account.uid}：{account.summary}。")
        for message in errors:
            self._log(message)
        count = len(self.accounts_data)
        self.accounts_count_var.set(f"账号（{count}）")
        if count:
            self.account_table.selection_set("0")
            self.account_table.focus("0")
            self._show_selected_preview()
        if any(account.stop is StopReason.LOGIN for account in self.accounts_data):
            self.login_generation += 1
            self._refresh_login_state()
        partial = any(
            a.stop not in (StopReason.END, StopReason.LIMIT) for a in self.accounts_data
        )
        if not count and errors:
            self._update_status("未确认有效主页，请查看运行日志。")
        elif errors or partial:
            self._update_status("预览部分完成，请查看各账号状态和运行日志。")
        else:
            self._update_status(f"预览完成，已识别 {count} 个账号。")
        self._sync_download_button()

    def _account_row(self, index):
        account = self.accounts_data[index]
        marker = "☑" if index in self.selected_accounts else "☐"
        status = {
            StopReason.END: "已取完",
            StopReason.LIMIT: "达到上限",
            StopReason.LOGIN: "需登录 · 未取完",
            StopReason.NETWORK: "请求失败 · 未取完",
            StopReason.INVALID: "数据异常 · 未取完",
            StopReason.UNCONFIRMED_ACCOUNT: "账号未确认",
            StopReason.WORKS_UNAVAILABLE: "作品不可见 · 未取完",
            StopReason.REPEATED: "分页异常 · 未取完",
            StopReason.CANCELLED: "已取消 · 未取完",
        }[account.stop]
        return marker, account.name or account.uid, len(account.works), status

    def _show_selected_preview(self, _event=None):
        selected = self.account_table.selection()
        if not selected:
            return
        account = self.accounts_data[int(selected[0])]
        total = "未知" if account.total is None else str(account.total)
        self.preview_label.set(f"作品预览（{len(account.works)} 条）")
        lines = [
            f"{account.name or account.uid}  ·  账号总作品数 {total}",
            account.summary,
            "",
        ]
        for item in account.works:
            lines.append(
                f"[{item.get('type', '')}] {item.get('id', '')}\n{item.get('desc', '')}\n"
            )
        self._render_text(self.preview_text, "\n".join(lines))
        self.preview_text.see("1.0")

    def _on_account_table_click(self, event):
        if self.account_table.identify_column(event.x) == "#1":
            row = self.account_table.identify_row(event.y)
            if row:
                self._toggle_account(int(row))

    def _toggle_focused_account(self, _event):
        row = self.account_table.focus()
        if row:
            self._toggle_account(int(row))
        return "break"

    def _toggle_account(self, index):
        if not self.accounts_data[index].works:
            return
        self.selected_accounts.symmetric_difference_update((index,))
        self.account_table.item(str(index), values=self._account_row(index))
        self._sync_download_button()

    def _sync_download_button(self):
        selected = [self.accounts_data[index] for index in self.selected_accounts]
        count = sum(len(account.works) for account in selected)
        covers = sum(
            bool(work.get("static_cover"))
            for account in selected
            for work in account.works
        )
        if self.preview_signature is None:
            self.batch_summary.set("勾选账号后显示待下载数量")
        else:
            text = f"已勾选 {len(selected)} 个账号 · 待下载 {count} 条"
            if self.preview_signature[1].cover:
                text += f" · 封面 {covers} 张"
            self.batch_summary.set(text)
        self.download_button.configure(
            state="normal" if count and not self.busy else "disabled"
        )

    def _on_download_clicked(self) -> None:
        if not self._ensure_idle() or self.preview_signature is None:
            return
        try:
            if self.preview_signature != self._batch_input():
                self._invalidate_preview()
                raise ValueError("采集条件已变更，请重新获取预览。")
        except ValueError as error:
            messagebox.showwarning("下载设置", str(error), parent=self.root)
            return
        self._save_basic_settings()
        selection = self.preview_signature[1]
        accounts = [self.accounts_data[i] for i in sorted(self.selected_accounts)]
        if not accounts:
            return
        overwrite = self.overwrite_var.get()
        if overwrite:
            root = self.settings_data.get("root") or PROJECT_ROOT
            if not messagebox.askyesno(
                "确认清空账号发布目录",
                f"将清空 {len(accounts)} 个所选账号的发布目录，再下载预览中的作品。"
                f"\n下载根目录：{root}\n\n确定继续？",
                icon="warning",
                parent=self.root,
            ):
                return
        self._update_status("正在下载预览中已勾选的作品……")
        self._run_coro_in_thread(
            self._download_coro(accounts, selection, overwrite),
            self._on_download_finished,
        )

    async def _download_coro(self, accounts, selection, overwrite):
        totals = dict.fromkeys(DownloadOutcome, 0)
        async with self._douyin_task() as app:
            cli = self._build_download_cli(
                app,
                download_main_files=bool(selection.media_types),
                download_cover=selection.cover,
            )
            for account in accounts:
                folder_name = app.parameter.CLEANER.filter_name(
                    account.name, "抖音账号"
                )
                self._console_log(
                    f"{account.name or account.uid}：队列 {len(account.works)} 条。"
                )
                try:
                    if overwrite and cli.downloader.download:
                        folder = cli.downloader.storage_folder(
                            "post", account.uid, folder_name
                        )
                        root = app.parameter.root.resolve()
                        if (
                            folder.resolve() != root / folder.name
                            or folder.is_symlink()
                        ):
                            raise ValueError("无法确认清理路径")
                        shutil.rmtree(folder)
                    with TemporaryDirectory(
                        prefix="homepage-", dir=app.parameter.cache
                    ) as cache:
                        cli.downloader.cache = Path(cache)
                        outcomes = (
                            await cli.download_detail_batch(
                                account.works,
                                tiktok=False,
                                mode="post",
                                user_id=account.uid,
                                user_name=folder_name,
                                identify_works=True,
                            )
                            or {}
                        )
                except Exception as exc:
                    outcomes = {}
                    self._console_log(
                        f"{account.name or account.uid} 下载操作失败（{type(exc).__name__}）。"
                    )
                for work in account.works:
                    work_id = work["id"]
                    outcome = outcomes.get(work_id, DownloadOutcome.FAILED)
                    totals[outcome] += 1
                    self._console_log(f"作品 {work_id}：{outcome.value}。")
                try:
                    await self._export_batch_results(cli, app.parameter, account)
                except Exception as exc:
                    self._console_log(f"作品数据导出失败（{type(exc).__name__}）。")
        return totals

    @staticmethod
    async def _export_batch_results(cli, parameter, account):
        if not parameter.storage_format:
            return
        root, params, logger = cli.record.run(parameter, type_="detail")
        async with logger(
            root, name=f"UID{account.uid}_发布作品", console=cli.console, **params
        ) as record:
            for work in account.works:
                await record.save([work.get(key, "") for key in record.field_keys])

    def _on_download_finished(self, result, error) -> None:
        if error:
            self._update_status(
                f"下载任务中断（{type(error).__name__}），请查看运行日志。"
            )
            return
        summary = "，".join(
            f"{outcome.value} {result[outcome]} 条" for outcome in DownloadOutcome
        )
        self._update_status(f"下载结果 · {summary}。")

    def _on_search_clicked(self) -> None:
        if not self._ensure_idle():
            return
        keyword = self.search_keyword_var.get().strip()
        if not keyword:
            messagebox.showwarning("提示", "请输入搜索关键词。")
            return
        try:
            pages = self._parse_positive_int(self.search_pages_var.get())
        except ValueError:
            messagebox.showwarning("提示", "页数必须是大于 0 的整数。")
            return

        channel = self.search_mode_map[self.search_mode_var.get()]
        model = TikTok.generate_model(
            channel,
            keyword,
            pages,
            self.search_sort_map[self.search_sort_var.get()],
            self.search_publish_map[self.search_publish_var.get()],
            self.search_duration_map[self.search_duration_var.get()],
            self.search_range_map[self.search_range_var.get()],
            self.search_content_type_map[self.search_content_type_var.get()],
            self.search_user_fans_map[self.search_user_fans_var.get()],
            self.search_user_type_map[self.search_user_type_var.get()],
        )
        if isinstance(model, str):
            self._update_status(f"搜索参数无效：{model}")
            return

        self._save_basic_settings()
        self._render_text(self.search_result_text, "")
        self._update_status("正在采集搜索结果...")
        self._run_coro_in_thread(self._search_coro(model), self._on_search_finished)

    async def _search_coro(self, model) -> dict[str, Any]:
        async with self._douyin_task() as app:
            cli = TikTok(app.parameter, app.database)
            name = cli._generate_search_name(model)
            data, issue = await cli.collect_search_data(model)
            return {
                "channel": model.channel,
                "name": name,
                "data": data or [],
                "issue": issue,
            }

    def _on_search_finished(self, result, error) -> None:
        if error:
            self._update_status(f"搜索采集失败：{error}")
            return
        data = self._flatten_records(result.get("data", []) if result else [])
        issue = result.get("issue") if result else None
        if not data:
            message = issue.value if issue else "未采集到搜索结果。"
            self._render_text(self.search_result_text, message)
            self._update_status(message)
            return
        content = self._format_search_result(
            result["channel"],
            result["name"],
            data,
        )
        self._render_text(self.search_result_text, content)
        if issue:
            self._update_status(f"搜索部分完成，已保存 {len(data)} 条。{issue.value}")
        else:
            self._update_status(
                f"搜索采集完成，已保存：{result['name']}，结果数：{len(data)}。"
            )

    def _on_comment_clicked(self) -> None:
        if not self._ensure_idle():
            return
        urls = self._parse_text_urls(self.comment_url_text)
        if not urls:
            messagebox.showwarning("提示", "请先输入至少一个作品链接。")
            return
        try:
            pages = self._parse_positive_int(
                self.comment_pages_var.get(),
                allow_empty=True,
            )
        except ValueError:
            messagebox.showwarning("提示", "最大页数必须为空或大于 0 的整数。")
            return

        self._save_basic_settings()
        self._render_text(self.comment_result_text, "")
        self._update_status("正在采集评论数据...")
        self._run_coro_in_thread(
            self._comment_coro(urls, self.comment_reply_var.get(), pages),
            self._on_comment_finished,
        )

    async def _comment_coro(
        self,
        urls: list[str],
        with_reply: bool,
        pages: int | None,
    ) -> dict[str, Any]:
        async with self._douyin_task() as app:
            cli = TikTok(app.parameter, app.database)

            records: list[tuple[str, list[dict[str, Any]]]] = []
            errors: list[str] = []
            for url in urls:
                ids = await cli.links.run(url)
                if not ids:
                    errors.append(f"链接 {url} 提取作品 ID 失败。")
                    continue
                for detail_id in ids:
                    try:
                        data = await cli.comment_handle_single(
                            detail_id,
                            pages=pages,
                            reply=with_reply,
                        )
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"作品 {detail_id} 评论采集失败：{exc}")
                        continue
                    if data:
                        records.append((detail_id, data))
                    else:
                        errors.append(f"作品 {detail_id} 未采集到评论数据。")
            return {"records": records, "errors": errors, "with_reply": with_reply}

    def _on_comment_finished(self, result, error) -> None:
        if error:
            self._update_status(f"评论采集失败：{error}")
            return
        result = result or {"records": [], "errors": [], "with_reply": False}
        content = self._format_comment_result(result["records"], result["with_reply"])
        if result["errors"]:
            content = content + "\n\n异常信息：\n" + "\n".join(result["errors"])
        self._render_text(
            self.comment_result_text, content.strip() or "未采集到评论数据。"
        )
        total_records = sum(len(data) for _, data in result["records"])
        self._update_status(
            f"评论采集完成，共保存 {len(result['records'])} 个作品的数据，记录数：{total_records}。"
        )

    def _on_user_clicked(self) -> None:
        if not self._ensure_idle():
            return
        urls = self._parse_text_urls(self.user_url_text)
        if not urls:
            messagebox.showwarning("提示", "请先输入至少一个账号主页链接。")
            return
        self._save_basic_settings()
        self._render_text(self.user_result_text, "")
        self._update_status("正在采集账号详细信息...")
        self._run_coro_in_thread(self._user_coro(urls), self._on_user_finished)

    async def _user_coro(self, urls: list[str]) -> dict[str, Any]:
        async with self._douyin_task() as app:
            cli = TikTok(app.parameter, app.database)

            users: list[dict[str, Any]] = []
            errors: list[str] = []
            for url in urls:
                sec_user_ids = await cli.links.run(url, type_="user")
                if not sec_user_ids:
                    errors.append(f"链接 {url} 提取账号 sec_user_id 失败。")
                    continue
                for sec_user_id in sec_user_ids:
                    try:
                        data = await cli._get_user_data(sec_user_id)
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"账号 {sec_user_id} 采集失败：{exc}")
                        continue
                    if data:
                        users.append(data)
                    else:
                        errors.append(f"账号 {sec_user_id} 未采集到详细数据。")
            extracted = await cli._deal_user_data(users) if users else []
            return {"data": extracted or [], "errors": errors}

    def _on_user_finished(self, result, error) -> None:
        if error:
            self._update_status(f"账号信息采集失败：{error}")
            return
        result = result or {"data": [], "errors": []}
        content = self._format_user_result(result["data"])
        if result["errors"]:
            content = content + "\n\n异常信息：\n" + "\n".join(result["errors"])
        self._render_text(
            self.user_result_text, content.strip() or "未采集到账号数据。"
        )
        count = len(result["data"])
        if result["errors"]:
            self._update_status(f"已保存 {count} 条账号数据，部分主页无法读取。")
        else:
            self._update_status(f"账号信息采集完成，共保存 {count} 条账号数据。")

    def _update_search_mode_controls(self) -> None:
        channel = self.search_mode_map[self.search_mode_var.get()]
        for combo in (
            self.search_sort_combo,
            self.search_publish_combo,
            self.search_duration_combo,
            self.search_range_combo,
            self.search_content_type_combo,
            self.search_user_fans_combo,
            self.search_user_type_combo,
        ):
            combo.configure(state="disabled")

        if channel == 0:
            enabled = (
                self.search_sort_combo,
                self.search_publish_combo,
                self.search_duration_combo,
                self.search_range_combo,
                self.search_content_type_combo,
            )
        elif channel == 1:
            enabled = (
                self.search_sort_combo,
                self.search_publish_combo,
                self.search_duration_combo,
                self.search_range_combo,
            )
        elif channel == 2:
            enabled = (self.search_user_fans_combo, self.search_user_type_combo)
        else:
            enabled = ()

        for combo in enabled:
            combo.configure(state="readonly")

    def _render_text(self, widget: tk.Text, content: str) -> None:
        state = widget.cget("state")
        widget.configure(state="normal")
        widget.delete("1.0", tk.END)
        widget.insert("1.0", content)
        widget.configure(state=state)

    def _format_fields(
        self,
        records: Iterable[dict[str, Any]],
        fields: list[tuple[str, str]],
        *,
        limit: int = 5,
    ) -> list[str]:
        lines: list[str] = []
        for index, record in enumerate(records, start=1):
            if index > limit:
                break
            parts: list[str] = []
            for key, label in fields:
                value = record.get(key)
                if value in (None, "", [], {}):
                    continue
                parts.append(f"{label}: {self._shorten(value)}")
            lines.append(
                f"{index}. " + (" | ".join(parts) if parts else self._shorten(record))
            )
        return lines

    def _format_search_result(
        self,
        channel: int,
        name: str,
        data: list[dict[str, Any]],
    ) -> str:
        header = [f"保存名称：{name}", f"结果数量：{len(data)}", "", "结果预览："]
        fields_map = {
            0: [
                ("id", "作品ID"),
                ("type", "类型"),
                ("nickname", "昵称"),
                ("desc", "描述"),
            ],
            1: [
                ("id", "作品ID"),
                ("type", "类型"),
                ("nickname", "昵称"),
                ("desc", "描述"),
            ],
            2: [
                ("nickname", "昵称"),
                ("unique_id", "抖音号"),
                ("follower_count", "粉丝"),
                ("signature", "签名"),
            ],
            3: [("room_id", "直播ID"), ("nickname", "昵称"), ("signature", "签名")],
        }
        return "\n".join(
            header + self._format_fields(data, fields_map.get(channel, []), limit=8)
        )

    def _format_comment_result(
        self,
        records: list[tuple[str, list[dict[str, Any]]]],
        with_reply: bool,
    ) -> str:
        lines = [
            f"采集作品数：{len(records)}",
            f"是否采集回复：{'是' if with_reply else '否'}",
            "",
        ]
        for detail_id, comments in records:
            reply_count = sum(1 for item in comments if item.get("reply_id"))
            lines.append(
                f"作品 {detail_id}: 评论记录 {len(comments)} 条，回复记录 {reply_count} 条，保存文件：作品{detail_id}_评论数据"
            )
            lines.extend(
                self._format_fields(
                    comments,
                    [
                        ("cid", "评论ID"),
                        ("nickname", "昵称"),
                        ("text", "内容"),
                        ("reply_id", "回复ID"),
                    ],
                    limit=4,
                )
            )
            lines.append("")
        return "\n".join(lines)

    def _format_user_result(self, data: list[dict[str, Any]]) -> str:
        lines = [f"账号数量：{len(data)}", "保存文件：UserData", "", "结果预览："]
        lines.extend(
            self._format_fields(
                data,
                [
                    ("nickname", "昵称"),
                    ("unique_id", "抖音号"),
                    ("uid", "UID"),
                    ("follower_count", "粉丝"),
                    ("signature", "签名"),
                ],
                limit=8,
            )
        )
        return "\n".join(lines)

    def _select_all_accounts(self) -> None:
        self.selected_accounts = {
            i for i, account in enumerate(self.accounts_data) if account.works
        }
        self._refresh_account_rows()

    def _deselect_all_accounts(self) -> None:
        self.selected_accounts.clear()
        self._refresh_account_rows()

    def _refresh_account_rows(self):
        for i in range(len(self.accounts_data)):
            self.account_table.item(str(i), values=self._account_row(i))
        self._sync_download_button()


def main() -> None:
    if sys.platform == "win32":
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    root = tk.Tk()
    DouKGuiApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
