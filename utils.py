# -*- coding: utf-8 -*-
"""通用工具模块

包含：
- strip_emoji               去除 emoji
- ErrorHandler              统一错误/警告/成功消息处理
- IconManager               矢量图标绘制 + emoji 图标
- DataCache                 Excel 数据缓存（含日期解析缓存）
- ProgressBar               进度条对话框
- SplashScreen              启动画面
- AsyncTask                 异步任务（线程安全 + Tk 主线程回调调度）
- Scheduler                 定时任务调度器

★ 本次修改（第 2 批）：
  1. DataCache 新增 `_parsed_cache` + `_parse_dates`：
     - 同一 mtime 内，日期列只做一次 `pd.to_datetime`
     - 结果 df 附加 `_dt` / `_year` / `_month` / `_day`，供下游统计复用
  2. `get_data` 读取 Excel 后自动走解析（若含日期列）
  3. `set_data` 支持显式传入已解析 df
  4. `invalidate()` 同步清理 `_parsed_cache`
  5. 所有原有对外 API 保持不变
"""

import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
import numpy as np
import os
import sys
import re
import time
import threading
from collections import OrderedDict
import logging
import inspect
import concurrent.futures
from datetime import datetime as dt

from config import StyleConfig, get_app_path, get_data_dir

logger = logging.getLogger(__name__)

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F1E0-\U0001F1FF"
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA00-\U0001FA6F"
    "\U0001FA70-\U0001FAFF"
    "\U00002600-\U000026FF"
    "\U00002700-\U000027BF"
    "\U00002B00-\U00002BFF"
    "\U0000FE00-\U0000FE0F"
    "\U000025A0-\U000025FF"
    "]",
    flags=re.UNICODE
)


def strip_emoji(text):
    """去除字符串中的 emoji 及变体选择符字符。"""
    if not isinstance(text, str):
        text = str(text)
    cleaned = _EMOJI_PATTERN.sub('', text)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


class ErrorHandler:
    @staticmethod
    def handle_error(e, context, show_message=True, parent=None):
        import traceback
        error_message = f"{context}: {str(e)}"
        logger.error(error_message)
        logger.error(f"错误堆栈: {traceback.format_exc()}")
        if show_message:
            messagebox.showerror("错误", error_message, parent=parent)
        return error_message

    @staticmethod
    def handle_warning(message, show_message=True, parent=None):
        logger.warning(message)
        if show_message:
            messagebox.showwarning("警告", message, parent=parent)

    @staticmethod
    def handle_success(message, show_message=True, parent=None):
        logger.info(message)
        if show_message:
            messagebox.showinfo("成功", message, parent=parent)

    @staticmethod
    def validate_input(condition, error_message, parent=None):
        if not condition:
            messagebox.showerror("输入错误", error_message, parent=parent)
            return False
        return True


