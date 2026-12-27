# -*- coding: utf-8 -*-
"""账本管理主界面骨架

包含：
- LedgerManagementInterface 主类（组合所有功能 Mixin）
- 表头 / 选项卡样式
- 数据文件管理
- 自动备份
- 状态保存
- 退出保护

★ 本次修改：
  - 移除「财务目标」「债务档案」相关 Mixin 与选项卡
  - 不再创建「债务」「目标」选项卡

★ 修复8：on_user_change 空用户保护，避免刷新时崩溃。
★ 修复16：_create_remaining_tabs 单点失败不阻断其他选项卡。
★ 修复17：refresh_header 安全取值，避免 COLORS 缺键时崩溃。
★ 修复21（第 2 批）：
  - update_all_widgets_style 移除递归 _update_widget_style，
    避免主题切换后所有 Frame 被强制改为白色，破坏视觉层次。
  - 副标题 / 时间标签统一使用 primary_50，
    保证任意主题下在 primary 背景上可读。
"""

import os
import sys
import json
import time
import shutil
import threading
import logging
import traceback
import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
from collections import OrderedDict
from datetime import datetime as dt

try:
    import matplotlib
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        try:
            matplotlib.use('TkAgg')
        except Exception:
            matplotlib.use('Agg')
    else:
        matplotlib.use('TkAgg')
except Exception:
    matplotlib.use('Agg')
import matplotlib.pyplot as plt
try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
except ImportError:
    FigureCanvasTkAgg = None

try:
    plt.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei',
                                        'DejaVu Sans']
    plt.rcParams['axes.unicode_minus'] = False
except Exception as e:
    logging.getLogger(__name__).warning(f"matplotlib中文字体设置失败: {e}")

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

from config import (StyleConfig, get_app_path, get_data_dir,
                    get_resource_path, APP_VERSION)
from utils import (ErrorHandler, IconManager, ProgressBar, SplashScreen,
                   AsyncTask, Scheduler, DataCache, strip_emoji)
from database import DatabaseManager, ThemeManager
from widgets import *  # noqa: F401,F403

# 导入各功能 Mixin
from ledger_records import LedgerRecordsMixin
from ledger_statistics import LedgerStatisticsMixin
from ledger_charts import LedgerChartsMixin
from ledger_calendar import LedgerCalendarMixin
from ledger_io import LedgerIOMixin
from ledger_admin import LedgerAdminMixin
from ledger_settings import LedgerSettingsMixin
from ledger_accounts import LedgerAccountsMixin   # 保留底层逻辑
from ledger_shortcuts import LedgerShortcutsMixin  # 键盘快捷键

logger = logging.getLogger(__name__)


