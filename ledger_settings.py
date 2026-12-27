# -*- coding: utf-8 -*-
"""主题设置 & 关于 Mixin

★ 修复4：
  - apply_theme / reset_theme / save_theme 增加属性保护，
    避免主题选项卡创建失败时 AttributeError。
  - 增加 color_vars / gradient1_var / gradient2_var 存在性检查。

★ 修复24（第 3 批）：
  - 界面设置 / 数据设置 / 安全设置子页的 ttk.Combobox
    统一替换为 ModernCombobox，保持全项目下拉框视觉一致。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import os
import json
import logging
from tkinter import colorchooser

from config import (StyleConfig, get_app_path, get_data_dir, APP_VERSION)
from ledger_base import LedgerBaseMixin
from utils import IconManager
from widgets import (ModernFrame, ModernLabel, ModernButton, ModernEntry,
                     ModernCombobox, CardFrame, SectionCard, SegmentedTabs,
                     Divider, Icon, ScrollFrame)

logger = logging.getLogger(__name__)


class LedgerSettingsMixin(LedgerBaseMixin):
    """主题设置与关于 Mixin"""

    # ==================== 主题设置选项卡 ====================

    def create_theme_settings_tab(self):
        """主题设置页：一张设置卡 + 分段页签 + 底部操作条"""
        theme_frame = ModernFrame(self.notebook,
                                  bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(theme_frame, text="🎨 主题设置")

        page = tk.Frame(theme_frame, bg=StyleConfig.BACKGROUND_COLOR)
        page.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        card = SectionCard(
            page, title="个性化设置",
            subtitle="配色、界面行为、数据备份、通知与安全",
            icon="settings", accent=StyleConfig.PRIMARY_COLOR)
        card.pack(fill='both', expand=True)

        # 底部操作条先占位
        bar = tk.Frame(card.content_frame,
                       bg=StyleConfig.CARD_BACKGROUND)
        bar.pack(side='bottom', fill='x', pady=(12, 0))

        ModernButton(bar, text="恢复默认", command=self.reset_theme,
                     variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5
                     ).pack(side='right')
        ModernButton(bar, text="保存主题", command=self.save_theme,
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5
                     ).pack(side='right', padx=(0, 6))
        ModernButton(bar, text="应用主题", command=self.apply_theme,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=14, pady=5).pack(side='right', padx=(0, 6))

        self.saved_settings = self.load_user_settings()

        tabs = SegmentedTabs(card.content_frame,
                             bg=StyleConfig.CARD_BACKGROUND)
        tabs.pack(fill='both', expand=True)

        theme_tab = tk.Frame(tabs, bg=StyleConfig.CARD_BACKGROUND)
        tabs.add(theme_tab, text="配色")

        interface_tab = tk.Frame(tabs, bg=StyleConfig.CARD_BACKGROUND)
        tabs.add(interface_tab, text="界面")
        self._build_interface_subtab(interface_tab)

        data_tab = tk.Frame(tabs, bg=StyleConfig.CARD_BACKGROUND)
        tabs.add(data_tab, text="数据")
        self._build_data_subtab(data_tab)

        notification_tab = tk.Frame(tabs, bg=StyleConfig.CARD_BACKGROUND)
        tabs.add(notification_tab, text="通知")
        self._build_notification_subtab(notification_tab)

        security_tab = tk.Frame(tabs, bg=StyleConfig.CARD_BACKGROUND)
        tabs.add(security_tab, text="安全")
        self._build_security_subtab(security_tab)

        self._build_theme_subtab(theme_tab)

    def _build_theme_subtab(self, theme_tab):
        """配色子页：两列色板行 + 渐变两色"""
        card_bg = StyleConfig.CARD_BACKGROUND
        border = StyleConfig.BORDER_COLOR

        hint = tk.Label(
            theme_tab,
            text="点击「修改」选择颜色；应用后部分组件需重启生效",
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=card_bg, fg=StyleConfig.TEXT_TERTIARY, anchor='w')
        hint.pack(fill='x', pady=(0, 8))

        color_settings = [
            ('主色调', 'primary'),
            ('主色调浅色', 'primary_light'),
            ('主色调深色', 'primary_dark'),
            ('次要颜色', 'secondary'),
            ('强调色', 'accent'),
            ('成功色', 'success'),
            ('警告色', 'warning'),
            ('错误色', 'error'),
            ('背景颜色', 'light'),
            ('卡片背景', 'white'),
            ('文本颜色', 'text'),
            ('边框颜色', 'border'),
        ]

        grid = tk.Frame(theme_tab, bg=card_bg)
        grid.pack(fill='x')
        grid.grid_columnconfigure(0, weight=1, uniform="swatch")
        grid.grid_columnconfigure(1, weight=1, uniform="swatch")

        self.color_vars = {}
        for i, (label_text, color_key) in enumerate(color_settings):
            row, col = i // 2, i % 2

            cell = tk.Frame(grid, bg=card_bg)
            cell.grid(row=row, column=col, sticky='ew',
                      padx=(0 if col == 0 else 8, 0), pady=3)

            try:
                current_color = self.theme_manager.current_theme[
                    'colors'].get(
                    color_key, StyleConfig.COLORS.get(color_key, '#cccccc'))
            except Exception:
                current_color = StyleConfig.COLORS.get(color_key, '#cccccc')

            color_var = tk.StringVar(value=current_color)
            self.color_vars[color_key] = color_var

            swatch = tk.Frame(cell, bg=color_var.get(), width=30, height=18,
                              highlightbackground=border,
                              highlightthickness=1)
            swatch.pack(side='left')
            swatch.pack_propagate(False)

            tk.Label(cell, text=label_text,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                     anchor='w', width=10).pack(side='left', padx=(8, 0))

            tk.Label(cell, textvariable=color_var,
                     font=(StyleConfig.FONT_FAMILY, 8),
                     bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(side='left', padx=(2, 0))

            def create_color_callback(ck, cd):
                def callback():
                    try:
                        current = self.color_vars[ck].get()
                        color = colorchooser.askcolor(
                            initialcolor=current)[1]
                        if color:
                            self.color_vars[ck].set(color)
                            cd.configure(bg=color)
                    except Exception as e:
                        messagebox.showerror(
                            "错误", f"选择颜色时出错: {e}",
                            parent=self.parent)
                return callback

            ModernButton(cell, text="修改",
                         command=create_color_callback(color_key, swatch),
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.PRIMARY_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=8, pady=2).pack(side='right')

        Divider(theme_tab).pack(fill='x', pady=(12, 10))

        tk.Label(theme_tab, text="渐变（顶栏与卡片头部配色）",
                 font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                 bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                 anchor='w').pack(fill='x', pady=(0, 6))

        grad_row = tk.Frame(theme_tab, bg=card_bg)
        grad_row.pack(fill='x')

        def make_gradient_picker(parent, label_text, var_name):
            box = tk.Frame(parent, bg=card_bg)
            box.pack(side='left', padx=(0, 16))

            tk.Label(box, text=label_text,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_SECONDARY
                     ).pack(side='left', padx=(0, 6))

            var = tk.StringVar(
                value=self.theme_manager.current_theme['gradient'][var_name])
            setattr(self, f"gradient{1 if var_name == 'start' else 2}_var",
                    var)

            swatch = tk.Frame(box, bg=var.get(), width=30, height=18,
                              highlightbackground=border,
                              highlightthickness=1)
            swatch.pack(side='left', padx=(0, 6))
            swatch.pack_propagate(False)

            tk.Label(box, textvariable=var,
                     font=(StyleConfig.FONT_FAMILY, 8),
                     bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w', width=9).pack(side='left', padx=(0, 4))

            def choose():
                try:
                    color = colorchooser.askcolor(
                        initialcolor=var.get())[1]
                    if color:
                        var.set(color)
                        swatch.configure(bg=color)
                except Exception as e:
                    messagebox.showerror(
                        "错误", f"选择颜色时出错: {e}",
                        parent=self.parent)

            ModernButton(box, text="修改", command=choose,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.PRIMARY_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=8, pady=2).pack(side='left')
            return box

        make_gradient_picker(grad_row, "渐变开始", 'start')
        make_gradient_picker(grad_row, "渐变结束", 'end')

    def _build_interface_subtab(self, interface_tab):
        interface_frame = tk.Frame(interface_tab,
                                   bg=StyleConfig.CARD_BACKGROUND)
        interface_frame.pack(fill='both', expand=True)

        interface_grid = ModernFrame(interface_frame,
                                      bg=StyleConfig.CARD_BACKGROUND)
        interface_grid.pack(fill='both', expand=True, pady=(8, 0))

        font_size_label = ModernLabel(interface_grid, text="字体大小",
                                       font=(StyleConfig.FONTS['body'], 11),
                                       bg=StyleConfig.CARD_BACKGROUND,
                                       fg=StyleConfig.TEXT_PRIMARY)
        font_size_label.grid(row=0, column=0, sticky='w', padx=10, pady=8)

        self.font_size_var = tk.StringVar(
            value=self.saved_settings["interface"]["font_size"])
        # ★ 修复24：ttk.Combobox → ModernCombobox
        font_size_menu = ModernCombobox(interface_grid,
                                        textvariable=self.font_size_var,
                                        values=["9", "10", "11", "12", "13", "14"],
                                        width=10)
        font_size_menu.grid(row=0, column=1, sticky='w', padx=5, pady=8)

        animation_label = ModernLabel(interface_grid, text="界面动画",
                                       font=(StyleConfig.FONTS['body'], 11),
                                       bg=StyleConfig.CARD_BACKGROUND,
                                       fg=StyleConfig.TEXT_PRIMARY)
        animation_label.grid(row=1, column=0, sticky='w', padx=10, pady=8)

        self.animation_var = tk.BooleanVar(
            value=self.saved_settings["interface"]["animation"])
        animation_checkbox = tk.Checkbutton(
            interface_grid, variable=self.animation_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        animation_checkbox.grid(row=1, column=1, sticky='w', padx=5, pady=8)

        auto_save_label = ModernLabel(interface_grid, text="自动保存",
                                       font=(StyleConfig.FONTS['body'], 11),
                                       bg=StyleConfig.CARD_BACKGROUND,
                                       fg=StyleConfig.TEXT_PRIMARY)
        auto_save_label.grid(row=2, column=0, sticky='w', padx=10, pady=8)

        self.auto_save_var = tk.BooleanVar(
            value=self.saved_settings["interface"]["auto_save"])
        auto_save_checkbox = tk.Checkbutton(
            interface_grid, variable=self.auto_save_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        auto_save_checkbox.grid(row=2, column=1, sticky='w', padx=5, pady=8)

        ModernButton(interface_frame, text="确认界面设置",
                     command=self.save_interface_settings,
                     bg=StyleConfig.PRIMARY_COLOR, fg="white",
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=16, pady=5).pack(anchor='w', pady=(14, 0))

    def _build_data_subtab(self, data_tab):
        data_frame = tk.Frame(data_tab, bg=StyleConfig.CARD_BACKGROUND)
        data_frame.pack(fill='both', expand=True)

        data_grid = ModernFrame(data_frame, bg=StyleConfig.CARD_BACKGROUND)
        data_grid.pack(fill='both', expand=True, pady=(8, 0))

        auto_backup_label = ModernLabel(data_grid, text="自动备份",
                                         font=(StyleConfig.FONTS['body'], 11),
                                         bg=StyleConfig.CARD_BACKGROUND,
                                         fg=StyleConfig.TEXT_PRIMARY)
        auto_backup_label.grid(row=0, column=0, sticky='w', padx=10, pady=8)

        self.auto_backup_var = tk.BooleanVar(
            value=self.saved_settings["data"]["auto_backup"])
        auto_backup_checkbox = tk.Checkbutton(
            data_grid, variable=self.auto_backup_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        auto_backup_checkbox.grid(row=0, column=1, sticky='w', padx=5, pady=8)

        backup_frequency_label = ModernLabel(data_grid, text="备份频率",
                                              font=(StyleConfig.FONTS['body'], 11),
                                              bg=StyleConfig.CARD_BACKGROUND,
                                              fg=StyleConfig.TEXT_PRIMARY)
        backup_frequency_label.grid(row=1, column=0, sticky='w', padx=10, pady=8)

        self.backup_frequency_var = tk.StringVar(
            value=self.saved_settings["data"]["backup_frequency"])
        # ★ 修复24：ttk.Combobox → ModernCombobox
        backup_frequency_menu = ModernCombobox(
            data_grid, textvariable=self.backup_frequency_var,
            values=["每天", "每周", "每月"], width=10)
        backup_frequency_menu.grid(row=1, column=1, sticky='w', padx=5, pady=8)

        ModernButton(data_frame, text="确认数据设置",
                     command=self.save_data_settings,
                     bg=StyleConfig.PRIMARY_COLOR, fg="white",
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=16, pady=5).pack(anchor='w', pady=(14, 0))

    def _build_notification_subtab(self, notification_tab):
        notification_frame = tk.Frame(notification_tab,
                                      bg=StyleConfig.CARD_BACKGROUND)
        notification_frame.pack(fill='both', expand=True)

        notification_grid = ModernFrame(notification_frame,
                                         bg=StyleConfig.CARD_BACKGROUND)
        notification_grid.pack(fill='both', expand=True, pady=(8, 0))

        success_notification_label = ModernLabel(
            notification_grid, text="操作成功通知",
            font=(StyleConfig.FONTS['body'], 11),
            bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_PRIMARY)
        success_notification_label.grid(row=0, column=0, sticky='w',
                                         padx=10, pady=8)

        self.success_notification_var = tk.BooleanVar(
            value=self.saved_settings["notification"]["success_notification"])
        success_notification_checkbox = tk.Checkbutton(
            notification_grid, variable=self.success_notification_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        success_notification_checkbox.grid(row=0, column=1, sticky='w',
                                            padx=5, pady=8)

        error_notification_label = ModernLabel(
            notification_grid, text="错误通知",
            font=(StyleConfig.FONTS['body'], 11),
            bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_PRIMARY)
        error_notification_label.grid(row=1, column=0, sticky='w',
                                       padx=10, pady=8)

        self.error_notification_var = tk.BooleanVar(
            value=self.saved_settings["notification"]["error_notification"])
        error_notification_checkbox = tk.Checkbutton(
            notification_grid, variable=self.error_notification_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        error_notification_checkbox.grid(row=1, column=1, sticky='w',
                                          padx=5, pady=8)

        ModernButton(notification_frame, text="确认通知设置",
                     command=self.save_notification_settings,
                     bg=StyleConfig.PRIMARY_COLOR, fg="white",
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=16, pady=5).pack(anchor='w', pady=(14, 0))

    def _build_security_subtab(self, security_tab):
        security_frame = tk.Frame(security_tab,
                                  bg=StyleConfig.CARD_BACKGROUND)
        security_frame.pack(fill='both', expand=True)

        security_grid = ModernFrame(security_frame,
                                     bg=StyleConfig.CARD_BACKGROUND)
        security_grid.pack(fill='both', expand=True, pady=(8, 0))

        auto_lock_label = ModernLabel(security_grid, text="自动锁定",
                                       font=(StyleConfig.FONTS['body'], 11),
                                       bg=StyleConfig.CARD_BACKGROUND,
                                       fg=StyleConfig.TEXT_PRIMARY)
        auto_lock_label.grid(row=0, column=0, sticky='w', padx=10, pady=8)

        self.auto_lock_var = tk.BooleanVar(
            value=self.saved_settings["security"]["auto_lock"])
        auto_lock_checkbox = tk.Checkbutton(
            security_grid, variable=self.auto_lock_var,
            bg=StyleConfig.CARD_BACKGROUND,
            activebackground=StyleConfig.COLORS['white'])
        auto_lock_checkbox.grid(row=0, column=1, sticky='w', padx=5, pady=8)

        lock_time_label = ModernLabel(security_grid, text="锁定时间",
                                       font=(StyleConfig.FONTS['body'], 11),
                                       bg=StyleConfig.CARD_BACKGROUND,
                                       fg=StyleConfig.TEXT_PRIMARY)
        lock_time_label.grid(row=1, column=0, sticky='w', padx=10, pady=8)

        self.lock_time_var = tk.StringVar(
            value=self.saved_settings["security"]["lock_time"])
        # ★ 修复24：ttk.Combobox → ModernCombobox
        lock_time_menu = ModernCombobox(
            security_grid, textvariable=self.lock_time_var,
            values=["1分钟", "5分钟", "10分钟", "30分钟"], width=10)
        lock_time_menu.grid(row=1, column=1, sticky='w', padx=5, pady=8)

        ModernButton(security_frame, text="确认安全设置",
                     command=self.save_security_settings,
                     bg=StyleConfig.PRIMARY_COLOR, fg="white",
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=16, pady=5).pack(anchor='w', pady=(14, 0))

    # ==================== 主题应用 / 重置 / 保存 ====================

    def apply_theme(self):
        """应用主题

        ★ 修复4：属性存在性检查，避免主题选项卡未就绪时崩溃。
        """
        try:
            if not hasattr(self, 'color_vars') or not self.color_vars:
                messagebox.showerror("错误", "主题设置尚未初始化",
                                     parent=self.parent)
                return

            if not hasattr(self, 'gradient1_var') or \
                    not hasattr(self, 'gradient2_var'):
                messagebox.showerror("错误", "渐变设置尚未初始化",
                                     parent=self.parent)
                return

            theme_data = {"colors": {}, "gradient": {}}
            for color_key, color_var in self.color_vars.items():
                theme_data["colors"][color_key] = color_var.get()
            theme_data["gradient"]["start"] = self.gradient1_var.get()
            theme_data["gradient"]["end"] = self.gradient2_var.get()

            # silent=True：update_all_widgets_style 内部不再弹窗
            self.theme_manager.update_theme(theme_data, silent=True)
            messagebox.showinfo(
                "成功",
                "主题已应用！请重启应用程序以完全应用所有样式更改。",
                parent=self.parent)
        except Exception as e:
            logger.error(f"应用主题失败: {e}")
            messagebox.showerror("错误", f"应用主题时出错: {e}",
                                 parent=self.parent)

    def reset_theme(self):
        """恢复默认主题

        ★ 修复4：属性存在性检查。
        """
        if not messagebox.askyesno("确认", "确定要恢复默认主题吗？",
                                    parent=self.parent):
            return
        try:
            self.theme_manager.reset_theme(silent=True)

            if hasattr(self, 'color_vars'):
                for color_key, color_var in self.color_vars.items():
                    try:
                        color_var.set(
                            self.theme_manager.current_theme['colors'][color_key])
                    except KeyError:
                        pass

            if hasattr(self, 'gradient1_var'):
                self.gradient1_var.set(
                    self.theme_manager.current_theme['gradient']['start'])
            if hasattr(self, 'gradient2_var'):
                self.gradient2_var.set(
                    self.theme_manager.current_theme['gradient']['end'])

            messagebox.showinfo(
                "成功",
                "已恢复默认主题！请重启应用程序以完全应用所有样式更改。",
                parent=self.parent)
        except Exception as e:
            logger.error(f"恢复默认主题失败: {e}")
            messagebox.showerror("错误", f"恢复默认主题时出错: {e}",
                                 parent=self.parent)

    def save_theme(self):
        try:
            self.theme_manager.save_theme()
            messagebox.showinfo("成功", "主题已保存！", parent=self.parent)
        except Exception as e:
            logger.error(f"保存主题失败: {e}")
            messagebox.showerror("错误", f"保存主题时出错: {e}",
                                 parent=self.parent)

    # ==================== 用户设置文件管理 ====================

    def get_settings_file(self):
        data_dir = get_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        return os.path.join(data_dir, "user_settings.json")

    def load_user_settings(self):
        settings_file = self.get_settings_file()
        default_settings = {
            "interface": {
                "font_size": "11",
                "animation": True,
                "auto_save": True
            },
            "data": {
                "auto_backup": True,
                "backup_frequency": "每天"
            },
            "notification": {
                "success_notification": True,
                "error_notification": True
            },
            "security": {
                "auto_lock": False,
                "lock_time": "5分钟"
            }
        }

        if os.path.exists(settings_file):
            try:
                with open(settings_file, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
                for key in default_settings:
                    if key in settings and isinstance(settings[key], dict):
                        default_settings[key].update(settings[key])
                return default_settings
            except Exception as e:
                logger.error(f"加载用户设置失败: {e}")
        return default_settings

    def save_user_settings(self, settings):
        settings_file = self.get_settings_file()
        try:
            with open(settings_file, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=2)
            logger.info("用户设置保存成功")
            return True
        except Exception as e:
            logger.error(f"保存用户设置失败: {e}")
            return False

    def save_interface_settings(self):
        try:
            settings = self.load_user_settings()
            settings["interface"]["font_size"] = self.font_size_var.get()
            settings["interface"]["animation"] = self.animation_var.get()
            settings["interface"]["auto_save"] = self.auto_save_var.get()

            if self.save_user_settings(settings):
                messagebox.showinfo(
                    "成功",
                    f"界面设置已保存！\n"
                    f"字体大小: {settings['interface']['font_size']}\n"
                    f"界面动画: {'开启' if settings['interface']['animation'] else '关闭'}\n"
                    f"自动保存: {'开启' if settings['interface']['auto_save'] else '关闭'}\n\n"
                    f"提示：请重启程序以完全应用所有样式更改。",
                    parent=self.parent)
            else:
                messagebox.showerror("错误", "保存界面设置失败！",
                                     parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"保存界面设置时出错: {e}",
                                 parent=self.parent)

    def save_data_settings(self):
        try:
            settings = self.load_user_settings()
            settings["data"]["auto_backup"] = self.auto_backup_var.get()
            settings["data"]["backup_frequency"] = self.backup_frequency_var.get()

            if self.save_user_settings(settings):
                messagebox.showinfo(
                    "成功",
                    f"数据设置已保存！\n"
                    f"自动备份: {'开启' if settings['data']['auto_backup'] else '关闭'}\n"
                    f"备份频率: {settings['data']['backup_frequency']}",
                    parent=self.parent)
            else:
                messagebox.showerror("错误", "保存数据设置失败！",
                                     parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"保存数据设置时出错: {e}",
                                 parent=self.parent)

    def save_notification_settings(self):
        try:
            settings = self.load_user_settings()
            settings["notification"]["success_notification"] = \
                self.success_notification_var.get()
            settings["notification"]["error_notification"] = \
                self.error_notification_var.get()

            if self.save_user_settings(settings):
                messagebox.showinfo(
                    "成功",
                    f"通知设置已保存！\n"
                    f"操作成功通知: "
                    f"{'开启' if settings['notification']['success_notification'] else '关闭'}\n"
                    f"错误通知: "
                    f"{'开启' if settings['notification']['error_notification'] else '关闭'}",
                    parent=self.parent)
            else:
                messagebox.showerror("错误", "保存通知设置失败！",
                                     parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"保存通知设置时出错: {e}",
                                 parent=self.parent)

    def save_security_settings(self):
        try:
            settings = self.load_user_settings()
            settings["security"]["auto_lock"] = self.auto_lock_var.get()
            settings["security"]["lock_time"] = self.lock_time_var.get()

            if self.save_user_settings(settings):
                messagebox.showinfo(
                    "成功",
                    f"安全设置已保存！\n"
                    f"自动锁定: {'开启' if settings['security']['auto_lock'] else '关闭'}\n"
                    f"锁定时间: {settings['security']['lock_time']}",
                    parent=self.parent)
            else:
                messagebox.showerror("错误", "保存安全设置失败！",
                                     parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"保存安全设置时出错: {e}",
                                 parent=self.parent)

    # ==================== 关于选项卡 ====================

    def create_about_tab(self):
        about_frame = ModernFrame(self.notebook,
                                  bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(about_frame, text="ℹ️ 关于")

        scroll = ScrollFrame(about_frame,
                             bg=StyleConfig.BACKGROUND_COLOR)
        scroll.pack(fill='both', expand=True)

        outer = tk.Frame(scroll.inner, bg=StyleConfig.BACKGROUND_COLOR)
        outer.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        card_bg = StyleConfig.CARD_BACKGROUND
        border = StyleConfig.BORDER_COLOR

        # ---------- Hero ----------
        hero = tk.Frame(outer, bg=card_bg, highlightbackground=border,
                        highlightthickness=1)
        hero.pack(fill='x')

        hero_inner = tk.Frame(hero, bg=card_bg)
        hero_inner.pack(fill='x', padx=22, pady=17)

        logo = tk.Frame(hero_inner, bg=StyleConfig.PRIMARY_COLOR,
                        width=54, height=54)
        logo.pack(side='left')
        logo.pack_propagate(False)
        Icon(logo, name="wallet", size=28, color="#ffffff",
             bg=StyleConfig.PRIMARY_COLOR).place(relx=0.5, rely=0.5,
                                                 anchor='center')

        hero_text = tk.Frame(hero_inner, bg=card_bg)
        hero_text.pack(side='left', padx=(16, 0))

        name_row = tk.Frame(hero_text, bg=card_bg)
        name_row.pack(anchor='w')
        tk.Label(name_row, text="个人账本管理系统",
                 font=(StyleConfig.FONT_FAMILY, 17, "bold"),
                 bg=card_bg, fg=StyleConfig.TEXT_PRIMARY
                 ).pack(side='left')
        tk.Label(name_row, text=f" v{APP_VERSION}",
                 font=(StyleConfig.FONT_FAMILY, 8),
                 bg=StyleConfig.PRIMARY_50,
                 fg=StyleConfig.PRIMARY_COLOR, padx=7, pady=2
                 ).pack(side='left', padx=(8, 0))

        tk.Label(hero_text,
                 text="本地优先的个人财务管理工具 · 数据存放在本机 SQLite",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(4, 0))

        ModernButton(hero_inner, text="打开数据目录",
                     command=lambda: os.startfile(get_data_dir()),
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=12, pady=5).pack(side='right')

        # ---------- 功能一览 ----------
        feature_card = SectionCard(outer, title="功能一览",
                                   subtitle="从日常记账到数据备份的完整闭环",
                                   icon="grid")
        feature_card.pack(fill='x', pady=(12, 0))

        features = [
            ("ledger", "账本管理", "收支记录、筛选、分页"),
            ("chart", "统计分析", "分类、月度、年度汇总"),
            ("pie", "图表分析", "柱状/饼图，可导出图片"),
            ("calendar", "日历热力", "按天查看收支金额"),
            ("folder", "导入导出", "Excel / CSV / PDF / 报表"),
            ("search", "高级搜索", "关键词与范围组合筛选"),
            ("money", "债务与还款", "借款、还款与结余追踪"),
            ("save", "数据备份", "一键备份与版本恢复"),
            ("user", "多用户", "按用户隔离账目"),
            ("lock", "安全锁定", "自动锁屏与密码保护"),
            ("grid", "照片凭证", "为记录附加照片"),
            ("settings", "主题定制", "配色、字体与界面行为"),
        ]

        feat_grid = tk.Frame(feature_card.content_frame, bg=card_bg)
        feat_grid.pack(fill='x')
        for c in range(4):
            feat_grid.grid_columnconfigure(c, weight=1, uniform="feat")

        for i, (icon_name, title, desc) in enumerate(features):
            r, c = i // 4, i % 4
            item = tk.Frame(feat_grid, bg=card_bg)
            item.grid(row=r, column=c, sticky='nw',
                      padx=(0 if c == 0 else 10, 0),
                      pady=(0 if r == 0 else 12, 0))

            chip = tk.Frame(item, bg=StyleConfig.PRIMARY_50,
                            width=24, height=24)
            chip.pack(anchor='w')
            chip.pack_propagate(False)
            Icon(chip, name=icon_name, size=14,
                 color=StyleConfig.PRIMARY_COLOR,
                 bg=StyleConfig.PRIMARY_50
                 ).place(relx=0.5, rely=0.5, anchor='center')

            tk.Label(item, text=title,
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w').pack(anchor='w', pady=(6, 1))
            tk.Label(item, text=desc,
                     font=(StyleConfig.FONT_FAMILY, 8),
                     bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(anchor='w')

        # ---------- 系统信息 ----------
        info_card = SectionCard(outer, title="系统信息",
                                subtitle="运行环境与数据位置", icon="info")
        info_card.pack(fill='x', pady=(12, 0))

        import platform
        import sys

        info_rows = [
            ("版本", f"v{APP_VERSION}"),
            ("开发者", "任江城"),
            ("数据库", "SQLite · ledger.db（本地）"),
            ("运行环境", f"Python {sys.version.split()[0]} · "
                        f"{platform.system()} {platform.release()}"),
        ]

        info_grid = tk.Frame(info_card.content_frame, bg=card_bg)
        info_grid.pack(fill='x')
        for c in (1, 3):
            info_grid.grid_columnconfigure(c, weight=1, uniform='info')

        for i, (key, value) in enumerate(info_rows):
            row_idx, col_idx = i // 2, (i % 2) * 2
            tk.Label(info_grid, text=key,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w', width=8
                     ).grid(row=row_idx, column=col_idx, sticky='w',
                            pady=4,
                            padx=(0 if col_idx == 0 else 24, 6))
            tk.Label(info_grid, text=value,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w', justify='left', wraplength=420
                     ).grid(row=row_idx, column=col_idx + 1,
                            sticky='w', pady=4)

        # ---------- 页脚 ----------
        tk.Label(outer,
                 text="© 2026 任江城 · 全部数据仅保存在本机，不上传云端",
                 font=(StyleConfig.FONT_FAMILY, 8),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY).pack(pady=(14, 0))
