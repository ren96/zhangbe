# -*- coding: utf-8 -*-
"""日历功能 Mixin - 日历显示、热力图着色、双击查看每日详情

★ 修复5：update_calendar 增加控件存在性检查，
  避免日历选项卡未创建时因缺失 calendar_year_var / calendar_frame 崩溃。
★ 修复19：日历缓存引入「数据版本号」，增删改记录后缓存自动失效。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
import calendar
import os
import re
import logging
from datetime import datetime as dt

from config import StyleConfig
from ledger_base import LedgerBaseMixin
from utils import ErrorHandler, IconManager
from widgets import (ModernFrame, ModernLabel, ModernButton, ModernCombobox,
                     ModernEntry, CardFrame, SectionCard)

logger = logging.getLogger(__name__)


class LedgerCalendarMixin(LedgerBaseMixin):

    # ==================== 界面创建 ====================

    def create_calendar_tab(self):
        """日历页：顶部年月与图例工具条 + 浅色热力日历"""
        calendar_frame = ModernFrame(self.notebook,
                                     bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(calendar_frame, text="📅 日历")

        page = tk.Frame(calendar_frame, bg=StyleConfig.BACKGROUND_COLOR)
        page.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        card = SectionCard(
            page, title="月度视图",
            subtitle="点击任意日期可查看当天明细",
            icon="calendar", accent=StyleConfig.PRIMARY_COLOR, padding=14)
        card.pack(fill='both', expand=True)

        # ---------- 工具条 ----------
        tools = tk.Frame(card.content_frame,
                         bg=StyleConfig.CARD_BACKGROUND)
        tools.pack(fill='x', pady=(0, 10))

        current_year = dt.now().year
        years = [str(year) for year in range(current_year - 5,
                                             current_year + 6)]
        self.calendar_year_var = tk.StringVar(value=str(current_year))
        year_combo = ModernCombobox(tools,
                                    textvariable=self.calendar_year_var,
                                    values=years, width=6)
        year_combo.pack(side='left', padx=(0, 2))
        year_combo.bind('<<ComboboxSelected>>', self.update_calendar)
        tk.Label(tools, text="年", font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 12))

        months = [f"{month:02d}" for month in range(1, 13)]
        self.calendar_month_var = tk.StringVar(
            value=f"{dt.now().month:02d}")
        month_combo = ModernCombobox(tools,
                                     textvariable=self.calendar_month_var,
                                     values=months, width=5)
        month_combo.pack(side='left', padx=(0, 2))
        month_combo.bind('<<ComboboxSelected>>', self.update_calendar)
        tk.Label(tools, text="月", font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 14))

        ModernButton(tools, text="‹ 上月", command=self.prev_month,
                     variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=4
                     ).pack(side='left', padx=(0, 4))
        ModernButton(tools, text="下月 ›", command=self.next_month,
                     variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=4
                     ).pack(side='left', padx=(0, 4))
        ModernButton(tools, text="今天", command=self.go_to_today,
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=4
                     ).pack(side='left')

        # ---------- 图例（右侧，小色块 + 极简标签） ----------
        legend = tk.Frame(tools, bg=StyleConfig.CARD_BACKGROUND)
        legend.pack(side='right')

        tk.Label(legend, text="单日支出", font=(StyleConfig.FONT_FAMILY, 8),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 6))
        for color, label in [('#ffffff', '无'), ('#ecfdf5', '<50'),
                             ('#d1fae5', '<200'), ('#fef3c7', '<500'),
                             ('#ffedd5', '<1000'), ('#fee2e2', '≥1000')]:
            swatch = tk.Frame(legend, bg=color, width=12, height=12,
                              highlightbackground=StyleConfig.BORDER_COLOR,
                              highlightthickness=1)
            swatch.pack(side='left', padx=(0, 3))
            swatch.pack_propagate(False)
            tk.Label(legend, text=label,
                     font=(StyleConfig.FONT_FAMILY, 8),
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_TERTIARY
                     ).pack(side='left', padx=(0, 7))

        # ---------- 日历主体 ----------
        self.calendar_frame = tk.Frame(card.content_frame,
                                       bg=StyleConfig.CARD_BACKGROUND)
        self.calendar_frame.pack(fill='both', expand=True)

        self.update_calendar()

    # ==================== 日历渲染 ====================

    def update_calendar(self, event=None):
        """刷新日历

        ★ 修复5：控件未就绪时静默返回，避免 AttributeError。
        """
        try:
            # ★ 修复5：控件存在性检查
            if (not hasattr(self, 'calendar_year_var')
                    or not hasattr(self, 'calendar_month_var')
                    or not hasattr(self, 'calendar_frame')
                    or not self.calendar_frame):
                logger.debug("日历控件尚未就绪，跳过刷新")
                return

            try:
                if not self.calendar_frame.winfo_exists():
                    return
            except Exception as e:
                logger.debug(f"检查日历控件失败: {e}")
                return

            for widget in self.calendar_frame.winfo_children():
                widget.destroy()

            year = int(self.calendar_year_var.get())
            month = int(self.calendar_month_var.get())

            weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
            week_header = tk.Frame(self.calendar_frame,
                                   bg=StyleConfig.CARD_BACKGROUND)
            week_header.pack(fill='x', pady=(0, 6))
            for i, weekday in enumerate(weekdays):
                week_header.grid_columnconfigure(i, weight=1)
                tk.Label(week_header, text=weekday,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=StyleConfig.CARD_BACKGROUND,
                         fg=StyleConfig.TEXT_TERTIARY,
                         pady=4).grid(row=0, column=i, sticky='ew')

            first_weekday, days_in_month = calendar.monthrange(year, month)

            grid_frame = tk.Frame(self.calendar_frame,
                                  bg=StyleConfig.CARD_BACKGROUND)
            grid_frame.pack(fill='both', expand=True)

            for i in range(7):
                grid_frame.grid_columnconfigure(i, weight=1, uniform="day")
            # 行高固定，避免窗口拉高后单格被拉成大片空白
            for i in range(6):
                grid_frame.grid_rowconfigure(i, weight=0, minsize=84)

            dates_with_records = self._get_dates_with_records(year, month)
            daily_amounts = self._get_daily_amounts(year, month)

            row, col = 0, 0
            for _ in range(first_weekday):
                self.create_calendar_cell(grid_frame, "", row, col,
                                          is_blank=True, is_today=False,
                                          has_record=False)
                col += 1

            today = dt.now()
            current_date_str = today.strftime(StyleConfig.DATE_FORMAT)

            for day in range(1, days_in_month + 1):
                date_str = f"{year}-{month:02d}-{day:02d}"
                is_today = (date_str == current_date_str)
                has_record = date_str in dates_with_records
                amount = daily_amounts.get(date_str, 0.0)

                self.create_calendar_cell(grid_frame, str(day), row, col,
                                          is_blank=False, is_today=is_today,
                                          has_record=has_record,
                                          date_str=date_str, amount=amount)

                col += 1
                if col > 6:
                    col = 0
                    row += 1

            while col < 7:
                self.create_calendar_cell(grid_frame, "", row, col,
                                          is_blank=True, is_today=False,
                                          has_record=False)
                col += 1

        except Exception as e:
            logger.error(f"更新日历失败: {e}")

    @staticmethod
    def _heat_color(amount):
        """金额 → (背景色, 前景色, 边框色)，浅色 pill 风格"""
        if amount <= 0:
            return '#ffffff', '#94a3b8', '#eef1f7'
        if amount < 50:
            return '#ecfdf5', '#059669', '#d1fae5'
        if amount < 200:
            return '#d1fae5', '#047857', '#a7f3d0'
        if amount < 500:
            return '#fef3c7', '#b45309', '#fde68a'
        if amount < 1000:
            return '#ffedd5', '#c2410c', '#fed7aa'
        return '#fee2e2', '#b91c1c', '#fecaca'

    def create_calendar_cell(self, parent, text, row, col, is_blank=False,
                             is_today=False, has_record=False, date_str=None,
                             amount=0.0):
        """创建日历单元格：白底卡片 + 日期 + 金额 pill"""
        card_bg = StyleConfig.CARD_BACKGROUND

        if is_blank:
            holder = tk.Frame(parent, bg=card_bg)
            holder.grid(row=row, column=col, sticky='nsew', padx=3, pady=3)
            return holder

        bg_color, fg_color, border_color = self._heat_color(
            amount if has_record else 0)

        cell = tk.Frame(parent, bg=bg_color,
                        highlightbackground=border_color,
                        highlightthickness=1)
        cell.grid(row=row, column=col, sticky='nsew', padx=3, pady=3)

        if is_today:
            try:
                cell.configure(highlightbackground=StyleConfig.PRIMARY_COLOR,
                               highlightthickness=2)
            except tk.TclError:
                pass

        inner = tk.Frame(cell, bg=bg_color)
        inner.place(x=8, rely=0.5, anchor='w')

        day_fg = (StyleConfig.PRIMARY_COLOR if is_today
                  else StyleConfig.TEXT_PRIMARY)
        day_label = tk.Label(inner, text=text,
                             font=(StyleConfig.FONT_FAMILY, 11, "bold"),
                             bg=bg_color, fg=day_fg, cursor='hand2')
        day_label.pack(anchor='w')

        if has_record and amount > 0:
            amt_label = tk.Label(
                inner, text=f"¥{amount:,.0f}",
                font=(StyleConfig.FONT_FAMILY, 8),
                bg=fg_color, fg='#ffffff',
                padx=6, pady=1, cursor='hand2')
            amt_label.pack(anchor='w', pady=(3, 0))
        else:
            amt_label = None
            if is_today:
                amt_label = tk.Label(
                    inner, text="今日",
                    font=(StyleConfig.FONT_FAMILY, 8),
                    bg=bg_color,
                    fg=StyleConfig.PRIMARY_COLOR,
                    cursor='hand2')
                amt_label.pack(anchor='w', pady=(2, 0))

        targets = [cell, inner, day_label]
        if amt_label is not None:
            targets.append(amt_label)
        for w in targets:
            w.bind('<Double-1>',
                   lambda e, d=date_str: self.on_date_double_click(d))
            w.config(cursor='hand2')

    # ==================== 日期缓存 ====================

    def _get_data_version(self):
        """计算数据版本号（所有账本数据集 version 之和）

        数据存在 SQLite 中，每次写入都会递增数据集 version，
        因此版本号变化即代表增删改，缓存自动失效。
        """
        version = 0
        try:
            import storage
            for _u, fp in self._iter_ledger_files():
                try:
                    version += int(storage.revision(fp))
                except Exception as e:
                    logger.debug(f"获取数据版本失败 {fp}: {e}")
                    continue
        except Exception as e:
            logger.debug(f"计算数据版本失败: {e}")
        return version

    def _get_dates_with_records(self, year, month):
        """返回该月有记录的日期集合

        ★ 修复19：cache_key 加入数据版本号，增删改后自动失效。
        """
        cache_key = (year, month, self._get_data_version())
        if (getattr(self, '_dates_with_records_key', None) == cache_key
                and hasattr(self, '_dates_with_records_cache')):
            return self._dates_with_records_cache

        dates_set = set()
        prefixes = [f"{year:04d}-{month:02d}-"]
        if month == 1:
            prefixes.append(f"{year - 1:04d}-12-")
        else:
            prefixes.append(f"{year:04d}-{month - 1:02d}-")
        if month == 12:
            prefixes.append(f"{year + 1:04d}-01-")
        else:
            prefixes.append(f"{year:04d}-{month + 1:02d}-")

        try:
            pattern = re.compile("^(" + "|".join(
                re.escape(p) for p in prefixes) + ")")
        except Exception as e:
            logger.debug(f"编译日期正则失败: {e}")
            pattern = None

        try:
            for _username, file_path in self._iter_ledger_files():
                try:
                    df = self._safe_read_excel(file_path)
                    if df is None or df.empty or '日期' not in df.columns:
                        continue
                    dates_str = df['日期'].dropna().astype(str)
                    if pattern is not None:
                        mask = dates_str.str.match(pattern)
                        dates_set.update(dates_str[mask].tolist())
                    else:
                        for prefix in prefixes:
                            mask = dates_str.str.startswith(prefix)
                            dates_set.update(dates_str[mask].tolist())
                except Exception as e:
                    logger.warning(f"读取 {file_path} 失败: {e}")
        except Exception as e:
            logger.error(f"构建日期缓存失败: {e}")

        self._dates_with_records_cache = dates_set
        self._dates_with_records_key = cache_key
        return dates_set

    def _get_daily_amounts(self, year, month):
        """返回 {date_str: 支出金额合计}

        ★ 修复19：cache_key 加入数据版本号，增删改后自动失效。
        """
        cache_key = (year, month, "amounts", self._get_data_version())
        if (getattr(self, '_daily_amounts_key', None) == cache_key
                and hasattr(self, '_daily_amounts_cache')):
            return self._daily_amounts_cache

        result = {}

        for _u, fp in self._iter_ledger_files():
            try:
                df = self._safe_read_excel(fp)
                if df is None or df.empty:
                    continue
                sub = df[df["类型"] == "支出"].copy()
                if sub.empty:
                    continue
                sub["日期"] = sub["日期"].astype(str).str.strip()
                sub = sub[sub["日期"].str.match(r"^\d{4}-\d{2}-\d{2}$")]
                sub["金额"] = pd.to_numeric(sub["金额"],
                                            errors='coerce').fillna(0)
                grouped = sub.groupby("日期")["金额"].sum().to_dict()
                for k, v in grouped.items():
                    result[k] = result.get(k, 0.0) + float(v)
            except Exception as e:
                logger.debug(f"统计日支出失败 {fp}: {e}")
                continue

        self._daily_amounts_cache = result
        self._daily_amounts_key = cache_key
        return result

    def check_date_has_record(self, date_str):
        try:
            year = int(date_str[:4])
            month = int(date_str[5:7])
            return date_str in self._get_dates_with_records(year, month)
        except Exception as e:
            logger.debug(f"检查日期记录失败: {e}")
            return False

    # ==================== 日期双击 - 每日详情 ====================

    def on_date_double_click(self, date_str):
        try:
            card_bg = StyleConfig.CARD_BACKGROUND

            details_window = tk.Toplevel(self.parent)
            details_window.title(f"{date_str} 的详细记录")
            details_window.geometry("820x640")
            details_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
            details_window.resizable(True, True)
            details_window.transient(self.parent)
            details_window.grab_set()

            details_window.update_idletasks()
            x = (details_window.winfo_screenwidth() // 2) - (820 // 2)
            y = (details_window.winfo_screenheight() // 2) - (640 // 2)
            details_window.geometry(f"+{x}+{y}")

            day_head = tk.Frame(details_window,
                                bg=StyleConfig.BACKGROUND_COLOR)
            day_head.pack(fill='x', padx=22, pady=(18, 12))
            tk.Label(day_head, text=date_str,
                     font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w').pack(anchor='w')
            tk.Label(day_head, text="当日明细 · 双击记录可编辑，右键查看更多操作",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(anchor='w', pady=(3, 0))

            main_container = tk.Frame(
                details_window, bg=card_bg,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightthickness=1)
            main_container.pack(fill='both', expand=True, padx=22,
                                pady=(0, 18))

            records = self.get_records_by_date(date_str)

            if not records:
                empty = tk.Frame(main_container, bg=card_bg)
                empty.pack(fill='both', expand=True)
                tk.Label(empty, text="这一天还没有记录",
                         font=(StyleConfig.FONT_FAMILY, 12, "bold"),
                         bg=card_bg, fg=StyleConfig.TEXT_SECONDARY
                         ).pack(expand=True, pady=(70, 4))
                tk.Label(empty, text="可以直接为这一天补记一笔",
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=card_bg, fg=StyleConfig.TEXT_TERTIARY
                         ).pack(pady=(0, 12))

                def quick_add_record():
                    details_window.destroy()
                    self.quick_add_record_for_date(date_str)

                ModernButton(empty, text="快速添加记录",
                             command=quick_add_record,
                             bg=StyleConfig.PRIMARY_COLOR, fg='white',
                             font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                             padx=18, pady=6).pack(pady=(0, 40))
                return

            total_income = sum(r['金额'] for r in records
                               if r['类型'] == '收入')
            total_expense = sum(r['金额'] for r in records
                                if r['类型'] == '支出')
            balance = total_income - total_expense

            stats_row = tk.Frame(main_container, bg=card_bg)
            stats_row.pack(fill='x', padx=16, pady=(16, 12))

            def _stat(parent, title, value, color):
                box = tk.Frame(parent, bg=StyleConfig.BACKGROUND_COLOR)
                box.pack(side='left', fill='x', expand=True, padx=(0, 10))
                tk.Label(box, text=title,
                         font=(StyleConfig.FONT_FAMILY, 8),
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=StyleConfig.TEXT_TERTIARY, anchor='w'
                         ).pack(anchor='w', padx=12, pady=(8, 0))
                tk.Label(box, text=value,
                         font=(StyleConfig.FONT_FAMILY, 12, "bold"),
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=color, anchor='w'
                         ).pack(anchor='w', padx=12, pady=(2, 8))

            _stat(stats_row, "总收入", f"￥{total_income:,.2f}",
                  StyleConfig.SUCCESS_COLOR)
            _stat(stats_row, "总支出", f"￥{total_expense:,.2f}",
                  StyleConfig.DANGER_COLOR)
            _stat(stats_row, "日结余", f"￥{balance:,.2f}",
                  StyleConfig.SUCCESS_COLOR if balance >= 0
                  else StyleConfig.DANGER_COLOR)
            _stat(stats_row, "记录数", f"{len(records)} 条",
                  StyleConfig.TEXT_PRIMARY)

            button_frame = tk.Frame(main_container, bg=card_bg)
            button_frame.pack(side='bottom', fill='x', padx=16,
                              pady=(0, 16))

            list_wrap = tk.Frame(main_container, bg=card_bg)
            list_wrap.pack(fill='both', expand=True, padx=16,
                           pady=(0, 12))

            columns = ("记录ID", "类型", "金额", "分类", "支付方式", "时间")
            record_tree = ttk.Treeview(list_wrap, columns=columns,
                                       show="headings", height=10,
                                       style="Treeview")

            for col, w, anchor in zip(columns, [80, 80, 110, 140, 120, 150],
                                      ['center', 'w', 'e', 'w', 'w', 'w']):
                record_tree.column(col, width=w, anchor=anchor)
                record_tree.heading(col, text=col)

            sb = ttk.Scrollbar(list_wrap, orient="vertical",
                               command=record_tree.yview)
            sb.pack(side=tk.RIGHT, fill='y')
            record_tree.configure(yscrollcommand=sb.set)
            record_tree.pack(side='left', fill='both', expand=True)

            for idx, record in enumerate(records):
                tags = ("even_row",) if idx % 2 == 0 else ("odd_row",)
                record_tree.insert("", "end", values=(
                    record['记录ID'],
                    record['类型'],
                    f"{record['金额']:,.2f}",
                    record['分类'],
                    record['支付方式'],
                    record['时间'] if pd.notna(record.get('时间')) else ""
                ), tags=tags)

            def edit_selected_record():
                selected = record_tree.selection()
                if not selected:
                    messagebox.showwarning("警告", "请先选择一条记录",
                                           parent=details_window)
                    return
                record_id = record_tree.item(selected[0])["values"][0]
                self.edit_record_by_id(record_id, date_str, details_window)

            def delete_selected_record():
                selected = record_tree.selection()
                if not selected:
                    messagebox.showwarning("警告", "请先选择一条记录",
                                           parent=details_window)
                    return
                record_id = record_tree.item(selected[0])["values"][0]
                self.delete_record_by_id(record_id, date_str, details_window)

            def add_new_record():
                details_window.destroy()
                self.quick_add_record_for_date(date_str)

            def refresh_records():
                details_window.destroy()
                self.on_date_double_click(date_str)

            ModernButton(button_frame, text="关闭",
                         command=details_window.destroy,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right')

            ModernButton(button_frame, text="刷新",
                         command=refresh_records,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right', padx=(0, 4))

            ModernButton(button_frame, text="添加记录",
                         command=add_new_record,
                         bg=StyleConfig.PRIMARY_COLOR, fg='white',
                         font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                         padx=16, pady=5).pack(side='right', padx=(0, 4))

            ModernButton(button_frame, text="删除",
                         command=delete_selected_record,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.DANGER_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right', padx=(0, 4))

            ModernButton(button_frame, text="编辑",
                         command=edit_selected_record,
                         variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=16, pady=5).pack(side='right', padx=(0, 4))

            def show_date_detail_context_menu(event):
                try:
                    item = record_tree.identify_row(event.y)
                    if item:
                        record_tree.selection_set(item)
                    date_context_menu.post(event.x_root, event.y_root)
                except Exception as e:
                    logger.error(f"右键菜单失败: {e}")

            def copy_date_detail_record():
                selected = record_tree.selection()
                if not selected:
                    return
                values = record_tree.item(selected[0])["values"]
                details_window.clipboard_clear()
                details_window.clipboard_append(
                    "\t".join([str(v) for v in values]))
                messagebox.showinfo("成功", "记录已复制到剪贴板",
                                    parent=details_window)

            date_context_menu = tk.Menu(record_tree, tearoff=0)
            date_context_menu.add_command(label="编辑记录",
                                          command=edit_selected_record)
            date_context_menu.add_command(label="删除记录",
                                          command=delete_selected_record)
            date_context_menu.add_separator()
            date_context_menu.add_command(label="复制记录",
                                          command=copy_date_detail_record)
            date_context_menu.add_separator()
            date_context_menu.add_command(label="添加记录",
                                          command=add_new_record)
            date_context_menu.add_command(label="刷新",
                                          command=refresh_records)

            record_tree.bind("<Button-3>", show_date_detail_context_menu)
            record_tree.bind('<Double-1>', lambda e: edit_selected_record())

        except Exception as e:
            messagebox.showerror("错误", f"显示详细记录失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 月份导航 ====================

    def prev_month(self):
        year = int(self.calendar_year_var.get())
        month = int(self.calendar_month_var.get())
        if month == 1:
            year -= 1
            month = 12
        else:
            month -= 1
        self.calendar_year_var.set(str(year))
        self.calendar_month_var.set(f"{month:02d}")
        self.update_calendar()

    def next_month(self):
        year = int(self.calendar_year_var.get())
        month = int(self.calendar_month_var.get())
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
        self.calendar_year_var.set(str(year))
        self.calendar_month_var.set(f"{month:02d}")
        self.update_calendar()

    def go_to_today(self):
        today = dt.now()
        self.calendar_year_var.set(str(today.year))
        self.calendar_month_var.set(f"{today.month:02d}")
        self.update_calendar()

    # ==================== 按类型显示记录详情 ====================

    def show_records_by_type(self, record_type, title, add_new_record=None):
        try:
            card_bg = StyleConfig.CARD_BACKGROUND

            details_window = tk.Toplevel(self.parent)
            details_window.title(f"{title}记录详情")
            details_window.geometry("1000x680")
            details_window.resizable(True, True)
            details_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
            details_window.transient(self.parent)
            details_window.grab_set()

            details_window.update_idletasks()
            x = (details_window.winfo_screenwidth() // 2) - (1000 // 2)
            y = (details_window.winfo_screenheight() // 2) - (680 // 2)
            details_window.geometry(f"+{x}+{y}")

            type_head = tk.Frame(details_window,
                                 bg=StyleConfig.BACKGROUND_COLOR)
            type_head.pack(fill='x', padx=22, pady=(18, 12))
            tk.Label(type_head, text=f"{title}记录",
                     font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w').pack(anchor='w')
            tk.Label(type_head, text="全部时间范围内的同类记录 · 双击可编辑",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(anchor='w', pady=(3, 0))

            main_container = tk.Frame(
                details_window, bg=card_bg,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightthickness=1)
            main_container.pack(fill='both', expand=True, padx=22,
                                pady=(0, 18))

            records = self.get_all_records(record_type)

            if not records:
                empty = tk.Frame(main_container, bg=card_bg)
                empty.pack(fill='both', expand=True)
                tk.Label(empty, text=f"没有找到{title}记录",
                         font=(StyleConfig.FONT_FAMILY, 12, "bold"),
                         bg=card_bg, fg=StyleConfig.TEXT_SECONDARY
                         ).pack(expand=True, pady=(80, 14))
                ModernButton(empty, text="关闭",
                             command=details_window.destroy,
                             bg=StyleConfig.PRIMARY_COLOR, fg='white',
                             font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                             padx=20, pady=6).pack(pady=(0, 60))
                return

            total_amount = sum(r['金额'] for r in records)

            stats_row = tk.Frame(main_container, bg=card_bg)
            stats_row.pack(fill='x', padx=16, pady=(16, 12))

            def _stat(parent, label, value, color):
                box = tk.Frame(parent, bg=StyleConfig.BACKGROUND_COLOR)
                box.pack(side='left', fill='x', expand=True, padx=(0, 10))
                tk.Label(box, text=label,
                         font=(StyleConfig.FONT_FAMILY, 8),
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=StyleConfig.TEXT_TERTIARY, anchor='w'
                         ).pack(anchor='w', padx=12, pady=(8, 0))
                tk.Label(box, text=value,
                         font=(StyleConfig.FONT_FAMILY, 12, "bold"),
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=color, anchor='w'
                         ).pack(anchor='w', padx=12, pady=(2, 8))

            _stat(stats_row, "总金额", f"￥{total_amount:,.2f}",
                  StyleConfig.PRIMARY_DARK)
            _stat(stats_row, "记录数", f"{len(records)} 条",
                  StyleConfig.TEXT_PRIMARY)

            list_wrap = tk.Frame(main_container, bg=card_bg)
            list_wrap.pack(fill='both', expand=True, padx=16,
                           pady=(0, 12))

            columns = ("记录ID", "类型", "金额", "分类", "日期",
                       "支付方式", "时间")
            record_tree = ttk.Treeview(list_wrap, columns=columns,
                                       show="headings", height=9,
                                       style="Treeview")
            for col, w, anchor in zip(columns, [80, 80, 110, 130, 110, 110,
                                                110],
                                      ['center', 'w', 'e', 'w', 'w', 'w',
                                       'w']):
                record_tree.column(col, width=w, anchor=anchor)
                record_tree.heading(col, text=col)

            sb = ttk.Scrollbar(list_wrap, orient="vertical",
                               command=record_tree.yview)
            sb.pack(side=tk.RIGHT, fill='y')
            record_tree.configure(yscrollcommand=sb.set)
            record_tree.pack(side='left', fill='both', expand=True)

            for idx, record in enumerate(records):
                tags = ("even_row",) if idx % 2 == 0 else ("odd_row",)
                record_tree.insert("", "end", values=(
                    record['记录ID'], record['类型'],
                    f"{record['金额']:,.2f}", record['分类'],
                    self._format_date_scalar(record['日期'])
                    if hasattr(self, '_format_date_scalar')
                    else record['日期'],
                    record['支付方式'],
                    record['时间'] if pd.notna(record.get('时间')) else ""
                ), tags=tags)

            button_frame = tk.Frame(main_container, bg=card_bg)
            button_frame.pack(fill='x', padx=16, pady=(0, 16))

            def edit_selected_record():
                selected = record_tree.selection()
                if not selected:
                    messagebox.showwarning("警告", "请先选择一条记录",
                                           parent=details_window)
                    return
                values = record_tree.item(selected[0])["values"]
                self.edit_record_by_id(values[0], values[4], details_window)

            def delete_selected_record():
                selected = record_tree.selection()
                if not selected:
                    messagebox.showwarning("警告", "请先选择一条记录",
                                           parent=details_window)
                    return
                values = record_tree.item(selected[0])["values"]
                self.delete_record_by_id(values[0], values[4], details_window)

            def refresh_records():
                details_window.destroy()
                self.show_records_by_type(record_type, title)

            ModernButton(button_frame, text="关闭",
                         command=details_window.destroy,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right')

            ModernButton(button_frame, text="刷新",
                         command=refresh_records,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right', padx=(0, 4))

            ModernButton(button_frame, text="删除",
                         command=delete_selected_record,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.DANGER_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=14, pady=5).pack(side='right', padx=(0, 4))

            ModernButton(button_frame, text="编辑",
                         command=edit_selected_record,
                         variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=16, pady=5).pack(side='right', padx=(0, 4))

            record_tree.bind('<Double-1>', lambda e: edit_selected_record())

        except Exception as e:
            messagebox.showerror("错误",
                                 f"显示{title}记录详情失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 快速添加辅助 ====================

    def quick_add_for_date(self, date_str, window):
        window.destroy()
        self.quick_add_record_for_date(date_str)