class IconManager:
    ICONS = {
        'wallet': '💳', 'user': '👤', 'lock': '🔒', 'unlock': '🔓',
        'eye': '👁', 'eye_off': '🙈', 'income': '📈', 'expense': '📉',
        'debt': '💳', 'add': '➕', 'edit': '✏️', 'delete': '🗑️',
        'search': '🔍', 'refresh': '🔄', 'settings': '⚙️', 'logout': '🚪',
        'password': '🔑', 'users': '👥', 'history': '📝', 'success': '✅',
        'warning': '⚠️', 'error': '❌', 'info': 'ℹ️', 'plus': '➕',
        'minus': '➖', 'trending_up': '📈', 'trending_down': '📉',
        'calendar': '📅', 'clock': '🕐', 'bank': '🏦', 'credit_card': '💳',
        'cash': '💵', 'receipt': '🧾', 'chart': '📊', 'pie_chart': '🥧',
        'bar_chart': '📈', 'home': '🏠', 'category': '📁', 'tag': '🏷️',
        'gift': '🎁', 'food': '🍔', 'transport': '🚗', 'shopping': '🛒',
        'entertainment': '🎬', 'health': '🏥', 'education': '📚',
        'salary': '💼', 'bonus': '🎁', 'investment': '📈', 'loan': '💰',
        'repayment': '✅', 'admin': '👑', 'export': '📤', 'import': '📥',
        'backup': '💾', 'restore': '🔄', 'filter': '🔍', 'sort': '↕️',
        'download': '⬇️', 'upload': '⬆️', 'print': '🖨️', 'email': '📧',
        'phone': '📱', 'map': '🗺️', 'image': '🖼️', 'camera': '📷',
        'folder': '📁', 'file': '📄', 'excel': '📊', 'pdf': '📕',
        'csv': '📋', 'check': '✓', 'cross': '✗', 'star': '⭐',
        'heart': '❤️', 'bell': '🔔', 'message': '💬', 'help': '❓',
        'about': 'ℹ️', 'close': '✕', 'minimize': '—', 'maximize': '□',
        'menu': '☰', 'arrow_left': '←', 'arrow_right': '→',
        'arrow_up': '↑', 'arrow_down': '↓', 'chevron_left': '‹',
        'chevron_right': '›', 'chevron_up': '‹', 'chevron_down': '›',
        'chevron_left_double': '«', 'chevron_right_double': '»',
    }

    MODERN_ICONS = {
        'wallet': '\uE7B0', 'user': '\uE716', 'lock': '\uE72E',
        'unlock': '\uE7FE', 'eye': '\uE770', 'eye_off': '\uE70F',
        'income': '\uE8B5', 'expense': '\uE8B6', 'add': '\uE710',
        'edit': '\uE70F', 'delete': '\uE74D', 'search': '\uE721',
        'refresh': '\uE72C', 'settings': '\uE713', 'logout': '\uE8AC',
        'password': '\uE71B', 'users': '\uE711', 'history': '\uE771',
        'success': '\uE73E', 'warning': '\uE7BA', 'error': '\uE71A',
        'info': '\uE946', 'plus': '\uE710', 'minus': '\uE949',
        'calendar': '\uE787', 'clock': '\uE85D', 'bank': '\uE73A',
        'credit_card': '\uE73E', 'cash': '\uE8C4', 'receipt': '\uE8DA',
        'chart': '\uE8B9', 'pie_chart': '\uE94B', 'bar_chart': '\uE8B9',
        'home': '\uE80F', 'category': '\uE871', 'tag': '\uE77B',
        'filter': '\uE79B', 'sort': '\uE81C', 'export': '\uE726',
        'import': '\uE725', 'backup': '\uE774', 'restore': '\uE72C',
        'download': '\uE72C', 'upload': '\uE72E', 'check': '\uE73E',
        'cross': '\uE71A', 'star': '\uE734', 'heart': '\uE73E',
        'bell': '\uE717', 'help': '\uE737', 'close': '\uE711',
        'menu': '\uE700', 'arrow_left': '\uE76B', 'arrow_right': '\uE76C',
        'arrow_up': '\uE76D', 'arrow_down': '\uE76E',
    }

    @staticmethod
    def get_icon(icon_name, use_modern=False):
        if use_modern and icon_name in IconManager.MODERN_ICONS:
            return IconManager.MODERN_ICONS[icon_name]
        return IconManager.ICONS.get(icon_name, '📦')

    @staticmethod
    def create_icon_label(parent, icon_name, font_size=14, fg='white',
                          bg='#667eea', use_modern=False):
        icon_char = IconManager.get_icon(icon_name, use_modern)
        font_family = "Segoe MDL2 Assets" if use_modern else "Arial"
        return tk.Label(parent, text=icon_char, font=(font_family, font_size),
                        bg=bg, fg=fg)

    @staticmethod
    def draw_wallet_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("wallet_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        radius = size * 0.38
        canvas.create_oval(center_x - radius, center_y - radius,
                           center_x + radius, center_y + radius,
                           fill=color, outline="", tags="wallet_icon")
        inner_radius = radius * 0.75
        canvas.create_oval(center_x - inner_radius, center_y - inner_radius,
                           center_x + inner_radius, center_y + inner_radius,
                           fill="#ffffff", outline="", tags="wallet_icon")
        line_y_offset = [0.35, 0.15, -0.05, -0.25]
        for i, offset in enumerate(line_y_offset):
            line_y = center_y + offset * inner_radius * 1.2
            line_length = inner_radius * 1.5 * (1 - i * 0.15)
            canvas.create_line(center_x - line_length / 2, line_y,
                               center_x + line_length / 2, line_y,
                               fill="#4f46e5", width=2, tags="wallet_icon")
        corner_size = size * 0.08
        canvas.create_rectangle(center_x - inner_radius + corner_size,
                                center_y - inner_radius + corner_size,
                                center_x - inner_radius + corner_size * 2,
                                center_y - inner_radius + corner_size * 2,
                                fill="#fbbf24", tags="wallet_icon")

    @staticmethod
    def draw_user_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("user_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        head_size = size * 0.3
        body_width = size * 0.4
        body_height = size * 0.4
        canvas.create_oval(center_x - head_size,
                           center_y - head_size - size * 0.1,
                           center_x + head_size,
                           center_y + head_size - size * 0.1,
                           fill=color, outline="", tags="user_icon")
        canvas.create_rectangle(center_x - body_width / 2,
                                center_y + head_size - size * 0.1,
                                center_x + body_width / 2,
                                center_y + head_size - size * 0.1 + body_height,
                                fill=color, outline="", tags="user_icon")

    @staticmethod
    def draw_lock_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("lock_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        shackle_width = size * 0.2
        shackle_height = size * 0.35
        body_width = size * 0.55
        body_height = size * 0.45
        canvas.create_arc(center_x - shackle_width,
                          center_y - shackle_height - size * 0.05,
                          center_x + shackle_width,
                          center_y - shackle_height + shackle_width * 0.6,
                          start=225, extent=90, fill=color, outline="",
                          tags="lock_icon")
        canvas.create_line(center_x - shackle_width,
                           center_y - shackle_height - size * 0.05,
                           center_x - shackle_width,
                           center_y - shackle_height + shackle_width * 0.3,
                           fill=color, width=shackle_width * 0.6,
                           tags="lock_icon")
        canvas.create_line(center_x + shackle_width,
                           center_y - shackle_height - size * 0.05,
                           center_x + shackle_width,
                           center_y - shackle_height + shackle_width * 0.3,
                           fill=color, width=shackle_width * 0.6,
                           tags="lock_icon")
        body_top = center_y - shackle_height + shackle_width * 0.3
        canvas.create_rectangle(center_x - body_width / 2, body_top,
                                center_x + body_width / 2,
                                body_top + body_height,
                                fill=color, outline="", tags="lock_icon")
        keyhole_size = size * 0.12
        canvas.create_oval(center_x - keyhole_size / 2,
                           body_top + body_height * 0.55,
                           center_x + keyhole_size / 2,
                           body_top + body_height * 0.75,
                           fill="#4f46e5", tags="lock_icon")

    @staticmethod
    def draw_eye_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("eye_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        eye_width = size * 0.6
        eye_height = size * 0.45
        canvas.create_oval(center_x - eye_width / 2, center_y - eye_height / 2,
                           center_x + eye_width / 2, center_y + eye_height / 2,
                           fill="white", outline=color, width=2,
                           tags="eye_icon")
        pupil_size = size * 0.2
        canvas.create_oval(center_x - pupil_size / 2, center_y - pupil_size / 2,
                           center_x + pupil_size / 2, center_y + pupil_size / 2,
                           fill="#4f46e5", tags="eye_icon")

    @staticmethod
    def draw_eye_off_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("eye_off_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        eye_width = size * 0.6
        eye_height = size * 0.45
        canvas.create_oval(center_x - eye_width / 2, center_y - eye_height / 2,
                           center_x + eye_width / 2, center_y + eye_height / 2,
                           fill="white", outline=color, width=2,
                           tags="eye_off_icon")
        canvas.create_line(center_x - eye_width / 2 - 5,
                           center_y - eye_height / 2 - 5,
                           center_x + eye_width / 2 + 5,
                           center_y + eye_height / 2 + 5,
                           fill=color, width=2, tags="eye_off_icon")
        canvas.create_line(center_x + eye_width / 2 + 5,
                           center_y - eye_height / 2 - 5,
                           center_x - eye_width / 2 - 5,
                           center_y + eye_height / 2 + 5,
                           fill=color, width=2, tags="eye_off_icon")

    @staticmethod
    def draw_plus_icon(canvas, x, y, size, color="#10b981"):
        canvas.delete("plus_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        line_width = size * 0.15
        padding = size * 0.3
        canvas.create_line(center_x - size / 2 + padding, center_y,
                           center_x + size / 2 - padding, center_y,
                           fill=color, width=line_width, tags="plus_icon")
        canvas.create_line(center_x, center_y - size / 2 + padding,
                           center_x, center_y + size / 2 - padding,
                           fill=color, width=line_width, tags="plus_icon")

    @staticmethod
    def draw_edit_icon(canvas, x, y, size, color="#f59e0b"):
        canvas.delete("edit_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        pencil_length = size * 0.7
        pencil_width = size * 0.15
        canvas.create_polygon(
            center_x - pencil_width / 2, center_y - pencil_length / 2,
            center_x + pencil_width / 2, center_y - pencil_length / 2,
            center_x + pencil_width / 2,
            center_y + pencil_length / 2 - size * 0.2,
            center_x, center_y + pencil_length / 2,
            center_x - pencil_width / 2,
            center_y + pencil_length / 2 - size * 0.2,
            fill=color, tags="edit_icon"
        )
        eraser_width = size * 0.2
        eraser_height = size * 0.15
        canvas.create_rectangle(
            center_x - eraser_width / 2,
            center_y + pencil_length / 2 - size * 0.2,
            center_x + eraser_width / 2, center_y + pencil_length / 2,
            fill="#64748b", tags="edit_icon"
        )

    @staticmethod
    def draw_delete_icon(canvas, x, y, size, color="#ef4444"):
        canvas.delete("delete_icon")
        padding = size * 0.2
        body_width = size * 0.55
        body_height = size * 0.6
        body_x = x + size / 2 - body_width / 2
        body_y = y + padding
        canvas.create_rectangle(body_x, body_y, body_x + body_width,
                                body_y + body_height, fill=color,
                                tags="delete_icon")
        lid_width = body_width * 1.15
        lid_height = size * 0.15
        lid_x = x + size / 2 - lid_width / 2
        lid_y = body_y - lid_height
        canvas.create_rectangle(lid_x, lid_y, lid_x + lid_width,
                                lid_y + lid_height, fill=color,
                                tags="delete_icon")
        canvas.create_line(lid_x + lid_width * 0.1, lid_y + lid_height / 2,
                           lid_x + lid_width * 0.9, lid_y + lid_height / 2,
                           fill="#991b1b", width=2, tags="delete_icon")

    @staticmethod
    def draw_search_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("search_icon")
        padding = size * 0.2
        center_x = x + size / 2
        center_y = y + size / 2
        radius = size * 0.3
        canvas.create_arc(center_x - radius, center_y - radius,
                          center_x + radius, center_y + radius,
                          start=45, extent=270, fill="", outline=color,
                          width=2, tags="search_icon")
        canvas.create_line(center_x + radius * 0.7, center_y + radius * 0.7,
                           center_x + size / 2 - padding,
                           center_y + size / 2 - padding,
                           fill=color, width=2, tags="search_icon")

    @staticmethod
    def draw_trending_up_icon(canvas, x, y, size, color="#10b981"):
        canvas.delete("trending_up_icon")
        chart_width = size * 0.7
        chart_height = size * 0.7
        chart_x = x + size / 2 - chart_width / 2
        chart_y = y + size / 2 - chart_height / 2
        bar_width = chart_width / 4
        bar_heights = [0.2, 0.4, 0.6, 0.85]
        for i, bar_height in enumerate(bar_heights):
            bar_x = chart_x + i * bar_width
            bar_y = chart_y + chart_height * (1 - bar_height)
            canvas.create_rectangle(bar_x + 2, bar_y, bar_x + bar_width - 2,
                                    chart_y + chart_height, fill=color,
                                    tags="trending_up_icon")
        line_points = []
        for i, bar_height in enumerate(bar_heights):
            point_x = chart_x + i * bar_width + bar_width / 2
            point_y = chart_y + chart_height * (1 - bar_height)
            line_points.extend([point_x, point_y])
        canvas.create_line(*line_points, fill="#059669", width=2, smooth=True,
                           tags="trending_up_icon")

    @staticmethod
    def draw_trending_down_icon(canvas, x, y, size, color="#ef4444"):
        canvas.delete("trending_down_icon")
        chart_width = size * 0.7
        chart_height = size * 0.7
        chart_x = x + size / 2 - chart_width / 2
        chart_y = y + size / 2 - chart_height / 2
        bar_width = chart_width / 4
        bar_heights = [0.85, 0.6, 0.4, 0.2]
        for i, bar_height in enumerate(bar_heights):
            bar_x = chart_x + i * bar_width
            bar_y = chart_y + chart_height * (1 - bar_height)
            canvas.create_rectangle(bar_x + 2, bar_y, bar_x + bar_width - 2,
                                    chart_y + chart_height, fill=color,
                                    tags="trending_down_icon")
        line_points = []
        for i, bar_height in enumerate(bar_heights):
            point_x = chart_x + i * bar_width + bar_width / 2
            point_y = chart_y + chart_height * (1 - bar_height)
            line_points.extend([point_x, point_y])
        canvas.create_line(*line_points, fill="#dc2626", width=2, smooth=True,
                           tags="trending_down_icon")

    @staticmethod
    def draw_chart_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("chart_icon")
        chart_width = size * 0.7
        chart_height = size * 0.7
        chart_x = x + size / 2 - chart_width / 2
        chart_y = y + size / 2 - chart_height / 2
        bar_width = chart_width / 5
        bar_heights = [0.5, 0.75, 0.4, 0.85, 0.6]
        for i, bar_height in enumerate(bar_heights):
            bar_x = chart_x + i * bar_width
            bar_y = chart_y + chart_height * (1 - bar_height)
            canvas.create_rectangle(bar_x + 2, bar_y, bar_x + bar_width - 2,
                                    chart_y + chart_height, fill=color,
                                    tags="chart_icon")

    @staticmethod
    def draw_pie_chart_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("pie_chart_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        radius = size * 0.35
        canvas.create_arc(center_x - radius, center_y - radius,
                          center_x + radius, center_y + radius,
                          start=0, extent=120, fill="#667eea",
                          tags="pie_chart_icon")
        canvas.create_arc(center_x - radius, center_y - radius,
                          center_x + radius, center_y + radius,
                          start=120, extent=130, fill="#8b5cf6",
                          tags="pie_chart_icon")
        canvas.create_arc(center_x - radius, center_y - radius,
                          center_x + radius, center_y + radius,
                          start=250, extent=110, fill="#06b6d4",
                          tags="pie_chart_icon")

    @staticmethod
    def draw_calendar_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("calendar_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        body_width = size * 0.7
        body_height = size * 0.7
        body_x = center_x - body_width / 2
        body_y = center_y - body_height / 2
        canvas.create_rectangle(body_x, body_y, body_x + body_width,
                                body_y + body_height, fill=color,
                                tags="calendar_icon")
        header_height = body_height * 0.25
        canvas.create_rectangle(body_x, body_y, body_x + body_width,
                                body_y + header_height, fill="#4f46e5",
                                tags="calendar_icon")
        day_number = str(dt.now().day)
        canvas.create_text(center_x, center_y, text=day_number,
                           font=("微软雅黑", int(size * 0.25), "bold"),
                           fill="white", tags="calendar_icon")

    @staticmethod
    def draw_settings_icon(canvas, x, y, size, color="#667eea"):
        canvas.delete("settings_icon")
        center_x = x + size / 2
        center_y = y + size / 2
        radius = size * 0.35
        canvas.create_oval(center_x - radius, center_y - radius,
                           center_x + radius, center_y + radius,
                           fill="white", outline=color, width=2,
                           tags="settings_icon")


class DataCache:
    """数据缓存（基于 SQLite 数据集版本号失效）

    数据已统一存进 SQLite（见 storage.py），因此缓存不再依赖文件 mtime，
    而是比对数据集 version：只要有人写过，version 就会 +1，缓存自动失效。
    这样彻底解决了旧版「Excel 延迟写盘 → 读到旧数据」的问题。

    ★ get_data 返回副本，调用方修改不会污染缓存。
    ★ 含「日期」列时会附加 _dt / _year / _month / _day 辅助列供统计复用。
    """

    LRU = "lru"
    MRU = "mru"
    FIFO = "fifo"
    SIZE_BASED = "size_based"
    LFU = "lfu"

    def __init__(self, cache_size=15, eviction_policy=LRU, timeout=3600,
                 max_cache_size_mb=200):
        self.cache = OrderedDict()          # key -> (version, df)
        self.cache_size = max(1, int(cache_size or 1))
        self.eviction_policy = eviction_policy
        self.timeout = timeout
        self.max_cache_size_mb = max_cache_size_mb
        self.current_cache_size = 0.0
        self.stats = {
            'hits': 0, 'misses': 0, 'evictions': 0, 'bytes_saved': 0,
            'load_time_saved': 0, 'preload_hits': 0, 'cache_efficiency': 0.0,
            'date_parse_hits': 0, 'date_parse_misses': 0,
        }
        self.preload_queue = []
        self.is_preloading = False
        self.preload_lock = threading.Lock()
        self.cache_lock = threading.RLock()
        self.initialized = True
        logger.info("数据缓存系统初始化完成（SQLite 版本号模式）")

    # ==================== 工具 ====================

    @staticmethod
    def _key(file_path):
        try:
            from storage import dataset_key
            return dataset_key(file_path)
        except Exception:
            return os.path.basename(str(file_path or ""))

    @staticmethod
    def _parse_dates(df):
        """附加 _dt / _year / _month / _day 辅助列（向量化）"""
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return df
        if "日期" not in df.columns or "_dt" in df.columns:
            return df
        try:
            dates = df["日期"].astype(str).str.strip()
            dt_series = pd.to_datetime(dates, errors="coerce")
            df["_dt"] = dt_series
            df["_year"] = dt_series.dt.year
            df["_month"] = dt_series.dt.month
            df["_day"] = dt_series.dt.day
        except Exception as e:
            logger.debug(f"日期解析失败: {e}")
        return df

    def _df_size_mb(self, df):
        try:
            return float(df.memory_usage(deep=True).sum()) / (1024 * 1024)
        except Exception:
            return 0.0

    # ==================== 主入口 ====================

    def get_data(self, file_path):
        """读取数据集（命中缓存时返回副本）"""
        if not file_path:
            return pd.DataFrame()
        key = self._key(file_path)
        try:
            from storage import read_df, revision
        except Exception as e:
            logger.error(f"存储层不可用: {e}")
            return pd.DataFrame()

        version = revision(key)
        with self.cache_lock:
            item = self.cache.get(key)
            if item is not None and item[0] == version:
                self.stats['hits'] += 1
                self.cache.move_to_end(key)
                self._refresh_efficiency()
                return item[1].copy()
            self.stats['misses'] += 1

        try:
            df = read_df(key)
        except Exception as e:
            logger.error(f"读取数据集失败: {file_path}, 错误: {e}")
            return pd.DataFrame()
        if df is None:
            df = pd.DataFrame()
        df = self._parse_dates(df)
        self.stats['date_parse_misses'] += 1

        with self.cache_lock:
            self._store(key, version, df)
            self._refresh_efficiency()
        return df.copy()

    def set_data(self, file_path, data, mtime=None, load_time=0,
                 file_size=None):
        """外部直接写入缓存（版本号取当前数据集版本）"""
        key = self._key(file_path)
        try:
            from storage import revision
            version = revision(key)
        except Exception:
            version = 0
        with self.cache_lock:
            self._store(key, version, data)
        if load_time > 0:
            self.stats['load_time_saved'] += load_time

    def _store(self, key, version, df):
        if df is None:
            df = pd.DataFrame()
        old = self.cache.pop(key, None)
        if old is not None:
            self.current_cache_size -= self._df_size_mb(old[1])
        guard = 0
        while len(self.cache) >= self.cache_size and self.cache and guard < 64:
            self._evict_item()
            guard += 1
        self.cache[key] = (version,
                           df.copy() if hasattr(df, 'copy') else df)
        self.current_cache_size += self._df_size_mb(self.cache[key][1])

    def _refresh_efficiency(self):
        total = self.stats['hits'] + self.stats['misses']
        if total > 0:
            self.stats['cache_efficiency'] = self.stats['hits'] / total

    def _evict_item(self):
        if not self.cache:
            return
        self.stats['evictions'] += 1
        if self.eviction_policy == self.MRU:
            key = next(reversed(self.cache))
        elif self.eviction_policy == self.LFU:
            key = next(iter(self.cache))
        else:
            key = next(iter(self.cache))
        old = self.cache.pop(key, None)
        if old is not None:
            self.current_cache_size -= self._df_size_mb(old[1])

    def invalidate(self, file_path=None):
        """清空缓存（或让某个数据集缓存失效）"""
        with self.cache_lock:
            if file_path:
                key = self._key(file_path)
                old = self.cache.pop(key, None)
                if old is not None:
                    self.current_cache_size -= self._df_size_mb(old[1])
            else:
                self.cache.clear()
                self.current_cache_size = 0.0
                self.stats = {
                    'hits': 0, 'misses': 0, 'evictions': 0,
                    'bytes_saved': 0, 'load_time_saved': 0,
                    'preload_hits': 0, 'cache_efficiency': 0.0,
                    'date_parse_hits': 0, 'date_parse_misses': 0,
                }

    def get_stats(self):
        with self.cache_lock:
            stats = self.stats.copy()
            stats['current_cache_size'] = round(self.current_cache_size, 2)
            stats['cache_size'] = len(self.cache)
            stats['max_cache_size'] = self.cache_size
            stats['parsed_cache_size'] = len(self.cache)
            return stats

    def update_config(self, cache_size=None, eviction_policy=None,
                      timeout=None, max_cache_size_mb=None):
        with self.cache_lock:
            if cache_size is not None:
                self.cache_size = max(1, int(cache_size))
                while len(self.cache) > self.cache_size and self.cache:
                    self._evict_item()
            if eviction_policy is not None:
                self.eviction_policy = eviction_policy
            if timeout is not None:
                self.timeout = timeout
            if max_cache_size_mb is not None:
                self.max_cache_size_mb = max_cache_size_mb

    def add_to_preload_queue(self, file_path, priority=1):
        with self.preload_lock:
            if file_path not in self.preload_queue:
                self.preload_queue.append((priority, file_path))
                if not self.is_preloading:
                    self.start_preloading()

    def start_preloading(self):
        with self.preload_lock:
            if not self.preload_queue or self.is_preloading:
                return
            self.is_preloading = True

        def preload_worker():
            try:
                while True:
                    with self.preload_lock:
                        if not self.preload_queue:
                            return
                        _priority, file_path = self.preload_queue.pop(0)
                    if self._key(file_path) in self.cache:
                        self.stats['preload_hits'] += 1
                        continue
                    try:
                        self.get_data(file_path)
                    except Exception as e:
                        logger.debug(f"预加载数据失败: {file_path}, 错误: {e}")
            finally:
                with self.preload_lock:
                    self.is_preloading = False

        threading.Thread(target=preload_worker, daemon=True,
                         name="preload_worker").start()

    def warmup_cache(self, file_paths):
        for file_path in file_paths:
            if file_path:
                self.add_to_preload_queue(file_path, priority=0)

    def get_cache_info(self):
        with self.cache_lock:
            return {
                'cache_size': len(self.cache),
                'max_cache_size': self.cache_size,
                'current_cache_size_mb': round(self.current_cache_size, 2),
                'max_cache_size_mb': self.max_cache_size_mb,
                'eviction_policy': self.eviction_policy,
                'timeout': self.timeout,
                'cached_files': list(self.cache.keys()),
                'parsed_cache_size': len(self.cache),
                'stats': self.get_stats()
            }


class ProgressBar(tk.Toplevel):
    def __init__(self, parent, title="处理中", max_value=100):
        super().__init__(parent)
        self.parent = parent
        self.title(title)
        self.geometry("300x100")
        self.resizable(False, False)
        self.attributes("-topmost", True)

        self.update_idletasks()
        width = self.winfo_width()
        height = self.winfo_height()
        x = (self.parent.winfo_width() // 2) - (width // 2) + self.parent.winfo_x()
        y = (self.parent.winfo_height() // 2) - (height // 2) + self.parent.winfo_y()
        self.geometry(f"{width}x{height}+{x}+{y}")

        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(
            self, variable=self.progress_var, maximum=max_value,
            mode="determinate", length=280
        )
        self.progress_bar.pack(pady=20)
        self.progress_label = tk.Label(self, text="0%")
        self.progress_label.pack()
        self.protocol("WM_DELETE_WINDOW", lambda: None)

    def update_progress(self, value, message=None):
        self.progress_var.set(value)
        if message:
            self.progress_label.config(text=message)
        else:
            percent = int((value / self.progress_bar.cget("maximum")) * 100)
            self.progress_label.config(text=f"{percent}%")
        self.update_idletasks()

    def close(self):
        self.destroy()


class SplashScreen:
    def __init__(self, parent=None, on_close=None):
        if parent:
            self.root = tk.Toplevel(parent)
        else:
            self.root = tk.Tk()
        self.root.title("账本管理系统")
        self.root.geometry("500x500")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x = (screen_width - 500) // 2
        y = (screen_height - 500) // 2
        self.root.geometry(f"500x500+{x}+{y}")
        self.root.configure(bg=StyleConfig.PRIMARY_COLOR)

        title_label = tk.Label(self.root, text="💰 账本管理系统",
                               font=("微软雅黑", 24, "bold"),
                               bg=StyleConfig.PRIMARY_COLOR, fg='white')
        title_label.pack(pady=50)

        self.progress = ttk.Progressbar(self.root, mode='indeterminate',
                                        length=300)
        self.progress.pack(pady=20)
        self.progress.start(10)

        from config import APP_VERSION
        version_label = tk.Label(self.root, text=f"Version {APP_VERSION}",
                                 font=("微软雅黑", 10),
                                 bg=StyleConfig.PRIMARY_COLOR,
                                 fg=StyleConfig.TEXT_TERTIARY)
        version_label.pack(side=tk.BOTTOM, pady=20)

        self.is_closing = False
        self.on_close = on_close
        self.root.after(2000, self.safe_destroy)

    def safe_destroy(self):
        if not self.is_closing:
            self.is_closing = True
            try:
                self.progress.stop()
                self.root.destroy()
                if self.on_close:
                    self.on_close()
            except Exception as e:
                logger.error(f"销毁启动画面时出错: {e}")


class AsyncTask:
    """异步任务管理器

    ★ 修复7（线程安全）：进度回调调度到 Tk 主线程；
      若 Tk root 已销毁则直接丢弃，绝不从工作线程调用 Tk 回调。
    """
    STATUS_PENDING = 'pending'
    STATUS_RUNNING = 'running'
    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_ERROR = 'error'

    def __init__(self, parent, task_func, callback=None, progress_callback=None):
        self.parent = parent
        self.task_func = task_func
        self.callback = callback
        self.progress_callback = progress_callback
        self.thread = None
        self._should_cancel = False
        self.result = None
        self.error = None
        self.status = self.STATUS_PENDING
        self.task_id = f"task_{id(self)}"
        self._tk_root = self._resolve_tk_root(parent)

    @staticmethod
    def _resolve_tk_root(obj):
        """从任意对象解析出可调用 after() 的 Tk 根"""
        if obj is None:
            return None
        if hasattr(obj, 'after'):
            return obj
        if hasattr(obj, 'root') and getattr(obj, 'root', None) and \
                hasattr(obj.root, 'after'):
            return obj.root
        if hasattr(obj, 'parent') and getattr(obj, 'parent', None) and \
                hasattr(obj.parent, 'after'):
            return obj.parent
        return None

    def _run_task(self):
        self.status = self.STATUS_RUNNING
        try:
            if self._should_cancel:
                self.status = self.STATUS_CANCELLED
                return
            sig = inspect.signature(self.task_func)
            if 'progress_callback' in sig.parameters:
                self.result = self.task_func(
                    progress_callback=self._update_progress)
            elif len(sig.parameters) == 1:
                self.result = self.task_func(self._update_progress)
            else:
                self.result = self.task_func()
            if not self._should_cancel:
                self.status = self.STATUS_COMPLETED
        except Exception as e:
            if not self._should_cancel:
                self.error = e
                self.status = self.STATUS_ERROR
                logger.error(f"异步任务 {self.task_id} 执行失败: {str(e)}")
        finally:
            if not self._should_cancel:
                if self._tk_root:
                    try:
                        self._tk_root.after(0, self._on_task_complete)
                    except Exception as e:
                        logger.debug(f"调度回调失败: {e}")
                        self._on_task_complete()
                else:
                    self._on_task_complete()

    def _update_progress(self, *args, **kwargs):
        """进度回调 - 必须调度到 Tk 主线程

        ★ 修复7：若 Tk root 已销毁，直接丢弃回调，避免跨线程调用 Tk。
        """
        if self._should_cancel or not self.progress_callback:
            return
        tk_root = self._tk_root

        if len(args) == 2:
            value, message = args
            fn = lambda: self.progress_callback(value, message)
        elif len(args) == 3:
            current, total, status = args
            progress = (current / total) * 100 if total > 0 else 0
            fn = lambda: self.progress_callback(min(100, progress), status)
        elif 'progress' in kwargs:
            progress = kwargs.get('progress', 0)
            status = kwargs.get('status', '处理中...')
            fn = lambda: self.progress_callback(progress, status)
        else:
            return

        if tk_root:
            try:
                if tk_root.winfo_exists():
                    tk_root.after(0, fn)
                    return
            except Exception as e:
                logger.debug(f"调度进度回调失败: {e}")
            return

        try:
            fn()
        except Exception as e:
            logger.debug(f"直接调用进度回调失败: {e}")

    def _on_task_complete(self):
        if self.callback:
            try:
                if self.error:
                    self.callback(None, self.error)
                else:
                    self.callback(self.result, None)
            except Exception as e:
                logger.error(f"异步任务 {self.task_id} 回调执行失败: {str(e)}")

    def start(self):
        if self.status == self.STATUS_PENDING:
            self.thread = threading.Thread(target=self._run_task,
                                           name=self.task_id)
            self.thread.daemon = True
            self.thread.start()
        return self

    def cancel(self):
        if self.status in [self.STATUS_PENDING, self.STATUS_RUNNING]:
            self._should_cancel = True
            self.status = self.STATUS_CANCELLED
            return True
        return False

    def is_running(self):
        return self.status == self.STATUS_RUNNING

    def wait(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)
        return self.result, self.error

    def get_status(self):
        return self.status


class Scheduler:
    """定时任务调度器"""
    def __init__(self):
        self.running = False
        self.thread = None
        self.app_instance = None

    def set_app_instance(self, app):
        self.app_instance = app

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name="scheduler")
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)

    def _run(self):
        last_clean_date = None
        while self.running:
            try:
                current_time = dt.now()
                current_date = current_time.date()
                if current_time.hour == 2 and last_clean_date != current_date:
                    logger.info("调度器执行登录历史清理")
                    self._clean_login_history()
                    self._check_auto_backup()
                    last_clean_date = current_date
                    time.sleep(3600)
                else:
                    time.sleep(3600)
            except Exception as e:
                logger.error(f"调度器执行失败: {e}")
                time.sleep(600)

    def _check_auto_backup(self):
        try:
            if self.app_instance:
                logger.info("调度器执行自动备份检查")
                if hasattr(self.app_instance, 'check_and_perform_backup'):
                    backup_thread = threading.Thread(
                        target=self.app_instance.check_and_perform_backup,
                        daemon=True, name="auto_backup_check"
                    )
                    backup_thread.start()
        except Exception as e:
            logger.error(f"执行自动备份检查失败: {e}")

    def _clean_login_history(self):
        try:
            if self.app_instance:
                self.app_instance.auto_clean_login_history()
        except Exception as e:
            logger.error(f"执行登录历史清理失败: {e}")