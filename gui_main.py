from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Iterable
from urllib.parse import urlsplit

from src.application import TikTokDownloader
from src.application.main_terminal import TikTok
from src.config import Settings
from src.custom import PROJECT_ROOT
from src.downloader import BilibiliDownloader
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
        self.root.geometry("1280x900")
        self.root.minsize(1040, 720)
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

        self.accounts_data: list[tuple[str, str, list[dict[str, Any]]]] = []
        self.account_check_vars: list[tk.BooleanVar] = []

        self.path_var = tk.StringVar(value=self.settings_data.get("root", ""))
        self.storage_format_var = tk.StringVar(
            value=self.settings_data.get("storage_format") or "xlsx"
        )
        self.login_state_var = tk.StringVar()
        self.status_var = tk.StringVar(value="就绪")

        self.total_var = tk.StringVar(value="0")
        self.image_var = tk.StringVar(value="0")
        self.video_var = tk.StringVar(value="0")
        self.cover_var = tk.StringVar(value="0")
        self.accounts_count_var = tk.StringVar(value="已识别主页数：0")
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

        self._refresh_login_state()
        self._build_ui()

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
        header = ttk.Frame(self.root, style="Header.TFrame", padding=(24, 12))
        header.pack(fill="x")
        brand = ttk.Frame(header, style="Header.TFrame")
        brand.pack(side="left")
        ttk.Label(
            brand,
            text="DouK Downloader",
            style="HeaderTitle.TLabel",
        ).pack(anchor="w")
        ttk.Label(
            brand,
            text="抖音 · TikTok · 哔哩哔哩素材采集与下载",
            style="HeaderSubtitle.TLabel",
        ).pack(anchor="w", pady=(2, 0))
        ttk.Label(
            header,
            textvariable=self.login_state_var,
            style="HeaderStatus.TLabel",
        ).pack(side="right", padx=(12, 0))

        path_frame = ttk.LabelFrame(self.root, text="工作区设置")
        path_frame.pack(fill="x", padx=20, pady=(12, 10))
        self._build_path_frame(path_frame)

        workspace = ttk.Panedwindow(self.root, orient=tk.VERTICAL)

        notebook = ttk.Notebook(workspace)

        single_tab = ttk.Frame(notebook)
        account_tab = ttk.Frame(notebook)
        search_tab = ttk.Frame(notebook)
        comment_tab = ttk.Frame(notebook)
        user_tab = ttk.Frame(notebook)
        notebook.add(single_tab, text="  ↓  单个素材  ")
        notebook.add(account_tab, text="  ▦  主页批量  ")
        notebook.add(search_tab, text="  ⌕  搜索采集  ")
        notebook.add(comment_tab, text="  ☵  评论采集  ")
        notebook.add(user_tab, text="  ◎  账号信息  ")

        self._build_single_tab(single_tab)
        self._build_account_tab(account_tab)
        self._build_search_tab(search_tab)
        self._build_comment_tab(comment_tab)
        self._build_user_tab(user_tab)

        log_frame = ttk.LabelFrame(workspace, text="运行日志")
        log_header = ttk.Frame(log_frame, style="Surface.TFrame")
        log_header.pack(fill="x")
        ttk.Label(
            log_header,
            text="实时查看任务进度与异常信息",
            style="SurfaceMuted.TLabel",
        ).pack(side="left")
        ttk.Button(
            log_header,
            text="清空",
            style="Ghost.TButton",
            command=self._clear_log,
        ).pack(
            side="right", padx=5, pady=2
        )
        log_body = ttk.Frame(log_frame, style="Surface.TFrame")
        log_body.pack(fill="both", expand=True, pady=(6, 0))
        self.log_text = tk.Text(log_body, height=4, wrap="word")
        log_scrollbar = ttk.Scrollbar(
            log_body,
            orient="vertical",
            command=self.log_text.yview,
        )
        self.log_text.configure(yscrollcommand=log_scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scrollbar.pack(side="right", fill="y")

        workspace.add(notebook, weight=5)
        workspace.add(log_frame, weight=1)

        status_frame = ttk.Frame(
            self.root,
            style="Status.TFrame",
            padding=(20, 7),
        )
        status_frame.pack(fill="x", side="bottom")
        ttk.Label(
            status_frame,
            text="●",
            style="StatusDot.TLabel",
        ).pack(side="left")
        ttk.Label(
            status_frame,
            textvariable=self.status_var,
            style="Status.TLabel",
            anchor="w",
        ).pack(
            fill="x",
            side="left",
            padx=(7, 0),
        )
        workspace.pack(fill="both", expand=True, padx=20, pady=(0, 8))

        self._style_text_widgets(self.root)
        self.log_text.configure(background="#111827", foreground="#DCE7F7")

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

    def _build_path_frame(self, parent: ttk.LabelFrame) -> None:
        ttk.Label(parent, text="下载目录", style="CardTitle.TLabel").grid(
            row=0,
            column=0,
            sticky="w",
        )
        path_entry = ttk.Entry(parent, textvariable=self.path_var)
        path_entry.grid(
            row=0,
            column=1,
            sticky="we",
            padx=(16, 8),
        )
        ttk.Button(parent, text="选择目录", command=self._select_directory).grid(
            row=0,
            column=2,
            sticky="e",
        )
        ttk.Button(
            parent,
            text="打开目录",
            style="Primary.TButton",
            command=self._open_download_root,
        ).grid(row=0, column=3, sticky="e", padx=(8, 0))

        ttk.Label(
            parent,
            text="数据格式",
            style="CardTitle.TLabel",
        ).grid(row=1, column=0, sticky="w", pady=(10, 0))
        ttk.Label(
            parent,
            text="用于搜索、评论和账号数据导出",
            style="SurfaceMuted.TLabel",
        ).grid(row=1, column=2, sticky="w", padx=(10, 0), pady=(10, 0))
        storage_combo = ttk.Combobox(
            parent,
            textvariable=self.storage_format_var,
            values=("xlsx", "csv", "sql"),
            state="readonly",
            width=12,
        )
        storage_combo.grid(
            row=1,
            column=1,
            sticky="w",
            padx=(16, 8),
            pady=(10, 0),
        )
        storage_combo.bind(
            "<<ComboboxSelected>>", lambda _event: self._save_basic_settings()
        )

        ttk.Button(
            parent,
            text="登录 / 更新抖音 Cookie",
            command=self._on_login_clicked,
        ).grid(
            row=1,
            column=3,
            sticky="e",
            pady=(10, 0),
        )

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
        padding = {"padx": 10, "pady": 5}
        self._add_page_header(
            parent,
            "主页作品批量下载",
            "预览账号作品数量，按账号与素材类型精准选择后批量下载。",
        )

        url_frame = ttk.LabelFrame(
            parent,
            text="抖音账号主页（可粘贴多条链接，每行一条或用空格分隔）",
        )
        url_frame.pack(fill="x", **padding)
        ttk.Label(url_frame, text="主页链接:").grid(row=0, column=0, sticky="nw")
        self.url_text = tk.Text(url_frame, height=2, wrap="none")
        self.url_text.grid(row=0, column=1, sticky="we", padx=5)
        self.url_text.bind("<Button-1>", self._on_url_text_click)
        ttk.Button(
            url_frame,
            text="获取预览",
            style="Primary.TButton",
            command=self._on_preview_clicked,
        ).grid(
            row=0,
            column=2,
            sticky="e",
        )
        url_frame.columnconfigure(1, weight=1)

        info_frame = ttk.LabelFrame(parent, text="作品统计与下载选项")
        info_frame.pack(fill="x", **padding)
        ttk.Label(info_frame, text="总作品数:").grid(row=0, column=0, sticky="w")
        ttk.Label(
            info_frame,
            textvariable=self.total_var,
            style="MetricValue.TLabel",
        ).grid(
            row=0, column=1, sticky="w"
        )
        ttk.Label(info_frame, text="图集数量:").grid(row=0, column=2, sticky="w")
        ttk.Label(
            info_frame,
            textvariable=self.image_var,
            style="MetricValue.TLabel",
        ).grid(
            row=0, column=3, sticky="w"
        )
        ttk.Label(info_frame, text="视频数量:").grid(row=0, column=4, sticky="w")
        ttk.Label(
            info_frame,
            textvariable=self.video_var,
            style="MetricValue.TLabel",
        ).grid(
            row=0, column=5, sticky="w"
        )
        ttk.Label(info_frame, text="封面数量:").grid(row=0, column=6, sticky="w")
        ttk.Label(
            info_frame,
            textvariable=self.cover_var,
            style="MetricValue.TLabel",
        ).grid(
            row=0, column=7, sticky="w"
        )

        ttk.Checkbutton(
            info_frame,
            text="下载图集",
            variable=self.download_image_var,
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Checkbutton(
            info_frame,
            text="下载视频（含实况）",
            variable=self.download_video_var,
        ).grid(row=1, column=2, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Checkbutton(
            info_frame,
            text="下载封面图",
            variable=self.download_cover_var,
        ).grid(row=1, column=4, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Checkbutton(
            info_frame,
            text="下载前清空账号文件夹（覆盖之前内容）",
            variable=self.overwrite_var,
        ).grid(row=1, column=6, columnspan=2, sticky="w", pady=(5, 0))
        ttk.Button(
            info_frame,
            text="下载所选内容",
            style="Primary.TButton",
            command=self._on_download_clicked,
        ).grid(
            row=2,
            column=7,
            sticky="e",
            pady=(5, 0),
        )
        for i in range(8):
            info_frame.columnconfigure(i, weight=1)

        review_pane = ttk.Panedwindow(parent, orient=tk.HORIZONTAL)
        review_pane.pack(fill="both", expand=True, **padding)

        accounts_frame = ttk.LabelFrame(
            review_pane,
            text="主页链接作品统计与选择",
        )
        header = ttk.Frame(accounts_frame)
        header.pack(fill="x", padx=5)
        ttk.Label(header, textvariable=self.accounts_count_var).pack(side="left")
        ttk.Button(
            header,
            text="全选",
            style="Compact.Ghost.TButton",
            command=self._select_all_accounts,
        ).pack(
            side="right"
        )
        ttk.Button(
            header,
            text="全不选",
            style="Compact.Ghost.TButton",
            command=self._deselect_all_accounts,
        ).pack(side="right", padx=(0, 5))

        accounts_body = ttk.Frame(accounts_frame)
        accounts_body.pack(fill="both", expand=True, padx=5, pady=2)
        self.accounts_canvas = tk.Canvas(
            accounts_body,
            background=self.COLORS["surface"],
            borderwidth=0,
            highlightthickness=0,
        )
        accounts_scrollbar = ttk.Scrollbar(
            accounts_body,
            orient="vertical",
            command=self.accounts_canvas.yview,
        )
        self.accounts_canvas.configure(yscrollcommand=accounts_scrollbar.set)
        accounts_scrollbar.pack(side="right", fill="y")
        self.accounts_canvas.pack(side="left", fill="both", expand=True)

        self.accounts_inner = ttk.Frame(self.accounts_canvas)
        accounts_window = self.accounts_canvas.create_window(
            (0, 0),
            window=self.accounts_inner,
            anchor="nw",
        )
        self.accounts_inner.bind(
            "<Configure>",
            lambda _event: self.accounts_canvas.configure(
                scrollregion=self.accounts_canvas.bbox("all")
            ),
        )
        self.accounts_canvas.bind(
            "<Configure>",
            lambda event: self.accounts_canvas.itemconfigure(
                accounts_window,
                width=event.width,
            ),
        )
        self._render_account_table_header()

        preview_frame = ttk.LabelFrame(
            review_pane,
            text="账号作品预览（每个账号展示前 5 条）",
        )
        self.preview_text = tk.Text(preview_frame, height=4, wrap="none")
        self.preview_text.pack(fill="both", expand=True)

        review_pane.add(accounts_frame, weight=2)
        review_pane.add(preview_frame, weight=3)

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

        input_frame = ttk.LabelFrame(parent, text="作品链接（可粘贴多条链接，每行一条或用空格分隔）")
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

        input_frame = ttk.LabelFrame(parent, text="抖音账号主页（可粘贴多条链接，每行一条或用空格分隔）")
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
        ).pack(
            side="right"
        )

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

    def _render_account_table_header(self) -> None:
        headers = ["选择", "序号", "UID", "昵称", "总作品数", "图集", "视频", "封面"]
        for widget in self.accounts_inner.winfo_children():
            widget.destroy()
        for col, text in enumerate(headers):
            ttk.Label(self.accounts_inner, text=text).grid(
                row=0,
                column=col,
                sticky="w",
                padx=2,
            )
        for col in range(len(headers)):
            self.accounts_inner.columnconfigure(col, weight=1)

    def _refresh_login_state(self) -> None:
        cookie = self.settings_data.get("cookie")
        logged_in = isinstance(cookie, dict) and (
            "sessionid" in cookie or "sessionid_ss" in cookie
        )
        self.login_state_var.set(
            "●  抖音已登录" if logged_in else "○  抖音未登录"
        )

    def _save_basic_settings(self) -> None:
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
        self._refresh_login_state()

    def _select_directory(self) -> None:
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
        self.log_text.insert(tk.END, text + "\n")
        self.log_text.see(tk.END)

    def _clear_log(self) -> None:
        self.log_text.delete("1.0", tk.END)

    def _console_log(self, text: str) -> None:
        self.root.after(0, lambda: self._log(text))

    def _update_status(self, text: str) -> None:
        self.status_var.set(text)
        self._log(text)
        self.root.update_idletasks()

    def _run_coro_in_thread(self, coro, callback) -> None:
        def worker() -> None:
            try:
                result = asyncio.run(coro)
                error = None
            except Exception as exc:  # noqa: BLE001
                result = None
                error = exc
                self._console_log(traceback.format_exc())
            self.root.after(0, lambda: callback(result, error))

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
        if (
            host == "b23.tv"
            or host == "bilibili.com"
            or host.endswith(".bilibili.com")
        ):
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

    def _configure_runtime_parameter(self, app: TikTokDownloader) -> None:
        root_value = self.path_var.get().strip()
        if root_value:
            root_path = Path(root_value)
            root_path.mkdir(parents=True, exist_ok=True)
            app.parameter.root = root_path
        app.parameter.storage_format = self.storage_format_var.get().strip().lower()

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

    def _on_url_text_click(self, event) -> str | None:
        try:
            index = self.url_text.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return None
        if self.url_text.compare(index, ">", "end-1c"):
            content = self.url_text.get("1.0", "end-1c")
            if content and not content.endswith("\n"):
                self.url_text.insert("end", "\n")
            self.url_text.mark_set("insert", "end-1c")
            self.url_text.see("end")
            return "break"
        return None
    def _on_login_clicked(self) -> None:
        self._update_status("正在启动 Playwright 获取抖音 Cookie...")
        self._run_coro_in_thread(self._login_coro(), self._on_login_finished)

    async def _login_coro(self):
        console = GuiConsole(gui_log=self._console_log, debug=False)
        # Cookie 更新不依赖下载器数据库、Parameter 或下载日志器。跳过它们可避免
        # 登录前的路径初始化失败，同时让该按钮只执行自身需要的最小流程。
        app = TikTokDownloader(console=console)
        return await app.auto_cookie_external()

    def _on_login_finished(self, result, error) -> None:
        if error:
            self._update_status(f"登录流程失败：{error}")
            return
        if not result:
            self._update_status("登录流程未完成，请查看运行日志。")
            return
        self.settings_data = self.settings.read()
        self._refresh_login_state()
        self._update_status("登录流程完成，Cookie 已更新。")

    def _on_single_download_clicked(self) -> None:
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
        root_value = (
            self.path_var.get().strip()
            or str(self.settings_data.get("root") or PROJECT_ROOT.joinpath("Download"))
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

        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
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
                console=console,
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
                    str(new_files[0]) if len(new_files) == 1 else str(output_dir.resolve())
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

    def _on_preview_clicked(self) -> None:
        urls = self._parse_text_urls(self.url_text)
        if not urls:
            messagebox.showwarning("提示", "请先输入至少一个抖音账号主页链接。")
            return
        self._save_basic_settings()
        self.preview_text.delete("1.0", tk.END)
        self._update_status("正在获取账号作品预览...")
        self._run_coro_in_thread(self._preview_coro(urls), self._on_preview_finished)

    async def _preview_coro(self, urls: list[str]):
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
            self._configure_runtime_parameter(app)
            cli = TikTok(app.parameter, app.database)

            accounts: list[tuple[str, str, list[dict[str, Any]]]] = []
            errors: list[str] = []
            for url in urls:
                try:
                    uid, name, data = await self._gui_fetch_account_works(cli, url)
                    if data:
                        accounts.append((uid, name, data))
                    else:
                        errors.append(f"链接 {url} 未获取到任何作品。")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"链接 {url} 预览失败：{exc}")
            return {"accounts": accounts, "errors": errors}

    @staticmethod
    async def _gui_fetch_account_works(
        cli: TikTok,
        homepage_url: str,
    ) -> tuple[str, str, list[dict[str, Any]]]:
        sec_user_id = await cli.check_sec_user_id(homepage_url)
        if not sec_user_id:
            raise RuntimeError("无法从主页链接中提取 sec_user_id。")

        info = await cli.get_user_info_data(sec_user_id=sec_user_id)
        account_data, earliest, latest = await cli._get_account_data(  # type: ignore[attr-defined]
            sec_user_id=sec_user_id,
            tab="post",
            earliest="",
            latest="",
            pages=None,
        )
        if not any(account_data):
            return sec_user_id, "", []

        data = await cli._batch_process_detail(  # type: ignore[attr-defined]
            account_data,
            api=True,
            earliest=earliest,
            latest=latest,
            tiktok=False,
            info=info,
            mode="post",
            mark="",
            user_id=sec_user_id,
        )
        if not data:
            return sec_user_id, "", []
        return data[0].get("uid", sec_user_id), data[0].get("nickname", ""), data

    def _on_preview_finished(self, result, error) -> None:
        if error:
            self._update_status(f"获取预览失败：{error}")
            return
        if not result or not result["accounts"]:
            for msg in (result or {}).get("errors", []):
                self._log(msg)
            self._update_status("未获取到任何作品。")
            return

        accounts = result["accounts"]
        for msg in result["errors"]:
            self._log(msg)

        self.accounts_data = accounts
        total = sum(len(data) for _, _, data in accounts)
        image_count = sum(
            1 for _, _, data in accounts for item in data if item.get("type") == "图集"
        )
        video_count = sum(
            1
            for _, _, data in accounts
            for item in data
            if item.get("type") in {"视频", "实况"}
        )
        cover_count = sum(
            1 for _, _, data in accounts for item in data if item.get("static_cover")
        )

        self.total_var.set(str(total))
        self.image_var.set(str(image_count))
        self.video_var.set(str(video_count))
        self.cover_var.set(str(cover_count))
        self.accounts_count_var.set(f"已识别主页数：{len(accounts)}")

        self._render_account_table_header()
        self.account_check_vars.clear()
        for row, (uid, name, data) in enumerate(accounts, start=1):
            var = tk.BooleanVar(value=True)
            self.account_check_vars.append(var)
            ttk.Checkbutton(self.accounts_inner, variable=var).grid(
                row=row,
                column=0,
                sticky="w",
                padx=2,
            )
            image_i = sum(1 for item in data if item.get("type") == "图集")
            video_i = sum(
                1 for item in data if item.get("type") in {"视频", "实况"}
            )
            cover_i = sum(1 for item in data if item.get("static_cover"))
            values = [
                str(row),
                uid,
                name,
                str(len(data)),
                str(image_i),
                str(video_i),
                str(cover_i),
            ]
            for col, value in enumerate(values, start=1):
                ttk.Label(self.accounts_inner, text=value).grid(
                    row=row,
                    column=col,
                    sticky="w",
                    padx=2,
                )

        lines: list[str] = []
        for index, (uid, name, data) in enumerate(accounts, start=1):
            lines.append(f"账号 {index}: UID={uid} 昵称={name} 作品数={len(data)}")
            for item in data[:5]:
                lines.append(
                    "  [{type}] {id} - {desc}".format(
                        type=item.get("type", ""),
                        id=item.get("id", ""),
                        desc=self._shorten(item.get("desc", ""), 90),
                    )
                )
            lines.append("")

        self.preview_text.delete("1.0", tk.END)
        self.preview_text.insert(
            tk.END,
            "\n".join(lines) if lines else "未获取到任何作品信息。\n",
        )
        self._update_status("预览完成。")

    def _on_download_clicked(self) -> None:
        if not self.accounts_data:
            messagebox.showwarning("提示", "请先获取预览，再进行下载。")
            return
        if not self.account_check_vars:
            messagebox.showwarning("提示", "未识别到主页链接，请重新获取预览。")
            return

        selected_accounts: list[tuple[str, str, list[dict[str, Any]]]] = []
        for account, var in zip(self.accounts_data, self.account_check_vars):
            if var.get():
                selected_accounts.append(account)
        if not selected_accounts:
            messagebox.showwarning("提示", "请至少选择一个主页链接再进行下载。")
            return

        media_types: set[str] = set()
        if self.download_image_var.get():
            media_types.add("图集")
        if self.download_video_var.get():
            media_types.update({"视频", "实况"})
        download_cover = self.download_cover_var.get()
        if not media_types and not download_cover:
            messagebox.showwarning("提示", "请至少选择一种下载内容。")
            return

        media_jobs: list[tuple[str, str, list[dict[str, Any]]]] = []
        cover_jobs: list[tuple[str, str, list[dict[str, Any]]]] = []
        cleanup_jobs: list[tuple[str, list[str]]] = []
        for uid, name, data in selected_accounts:
            cleanup_jobs.append(
                (uid, [str(item.get("id")) for item in data if item.get("id")])
            )
            if media_types:
                filtered = [item for item in data if item.get("type") in media_types]
                if filtered:
                    media_jobs.append((uid, name, filtered))
            if download_cover:
                cover_items = [item for item in data if item.get("static_cover")]
                if cover_items:
                    cover_jobs.append((uid, name, cover_items))

        if not media_jobs and not cover_jobs:
            messagebox.showwarning("提示", "当前筛选条件下没有可下载的内容。")
            return

        self._save_basic_settings()
        self._update_status("正在下载选中的内容...")
        self._run_coro_in_thread(
            self._download_coro(media_jobs, cover_jobs, cleanup_jobs),
            self._on_download_finished,
        )

    @staticmethod
    def _clear_account_folder(root: Path, uid: str) -> None:
        root_path = Path(root)
        if not root_path.is_dir():
            return
        prefix = f"UID{uid}_"
        for child in root_path.iterdir():
            if child.is_dir() and child.name.startswith(prefix):
                shutil.rmtree(child, ignore_errors=True)

    async def _download_coro(
        self,
        media_jobs: list[tuple[str, str, list[dict[str, Any]]]],
        cover_jobs: list[tuple[str, str, list[dict[str, Any]]]],
        cleanup_jobs: list[tuple[str, list[str]]],
    ) -> dict[str, int]:
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
            self._configure_runtime_parameter(app)

            if self.overwrite_var.get():
                for uid, ids in cleanup_jobs:
                    self._clear_account_folder(app.parameter.root, uid)
                    if ids:
                        try:
                            await app.database.delete_download_data(ids)
                        except Exception:  # noqa: BLE001
                            pass

            if media_jobs:
                media_cli = self._build_download_cli(
                    app,
                    download_main_files=True,
                    download_cover=False,
                )
                for uid, name, data in media_jobs:
                    self._console_log(
                        f"开始下载主页 UID={uid} 昵称={name} 的作品文件，数量: {len(data)}"
                    )
                    await media_cli.download_detail_batch(
                        data,
                        tiktok=False,
                        mode="post",
                        mark="",
                        user_id=uid,
                        user_name=name,
                    )

            if cover_jobs:
                cover_cli = self._build_download_cli(
                    app,
                    download_main_files=False,
                    download_cover=True,
                )
                for uid, name, data in cover_jobs:
                    self._console_log(
                        f"开始下载主页 UID={uid} 昵称={name} 的封面图，数量: {len(data)}"
                    )
                    await cover_cli.download_detail_batch(
                        data,
                        tiktok=False,
                        mode="post",
                        mark="",
                        user_id=uid,
                        user_name=name,
                    )

        return {
            "media_accounts": len(media_jobs),
            "cover_accounts": len(cover_jobs),
        }

    def _on_download_finished(self, result, error) -> None:
        if error:
            self._update_status(f"下载失败：{error}")
            return
        media_accounts = result.get("media_accounts", 0) if result else 0
        cover_accounts = result.get("cover_accounts", 0) if result else 0
        self._update_status(
            f"下载完成。作品下载账号数：{media_accounts}，封面下载账号数：{cover_accounts}。"
        )
    def _on_search_clicked(self) -> None:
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
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
            self._configure_runtime_parameter(app)
            cli = TikTok(app.parameter, app.database)
            name = cli._generate_search_name(model)
            data = await cli.deal_search_data(model)
            return {"channel": model.channel, "name": name, "data": data or []}

    def _on_search_finished(self, result, error) -> None:
        if error:
            self._update_status(f"搜索采集失败：{error}")
            return
        data = self._flatten_records(result.get("data", []) if result else [])
        if not data:
            self._render_text(self.search_result_text, "未采集到搜索结果。")
            self._update_status("搜索结果为空。")
            return
        content = self._format_search_result(
            result["channel"],
            result["name"],
            data,
        )
        self._render_text(self.search_result_text, content)
        self._update_status(
            f"搜索采集完成，已保存：{result['name']}，结果数：{len(data)}。"
        )

    def _on_comment_clicked(self) -> None:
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
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
            self._configure_runtime_parameter(app)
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
        self._render_text(self.comment_result_text, content.strip() or "未采集到评论数据。")
        total_records = sum(len(data) for _, data in result["records"])
        self._update_status(
            f"评论采集完成，共保存 {len(result['records'])} 个作品的数据，记录数：{total_records}。"
        )

    def _on_user_clicked(self) -> None:
        urls = self._parse_text_urls(self.user_url_text)
        if not urls:
            messagebox.showwarning("提示", "请先输入至少一个账号主页链接。")
            return
        self._save_basic_settings()
        self._render_text(self.user_result_text, "")
        self._update_status("正在采集账号详细信息...")
        self._run_coro_in_thread(self._user_coro(urls), self._on_user_finished)

    async def _user_coro(self, urls: list[str]) -> dict[str, Any]:
        console = GuiConsole(gui_log=self._console_log, debug=False)
        async with TikTokDownloader(console=console) as app:
            app.check_config()
            await app.check_settings(restart=False)
            self._configure_runtime_parameter(app)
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
        self._render_text(self.user_result_text, content.strip() or "未采集到账号数据。")
        self._update_status(f"账号信息采集完成，共保存 {len(result['data'])} 条账号数据。")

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
        widget.delete("1.0", tk.END)
        widget.insert(tk.END, content)
        widget.see("1.0")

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
            0: [("id", "作品ID"), ("type", "类型"), ("nickname", "昵称"), ("desc", "描述")],
            1: [("id", "作品ID"), ("type", "类型"), ("nickname", "昵称"), ("desc", "描述")],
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
        for var in self.account_check_vars:
            var.set(True)

    def _deselect_all_accounts(self) -> None:
        for var in self.account_check_vars:
            var.set(False)


def main() -> None:
    root = tk.Tk()
    DouKGuiApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
