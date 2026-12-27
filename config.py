# 账本管理系统 - 配置模块
# 包含路径配置、日志配置、样式配置、工具函数等公共配置内容

import tkinter as tk
from tkinter import messagebox, ttk, filedialog, colorchooser
import pandas as pd
import numpy as np
import os
import sys
import hashlib
import secrets
import datetime
from datetime import datetime as dt
import shutil
import calendar
from dateutil.relativedelta import relativedelta
import threading
import time
import socket
import json
import base64
import inspect
import concurrent.futures
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from collections import OrderedDict
import logging
from logging.handlers import RotatingFileHandler
import tempfile
import traceback
import ctypes
from ctypes import wintypes

# ============================================================
# 确定应用程序路径和数据目录
# ============================================================
if getattr(sys, 'frozen', False):
    _APP_PATH = os.path.dirname(sys.executable)
else:
    _APP_PATH = os.path.dirname(os.path.abspath(__file__))

# 测试模式优先：若设置了 LEDGER_TEST_DIR 环境变量，则使用该目录
_TEST_DIR_ENV = os.environ.get("LEDGER_TEST_DIR")
if _TEST_DIR_ENV:
    _DATA_DIR = _TEST_DIR_ENV
else:
    _DATA_DIR = os.path.join(_APP_PATH, "账本管理系统数据")

os.makedirs(_DATA_DIR, exist_ok=True)

# 应用版本号 - 全项目统一引用
APP_VERSION = "24.0.0"


def cleanup_old_logs(log_dir, max_age_days=365):
    """清理指定目录中超过指定天数的日志文件

    说明：使用局部 logger，避免调用时全局 logger 尚未初始化的问题。
    """
    _lg = logging.getLogger(__name__ + ".log_cleanup")
    try:
        if not os.path.exists(log_dir):
            return
        now = time.time()
        deleted_count = 0
        for filename in os.listdir(log_dir):
            filepath = os.path.join(log_dir, filename)
            if not os.path.isfile(filepath):
                continue
            is_log = filename.endswith('.log') or '.log.' in filename
            if not is_log:
                continue
            file_mtime = os.path.getmtime(filepath)
            age_days = (now - file_mtime) / (24 * 3600)
            if age_days > max_age_days:
                try:
                    os.remove(filepath)
                    deleted_count += 1
                    _lg.info(f"[日志清理] 已删除过期日志: {filename} "
                             f"({age_days:.0f}天前)")
                except Exception as e:
                    _lg.warning(f"[日志清理] 删除日志失败 {filename}: {e}")
        if deleted_count > 0:
            _lg.info(f"[日志清理] 共清理 {deleted_count} 个过期日志文件")
    except Exception as e:
        _lg.warning(f"[日志清理] 清理日志时出错: {e}")


# 配置日志记录
if getattr(sys, 'frozen', False):
    logging.disable(logging.CRITICAL)
    logging.basicConfig(level=logging.CRITICAL)
else:
    _LOG_FILE = os.path.join(_DATA_DIR, '账本管理系统.log')
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            RotatingFileHandler(_LOG_FILE, maxBytes=5 * 1024 * 1024,
                                backupCount=3, encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )
logger = logging.getLogger(__name__)
logger.info(f"应用程序启动，数据目录: {_DATA_DIR}")

# 日志清理：放在 logger 定义之后，改用 logger
cleanup_old_logs(_DATA_DIR, max_age_days=365)

try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("账本管理系统.App")
except Exception as e:
    logger.debug(f"设置应用程序用户模型ID失败（非关键错误）: {e}")

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


def cleanup_temp_directories():
    """清理PyInstaller残留的临时目录"""
    try:
        temp_dir = tempfile.gettempdir()
        if os.path.exists(temp_dir):
            for item in os.listdir(temp_dir):
                item_path = os.path.join(temp_dir, item)
                if os.path.isdir(item_path) and item.startswith('_MEI'):
                    try:
                        shutil.rmtree(item_path, ignore_errors=True)
                        logger.info(f"已清理残留临时目录: {item_path}")
                    except Exception as e:
                        logger.warning(f"无法删除临时目录 {item_path}: {e}")
    except Exception as e:
        logger.warning(f"清理临时目录时出错: {e}")