class LedgerManagementInterface(
    LedgerShortcutsMixin,          # 放最前，优先解析快捷键方法
    LedgerRecordsMixin,
    LedgerStatisticsMixin,
    LedgerChartsMixin,
    LedgerCalendarMixin,
    LedgerIOMixin,
    LedgerAdminMixin,
    LedgerSettingsMixin,
    LedgerAccountsMixin,
):
    """账本管理主界面类 - 组合所有功能 Mixin"""

    def __init__(self, parent, username, role, data_dir, user_data_file,
                 login_history_file, db_manager=None, photos_dir=None):
        self.root = None
        self.parent = parent
        self.username = username
        self.role = role
        self.data_dir = data_dir
        self.user_data_file = user_data_file
        self.login_history_file = login_history_file
        self.db_manager = db_manager

        if photos_dir:
            self.photos_dir = photos_dir
        else:
            self.photos_dir = os.path.join(self.data_dir, "photos")
        os.makedirs(self.photos_dir, exist_ok=True)

        self.load_ledger_state()

        self._page_cache = OrderedDict()
        self._cache_size = 20

        self.data_cache = DataCache(cache_size=10)

        if self.role == "admin":
            self.is_admin = True
            self.ledger_data_files = self.get_all_ledger_data_files()
        else:
            self.is_admin = False
            self.ledger_data_file = os.path.join(
                data_dir, f"{username}_账本数据.xlsx")
            self.ensure_ledger_data_file()

        self.selected_record_id = None
        self.selected_record_owner = None

        self.status_var = tk.StringVar()
        self.status_label = None

        self.income_label = None
        self.expense_label = None
        self.balance_label = None
        self.debt_label = None
        self.repayment_label = None
        self.category_stats_text = None
        self.payment_stats_text = None

        # 表头控件引用（供 refresh_header 精确更新主题色）
        self._header_frames = []
        self._header_labels_on_primary = []
        self._header_labels_muted = []
        self._header_badge_frames = []
        self._header_badge_canvases = []
        self._header_pills = []

        self.backup_dir = os.path.join(get_app_path(), "backup")
        self.backup_state_file = os.path.join(
            self.data_dir, f"{self.username}_backup_state.json")
        self.backup_thread = None
        self._backup_running = False

        self.theme_manager = ThemeManager(self)

        self.parent.after(10000, self.setup_auto_backup)

        self.create_interface()

        self.parent.after(100, self.load_ledger_data)
        self.parent.after(1500, self._init_new_data_files)

    def _init_new_data_files(self):
        """初始化新增数据文件（账户）—— 管理员不创建个人数据表"""
        try:
            if self.is_admin:
                logger.info("当前用户是管理员，跳过个人数据表初始化")
                return

            if hasattr(self, '_ensure_accounts_file'):
                self._ensure_accounts_file()
        except Exception as e:
            logger.debug(f"初始化新数据文件失败: {e}")

    # ==================== 自动备份 ====================

    def setup_auto_backup(self):
        try:
            os.makedirs(self.backup_dir, exist_ok=True)
            logger.info(f"备份目录已准备: {self.backup_dir}")
            self.backup_thread = threading.Thread(
                target=self.check_and_perform_backup, daemon=True)
            self.backup_thread.start()
        except Exception as e:
            logger.error(f"设置自动备份失败: {e}")

    def check_and_perform_backup(self):
        try:
            if self.should_perform_backup():
                logger.info("检测到需要执行本月自动备份...")
                success = self.perform_auto_backup()
                if success:
                    logger.info("本月自动备份完成")
                else:
                    logger.error("本月自动备份失败")
            else:
                logger.debug("本月已执行过备份，跳过自动备份")
        except Exception as e:
            logger.error(f"自动备份检查失败: {e}")

    def should_perform_backup(self):
        try:
            if not os.path.exists(self.backup_state_file):
                return True
            with open(self.backup_state_file, 'r', encoding='utf-8') as f:
                backup_state = json.load(f)
            last_backup_month = backup_state.get('last_backup_month', '')
            current_month = dt.now().strftime(StyleConfig.MONTH_FORMAT)
            return last_backup_month != current_month
        except Exception as e:
            logger.error(f"检查备份状态失败: {e}")
            return True

    def perform_auto_backup(self):
        """月度自动备份：SQLite 数据库快照 + Excel 可读快照"""
        try:
            current_time = dt.now()
            backup_folder_name = (
                f"账本备份_{current_time.strftime(StyleConfig.MONTH_FORMAT)}")
            backup_path = os.path.join(self.backup_dir, backup_folder_name)

            try:
                os.makedirs(backup_path, exist_ok=True)
            except Exception as e:
                logger.error(f"创建备份目录失败: {e}")
                return False

            import storage
            backup_files = []
            backup_errors = []

            db_snapshot = os.path.join(backup_path, storage.DB_FILE_NAME)
            if storage.backup_to(db_snapshot):
                backup_files.append(storage.DB_FILE_NAME)
            else:
                backup_errors.append(f"{storage.DB_FILE_NAME}: 数据库快照失败")

            try:
                backup_files.extend(storage.snapshot_excel(backup_path))
            except Exception as e:
                logger.error(f"导出 Excel 快照失败: {e}")
                backup_errors.append(f"Excel 快照: {str(e)}")

            try:
                self.save_backup_state(
                    current_time.strftime(StyleConfig.MONTH_FORMAT))
            except Exception as e:
                logger.error(f"保存备份状态失败: {e}")

            try:
                backup_log_file = os.path.join(backup_path, "备份日志.txt")
                with open(backup_log_file, 'w', encoding='utf-8') as f:
                    f.write(
                        f"备份时间: "
                        f"{current_time.strftime(StyleConfig.DATETIME_FORMAT)}\n")
                    f.write(f"备份路径: {backup_path}\n")
                    f.write(f"备份内容: {', '.join(backup_files)}\n")
                    f.write(f"备份大小: {self.get_folder_size(backup_path)}\n")
                    f.write(f"用户: {self.username}\n")
                    if backup_errors:
                        f.write(f"\n备份错误:\n")
                        for error in backup_errors:
                            f.write(f"- {error}\n")
            except Exception as e:
                logger.error(f"记录备份日志失败: {e}")

            return bool(backup_files)
        except Exception as e:
            logger.error(f"自动备份失败: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")
            return False

    def save_backup_state(self, month):
        try:
            backup_state = {
                'last_backup_month': month,
                'last_backup_time': dt.now().strftime(
                    StyleConfig.DATETIME_FORMAT)
            }
            os.makedirs(os.path.dirname(self.backup_state_file), exist_ok=True)
            with open(self.backup_state_file, 'w', encoding='utf-8') as f:
                json.dump(backup_state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存备份状态失败: {e}")

    # ==================== 状态保存 ====================

    def load_ledger_state(self):
        try:
            state_file = os.path.join(self.data_dir,
                                       f"{self.username}_ledger_state.json")
            if os.path.exists(state_file):
                with open(state_file, 'r', encoding='utf-8') as f:
                    state = json.load(f)
                self.current_page = state.get('current_page', 1)
                self.records_per_page = state.get('records_per_page', 20)
                self.sort_by = state.get('sort_by', '记录ID')
                self.sort_order = state.get('sort_order', '升序')
                self.search_term = state.get('search_term', '')
            else:
                self.current_page = 1
                self.records_per_page = 20
                self.sort_by = '记录ID'
                self.sort_order = '升序'
                self.search_term = ''

            self.total_records = 0
            self.total_pages = 1
            self.current_data = []
            self.original_data = []
        except Exception as e:
            logger.error(f"加载界面状态失败: {e}")
            self.current_page = 1
            self.records_per_page = 20
            self.sort_by = '记录ID'
            self.sort_order = '升序'
            self.search_term = ''
            self.total_records = 0
            self.total_pages = 1
            self.current_data = []
            self.original_data = []

    def save_ledger_state(self):
        try:
            state_file = os.path.join(self.data_dir,
                                       f"{self.username}_ledger_state.json")
            state = {
                'current_page': self.current_page,
                'records_per_page': self.records_per_page,
                'sort_by': self.sort_by,
                'sort_order': self.sort_order,
                'search_term': self.search_term,
            }
            with open(state_file, 'w', encoding='utf-8') as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"保存界面状态失败: {e}")

    # ==================== 数据文件管理 ====================

    def get_all_ledger_data_files(self, exclude_admin=True):
        """列出所有用户账本数据集（数据来自 SQLite，不再依赖文件系统）"""
        ledger_files = {}
        try:
            import storage
            admin_users = set()
            if exclude_admin:
                try:
                    users_df = self._safe_read_excel(self.user_data_file)
                    if ('角色' in users_df.columns
                            and '用户名' in users_df.columns):
                        admin_users = set(
                            users_df[users_df['角色'] == 'admin']
                            ['用户名'].tolist())
                except Exception as e:
                    logger.warning(f"读取用户角色信息失败: {e}")

            for username, _key in storage.list_user_ledgers():
                if not username:
                    continue
                if exclude_admin and username in admin_users:
                    continue
                ledger_files[username] = os.path.join(
                    self.data_dir, f"{username}_账本数据.xlsx")
            return ledger_files
        except Exception as e:
            logger.error(f"获取账本数据集失败: {e}")
            return {}

    def ensure_ledger_data_file(self):
        try:
            import storage
            if not storage.exists(self.ledger_data_file):
                logger.info(f"创建用户账本数据集: {self.ledger_data_file}")
                storage.ensure_dataset(self.ledger_data_file, [
                    "记录ID", "类型", "金额", "分类", "日期",
                    "支付方式", "时间", "创建时间", "用户名",
                    "标签", "照片"])
        except Exception as e:
            messagebox.showerror("错误",
                                 f"创建账本数据集失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 界面骨架 ====================

    def create_interface(self):
        loading_label = ModernLabel(
            self.parent, text="正在加载界面...",
            font=(StyleConfig.FONT_FAMILY, 12),
            bg=StyleConfig.COLORS['light'],
            fg=StyleConfig.COLORS['primary'])
        loading_label.place(relx=0.5, rely=0.5, anchor='center')

        self.parent.update()

        self.main_container = ModernFrame(self.parent,
                                           bg=StyleConfig.COLORS['light'])
        self.main_container.pack(fill='both', expand=True)

        self.create_header(self.main_container)

        # ---- 主体：左侧导航 + 右侧内容 ----
        body = tk.Frame(self.main_container, bg=StyleConfig.BACKGROUND_COLOR)
        body.pack(fill='both', expand=True)

        self.nav_rail = NavRail(
            body, width=206, bg=StyleConfig.CARD_BACKGROUND,
            on_select=self._on_nav_select)
        self.nav_rail.pack(side='left', fill='y')
        tk.Frame(body, bg=StyleConfig.BORDER_SOFT, width=1
                 ).pack(side='left', fill='y')
        self._build_nav_items()

        content = tk.Frame(body, bg=StyleConfig.BACKGROUND_COLOR)
        content.pack(side='left', fill='both', expand=True)
        self.content_area = content

        self._build_page_header(content)

        self.notebook = PageHost(content, bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.pack(fill='both', expand=True, padx=18, pady=(0, 14))
        self.notebook.on_change(self._on_page_changed)
        self.notebook.on_add(self._on_page_added)

        self._pending_page = 0

        self.configure_notebook_style()

        self.create_ledger_management_tab()

        loading_label.destroy()

        self.parent.after(500, self._create_remaining_tabs)
        self.parent.after(800, self._bind_shortcuts_safe)

    # ---------- 导航 / 页头 ----------

    _PAGE_META = {
        "账本管理": "记录每一笔收支，支持筛选、排序与批量操作",
        "统计信息": "按分类、支付方式与时间维度查看收支结构",
        "图表分析": "11 种可视化视图，快速掌握财务趋势",
        "导入导出": "Excel / CSV / JSON 互转，一键备份与恢复",
        "日历": "按日热力图查看支出分布，双击查看当日明细",
        "主题设置": "自定义配色、数据、通知与安全选项",
        "关于": "版本信息与功能概览",
        "管理员工具": "多用户管理与系统统计数据",
    }

    _NAV_ORDER = ["账本管理", "统计信息", "图表分析", "导入导出",
                  "日历", "---", "主题设置", "关于", "管理员工具"]

    _NAV_ICONS = {
        "账本管理": "ledger", "统计信息": "chart", "图表分析": "pie",
        "导入导出": "folder", "日历": "calendar", "主题设置": "settings",
        "关于": "info", "管理员工具": "shield",
    }

    def _build_nav_items(self):
        items = []
        for name in self._NAV_ORDER:
            if name == "---":
                items.append(("---", "---", None))
                continue
            if name == "管理员工具" and not self.is_admin:
                continue
            items.append((name, name, self._NAV_ICONS.get(name, "dot")))
        self._nav_keys = [item[0] for item in items if item[0] != "---"]
        self.nav_rail.build(items)

        try:
            version_label = tk.Label(
                self.nav_rail._footer,
                text=f"v{APP_VERSION}  ·  本地存储",
                font=(StyleConfig.FONT_FAMILY, 8),
                bg=StyleConfig.CARD_BACKGROUND,
                fg=StyleConfig.TEXT_TERTIARY, anchor='w')
            version_label.pack(fill='x', padx=22, pady=(6, 0))
        except Exception as e:
            logger.debug(f"导航栏版本标签创建失败: {e}")

    def _on_nav_select(self, key):
        try:
            idx = self._nav_keys.index(key)
        except ValueError:
            return
        if idx < len(self.notebook.tabs()):
            self.notebook.select(idx)
        else:
            self._pending_page = idx

    def _on_page_added(self, idx):
        """页面注册后：若用户已在导航上点了尚未创建的页面，这里补选"""
        try:
            if idx == getattr(self, '_pending_page', 0) and idx > 0:
                self.notebook.select(idx)
                self._pending_page = 0
                return
            self._on_page_changed(self.notebook.current_index() or 0)
        except Exception as e:
            logger.debug(f"页面注册后刷新失败: {e}")

    def _on_page_changed(self, idx):
        try:
            title = self.notebook.page_meta(idx)[0] or "账本管理"
        except Exception:
            title = "账本管理"

        try:
            self.page_title_label.config(text=title)
            self.page_sub_label.config(
                text=self._PAGE_META.get(title, ""))
        except Exception as e:
            logger.debug(f"刷新页头失败: {e}")

        try:
            if idx < len(self._nav_keys):
                self._current_nav_key = self._nav_keys[idx]
                self.nav_rail.select(self._nav_keys[idx])
        except Exception as e:
            logger.debug(f"同步导航选中态失败: {e}")

    def _build_page_header(self, parent):
        header = tk.Frame(parent, bg=StyleConfig.BACKGROUND_COLOR)
        header.pack(fill='x', padx=20, pady=(16, 10))

        text_box = tk.Frame(header, bg=StyleConfig.BACKGROUND_COLOR)
        text_box.pack(side='left')

        self.page_title_label = tk.Label(
            text_box, text="账本管理",
            font=(StyleConfig.FONT_FAMILY, 16, "bold"),
            bg=StyleConfig.BACKGROUND_COLOR,
            fg=StyleConfig.TEXT_PRIMARY, anchor='w')
        self.page_title_label.pack(anchor='w')

        self.page_sub_label = tk.Label(
            text_box, text=self._PAGE_META.get("账本管理", ""),
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=StyleConfig.BACKGROUND_COLOR,
            fg=StyleConfig.TEXT_TERTIARY, anchor='w')
        self.page_sub_label.pack(anchor='w', pady=(3, 0))

        # 右侧：今日日期胶囊（纯展示，不参与业务）
        today_box = RoundedBox(header, radius=StyleConfig.RADIUS_CHIP,
                               outer_bg=StyleConfig.BACKGROUND_COLOR,
                               fill=StyleConfig.CARD_BACKGROUND,
                               border=StyleConfig.BORDER_SOFT)
        today_box.pack(side='right', pady=(3, 0))
        try:
            week = "一二三四五六日"[dt.now().weekday()]
            today_text = dt.now().strftime("%Y-%m-%d") + f"  周{week}"
        except Exception:
            today_text = ""
        tk.Label(today_box.inner, text=today_text,
                 font=(StyleConfig.FONT_FAMILY, 8),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY
                 ).pack(padx=12, pady=6)
        self._header_pills.append(today_box)

    def _bind_shortcuts_safe(self):
        try:
            self.bind_shortcuts()
        except Exception as e:
            logger.error(f"绑定快捷键失败: {e}")

    def configure_notebook_style(self):
        try:
            import ui_theme
            ui_theme.apply(self.parent if hasattr(self, 'parent') else None,
                           force=True)
        except Exception as e:
            logger.debug(f"应用统一主题失败: {e}")

    def update_all_widgets_style(self, silent=False):
        """主题更新后刷新可立即生效的样式

        主题切换影响：ttk 样式（表格 / 滚动条 / 输入框）、组合框、
        顶栏与导航、主容器背景。其余控件建议重启后完全生效。
        """
        self.configure_notebook_style()

        for widget in (getattr(self, 'main_container', None),
                       getattr(self, 'parent', None)):
            if widget is None:
                continue
            try:
                widget.configure(bg=StyleConfig.COLORS['light'])
            except Exception as e:
                logger.debug(f"刷新容器背景失败: {e}")

        try:
            ModernCombobox.refresh_style()
        except Exception as e:
            logger.debug(f"刷新Combobox样式失败: {e}")

        self.refresh_header()

        if not silent:
            messagebox.showinfo(
                "成功",
                "主题已更新！请重启应用程序以完全应用所有样式更改。",
                parent=self.parent)

    def refresh_header(self):
        """刷新顶栏 / 导航配色（主题切换后调用）"""
        card = StyleConfig.CARD_BACKGROUND
        text = StyleConfig.TEXT_PRIMARY
        muted = StyleConfig.TEXT_SECONDARY

        def _safe(widget, **kw):
            try:
                if widget is not None and widget.winfo_exists():
                    widget.configure(**kw)
            except Exception:
                pass

        def _safe_call(func, *args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception:
                return None

        _safe(getattr(self, 'header_frame', None), bg=card)
        _safe(getattr(self, 'header_border', None), bg=StyleConfig.BORDER_SOFT)
        _safe(getattr(self, 'brand_title', None), bg=card, fg=text)
        _safe(getattr(self, 'brand_sub', None), bg=card, fg=muted)
        _safe(getattr(self, 'time_label', None), bg=card, fg=muted)

        for label in getattr(self, '_header_labels_on_primary', []):
            _safe(label, bg=card, fg=text)
        for frame in getattr(self, '_header_frames', []):
            _safe(frame, bg=card)
        for badge in getattr(self, '_header_badge_frames', []):
            if hasattr(badge, 'set_colors'):
                _safe_call(badge.set_colors, StyleConfig.PRIMARY_50,
                           StyleConfig.PRIMARY_COLOR)
            elif hasattr(badge, 'set_fill'):
                _safe_call(badge.set_fill, StyleConfig.PRIMARY_50)
            else:
                _safe(badge, bg=StyleConfig.PRIMARY_50)
        for pill in getattr(self, '_header_pills', []):
            if hasattr(pill, 'set_outer_bg'):
                _safe_call(pill.set_outer_bg, card)

        rail = getattr(self, 'nav_rail', None)
        if rail is not None:
            if hasattr(rail, 'set_bg'):
                try:
                    rail.set_bg(card)
                except Exception as e:
                    logger.debug(f"刷新导航配色失败: {e}")
            else:
                _safe(rail, bg=card)
                _safe(getattr(rail, '_footer', None), bg=card)
            rail.select(getattr(self, '_current_nav_key', "账本管理"))

    def _create_remaining_tabs(self):
        """顺序递归创建剩余 Tab，避免硬编码延迟 & 单点失败阻断"""
        tab_creators = [
            self.create_statistics_tab,
            self.create_charts_tab,
            self.create_import_export_tab,
            self.create_calendar_tab,
            self.create_theme_settings_tab,
            self.create_about_tab,
        ]
        if self.is_admin:
            tab_creators.append(self.create_admin_tools_tab)

        failed_tabs = []

        def create_next(index=0):
            if index >= len(tab_creators):
                logger.info("所有选项卡加载完成")
                if failed_tabs:
                    logger.warning(f"以下选项卡创建失败: {failed_tabs}")
                return
            creator = tab_creators[index]
            try:
                creator()
            except Exception as e:
                failed_tabs.append(creator.__name__)
                logger.error(
                    f"创建选项卡 {creator.__name__} 失败: {e}")
                logger.error(traceback.format_exc())
            self.parent.after(50, lambda: create_next(index + 1))

        self.parent.after(50, create_next)

    # ==================== 表头 ====================

    def create_header(self, parent):
        """构建顶部工具栏（品牌 + 操作 + 用户 + 时钟）"""
        card = StyleConfig.CARD_BACKGROUND
        primary = StyleConfig.PRIMARY_COLOR
        text = StyleConfig.TEXT_PRIMARY
        muted = StyleConfig.TEXT_SECONDARY
        surface = getattr(StyleConfig, "SURFACE_MUTED", "#f7f9fc")

        header = tk.Frame(parent, bg=card, height=64)
        header.pack(fill='x')
        header.pack_propagate(False)
        self.header_frame = header

        # ---------- 左：品牌 ----------
        brand = tk.Frame(header, bg=card)
        brand.pack(side='left', padx=(20, 0))
        self._header_frames = [header, brand]

        logo = RoundedBox(brand, radius=9, outer_bg=card, fill=primary)
        logo.pack(side='left')
        logo.configure(width=36, height=36)
        logo.pack_propagate(False)
        self._logo_box = logo
        Icon(logo.inner, name="wallet", size=16, color="white", bg=primary
             ).place(relx=0.5, rely=0.5, anchor='center')

        title_box = tk.Frame(brand, bg=card)
        title_box.pack(side='left', padx=(11, 0))
        self._header_frames.append(title_box)

        self.brand_title = tk.Label(
            title_box, text="个人账本管理系统",
            font=(StyleConfig.FONT_FAMILY, 11, "bold"),
            bg=card, fg=text, anchor='w')
        self.brand_title.pack(anchor='w')

        role_text = "管理员" if self.is_admin else "普通用户"
        self.brand_sub = tk.Label(
            title_box, text=f"{role_text} · {self.username}",
            font=(StyleConfig.FONT_FAMILY, 8),
            bg=card, fg=StyleConfig.TEXT_TERTIARY, anchor='w')
        self.brand_sub.pack(anchor='w')
        self._header_labels_muted.append(self.brand_sub)

        # ---------- 右：用户 / 操作 / 时钟 ----------
        actions = tk.Frame(header, bg=card)
        actions.pack(side='right', padx=(0, 20))
        self._header_frames.append(actions)

        # 用户胶囊（首字母头像 + 用户名）
        user_box = RoundedBox(actions, radius=18, outer_bg=card, fill=surface)
        user_box.pack(side='right')
        self._header_pills.append(user_box)

        user_inner = tk.Frame(user_box.inner, bg=surface)
        user_inner.pack(padx=5, pady=4)

        initial = (self.username or "?")[:1].upper()
        avatar = CircleAvatar(user_inner, text=initial, size=26,
                              fill=StyleConfig.PRIMARY_50,
                              fg=primary, bg=surface, font_size=10)
        avatar.pack(side='left')
        self._header_badge_frames.append(avatar)

        tk.Label(user_inner, text=self.username,
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=surface, fg=muted).pack(side='left', padx=(7, 9))

        def divider():
            line = tk.Frame(actions, bg=StyleConfig.BORDER_SOFT, width=1,
                            height=20)
            line.pack(side='right', padx=10)

        def action(text, cmd, fg=muted, bg=card, variant='ghost'):
            btn = ModernButton(
                actions, text=text, command=cmd, variant=variant,
                bg=bg, fg=fg,
                font=(StyleConfig.FONT_FAMILY, 9), padx=11, pady=5)
            btn.pack(side='right', padx=2)
            return btn

        # 注意：pack side='right' 会让先加入的控件更靠右
        action("退出", self.logout,
               fg=StyleConfig.DANGER_DARK, bg=StyleConfig.DANGER_LIGHT)
        if self.is_admin:
            action("登录历史", self.view_login_history)
            action("用户管理", self.manage_users)
        action("修改密码", self.change_password)

        divider()

        # 时钟
        time_box = tk.Frame(actions, bg=card)
        time_box.pack(side='right', padx=(0, 2))
        self._header_frames.append(time_box)

        Icon(time_box, name="clock", size=14, color=StyleConfig.TEXT_TERTIARY,
             bg=card).pack(side='left', padx=(0, 5))
        self.time_label = tk.Label(
            time_box, text="",
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=card, fg=StyleConfig.TEXT_TERTIARY)
        self.time_label.pack(side='left')
        self._header_labels_muted.append(self.time_label)
        self.update_time()

        # 顶栏底部分隔线
        self.header_border = tk.Frame(parent, bg=StyleConfig.BORDER_SOFT,
                                      height=1)
        self.header_border.pack(fill='x')

    def update_time(self):
        try:
            if self.time_label and self.time_label.winfo_exists():
                current_time = dt.now().strftime("%m-%d %H:%M:%S")
                self.time_label.config(text=current_time)
                self.parent.after(1000, self.update_time)
        except (tk.TclError, AttributeError) as e:
            logger.debug(f"时间标签更新失败: {e}")

    def on_user_change(self, event=None):
        if not self.is_admin:
            return

        selected = (self.user_var.get()
                    if hasattr(self, 'user_var') else None)
        if not selected or selected not in self.ledger_data_files:
            return

        for attr in ('_dates_with_records_key', '_daily_amounts_key'):
            if hasattr(self, attr):
                try:
                    delattr(self, attr)
                except Exception:
                    pass

        self.load_ledger_data()
        self.update_statistics()
        self.update_calendar()
        if hasattr(self, 'load_accounts'):
            self.load_accounts()

    # ==================== 退出保护 ====================

    def _has_running_tasks(self):
        try:
            if (hasattr(self, 'current_task') and self.current_task
                    and self.current_task.is_running()):
                return True
            if getattr(self, '_backup_running', False):
                return True
        except Exception as e:
            logger.debug(f"检查运行任务失败: {e}")
        return False

    def logout(self):
        if self._has_running_tasks():
            if not messagebox.askyesno(
                    "操作进行中",
                    "有正在进行的操作（如添加/导入/备份数据）。\n"
                    "强制退出可能导致数据丢失！\n\n"
                    "确定要退出吗？",
                    parent=self.parent, icon='warning'):
                return

        if messagebox.askokcancel("退出", "确定要退出系统吗？",
                                  parent=self.parent):
            self.save_ledger_state()
            try:
                if hasattr(self, 'current_task') and self.current_task:
                    self.current_task.cancel()
            except Exception as e:
                logger.debug(f"取消任务失败: {e}")
            try:
                self.parent.quit()
            except Exception as e:
                logger.debug(f"退出主循环失败: {e}")
            try:
                self.parent.destroy()
            except Exception as e:
                logger.debug(f"销毁窗口失败: {e}")

    def _on_window_close(self):
        try:
            if self._has_running_tasks():
                if not messagebox.askyesno(
                        "操作进行中",
                        "有数据操作正在进行，退出可能丢失数据。\n"
                        "确定退出吗？",
                        parent=self.parent, icon='warning'):
                    return False
        except Exception as e:
            logger.debug(f"关闭窗口检查失败: {e}")
        return True