try:
    cleanup_temp_directories()
except Exception as e:
    logger.warning(f"清理临时目录失败: {e}")

# 安全导入matplotlib
matplotlib = None
try:
    import matplotlib as _mpl
    matplotlib = _mpl
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        try:
            matplotlib.use('TkAgg')
        except Exception:
            matplotlib.use('Agg')
    else:
        matplotlib.use('TkAgg')
except Exception as e:
    logger.error(f"matplotlib后端设置失败: {e}")
    try:
        import matplotlib as _mpl2
        matplotlib = _mpl2
        matplotlib.use('Agg')
    except Exception as e2:
        logger.error(f"matplotlib 完全不可用: {e2}")

import matplotlib.pyplot as plt
try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
except ImportError as e:
    logger.error(f"无法导入FigureCanvasTkAgg: {e}")
    FigureCanvasTkAgg = None

try:
    plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
except Exception as e:
    logger.warning(f"设置matplotlib中文字体失败: {e}")

# 默认管理员配置
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"


class StyleConfig:
    # ============================================================
    # 品牌主色 —— Indigo
    # ============================================================
    PRIMARY_50      = "#eef2ff"
    PRIMARY_100     = "#e0e7ff"
    PRIMARY_200     = "#c7d2fe"
    PRIMARY_300     = "#a5b4fc"
    PRIMARY_400     = "#818cf8"
    PRIMARY_500     = "#6366f1"
    PRIMARY_600     = "#4f46e5"
    PRIMARY_700     = "#4338ca"
    PRIMARY_800     = "#3730a3"
    PRIMARY_900     = "#312e81"

    PRIMARY_COLOR   = PRIMARY_500
    PRIMARY_LIGHT   = PRIMARY_400
    PRIMARY_DARK    = PRIMARY_600

    # 次级品牌色 —— Violet（用于渐变、强调）
    SECONDARY_COLOR   = "#8b5cf6"
    SECONDARY_LIGHT   = "#a78bfa"
    SECONDARY_DARK    = "#7c3aed"
    SECONDARY_PRIMARY = SECONDARY_COLOR

    # 强调色 —— Cyan
    ACCENT_COLOR    = "#06b6d4"
    ACCENT_LIGHT    = "#22d3ee"
    ACCENT_DARK     = "#0891b2"

    # ============================================================
    # 语义色
    # ============================================================
    # 成功 —— Emerald
    SUCCESS_COLOR   = "#10b981"
    SUCCESS_LIGHT   = "#d1fae5"
    SUCCESS_DARK    = "#059669"
    SUCCESS_SUBTLE  = "#ecfdf5"

    # 警告 —— Amber
    WARNING_COLOR   = "#f59e0b"
    WARNING_LIGHT   = "#fef3c7"
    WARNING_DARK    = "#d97706"
    WARNING_SUBTLE  = "#fffbeb"

    # 错误 —— Red
    ERROR_COLOR     = "#ef4444"
    ERROR_LIGHT     = "#fee2e2"
    ERROR_DARK      = "#dc2626"
    ERROR_SUBTLE    = "#fef2f2"

    # 危险 —— Rose（更鲜艳）
    DANGER_COLOR    = "#f43f5e"
    DANGER_LIGHT    = "#ffe4e6"
    DANGER_DARK     = "#e11d48"

    # 信息 —— Sky
    INFO_COLOR      = "#0ea5e9"
    INFO_LIGHT      = "#e0f2fe"
    INFO_DARK       = "#0284c7"

    # ============================================================
    # 中性色 —— Slate 全色阶
    # ============================================================
    SLATE_50   = "#f8fafc"
    SLATE_100  = "#f1f5f9"
    SLATE_200  = "#e2e8f0"
    SLATE_300  = "#cbd5e1"
    SLATE_400  = "#94a3b8"
    SLATE_500  = "#64748b"
    SLATE_600  = "#475569"
    SLATE_700  = "#334155"
    SLATE_800  = "#1e293b"
    SLATE_900  = "#0f172a"

    BACKGROUND_COLOR = SLATE_50
    SURFACE_COLOR    = "#ffffff"
    SURFACE_MUTED    = "#f7f9fc"      # 次级面（分段控件轨道 / 表头）
    CARD_BACKGROUND  = "#ffffff"
    INPUT_BACKGROUND = SLATE_100
    INPUT_BORDER     = SLATE_300
    BORDER_COLOR     = SLATE_200
    BORDER_LIGHT     = SLATE_100
    BORDER_SOFT      = "#eceff5"      # 卡片描边：比 BORDER_COLOR 更轻，减少压迫感
    SHADOW_COLOR     = SLATE_200
    SHADOW_SOFT      = "#eef1f7"

    TEXT_PRIMARY     = SLATE_900
    TEXT_SECONDARY   = SLATE_600
    TEXT_TERTIARY    = SLATE_400
    TEXT_MUTED       = SLATE_500
    MUTED_TEXT       = SLATE_500

    LOGIN_BG         = PRIMARY_600
    LOGIN_GRADIENT_1 = "#818cf8"
    LOGIN_GRADIENT_2 = "#8b5cf6"

    # ============================================================
    # 字体 —— 微软雅黑 / 思源黑体
    # ============================================================
    FONT_FAMILY = "微软雅黑"

    FONT_MICRO   = (FONT_FAMILY, 8)
    FONT_SMALL   = (FONT_FAMILY, 9)
    FONT_REGULAR = (FONT_FAMILY, 10)
    FONT_MEDIUM  = (FONT_FAMILY, 11)
    FONT_LARGE   = (FONT_FAMILY, 12, "bold")
    FONT_XLARGE  = (FONT_FAMILY, 14, "bold")
    FONT_XXLARGE = (FONT_FAMILY, 20, "bold")
    FONT_DISPLAY = (FONT_FAMILY, 26, "bold")

    # 字重语义化
    FONT_WEIGHT_REGULAR  = "normal"
    FONT_WEIGHT_MEDIUM   = "normal"
    FONT_WEIGHT_SEMIBOLD = "bold"
    FONT_WEIGHT_BOLD     = "bold"

    FONTS = {
        'body':  FONT_FAMILY,
        'title': FONT_FAMILY,
        'small': FONT_FAMILY,
        'large': FONT_FAMILY,
    }

    # ============================================================
    # 时间格式
    # ============================================================
    DATE_FORMAT     = "%Y-%m-%d"
    TIME_FORMAT     = "%H:%M:%S"
    DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
    MONTH_FORMAT    = "%Y-%m"

    # ============================================================
    # 设计 Token —— 圆角 / 间距 / 动效
    # ============================================================
    RADIUS_XS   = 3
    RADIUS_SM   = 4
    RADIUS_MD   = 8
    RADIUS_LG   = 12
    RADIUS_XL   = 16
    RADIUS_PILL = 999

    # 组件级圆角语义（v24 起界面统一引用这三个值）
    RADIUS_CARD    = 14   # 卡片 / 面板
    RADIUS_CONTROL = 10   # 按钮 / 输入框容器 / 分段控件
    RADIUS_CHIP    = 9    # 图标芯片 / 小徽标

    SPACE_XS  = 4
    SPACE_SM  = 8
    SPACE_MD  = 12
    SPACE_LG  = 16
    SPACE_XL  = 24
    SPACE_2XL = 32

    BORDER_RADIUS  = RADIUS_MD
    PADDING_SMALL  = SPACE_SM
    PADDING_MEDIUM = SPACE_MD
    PADDING_LARGE  = SPACE_LG
    PADDING_XLARGE = SPACE_XL

    ANIM_FAST   = 100
    ANIM_NORMAL = 180
    ANIM_SLOW   = 280

    # ============================================================
    # 统一颜色字典
    # ============================================================
    COLORS = {
        # 品牌
        'primary':           PRIMARY_COLOR,
        'primary_light':     PRIMARY_LIGHT,
        'primary_dark':      PRIMARY_DARK,
        'primary_50':        PRIMARY_50,
        'primary_100':       PRIMARY_100,
        'primary_200':       PRIMARY_200,
        'primary_300':       PRIMARY_300,
        'primary_400':       PRIMARY_400,
        'primary_500':       PRIMARY_500,
        'primary_600':       PRIMARY_600,
        'primary_700':       PRIMARY_700,

        'secondary':         SECONDARY_COLOR,
        'secondary_light':   SECONDARY_LIGHT,
        'secondary_dark':    SECONDARY_DARK,
        'secondary_primary': SECONDARY_PRIMARY,

        'accent':            ACCENT_COLOR,
        'accent_light':      ACCENT_LIGHT,
        'accent_dark':       ACCENT_DARK,

        # 语义
        'success':           SUCCESS_COLOR,
        'success_light':     SUCCESS_LIGHT,
        'success_dark':      SUCCESS_DARK,
        'success_subtle':    SUCCESS_SUBTLE,

        'warning':           WARNING_COLOR,
        'warning_light':     WARNING_LIGHT,
        'warning_dark':      WARNING_DARK,
        'warning_subtle':    WARNING_SUBTLE,

        'error':             ERROR_COLOR,
        'error_light':       ERROR_LIGHT,
        'error_dark':        ERROR_DARK,
        'error_subtle':      ERROR_SUBTLE,

        'danger':            DANGER_COLOR,
        'danger_light':      DANGER_LIGHT,
        'danger_dark':       DANGER_DARK,

        'info':              INFO_COLOR,
        'info_light':        INFO_LIGHT,
        'info_dark':         INFO_DARK,

        # 中性
        'light':             BACKGROUND_COLOR,
        'light_hover':       BORDER_COLOR,
        'white':             CARD_BACKGROUND,
        'surface':           SURFACE_COLOR,
        'card':              CARD_BACKGROUND,
        'background':        BACKGROUND_COLOR,

        'dark':              TEXT_PRIMARY,
        'text':              TEXT_PRIMARY,
        'text_secondary':    TEXT_SECONDARY,
        'text_tertiary':     TEXT_TERTIARY,
        'text_muted':        TEXT_MUTED,
        'gray':              TEXT_SECONDARY,
        'neutral':           MUTED_TEXT,

        'input_bg':          INPUT_BACKGROUND,
        'input_border':      INPUT_BORDER,
        'shadow':            SHADOW_COLOR,
        'shadow_soft':       SHADOW_SOFT,
        'border':            BORDER_COLOR,
        'border_light':      BORDER_LIGHT,
        'border_soft':       BORDER_SOFT,
        'surface_muted':     SURFACE_MUTED,

        # Slate 完整色阶
        'slate_50':  SLATE_50,
        'slate_100': SLATE_100,
        'slate_200': SLATE_200,
        'slate_300': SLATE_300,
        'slate_400': SLATE_400,
        'slate_500': SLATE_500,
        'slate_600': SLATE_600,
        'slate_700': SLATE_700,
        'slate_800': SLATE_800,
        'slate_900': SLATE_900,
    }


def get_app_path():
    return _APP_PATH


def get_data_dir():
    """获取用户数据目录"""
    return _DATA_DIR


def get_resource_path(relative_path):
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(get_app_path(), relative_path)


def set_window_icon(hwnd, icon_path):
    """设置窗口图标（仅Windows平台）"""
    if not sys.platform.startswith('win'):
        logger.debug("非Windows平台，跳过窗口图标设置")
        return False
    try:
        if not os.path.exists(icon_path):
            logger.warning(f"图标文件不存在: {icon_path}")
            return False

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x00000010
        LR_DEFAULTSIZE = 0x00000040
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT
        ]
        user32.SendMessageW.argtypes = [
            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]

        hicon = user32.LoadImageW(
            None, icon_path, IMAGE_ICON, 0, 0,
            LR_LOADFROMFILE | LR_DEFAULTSIZE
        )

        if hicon == 0:
            logger.warning(f"加载图标失败，错误码: {kernel32.GetLastError()}")
            return False

        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon)
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon)

        logger.info(f"窗口图标设置成功，句柄: {hwnd}")
        return True
    except Exception as e:
        logger.warning(f"设置窗口图标失败: {e}")
        return False

