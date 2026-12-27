# -*- coding: utf-8 -*-
"""账本记录管理 Mixin

★ 本次修改（移除债务档案）：
1. 删除所有债务档案自动关联 / 联动删除逻辑
2. 删除债务档案相关方法：
   _normalize_match_text / _load_open_debts / _find_matching_debt /
   _get_debt_remaining / _create_debt_entry / _invalidate_debt_index /
   _resolve_debt_id_for_record / _check_debt_can_delete / _delete_debt_entry
3. 账本记录中仍保留「债务ID」列（恒为空字符串），以兼容历史数据

★ 修复10：show_record_details / on_record_select 增加列数校验，
  避免数据结构异常时 IndexError。
★ 修复22（第 3 批）：on_data_loaded 中 current_data 改为 list() 副本，
  避免与 original_data / 局部 all_data 共享引用。
"""

import tkinter as tk
from tkinter import messagebox, ttk, filedialog
import pandas as pd
import os
import sys
import time
import json
import shutil
import logging
import traceback
import concurrent.futures
from collections import OrderedDict
from datetime import datetime as dt

from config import StyleConfig, get_app_path, get_data_dir, get_resource_path
from ledger_base import LedgerBaseMixin
from utils import (ErrorHandler, IconManager, ProgressBar, AsyncTask, DataCache)
from widgets import *  # noqa: F401,F403

logger = logging.getLogger(__name__)


class LedgerRecordsMixin(LedgerBaseMixin):
    """账本记录管理功能 Mixin"""

    # ==================== 界面创建 ====================

    def create_ledger_management_tab(self):
        page = ModernFrame(self.notebook, bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(page, text="账本管理", icon="ledger")

        outer = tk.Frame(page, bg=StyleConfig.BACKGROUND_COLOR)
        outer.pack(fill='both', expand=True, padx=16, pady=(0, 16))
        outer.grid_columnconfigure(0, minsize=424, weight=0)
        outer.grid_columnconfigure(1, minsize=520, weight=1)
        outer.grid_rowconfigure(0, weight=1)

        left_col = tk.Frame(outer, bg=StyleConfig.BACKGROUND_COLOR, width=424)
        left_col.grid(row=0, column=0, sticky='nsew', padx=(0, 12))
        left_col.grid_propagate(False)

        right_col = tk.Frame(outer, bg=StyleConfig.BACKGROUND_COLOR)
        right_col.grid(row=0, column=1, sticky='nsew')

        self.form_card = CardFrame(
            left_col, title="新增记录",
            subtitle="带 * 为必填项，保存后可继续录入",
            icon="plus", accent=StyleConfig.COLORS['primary'])
        self.form_card.pack(fill='both', expand=True)

        self.list_card = CardFrame(
            right_col,
            title="记录列表" + ("（全部用户）" if self.is_admin else ""),
            subtitle="点击行可回填到左侧编辑，双击查看详情",
            icon="list", accent=StyleConfig.COLORS['info'])
        self.list_card.pack(fill='both', expand=True)

        self.create_form_section(self.form_card)
        self.create_list_section(self.list_card)

    # ---------- 表单小工具 ----------

    def _field(self, parent, label, required=False):
        """创建「上方标签 + 下方控件」的表单单元"""
        box = tk.Frame(parent, bg=StyleConfig.CARD_BACKGROUND)
        head = tk.Frame(box, bg=StyleConfig.CARD_BACKGROUND)
        head.pack(anchor='w', pady=(0, 3))
        tk.Label(head, text=label,
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_SECONDARY, anchor='w'
                 ).pack(side='left')
        if required:
            tk.Label(head, text="*",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.DANGER_COLOR).pack(side='left',
                                                       padx=(2, 0))

        body = tk.Frame(box, bg=StyleConfig.CARD_BACKGROUND)
        body.pack(fill='x', expand=True)
        return box, body

    def create_form_section(self, parent):
        # 删除操作放在卡片头部，底部只留主流程按钮，避免小窗口下被裁
        if self.is_admin and getattr(parent, 'actions', None) is not None:
            self.delete_button = ModernButton(
                parent.actions, text="删除所选", command=self.delete_record,
                variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
                fg=StyleConfig.COLORS['danger'],
                font=(StyleConfig.FONT_FAMILY, 9), padx=8, pady=3,
                state=tk.DISABLED)
            self.delete_button.pack(side='right')

        # 按钮区先占住卡片底部，表单再填充剩余空间
        buttons = tk.Frame(parent.content_frame,
                           bg=StyleConfig.CARD_BACKGROUND)
        buttons.pack(side='bottom', fill='x', pady=(10, 0))

        form = tk.Frame(parent.content_frame,
                        bg=StyleConfig.CARD_BACKGROUND)
        form.pack(fill='both', expand=True)

        form.grid_columnconfigure(0, weight=1, uniform="field")
        form.grid_columnconfigure(1, weight=1, uniform="field")

        row = 0

        # ---- 记账用户（管理员） ----
        if self.is_admin:
            box, body = self._field(form, "记账用户", required=True)
            box.grid(row=row, column=0, columnspan=2, sticky='ew',
                     pady=(0, 8))
            self.user_var = tk.StringVar()
            self.user_combo = ModernCombobox(
                body, textvariable=self.user_var)
            self.user_combo['values'] = list(self.ledger_data_files.keys())
            if self.username in self.ledger_data_files:
                self.user_var.set(self.username)
            elif self.ledger_data_files:
                self.user_var.set(list(self.ledger_data_files.keys())[0])
            self.user_combo.pack(fill='x')
            self.user_combo.bind('<<ComboboxSelected>>', self.on_user_change)
            row += 1

        self.form_widgets = {}

        # ---- 类型 / 金额 ----
        box, body = self._field(form, "类型", required=True)
        box.grid(row=row, column=0, sticky='ew', padx=(0, 6), pady=(0, 8))
        self.type_combo = ModernCombobox(
            body, values=["收入", "支出", "债务", "还款"])
        self.type_combo.pack(fill='x')
        self.form_widgets["type_combo"] = self.type_combo

        box, body = self._field(form, "金额（元）", required=True)
        box.grid(row=row, column=1, sticky='ew', padx=(6, 0), pady=(0, 8))
        self.amount_entry = ModernEntry(body, width=16,
                                        font=(StyleConfig.FONT_FAMILY, 11))
        vcmd = (self.parent.register(self._validate_amount_input), '%P')
        self.amount_entry.config(validate='key', validatecommand=vcmd)
        self.amount_entry.bind('<<Paste>>',
                               lambda e: self.parent.after(
                                   1, self._sanitize_amount))
        self.amount_entry.bind('<FocusOut>',
                               lambda e: self._sanitize_amount())
        self.amount_entry.pack(fill='x', ipady=3)
        self.form_widgets["amount_entry"] = self.amount_entry

        row += 1

        # ---- 分类 / 日期 ----
        box, body = self._field(form, "分类", required=True)
        box.grid(row=row, column=0, sticky='ew', padx=(0, 6), pady=(0, 8))
        self.category_combo = ModernCombobox(body, values=[
            "🍽️ 餐食", "🚗 交通", "🛍️ 购物", "🎮 娱乐", "🏥 医疗",
            "📚 教育", "🏠 住房", "📱 通讯", "🎁 人情", "💰 工资",
            "🎯 奖金", "📈 投资", "🍶饮料", "其他", "👅早餐",
            "🐊水", "😋小吃", "🥬菜", "💵生活费", "🍟零食",
            "💳 信用卡", "🏦 贷款", "👥 借款", "📝 欠款", "🔁 转账"])
        self.category_combo.pack(fill='x')
        self.form_widgets["category_combo"] = self.category_combo

        box, body = self._field(form, "日期", required=True)
        box.grid(row=row, column=1, sticky='ew', padx=(6, 0), pady=(0, 8))
        self.date_entry = ModernEntry(body, width=16)
        self.date_entry.insert(0, dt.now().strftime(StyleConfig.DATE_FORMAT))
        self.date_entry.bind('<KeyRelease>', self.on_date_input)
        self.date_entry.bind('<FocusOut>', self.validate_date_format)
        self.date_entry.pack(fill='x', ipady=3)
        self.form_widgets["date_entry"] = self.date_entry

        row += 1

        # ---- 支付方式 / 时间 ----
        box, body = self._field(form, "支付方式")
        box.grid(row=row, column=0, sticky='ew', padx=(0, 6), pady=(0, 8))
        self.payment_combo = ModernCombobox(body, values=[
            "💵 现金", "💳 银行卡", "🔵 支付宝", "🟢 微信",
            "💳 信用卡", "数字人民币", "其他", "转账"])
        self.payment_combo.pack(fill='x')
        self.form_widgets["payment_combo"] = self.payment_combo

        box, body = self._field(form, "时间（可选）")
        box.grid(row=row, column=1, sticky='ew', padx=(6, 0), pady=(0, 8))
        self.time_entry = ModernEntry(body, width=16)
        self.time_entry.bind('<FocusOut>', self.validate_time_format)
        self.time_entry.pack(fill='x', ipady=3)
        self.form_widgets["time_entry"] = self.time_entry

        row += 1

        # ---- 标签 ----
        box, body = self._field(form, "标签（可选）")
        box.grid(row=row, column=0, columnspan=2, sticky='ew', pady=(0, 8))
        self.tags_entry = ModernEntry(body, width=24)
        self.tags_entry.pack(fill='x', ipady=3)
        self.form_widgets["tags_entry"] = self.tags_entry

        row += 1

        # ---- 照片（单行：说明 + 文件名 + 选择/清除） ----
        photo_row = tk.Frame(form, bg=StyleConfig.CARD_BACKGROUND)
        photo_row.grid(row=row, column=0, columnspan=2, sticky='ew',
                       pady=(0, 8))

        self.photo_path = tk.StringVar(value="")
        self.photo_label = tk.Label(
            photo_row, text="照片凭证：未选择",
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_TERTIARY, anchor='w')
        self.photo_label.pack(side='left', fill='x', expand=True)

        ModernButton(photo_row, text="选择", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.COLORS['primary'],
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=3,
                     command=self.select_photo
                     ).pack(side='left', padx=(0, 4))
        ModernButton(photo_row, text="清除", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_TERTIARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=8, pady=3,
                     command=self.clear_photo
                     ).pack(side='left')

        row += 1

        # ---- 操作按钮 ----
        buttons_frame = buttons
        for col in range(2):
            buttons_frame.grid_columnconfigure(col, weight=1)

        self.add_button = ModernButton(
            buttons_frame, text="添加记录", command=self.add_record,
            bg=StyleConfig.COLORS['primary'], fg='white',
            font=(StyleConfig.FONT_FAMILY, 10, "bold"), pady=8)
        self.add_button.grid(row=0, column=0, columnspan=2,
                             sticky='ew', pady=(0, 8))

        self.update_button = ModernButton(
            buttons_frame, text="更新记录", command=self.update_record,
            variant='soft', bg=StyleConfig.COLORS['primary'],
            font=(StyleConfig.FONT_FAMILY, 9), pady=6,
            state=tk.DISABLED)
        self.update_button.grid(row=1, column=0, sticky='ew', padx=(0, 5))

        self.clear_button = ModernButton(
            buttons_frame, text="清空表单", command=self.clear_form,
            variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_SECONDARY,
            font=(StyleConfig.FONT_FAMILY, 9), pady=6)
        self.clear_button.grid(row=1, column=1, sticky='ew', padx=(5, 0))

        # 默认值：让表单一打开就是可用状态，而不是一排空白
        try:
            self.type_combo.set("支出")
            self.category_combo.set("🍽️ 餐食")
            self.payment_combo.set("🟢 微信")
        except Exception as e:
            logger.debug(f"设置表单默认值失败: {e}")

    # ==================== 金额输入防呆 ====================

    def _validate_amount_input(self, value):
        if value == '':
            return True
        if not all(c.isdigit() or c == '.' for c in value):
            return False
        if value.count('.') > 1:
            return False
        if value == '.' or value.startswith('.'):
            return False
        if '.' in value:
            int_part, dec_part = value.split('.', 1)
            if len(int_part) > 7 or len(dec_part) > 2:
                return False
        else:
            if len(value) > 7:
                return False
        if len(value) > 1 and value[0] == '0' and '.' not in value:
            return False
        return True

    def _sanitize_amount(self):
        try:
            if not hasattr(self, 'amount_entry') or not self.amount_entry:
                return
            value = self.amount_entry.get()
            if not value:
                return
            cleaned = ''.join(c for c in value if c.isdigit() or c == '.')
            if cleaned.count('.') > 1:
                parts = cleaned.split('.')
                cleaned = parts[0] + '.' + ''.join(parts[1:])
            if '.' in cleaned:
                int_part, dec_part = cleaned.split('.', 1)
                cleaned = int_part[:7] + '.' + dec_part[:2]
            else:
                cleaned = cleaned[:7]
            if cleaned != value:
                self.amount_entry.delete(0, tk.END)
                self.amount_entry.insert(0, cleaned)
        except Exception as e:
            logger.debug(f"金额清理失败: {e}")

    # ==================== 列表区域 ====================

    def create_list_section(self, parent):
        wrap = tk.Frame(parent.content_frame, bg=StyleConfig.CARD_BACKGROUND)
        wrap.pack(fill='both', expand=True)

        # ==================== 工具栏：搜索 ====================
        toolbar = tk.Frame(wrap, bg=StyleConfig.CARD_BACKGROUND)
        toolbar.pack(fill='x')

        search_box = tk.Frame(toolbar, bg=StyleConfig.CARD_BACKGROUND)
        search_box.pack(side='left', fill='x', expand=True, padx=(0, 8))

        self.search_entry = ModernEntry(
            search_box, font=(StyleConfig.FONT_FAMILY, 10))
        self.search_entry.pack(fill='x', ipady=4)
        self.search_entry.insert(0, self.search_term)
        self._search_after_id = None
        self.search_entry.bind('<KeyRelease>', self._on_search_key_release)
        self.search_entry.bind('<Return>', lambda e: self.search_records())

        ModernButton(toolbar, text="搜索", variant='soft',
                     bg=StyleConfig.COLORS['primary'],
                     font=(StyleConfig.FONT_FAMILY, 9), padx=14, pady=5,
                     command=self.search_records
                     ).pack(side='left', padx=(0, 6))

        ModernButton(toolbar, text="高级", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5,
                     command=self.open_advanced_search
                     ).pack(side='left', padx=(0, 4))

        ModernButton(toolbar, text="清空", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_TERTIARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=5,
                     command=self.clear_search).pack(side='left')

        # ==================== 工具栏：排序 / 每页 ====================
        controls = tk.Frame(wrap, bg=StyleConfig.CARD_BACKGROUND)
        controls.pack(fill='x', pady=(10, 8))

        if self.sort_by == "添加时间":
            self.sort_by = "创建时间"
        self.sort_var = tk.StringVar(value=self.sort_by)
        sort_combo = ModernCombobox(
            controls, textvariable=self.sort_var,
            values=["记录ID", "日期", "金额", "类型", "分类", "创建时间"],
            width=9)
        sort_combo.pack(side='left', padx=(0, 6))
        sort_combo.bind('<<ComboboxSelected>>', self.sort_records)

        self.sort_order_var = tk.StringVar(value=self.sort_order)
        order_combo = ModernCombobox(controls,
                                     textvariable=self.sort_order_var,
                                     values=["升序", "降序"], width=6)
        order_combo.pack(side='left', padx=(0, 10))
        order_combo.bind('<<ComboboxSelected>>', self.sort_records)

        tk.Label(controls, text="每页",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 4))

        self.page_size_var = tk.StringVar(value=str(self.records_per_page))
        page_size_combo = ModernCombobox(controls,
                                         textvariable=self.page_size_var,
                                         values=["10", "20", "50", "100"],
                                         width=4)
        page_size_combo.pack(side='left')
        page_size_combo.bind('<<ComboboxSelected>>', self.change_page_size)

        # 当前页信息（右侧）
        self.pagination_label = tk.Label(
            controls, text="第 1 / 1 页 · 0 条记录",
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_TERTIARY)
        self.pagination_label.pack(side='right')

        # ==================== 表格 ====================
        # 底部操作栏先占住卡片底部，表格再填充剩余空间，避免窗口偏矮时被裁
        batch = tk.Frame(wrap, bg=StyleConfig.CARD_BACKGROUND)
        batch.pack(side='bottom', fill='x', pady=(10, 0))

        table_wrap = tk.Frame(wrap, bg=StyleConfig.CARD_BACKGROUND)
        table_wrap.pack(fill='both', expand=True)
        self._table_wrap = table_wrap

        import ui_theme
        style = ttk.Style()
        ui_theme.configure_treeview(
            style, "Custom.Treeview",
            header_bg=StyleConfig.COLORS.get('light', '#f8fafc'),
            header_fg=StyleConfig.COLORS.get('text_secondary', '#475569'),
            row_height=36)

        if self.is_admin:
            columns = ("记录ID", "类型", "金额", "分类", "日期",
                       "支付方式", "时间", "所属用户", "创建时间")
        else:
            columns = ("记录ID", "类型", "金额", "分类", "日期",
                       "支付方式", "时间", "创建时间")

        self.record_tree = ttk.Treeview(table_wrap, columns=columns,
                                        show="headings", height=8,
                                        style="Custom.Treeview")

        column_widths = {
            "记录ID": 56, "类型": 62, "金额": 92, "分类": 108,
            "日期": 96, "支付方式": 86, "时间": 64,
            "创建时间": 132, "所属用户": 88,
        }
        column_weights = {
            "记录ID": 5, "类型": 7, "金额": 12, "分类": 14, "日期": 12,
            "支付方式": 11, "时间": 7, "创建时间": 13, "所属用户": 11,
        }

        for col in columns:
            self.record_tree.heading(col, text=col,
                                     anchor='w' if col == "分类" else 'center')
            self.record_tree.column(col, width=column_widths.get(col, 90),
                                    anchor='e' if col == "金额" else 'center',
                                    minwidth=40,
                                    stretch=True)

        # 时间 / 记录ID / 创建时间默认折叠：窄列宽下优先保证关键字段可读
        visible = [c for c in columns
                   if c not in ("记录ID", "时间", "创建时间")]
        self.record_tree.configure(displaycolumns=visible)

        def _fit_columns(event=None):
            try:
                total = self.record_tree.winfo_width()
                if total <= 1:
                    return
                available = max(total - 4, 320)
                weight_sum = sum(column_weights.get(c, 8) for c in visible)
                used = 0
                for i, col in enumerate(visible):
                    if i == len(visible) - 1:
                        width = max(available - used, 40)
                    else:
                        width = max(
                            int(available * column_weights.get(col, 8)
                                / weight_sum), 40)
                        used += width
                    if int(self.record_tree.column(col, "width")) != width:
                        self.record_tree.column(col, width=width)
            except Exception as e:
                logger.debug(f"列宽自适应失败: {e}")

        self.record_tree.bind("<Configure>", _fit_columns, add="+")

        # 按可用高度估算行数：让控件请求高度贴合可用空间，
        # 小窗口时表格内部滚动而不是把底部工具栏挤出卡片
        ROW_H, HEAD_H = 38, 44

        def _fit_rows(event=None):
            try:
                h = table_wrap.winfo_height()
                if h <= 1:
                    return
                rows = max(4, int((h - HEAD_H - 2) // ROW_H))
                if int(self.record_tree.cget('height')) != rows:
                    self.record_tree.configure(height=rows)
            except Exception as e:
                logger.debug(f"行数自适应失败: {e}")

        table_wrap.bind("<Configure>", _fit_rows, add="+")

        scrollbar = ttk.Scrollbar(table_wrap, orient="vertical",
                                  command=self.record_tree.yview)
        scrollbar.pack(side='right', fill='y')
        self.record_tree.configure(yscrollcommand=scrollbar.set)
        self.record_tree.pack(fill='both', expand=True)

        # 空状态提示（覆盖在表格上，有数据时隐藏）
        self._empty_hint = tk.Frame(table_wrap, bg=StyleConfig.CARD_BACKGROUND)
        Icon(self._empty_hint, name="list", size=30,
             color=StyleConfig.TEXT_TERTIARY,
             bg=StyleConfig.CARD_BACKGROUND).pack(pady=(16, 6))
        tk.Label(self._empty_hint, text="还没有记录",
                 font=(StyleConfig.FONT_FAMILY, 10, "bold"),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_SECONDARY).pack()
        tk.Label(self._empty_hint, text="在左侧填写第一笔收支试试",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.CARD_BACKGROUND,
                 fg=StyleConfig.TEXT_TERTIARY).pack(pady=(3, 0))

        # ---------- 斑马纹 & 悬停高亮 ----------
        self.record_tree.tag_configure("income", background="#f2fbf7")
        self.record_tree.tag_configure("expense", background="#ffffff")
        self.record_tree.tag_configure("debt", background="#fff5f6")
        self.record_tree.tag_configure("odd_row", background="#ffffff")
        self.record_tree.tag_configure("even_row", background="#fafbfd")
        self.record_tree.tag_configure("hover", background="#f4f6ff")

        self._hovered_row = None

        def _on_row_motion(event):
            try:
                item = self.record_tree.identify_row(event.y)
                if item == self._hovered_row:
                    return
                prev = self._hovered_row
                self._hovered_row = item
                if prev:
                    self._restore_row_style(prev)
                if item:
                    self.record_tree.item(item, tags=("hover",))
            except Exception as e:
                logger.debug(f"行悬停处理失败: {e}")

        self.record_tree.bind("<Motion>", _on_row_motion, add="+")
        self.record_tree.bind(
            "<Leave>",
            lambda e: (self._restore_row_style(self._hovered_row)
                       if self._hovered_row else None),
            add="+")

        # ==================== 底部批量操作 + 分页 ====================
        # （batch 已在上方按 side='bottom' 占位，这里只填充内容）
        ModernButton(batch, text="批量删除", variant='soft',
                     bg=StyleConfig.COLORS['danger'],
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5,
                     command=self.batch_delete_records
                     ).pack(side='left', padx=(0, 6))

        ModernButton(batch, text="批量导出", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5,
                     command=self.batch_export_records
                     ).pack(side='left', padx=(0, 6))

        ModernButton(batch, text="全选", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=5,
                     command=self.select_all_records
                     ).pack(side='left', padx=(0, 4))

        ModernButton(batch, text="取消全选", variant='ghost',
                     bg=StyleConfig.CARD_BACKGROUND,
                     fg=StyleConfig.TEXT_TERTIARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=10, pady=5,
                     command=self.deselect_all_records).pack(side='left')

        pager = tk.Frame(batch, bg=StyleConfig.CARD_BACKGROUND)
        pager.pack(side='right')

        # 从右往左打包：» › [页码] ‹ «
        self.last_page_btn = ModernButton(
            pager, text="»", command=self.go_to_last_page,
            variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_TERTIARY,
            font=(StyleConfig.FONT_FAMILY, 12, "bold"), padx=6, pady=2)
        self.last_page_btn.pack(side='right', padx=(4, 0))

        self.next_page_btn = ModernButton(
            pager, text="›", command=self.go_to_next_page,
            variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_SECONDARY,
            font=(StyleConfig.FONT_FAMILY, 11, "bold"), padx=8, pady=2)
        self.next_page_btn.pack(side='right', padx=(2, 0))

        self.page_entry = ModernEntry(pager, width=4,
                                      font=(StyleConfig.FONT_FAMILY, 9),
                                      justify='center')
        self.page_entry.pack(side='right', padx=2, ipady=2)
        self.page_entry.bind('<Return>', self.go_to_specific_page)

        self.prev_page_btn = ModernButton(
            pager, text="‹", command=self.go_to_previous_page,
            variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_SECONDARY,
            font=(StyleConfig.FONT_FAMILY, 11, "bold"), padx=8, pady=2)
        self.prev_page_btn.pack(side='right', padx=(0, 2))

        self.first_page_btn = ModernButton(
            pager, text="«", command=self.go_to_first_page,
            variant='ghost', bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_TERTIARY,
            font=(StyleConfig.FONT_FAMILY, 12, "bold"), padx=6, pady=2)
        self.first_page_btn.pack(side='right')

        self.record_tree.bind('<<TreeviewSelect>>', self.on_record_select)
        self.record_tree.bind('<Double-1>', self.show_record_details)

        self.create_record_context_menu()

    def _restore_row_style(self, item):
        """根据记录类型 + 索引恢复某行原始 tag（斑马纹 + 语义色）"""
        try:
            if not item or not self.record_tree.exists(item):
                return
            values = self.record_tree.item(item, "values")
            if not values or len(values) < 2:
                return
            rtype = values[1]
            idx = self.record_tree.index(item)
            self.record_tree.item(item, tags=self._row_tags(rtype, idx))
        except Exception as e:
            logger.debug(f"恢复行样式失败: {e}")

    def create_record_context_menu(self):
        self.record_context_menu = tk.Menu(self.record_tree, tearoff=0)
        self.record_context_menu.add_command(
            label="✏️ 编辑记录",
            command=self.edit_selected_record_from_menu)
        self.record_context_menu.add_command(
            label="🗑️ 删除记录",
            command=self.delete_selected_record_from_menu)
        self.record_context_menu.add_separator()
        self.record_context_menu.add_command(
            label="📋 复制记录", command=self.copy_selected_record)
        self.record_context_menu.add_separator()
        self.record_context_menu.add_command(
            label="✅ 全选", command=self.select_all_records)
        self.record_context_menu.add_command(
            label="❌ 取消全选", command=self.deselect_all_records)
        self.record_tree.bind("<Button-3>", self.show_record_context_menu)

    def show_record_context_menu(self, event):
        try:
            item = self.record_tree.identify_row(event.y)
            if item:
                self.record_tree.selection_set(item)
            self.record_context_menu.post(event.x_root, event.y_root)
        except Exception as e:
            logger.error(f"显示右键菜单失败: {e}")

    def edit_selected_record_from_menu(self):
        selected = self.record_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择一条记录",
                                   parent=self.parent)
            return
        values = self.record_tree.item(selected[0])["values"]
        if not values or not str(values[0]).strip().isdigit():
            messagebox.showwarning("警告", "请选择有效的记录",
                                   parent=self.parent)
            return
        self.edit_record_by_id(values[0], values[4], self.parent)

    def delete_selected_record_from_menu(self):
        selected = self.record_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择一条记录",
                                   parent=self.parent)
            return
        values = self.record_tree.item(selected[0])["values"]
        if not values or not str(values[0]).strip().isdigit():
            messagebox.showwarning("警告", "请选择有效的记录",
                                   parent=self.parent)
            return
        self.delete_record_by_id(values[0], values[4], self.parent)

    def copy_selected_record(self):
        selected = self.record_tree.selection()
        if not selected:
            messagebox.showwarning("警告", "请先选择一条记录",
                                   parent=self.parent)
            return
        values = self.record_tree.item(selected[0])["values"]
        copy_text = "\t".join([str(v) for v in values])
        self.parent.clipboard_clear()
        self.parent.clipboard_append(copy_text)
        messagebox.showinfo("成功", "记录已复制到剪贴板", parent=self.parent)

    # ==================== 任务互斥辅助 ====================

    def _is_task_running(self):
        return (hasattr(self, 'current_task') and self.current_task
                and self.current_task.is_running())

    def _guard_concurrent(self):
        if self._is_task_running():
            messagebox.showwarning(
                "请稍候",
                "上一次操作仍在进行中，请稍候再试...",
                parent=self.parent)
            return False
        return True

    # ==================== 增删改查 ====================

    def add_record(self):
        try:
            if not self._guard_concurrent():
                return

            if (hasattr(self, 'add_button') and self.add_button
                    and str(self.add_button['state']) == 'disabled'):
                return

            record_type = self.type_combo.get().strip()
            amount_str = self.amount_entry.get().strip()
            category = self.category_combo.get().strip()
            date = self.date_entry.get().strip()
            time_str = self.time_entry.get().strip()
            payment = self.payment_combo.get().strip()
            tags = self.tags_entry.get().strip()
            account_text = ""
            if hasattr(self, 'account_combo') and self.account_combo:
                try:
                    account_text = self.account_combo.get().strip()
                except Exception:
                    account_text = ""

            if not all([record_type, amount_str, category, date]):
                messagebox.showerror("错误", "请填写类型、金额、分类和日期",
                                     parent=self.parent)
                return

            try:
                amount = float(amount_str)
                if amount <= 0 or amount > 9999999:
                    messagebox.showerror("错误", "金额必须在0-9999999之间",
                                         parent=self.parent)
                    return
            except ValueError:
                messagebox.showerror("错误", "金额必须是有效数字",
                                     parent=self.parent)
                return

            try:
                parsed_date = dt.strptime(date, StyleConfig.DATE_FORMAT)
                if parsed_date > dt.now():
                    messagebox.showerror("错误", "日期不能是未来日期",
                                         parent=self.parent)
                    return
                if parsed_date.year < 2000:
                    messagebox.showerror("错误", "日期不能早于 2000 年",
                                         parent=self.parent)
                    return
            except ValueError:
                fixed_date = self.fix_date_format(date)
                if fixed_date:
                    try:
                        parsed = dt.strptime(fixed_date,
                                             StyleConfig.DATE_FORMAT)
                        if parsed > dt.now():
                            messagebox.showerror("错误", "日期不能是未来日期",
                                                 parent=self.parent)
                            return
                        if parsed.year < 2000:
                            messagebox.showerror("错误", "日期不能早于 2000 年",
                                                 parent=self.parent)
                            return
                    except ValueError:
                        logger.debug("日期二次校验失败")
                    date = fixed_date
                    self.date_entry.delete(0, tk.END)
                    self.date_entry.insert(0, date)
                else:
                    messagebox.showerror(
                        "错误",
                        "日期格式不正确，请使用 YYYY-MM-DD 格式",
                        parent=self.parent)
                    return

            if self.is_admin:
                selected_user = (self.user_var.get()
                                 if hasattr(self, 'user_var') else None)
                if not selected_user:
                    messagebox.showerror("错误", "请先选择用户",
                                         parent=self.parent)
                    return
                data_file = self.ledger_data_files[selected_user]
                current_username = selected_user
            else:
                data_file = self.ledger_data_file
                current_username = self.username

            if hasattr(self, 'status_label') and self.status_label:
                try:
                    self.status_label.destroy()
                except Exception as e:
                    logger.debug(f"销毁状态标签失败: {e}")
                self.status_label = None

            self._show_status("正在处理添加记录请求...")

            if hasattr(self, 'add_button') and self.add_button:
                self.add_button.config(state=tk.DISABLED)

            account_id = self._parse_account_id(account_text)

            def async_add_record(progress_callback=None):
                try:
                    start_time = time.time()

                    if progress_callback:
                        progress_callback(progress=10, status="验证数据...")

                    if not self._data_exists(data_file):
                        columns = ["记录ID", "类型", "金额", "分类", "日期",
                                   "支付方式", "时间", "创建时间", "用户名",
                                   "标签", "照片", "账户ID", "债务ID"]
                        df = pd.DataFrame(columns=columns)
                        self._safe_write_excel(df, data_file)
                        logger.info(f"创建新的账本数据集: {data_file}")
                    else:
                        df = self._safe_read_excel(data_file)
                        required_columns = ["记录ID", "类型", "金额", "分类",
                                            "日期", "支付方式", "时间",
                                            "创建时间", "用户名", "标签",
                                            "照片", "账户ID", "债务ID"]
                        for col in required_columns:
                            if col not in df.columns:
                                df[col] = "" if col != "金额" else 0
                        if "添加时间" in df.columns:
                            if "创建时间" not in df.columns:
                                df.rename(columns={"添加时间": "创建时间"},
                                          inplace=True)
                            else:
                                df.drop(columns=["添加时间"], inplace=True)

                    if progress_callback:
                        progress_callback(progress=30, status="生成记录ID...")

                    record_id = 1 if df.empty else int(df["记录ID"].max()) + 1
                    current_time = dt.now().strftime(
                        StyleConfig.DATETIME_FORMAT)

                    debt_id_value = ""

                    if progress_callback:
                        progress_callback(progress=50, status="创建新记录...")

                    photo_path = (self.photo_path.get()
                                  if hasattr(self, 'photo_path') else "")
                    new_record = pd.DataFrame({
                        "记录ID": [record_id],
                        "类型": [record_type],
                        "金额": [amount],
                        "分类": [category],
                        "日期": [date],
                        "支付方式": [payment],
                        "时间": [time_str],
                        "创建时间": [current_time],
                        "用户名": [current_username],
                        "标签": [tags],
                        "照片": [photo_path],
                        "账户ID": [account_id],
                        "债务ID": [debt_id_value]
                    })

                    if progress_callback:
                        progress_callback(progress=70, status="合并数据...")

                    df = pd.concat([df, new_record], ignore_index=True)

                    if progress_callback:
                        progress_callback(progress=90, status="保存数据...")

                    self._safe_write_excel(df, data_file)
                    end_time = time.time()
                    logger.info(f"记录添加完成: ID={record_id}, "
                                f"耗时 {end_time - start_time:.3f}秒")

                    if progress_callback:
                        progress_callback(progress=100, status="记录添加成功")

                    return record_id
                except Exception as e:
                    logger.error(f"添加记录失败: {str(e)}")
                    raise

            def on_record_added(result, error):
                try:
                    if hasattr(self, 'add_button') and self.add_button:
                        self.add_button.config(state=tk.NORMAL)
                    if hasattr(self, 'status_label') and self.status_label:
                        try:
                            self.status_label.destroy()
                        except Exception as e:
                            logger.debug(f"销毁状态标签失败: {e}")
                        self.status_label = None

                    if error:
                        messagebox.showerror("错误",
                                             f"添加记录失败: {str(error)}",
                                             parent=self.parent)
                        return

                    messagebox.showinfo("成功", "记录添加成功！",
                                        parent=self.parent)
                    self.clear_form()
                    self.load_ledger_data()
                    if hasattr(self, 'update_statistics'):
                        self.update_statistics()
                    if hasattr(self, 'update_calendar'):
                        self.update_calendar()
                    self._refresh_related_views()
                except Exception as e:
                    logger.error(f"处理添加记录结果时出错: {str(e)}")
                    messagebox.showerror("错误",
                                         f"处理添加结果时出错: {str(e)}",
                                         parent=self.parent)

            self.current_task = AsyncTask(
                parent=self.parent,
                task_func=async_add_record,
                callback=on_record_added,
                progress_callback=lambda p, s: self.status_var.set(s)
            ).start()

        except Exception as e:
            if hasattr(self, 'add_button') and self.add_button:
                self.add_button.config(state=tk.NORMAL)
            if hasattr(self, 'status_label') and self.status_label:
                try:
                    self.status_label.destroy()
                except Exception as ex:
                    logger.debug(f"销毁状态标签失败: {ex}")
                self.status_label = None
            logger.error(f"添加记录失败: {str(e)}")
            messagebox.showerror("错误", f"添加记录失败: {str(e)}",
                                 parent=self.parent)

    def update_record(self):
        try:
            if not self._guard_concurrent():
                return

            if not self.selected_record_id:
                messagebox.showwarning("警告", "请先选择要更新的记录",
                                       parent=self.parent)
                return

            record_type = self.type_combo.get().strip()
            amount_str = self.amount_entry.get().strip()
            category = self.category_combo.get().strip()
            date = self.date_entry.get().strip()
            time_str = self.time_entry.get().strip()
            payment = self.payment_combo.get().strip()
            tags = self.tags_entry.get().strip()
            account_text = ""
            if hasattr(self, 'account_combo') and self.account_combo:
                try:
                    account_text = self.account_combo.get().strip()
                except Exception:
                    account_text = ""

            if not record_type or not amount_str or not category or not date:
                messagebox.showerror("错误", "请填写类型、金额、分类和日期",
                                     parent=self.parent)
                return

            try:
                amount = float(amount_str)
                if amount <= 0:
                    messagebox.showerror("错误", "金额必须大于0",
                                         parent=self.parent)
                    return
            except ValueError:
                messagebox.showerror("错误", "金额必须是数字",
                                     parent=self.parent)
                return

            try:
                parsed_date = dt.strptime(date, StyleConfig.DATE_FORMAT)
                if parsed_date > dt.now():
                    messagebox.showerror("错误", "日期不能是未来日期",
                                         parent=self.parent)
                    return
            except ValueError:
                messagebox.showerror(
                    "错误",
                    f"日期格式不正确，请使用 {StyleConfig.DATE_FORMAT} 格式",
                    parent=self.parent)
                return

            if self.is_admin:
                if not self.selected_record_owner:
                    messagebox.showerror("错误", "无法确定记录所属用户",
                                         parent=self.parent)
                    return
                data_file = self.ledger_data_files[self.selected_record_owner]
                target_user = self.selected_record_owner
            else:
                data_file = self.ledger_data_file
                target_user = self.username

            record_id = self.selected_record_id
            update_account = bool(account_text)

            def async_update_record():
                df = self._safe_read_excel(data_file)
                mask = df["记录ID"] == record_id
                if not mask.any():
                    raise Exception("记录不存在")

                df.loc[mask, "类型"] = record_type
                df.loc[mask, "金额"] = amount
                df.loc[mask, "分类"] = category
                df.loc[mask, "日期"] = date
                df.loc[mask, "时间"] = time_str
                df.loc[mask, "支付方式"] = payment
                if "标签" in df.columns:
                    df.loc[mask, "标签"] = tags
                if update_account and "账户ID" in df.columns:
                    df.loc[mask, "账户ID"] = self._parse_account_id(
                        account_text)
                if "债务ID" in df.columns:
                    df.loc[mask, "债务ID"] = ""

                self._safe_write_excel(df, data_file)
                return True

            def on_record_updated(result, error):
                if error:
                    messagebox.showerror("错误",
                                         f"更新记录失败: {str(error)}",
                                         parent=self.parent)
                    return

                messagebox.showinfo("成功", "记录更新成功！",
                                    parent=self.parent)
                self.clear_form()
                self.load_ledger_data()
                if hasattr(self, 'update_statistics'):
                    self.update_statistics()
                if hasattr(self, 'update_calendar'):
                    self.update_calendar()
                self._refresh_related_views()

            self.current_task = AsyncTask(
                parent=self.parent, task_func=async_update_record,
                callback=on_record_updated).start()

        except Exception as e:
            messagebox.showerror("错误", f"更新记录失败: {str(e)}",
                                 parent=self.parent)

    def delete_record(self):
        try:
            if not self._guard_concurrent():
                return

            if not self.selected_record_id:
                messagebox.showwarning("警告", "请先选择要删除的记录",
                                       parent=self.parent)
                return

            if not messagebox.askyesno("确认删除",
                                       "确定要删除这条记录吗？\n\n"
                                       "⚠️ 此操作不可撤销！",
                                       parent=self.parent, icon='warning'):
                return

            if self.is_admin:
                if not self.selected_record_owner:
                    messagebox.showerror("错误", "无法确定记录所属用户",
                                         parent=self.parent)
                    return
                data_file = self.ledger_data_files[self.selected_record_owner]
                target_owner = self.selected_record_owner
            else:
                data_file = self.ledger_data_file
                target_owner = self.username

            record_id = self.selected_record_id

            def async_delete_record():
                df = self._safe_read_excel(data_file)
                mask = df["记录ID"] == record_id
                if not mask.any():
                    raise Exception("记录不存在")
                df = df[~mask].reset_index(drop=True)
                self._safe_write_excel(df, data_file)
                return True

            def on_record_deleted(result, error):
                if error:
                    messagebox.showerror("错误",
                                         f"删除记录失败: {str(error)}",
                                         parent=self.parent)
                    return
                messagebox.showinfo("成功", "记录删除成功！",
                                    parent=self.parent)
                self.clear_form()
                self.load_ledger_data()
                if hasattr(self, 'update_statistics'):
                    self.update_statistics()
                if hasattr(self, 'update_calendar'):
                    self.update_calendar()
                self._refresh_related_views()

            self.current_task = AsyncTask(
                parent=self.parent, task_func=async_delete_record,
                callback=on_record_deleted).start()

        except Exception as e:
            messagebox.showerror("错误", f"删除记录失败: {str(e)}",
                                 parent=self.parent)

    def delete_record_by_id(self, record_id, date_str, parent_window):
        try:
            if not messagebox.askyesno("确认删除", "确定要删除这条记录吗？",
                                       parent=parent_window):
                return

            record_owner = None
            if self.is_admin:
                selected_user = (self.user_var.get()
                                 if hasattr(self, 'user_var') else None)
                if selected_user and selected_user in self.ledger_data_files:
                    record_owner = selected_user
                else:
                    for username, file_path in self.ledger_data_files.items():
                        try:
                            df = self._safe_read_excel(file_path)
                            if not df[df['记录ID'] == record_id].empty:
                                record_owner = username
                                break
                        except Exception as e:
                            logger.debug(
                                f"查找记录所属用户失败 {file_path}: {e}")
                            continue
            else:
                record_owner = self.username

            if not record_owner:
                messagebox.showerror("错误", "未找到指定的记录",
                                     parent=parent_window)
                return

            if self.is_admin:
                data_file = self.ledger_data_files[record_owner]
            else:
                data_file = self.ledger_data_file

            df = self._safe_read_excel(data_file)
            mask = df["记录ID"] == record_id
            if not mask.any():
                messagebox.showerror("错误", "记录不存在",
                                     parent=parent_window)
                return

            df = df[~mask].reset_index(drop=True)
            self._safe_write_excel(df, data_file)

            messagebox.showinfo("成功", "记录删除成功！",
                                parent=parent_window)
            parent_window.destroy()
            self._refresh_related_views()
            if date_str:
                self.on_date_double_click(date_str)

        except Exception as e:
            messagebox.showerror("错误", f"删除记录失败: {str(e)}",
                                 parent=parent_window)

    def edit_record_by_id(self, record_id, date_str, parent_window):
        try:
            record_data = None
            record_owner = None

            if self.is_admin:
                selected_user = (self.user_var.get()
                                 if hasattr(self, 'user_var') else None)
                if selected_user and selected_user in self.ledger_data_files:
                    df = self._safe_read_excel(
                        self.ledger_data_files[selected_user])
                    record_match = df[df['记录ID'] == record_id]
                    if not record_match.empty:
                        record_data = record_match.iloc[0]
                        record_owner = selected_user
                else:
                    for username, file_path in self.ledger_data_files.items():
                        try:
                            df = self._safe_read_excel(file_path)
                            record_match = df[df['记录ID'] == record_id]
                            if not record_match.empty:
                                record_data = record_match.iloc[0]
                                record_owner = username
                                break
                        except Exception as e:
                            logger.debug(
                                f"查找记录所属用户失败 {file_path}: {e}")
                            continue
            else:
                df = self._safe_read_excel(self.ledger_data_file)
                record_match = df[df['记录ID'] == record_id]
                if not record_match.empty:
                    record_data = record_match.iloc[0]
                    record_owner = self.username

            if record_data is None:
                messagebox.showerror("错误", "未找到指定的记录",
                                     parent=parent_window)
                return

            edit_window = tk.Toplevel(parent_window)
            edit_window.title(f"编辑记录 - {date_str}")
            edit_window.geometry("520x620")
            edit_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
            edit_window.resizable(False, False)
            edit_window.transient(parent_window)
            edit_window.grab_set()
            self._center_window(edit_window, 520, 620)

            card_bg = StyleConfig.CARD_BACKGROUND

            edit_head = tk.Frame(edit_window,
                                 bg=StyleConfig.BACKGROUND_COLOR)
            edit_head.pack(fill='x', padx=22, pady=(18, 12))
            tk.Label(edit_head, text="编辑记录",
                     font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w').pack(anchor='w')
            tk.Label(edit_head, text=f"记录 #{record_id} · {date_str}",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(anchor='w', pady=(3, 0))

            form_container = tk.Frame(
                edit_window, bg=card_bg,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightthickness=1)
            form_container.pack(fill='both', expand=True, padx=22,
                                pady=(0, 12))

            edit_buttons = tk.Frame(edit_window,
                                    bg=StyleConfig.BACKGROUND_COLOR)
            edit_buttons.pack(fill='x', padx=22, pady=(0, 18))

            form_content = tk.Frame(form_container, bg=card_bg)
            form_content.pack(fill='both', expand=True, padx=18, pady=16)
            form_content.columnconfigure(0, weight=1, uniform='col')
            form_content.columnconfigure(1, weight=1, uniform='col')

            def _edit_cell(row, col, label_text, span=1, last=False):
                cell = tk.Frame(form_content, bg=card_bg)
                padx = (0, 0 if span > 1 else (12 if col == 0 else 0))
                cell.grid(row=row, column=col, columnspan=span,
                          sticky='ew', padx=padx, pady=(0, 0 if last else 12))
                tk.Label(cell, text=label_text,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                         anchor='w').pack(fill='x', pady=(0, 5))
                return cell

            type_frame = _edit_cell(0, 0, "类型")
            type_combo = ModernCombobox(type_frame, width=18,
                                        values=["收入", "支出", "债务", "还款"])
            type_combo.pack(fill='x')
            type_combo.set(record_data["类型"])

            amount_frame = _edit_cell(0, 1, "金额")
            amount_entry = ModernEntry(amount_frame, bg=card_bg,
                                       font=StyleConfig.FONT_MEDIUM)
            amount_entry.pack(fill='x', ipady=4)
            try:
                amount_entry.insert(0, f"{float(record_data['金额']):.2f}")
            except (TypeError, ValueError):
                amount_entry.insert(0, str(record_data["金额"]))
            vcmd_edit = (edit_window.register(self._validate_amount_input),
                         '%P')
            amount_entry.config(validate='key', validatecommand=vcmd_edit)

            category_frame = _edit_cell(1, 0, "分类")
            category_combo = ModernCombobox(
                category_frame, width=18,
                values=["🍽️ 餐食", "🚗 交通", "🛍️ 购物", "🎮 娱乐",
                        "🏥 医疗", "📚 教育", "🏠 住房", "📱 通讯",
                        "🎁 人情", "💰 工资", "🎯 奖金", "📈 投资",
                        "饮料", "其他", "👅早餐", "🐊水", "😋小吃",
                        "💵生活费", "🍟零食", "🥬菜", "水电费",
                        "🔁 转账"])
            category_combo.pack(fill='x')
            category_combo.set(record_data["分类"])

            date_frame = _edit_cell(1, 1, "日期")
            date_entry = ModernEntry(date_frame, bg=card_bg,
                                     font=StyleConfig.FONT_MEDIUM)
            date_entry.pack(fill='x', ipady=4)
            existing_date = self._format_date_scalar(
                record_data.get("日期", ""))
            date_entry.insert(0, existing_date if existing_date else
                              dt.now().strftime(StyleConfig.DATE_FORMAT))

            payment_frame = _edit_cell(2, 0, "支付方式")
            payment_combo = ModernCombobox(
                payment_frame, width=16,
                values=["💵 现金", "💳 银行卡", "🔵 支付宝", "🟢 微信",
                        "💳 信用卡", "👛数字人民币", "其他", "转账"])
            payment_combo.pack(fill='x')
            payment_combo.set(record_data["支付方式"])

            time_frame = _edit_cell(2, 1, "时间")
            time_entry = ModernEntry(time_frame, bg=card_bg,
                                     font=StyleConfig.FONT_MEDIUM)
            time_entry.pack(fill='x', ipady=4)
            if ('时间' in record_data.index
                    and pd.notna(record_data.get('时间'))):
                time_entry.insert(0, str(record_data['时间']))

            tags_frame = _edit_cell(3, 0, "标签", span=2)
            tags_entry = ModernEntry(tags_frame, bg=card_bg,
                                     font=StyleConfig.FONT_MEDIUM)
            tags_entry.pack(fill='x', ipady=4)
            if ('标签' in record_data.index
                    and pd.notna(record_data.get('标签'))):
                tags_entry.insert(0, str(record_data['标签']))

            photo_frame = _edit_cell(4, 0, "照片", span=2)

            photo_row = tk.Frame(photo_frame, bg=card_bg)
            photo_row.pack(fill='x')

            photo_path = tk.StringVar()
            photo_label = tk.Label(photo_row, text="未选择照片",
                                   font=(StyleConfig.FONT_FAMILY, 9),
                                   bg=card_bg,
                                   fg=StyleConfig.TEXT_TERTIARY,
                                   anchor='w')
            photo_label.pack(side=tk.LEFT, fill='x', expand=True)

            def select_edit_photo():
                file_path = filedialog.askopenfilename(
                    title="选择照片",
                    filetypes=[("图片文件",
                                "*.jpg *.jpeg *.png *.bmp *.gif *.webp"),
                               ("所有文件", "*.*")])
                if file_path:
                    try:
                        photos_dir = getattr(self, 'photos_dir', None)
                        if photos_dir and os.path.exists(photos_dir):
                            now = dt.now()
                            date_folder = os.path.join(
                                photos_dir, f"{now.year}",
                                f"{now.month:02d}", f"{now.day:02d}")
                            os.makedirs(date_folder, exist_ok=True)
                            timestamp = int(time.time() * 1000)
                            file_ext = os.path.splitext(file_path)[1]
                            new_file_name = f"photo_{timestamp}{file_ext}"
                            new_file_path = os.path.join(date_folder,
                                                         new_file_name)
                            shutil.copy2(file_path, new_file_path)
                            photo_path.set(new_file_path)
                            file_name = new_file_name
                        else:
                            photo_path.set(file_path)
                            file_name = os.path.basename(file_path)
                        photo_label.config(
                            text=file_name, fg=StyleConfig.SUCCESS_COLOR)
                    except Exception as e:
                        messagebox.showerror("错误",
                                             f"保存照片失败: {str(e)}",
                                             parent=edit_window)

            def clear_edit_photo():
                photo_path.set("")
                photo_label.config(text="未选择照片",
                                   fg=StyleConfig.TEXT_TERTIARY)

            ModernButton(photo_row, text="清除",
                         command=clear_edit_photo,
                         variant='ghost', bg=card_bg,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=10, pady=3).pack(side='right')

            ModernButton(photo_row, text="选择照片",
                         command=select_edit_photo,
                         variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=12, pady=3).pack(side='right', padx=(0, 6))

            if ('照片' in record_data.index
                    and pd.notna(record_data.get('照片'))
                    and record_data['照片']):
                photo_path.set(str(record_data['照片']))
                photo_label.config(
                    text=os.path.basename(str(record_data['照片'])),
                    fg=StyleConfig.SUCCESS_COLOR)

            button_frame = edit_buttons

            def save_changes():
                try:
                    r_type = type_combo.get().strip()
                    amount_str = amount_entry.get().strip()
                    category = category_combo.get().strip()
                    payment = payment_combo.get().strip()
                    time_str = time_entry.get().strip()
                    tags = tags_entry.get().strip()
                    new_date = date_entry.get().strip()

                    if (not r_type or not amount_str
                            or not category or not new_date):
                        messagebox.showerror(
                            "错误",
                            "请填写类型、金额、分类和日期",
                            parent=edit_window)
                        return
                    try:
                        amt = float(amount_str)
                        if amt <= 0 or amt > 9999999:
                            messagebox.showerror(
                                "错误",
                                "金额必须在 0-9999999 之间",
                                parent=edit_window)
                            return
                    except ValueError:
                        messagebox.showerror("错误", "金额必须是数字",
                                             parent=edit_window)
                        return

                    try:
                        parsed_date = dt.strptime(
                            new_date, StyleConfig.DATE_FORMAT)
                        if parsed_date > dt.now():
                            messagebox.showerror(
                                "错误", "日期不能是未来日期",
                                parent=edit_window)
                            return
                        if parsed_date.year < 2000:
                            messagebox.showerror(
                                "错误", "日期不能早于 2000 年",
                                parent=edit_window)
                            return
                    except ValueError:
                        fixed = self.fix_date_format(new_date)
                        if not fixed:
                            messagebox.showerror(
                                "错误",
                                f"日期格式不正确，请使用 "
                                f"{StyleConfig.DATE_FORMAT} 格式",
                                parent=edit_window)
                            return
                        new_date = fixed

                    if self.is_admin:
                        if not record_owner:
                            messagebox.showerror(
                                "错误", "无法确定记录所属用户",
                                parent=edit_window)
                            return
                        df_path = self.ledger_data_files[record_owner]
                    else:
                        df_path = self.ledger_data_file

                    df = self._safe_read_excel(df_path)
                    mask = df["记录ID"] == record_id
                    if not mask.any():
                        messagebox.showerror("错误", "记录不存在",
                                             parent=edit_window)
                        return

                    df.loc[mask, "类型"] = r_type
                    df.loc[mask, "金额"] = amt
                    df.loc[mask, "分类"] = category
                    df.loc[mask, "支付方式"] = payment
                    df.loc[mask, "时间"] = time_str
                    df.loc[mask, "日期"] = new_date
                    if '标签' in df.columns:
                        df.loc[mask, "标签"] = tags
                    if '照片' in df.columns:
                        df.loc[mask, "照片"] = photo_path.get()
                    if '债务ID' in df.columns:
                        df.loc[mask, "债务ID"] = ""

                    self._safe_write_excel(df, df_path)

                    messagebox.showinfo("成功", "记录更新成功！",
                                        parent=edit_window)
                    edit_window.destroy()
                    try:
                        parent_window.destroy()
                    except Exception as e:
                        logger.debug(f"销毁父窗口失败: {e}")
                    self._refresh_related_views()
                    self.load_ledger_data()
                    if hasattr(self, 'update_statistics'):
                        self.update_statistics()
                    if hasattr(self, 'update_calendar'):
                        self.update_calendar()
                except Exception as e:
                    messagebox.showerror("错误", f"更新记录失败: {str(e)}",
                                         parent=edit_window)

            ModernButton(button_frame, text="取消",
                         command=edit_window.destroy,
                         variant='ghost',
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=16, pady=5).pack(side='right')

            ModernButton(button_frame, text="保存修改",
                         command=save_changes,
                         bg=StyleConfig.PRIMARY_COLOR, fg='white',
                         font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                         padx=20, pady=5).pack(side='right', padx=(0, 8))

        except Exception as e:
            messagebox.showerror("错误", f"编辑记录失败: {str(e)}",
                                 parent=parent_window)

    # ==================== 分页 ====================

    def change_page_size(self, event=None):
        try:
            new_size = int(self.page_size_var.get())
            if 0 < new_size <= 500:
                self.records_per_page = new_size
                self.current_page = 1
                self.save_ledger_state()
                self.update_pagination()
            else:
                messagebox.showerror("错误", "每页显示数量必须在 1-500 之间",
                                     parent=self.parent)
                self.page_size_var.set(str(self.records_per_page))
        except ValueError:
            messagebox.showerror("错误", "请输入有效的数字",
                                 parent=self.parent)
            self.page_size_var.set(str(self.records_per_page))

    def go_to_first_page(self):
        if self.current_page != 1:
            self.current_page = 1
            self.save_ledger_state()
            self.update_pagination()

    def go_to_previous_page(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.save_ledger_state()
            self.update_pagination()

    def go_to_next_page(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.save_ledger_state()
            self.update_pagination()

    def go_to_last_page(self):
        if self.current_page != self.total_pages:
            self.current_page = self.total_pages
            self.save_ledger_state()
            self.update_pagination()

    def go_to_specific_page(self, event=None):
        try:
            page_input = self.page_entry.get().strip()
            if not page_input:
                return

            if page_input.endswith('%'):
                try:
                    percentage = float(page_input[:-1])
                    if 0 <= percentage <= 100:
                        page_num = max(
                            1, int(self.total_pages * percentage / 100))
                    else:
                        messagebox.showwarning("警告", "必须在 0-100 之间",
                                               parent=self.parent)
                        self.page_entry.delete(0, tk.END)
                        self.page_entry.insert(0, str(self.current_page))
                        return
                except ValueError:
                    messagebox.showerror("错误", "无效的百分比格式",
                                         parent=self.parent)
                    self.page_entry.delete(0, tk.END)
                    self.page_entry.insert(0, str(self.current_page))
                    return
            else:
                page_num = int(page_input)

            if 1 <= page_num <= self.total_pages:
                if page_num != self.current_page:
                    self.current_page = page_num
                    self.save_ledger_state()
                    self.update_pagination()
            else:
                messagebox.showwarning(
                    "警告",
                    f"页码必须在 1 到 {self.total_pages} 之间",
                    parent=self.parent)
                self.page_entry.delete(0, tk.END)
                self.page_entry.insert(0, str(self.current_page))
        except ValueError:
            messagebox.showerror("错误",
                                 "请输入有效的页码数字或百分比（如 50%）",
                                 parent=self.parent)
            self.page_entry.delete(0, tk.END)
            self.page_entry.insert(0, str(self.current_page))

    def update_pagination(self):
        if self.total_records == 0:
            self.total_pages = 1
        else:
            self.total_pages = ((self.total_records + self.records_per_page - 1)
                                // self.records_per_page)

        self.current_page = max(1, min(self.current_page, self.total_pages))
        self._clear_page_cache()
        self.display_current_page()
        self.update_pagination_info()
        self.update_button_states()

    def _clear_page_cache(self):
        if hasattr(self, '_page_cache'):
            self._page_cache.clear()

    def display_current_page(self):
        if self.total_records == 0:
            self.display_page_data([])
            return

        cache_key = f"page_{self.current_page}"
        if cache_key in self._page_cache:
            page_data = self._page_cache[cache_key]
        else:
            start_index = (self.current_page - 1) * self.records_per_page
            end_index = min(start_index + self.records_per_page,
                            self.total_records)
            page_data = self.current_data[start_index:end_index]
            self._page_cache[cache_key] = page_data
            self._page_cache.move_to_end(cache_key)
            while len(self._page_cache) > self._cache_size:
                self._page_cache.popitem(last=False)

        self.display_page_data(page_data)

    def _row_tags(self, rtype, idx):
        """行标签：支出走斑马纹，收入/债务额外给一层语义底色。

        支出通常占绝大多数，若整屏刷成黄色会很压抑，所以只给少数派的行上色。
        """
        zebra = "even_row" if idx % 2 == 0 else "odd_row"
        if rtype == "收入":
            return ("income", zebra)
        if rtype == "债务":
            return ("debt", zebra)
        return (zebra,)

    def display_page_data(self, data):
        """渲染当前页数据（斑马纹 + 语义色）"""
        try:
            children = self.record_tree.get_children()
            if children:
                self.record_tree.delete(*children)

            if data:
                for i, record in enumerate(data):
                    self.record_tree.insert(
                        "", "end", values=record,
                        tags=self._row_tags(record[1], i))

            self._hovered_row = None
            self._toggle_empty_hint(not data)
        except Exception as e:
            logger.error(f"显示页面数据失败: {e}")

    def _toggle_empty_hint(self, show):
        """空列表时在表格区域显示引导提示"""
        hint = getattr(self, '_empty_hint', None)
        if hint is None:
            return
        try:
            if show:
                hint.place(relx=0.5, rely=0.42, anchor='center')
            else:
                hint.place_forget()
        except Exception as e:
            logger.debug(f"切换空状态提示失败: {e}")

    def _show_status(self, text):
        """在内容区底部显示一条浮动状态提示（自动覆盖上一条）"""
        try:
            if getattr(self, 'status_label', None):
                try:
                    self.status_label.destroy()
                except Exception as e:
                    logger.debug(f"销毁状态标签失败: {e}")
                self.status_label = None

            self.status_var = tk.StringVar(value=text)
            self.status_label = tk.Label(
                self.main_container, textvariable=self.status_var,
                font=(StyleConfig.FONT_FAMILY, 9),
                bg=StyleConfig.CARD_BACKGROUND,
                fg=StyleConfig.INFO_COLOR, padx=14, pady=5,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightthickness=1)
            self.status_label.place(relx=0.5, rely=0.975, anchor='s')
        except Exception as e:
            logger.debug(f"显示状态提示失败: {e}")

    def update_pagination_info(self):
        if self.total_records == 0:
            info_text = "暂无记录"
        else:
            start_record = ((self.current_page - 1)
                            * self.records_per_page + 1)
            end_record = min(self.current_page * self.records_per_page,
                             self.total_records)
            info_text = (f"第 {self.current_page} / {self.total_pages} 页"
                         f" · {start_record}-{end_record} / "
                         f"{self.total_records} 条")

        self.pagination_label.config(text=info_text)

        try:
            if hasattr(self, 'list_card') and self.list_card:
                self.list_card.set_subtitle(
                    f"共 {self.total_records} 条记录 · 当前第 "
                    f"{self.current_page} 页")
        except Exception as e:
            logger.debug(f"更新列表副标题失败: {e}")

        current_value = self.page_entry.get()
        new_value = str(self.current_page)
        if current_value != new_value:
            self.page_entry.delete(0, tk.END)
            self.page_entry.insert(0, new_value)

    def update_button_states(self):
        can_go_prev = self.current_page > 1
        can_go_next = self.current_page < self.total_pages

        prev_state = tk.NORMAL if can_go_prev else tk.DISABLED
        next_state = tk.NORMAL if can_go_next else tk.DISABLED

        self.first_page_btn.config(state=prev_state)
        self.prev_page_btn.config(state=prev_state)
        self.next_page_btn.config(state=next_state)
        self.last_page_btn.config(state=next_state)

        self.page_entry.config(state=tk.NORMAL if self.total_pages > 1
                               else tk.DISABLED)

    # ==================== 搜索防抖 ====================

    def _on_search_key_release(self, event=None):
        try:
            value = self.search_entry.get()
            if len(value) > 100:
                self.search_entry.delete(100, tk.END)
                value = value[:100]
            if self._search_after_id:
                try:
                    self.parent.after_cancel(self._search_after_id)
                except Exception as e:
                    logger.debug(f"取消防抖失败: {e}")
            self._search_after_id = self.parent.after(
                500, self._do_debounced_search)
        except Exception as e:
            logger.debug(f"搜索防抖失败: {e}")

    def _do_debounced_search(self):
        self._search_after_id = None
        self.search_records()

    # ==================== 搜索/排序 ====================

    def search_records(self, event=None):
        search_term = self.search_entry.get().strip().lower()
        self.search_term = search_term
        self.save_ledger_state()

        if not search_term:
            self.current_data = list(self.original_data)
            self.total_records = len(self.current_data)
            self.current_page = 1
            self.sort_records()
            self._clear_page_cache()
            self.update_pagination()
            return

        if hasattr(self, 'status_label') and self.status_label:
            try:
                self.status_label.destroy()
            except Exception as e:
                logger.debug(f"销毁状态标签失败: {e}")
            self.status_label = None

        self._show_status("正在搜索记录...")

        original = list(self.original_data)

        def async_search():
            return [record for record in original
                    if any(search_term in str(field).lower()
                           for field in record)]

        def on_search_completed(result, error):
            if hasattr(self, 'status_label') and self.status_label:
                try:
                    self.status_label.destroy()
                except Exception as e:
                    logger.debug(f"销毁状态标签失败: {e}")
                self.status_label = None

            if error:
                messagebox.showerror("错误", f"搜索记录失败: {str(error)}",
                                     parent=self.parent)
                return

            self.current_data = result
            self.total_records = len(result)
            self.current_page = 1
            self.total_pages = max(
                1, (self.total_records + self.records_per_page - 1)
                // self.records_per_page)
            self._clear_page_cache()
            self.display_current_page()
            self.update_pagination_info()
            self.update_button_states()

        AsyncTask(parent=self.parent, task_func=async_search,
                  callback=on_search_completed,
                  progress_callback=lambda p, s: self.status_var.set(s)).start()

    def clear_search(self):
        self.search_entry.delete(0, tk.END)
        self.search_term = ''
        self.save_ledger_state()
        self.load_ledger_data()

    def sort_records(self, event=None):
        sort_by = self.sort_var.get()
        sort_order = self.sort_order_var.get()

        if sort_by == "添加时间":
            sort_by = "创建时间"
            self.sort_var.set(sort_by)

        self.sort_by = sort_by
        self.sort_order = sort_order
        self.save_ledger_state()

        if not self.current_data:
            return

        try:
            columns_map = {
                "记录ID": 0, "类型": 1, "金额": 2, "分类": 3,
                "日期": 4, "支付方式": 5, "时间": 6,
            }
            if self.is_admin:
                columns_map["所属用户"] = 7
                columns_map["创建时间"] = 8
            else:
                columns_map["创建时间"] = 7

            if sort_by not in columns_map:
                sort_by = "记录ID"
                self.sort_var.set(sort_by)
                self.sort_by = sort_by
                self.save_ledger_state()

            sort_column_index = columns_map[sort_by]

            if sort_by == "记录ID":
                key_func = lambda r: int(r[sort_column_index])
            elif sort_by == "金额":
                key_func = lambda r: float(
                    str(r[sort_column_index])
                    .replace('￥', '').replace('元', '').strip() or 0
                )
            elif sort_by in ["日期", "创建时间"]:
                key_func = lambda r: r[sort_column_index]
            else:
                key_func = lambda r: str(r[sort_column_index]).lower()

            reverse_order = (sort_order == "降序")
            self.current_data.sort(key=key_func, reverse=reverse_order)

            self.current_page = 1
            self.update_pagination()
        except Exception as e:
            logger.error(f"排序记录失败: {e}")
            sort_by = "记录ID"
            self.sort_var.set(sort_by)
            self.sort_by = sort_by
            self.save_ledger_state()
            if self.current_data:
                self.current_data.sort(key=lambda r: int(r[0]),
                                       reverse=(sort_order == "降序"))
                self.current_page = 1
                self.update_pagination()

    def open_advanced_search(self):
        advanced_window = tk.Toplevel(self.parent)
        advanced_window.title("高级搜索")
        advanced_window.geometry("620x700")
        advanced_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
        advanced_window.resizable(False, False)
        advanced_window.transient(self.parent)
        advanced_window.grab_set()
        self._center_window(advanced_window, 620, 700)

        card_bg = StyleConfig.CARD_BACKGROUND

        adv_head = tk.Frame(advanced_window,
                            bg=StyleConfig.BACKGROUND_COLOR)
        adv_head.pack(fill='x', padx=22, pady=(18, 12))
        tk.Label(adv_head, text="高级搜索",
                 font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(anchor='w')
        tk.Label(adv_head, text="组合关键词、字段与日期范围，精确定位记录",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(3, 0))

        search_container = tk.Frame(
            advanced_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        search_container.pack(fill='both', expand=True, padx=22,
                              pady=(0, 12))

        adv_buttons = tk.Frame(advanced_window,
                               bg=StyleConfig.BACKGROUND_COLOR)
        adv_buttons.pack(fill='x', padx=22, pady=(0, 18))

        search_content = tk.Frame(search_container, bg=card_bg)
        search_content.pack(fill='both', expand=True, padx=18, pady=16)
        search_content.columnconfigure(0, weight=1, uniform='col')
        search_content.columnconfigure(1, weight=1, uniform='col')

        def _adv_cell(row, col, label_text, span=1, last=False):
            cell = tk.Frame(search_content, bg=card_bg)
            padx = (0, 0 if span > 1 else (12 if col == 0 else 0))
            cell.grid(row=row, column=col, columnspan=span, sticky='ew',
                      padx=padx, pady=(0, 0 if last else 12))
            tk.Label(cell, text=label_text,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                     anchor='w').pack(fill='x', pady=(0, 5))
            return cell

        keyword_frame = _adv_cell(0, 0, "关键词", span=2)
        self.adv_keyword_entry = ModernEntry(keyword_frame, bg=card_bg,
                                             font=StyleConfig.FONT_MEDIUM)
        self.adv_keyword_entry.pack(fill='x', ipady=4)

        field_frame = _adv_cell(1, 0, "搜索字段（可多选）", span=2)
        self.adv_search_fields = tk.Listbox(
            field_frame, selectmode=tk.MULTIPLE, height=4,
            font=(StyleConfig.FONT_FAMILY, 9),
            bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
            relief='flat', bd=0, highlightthickness=1,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightcolor=StyleConfig.PRIMARY_COLOR,
            selectbackground=StyleConfig.PRIMARY_50,
            selectforeground=StyleConfig.PRIMARY_DARK,
            activestyle='none')
        self.adv_search_fields.pack(fill='x')
        search_fields = ["类型", "分类", "支付方式", "标签"]
        for field in search_fields:
            self.adv_search_fields.insert(tk.END, field)
        for i in range(len(search_fields)):
            self.adv_search_fields.selection_set(i)

        type_frame = _adv_cell(2, 0, "类型")
        self.adv_type_var = tk.StringVar(value="全部")
        ModernCombobox(type_frame, textvariable=self.adv_type_var,
                       values=["全部", "收入", "支出", "债务", "还款"]
                       ).pack(fill='x')

        category_frame = _adv_cell(2, 1, "分类")
        self.adv_category_var = tk.StringVar(value="全部")
        categories = ["全部", "🍽️ 餐食", "🚗 交通", "🛍️ 购物", "🎮 娱乐",
                      "🏥 医疗", "📚 教育", "🏠 住房", "📱 通讯",
                      "🎁 人情", "💰 工资", "🎯 奖金", "📈 投资",
                      "饮料", "其他", "👅早餐", "🐊水", "😋小吃",
                      "💵生活费", "🍟零食", "🥬菜", "水电费", "🔁 转账"]
        ModernCombobox(category_frame, textvariable=self.adv_category_var,
                       values=categories).pack(fill='x')

        payment_frame = _adv_cell(3, 0, "支付方式")
        self.adv_payment_var = tk.StringVar(value="全部")
        payments = ["全部", "💵 现金", "💳 银行卡", "🔵 支付宝",
                    "🟢 微信", "💳 信用卡", "👛数字人民币", "其他", "转账"]
        ModernCombobox(payment_frame, textvariable=self.adv_payment_var,
                       values=payments).pack(fill='x')

        sort_frame = _adv_cell(3, 1, "排序方式")
        sort_row = tk.Frame(sort_frame, bg=card_bg)
        sort_row.pack(fill='x')
        sort_row.columnconfigure(0, weight=3, uniform='s')
        sort_row.columnconfigure(1, weight=1, uniform='s')
        self.adv_sort_by = tk.StringVar(value="记录ID")
        ModernCombobox(sort_row, textvariable=self.adv_sort_by,
                       values=["记录ID", "日期", "金额", "类型", "分类"]
                       ).grid(row=0, column=0, sticky='ew')
        self.adv_sort_order = tk.StringVar(value="升序")
        ModernCombobox(sort_row, textvariable=self.adv_sort_order,
                       values=["升序", "降序"]
                       ).grid(row=0, column=1, sticky='ew', padx=(8, 0))

        amount_frame = _adv_cell(4, 0, "金额范围")
        amount_subframe = tk.Frame(amount_frame, bg=card_bg)
        amount_subframe.pack(fill='x')
        self.adv_min_amount = ModernEntry(amount_subframe, width=8,
                                          bg=card_bg,
                                          font=StyleConfig.FONT_MEDIUM)
        self.adv_min_amount.pack(side='left', fill='x', expand=True,
                                 ipady=4)
        self.adv_min_amount.insert(0, "0")
        tk.Label(amount_subframe, text="~",
                 font=(StyleConfig.FONT_FAMILY, 10),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='left', padx=6)
        self.adv_max_amount = ModernEntry(amount_subframe, width=8,
                                          bg=card_bg,
                                          font=StyleConfig.FONT_MEDIUM)
        self.adv_max_amount.pack(side='left', fill='x', expand=True,
                                 ipady=4)
        self.adv_max_amount.insert(0, "999999")

        date_frame = _adv_cell(5, 0, "日期范围", span=2, last=True)
        self.date_range_selector = DateRangeSelector(date_frame,
                                                     label="",
                                                     default_days=30)
        self.date_range_selector.pack(fill='x')

        def _adv_btn(text, command, variant, bg, fg, bold=False):
            ModernButton(adv_buttons, text=text, command=command,
                         variant=variant, bg=bg, fg=fg,
                         font=(StyleConfig.FONT_FAMILY, 9,
                               "bold" if bold else "normal"),
                         padx=16, pady=5).pack(side='right', padx=(8, 0))

        _adv_btn("取消", advanced_window.destroy, 'ghost',
                 StyleConfig.BACKGROUND_COLOR, StyleConfig.TEXT_SECONDARY)
        _adv_btn("重置条件", self.reset_advanced_search, 'ghost',
                 StyleConfig.BACKGROUND_COLOR, StyleConfig.WARNING_COLOR)
        _adv_btn("开始搜索",
                 lambda: self.execute_advanced_search(advanced_window),
                 'solid', StyleConfig.PRIMARY_COLOR, 'white', True)

        self.adv_keyword_entry.focus_set()

    def reset_advanced_search(self):
        self.adv_keyword_entry.delete(0, tk.END)
        self.adv_search_fields.selection_clear(0, tk.END)
        for i in range(self.adv_search_fields.size()):
            self.adv_search_fields.selection_set(i)
        self.adv_type_var.set("全部")
        self.adv_category_var.set("全部")
        self.adv_payment_var.set("全部")
        self.adv_min_amount.delete(0, tk.END)
        self.adv_min_amount.insert(0, "0")
        self.adv_max_amount.delete(0, tk.END)
        self.adv_max_amount.insert(0, "999999")
        self.date_range_selector.reset()
        self.adv_sort_by.set("记录ID")
        self.adv_sort_order.set("升序")

    def execute_advanced_search(self, window):
        try:
            keyword = self.adv_keyword_entry.get().strip()
            selected_fields = [self.adv_search_fields.get(i)
                               for i in self.adv_search_fields.curselection()]
            record_type = self.adv_type_var.get()
            category = self.adv_category_var.get()
            payment = self.adv_payment_var.get()
            min_amount = self.adv_min_amount.get().strip()
            max_amount = self.adv_max_amount.get().strip()
            start_date, end_date = self.date_range_selector.get_date_range()
            sort_by = self.adv_sort_by.get()
            sort_order = self.adv_sort_order.get()

            try:
                min_amount_val = float(min_amount) if min_amount else 0
                max_amount_val = float(max_amount) if max_amount else 999999
                if min_amount_val > max_amount_val:
                    messagebox.showerror("错误", "最小金额不能大于最大金额",
                                         parent=self.parent)
                    return
            except ValueError:
                messagebox.showerror("错误", "金额必须是数字",
                                     parent=self.parent)
                return

            valid, error_msg = self.date_range_selector.validate_date_range()
            if not valid:
                messagebox.showerror("错误", error_msg, parent=self.parent)
                return

            start_date_obj = (dt.strptime(start_date, StyleConfig.DATE_FORMAT)
                              if start_date else None)
            end_date_obj = (dt.strptime(end_date, StyleConfig.DATE_FORMAT)
                            if end_date else None)

            self.perform_advanced_search(
                keyword, selected_fields, record_type, category, payment,
                min_amount_val, max_amount_val, start_date_obj, end_date_obj,
                sort_by, sort_order)

            window.destroy()
            messagebox.showinfo("搜索完成", "高级搜索已完成！",
                                parent=self.parent)

        except Exception as e:
            messagebox.showerror("错误", f"执行搜索时出错: {str(e)}",
                                 parent=self.parent)

    def perform_advanced_search(self, keyword, fields, record_type, category,
                                payment, min_amount, max_amount,
                                start_date, end_date, sort_by, sort_order):
        try:
            for item in self.record_tree.get_children():
                self.record_tree.delete(item)

            if self.is_admin:
                self.record_tree.insert('', 'end',
                                        values=("搜索中...",) + ("",) * 8)
            else:
                self.record_tree.insert('', 'end',
                                        values=("搜索中...",) + ("",) * 7)

            if hasattr(self, 'status_label') and self.status_label:
                try:
                    self.status_label.destroy()
                except Exception as e:
                    logger.debug(f"销毁状态标签失败: {e}")
                self.status_label = None

            self._show_status("正在执行高级搜索...")

            def async_search():
                filtered_data = []
                if self.is_admin:
                    selected_user = (self.user_var.get()
                                     if hasattr(self, 'user_var') else None)
                    if (selected_user
                            and selected_user in self.ledger_data_files):
                        df = self._safe_read_excel(
                            self.ledger_data_files[selected_user])
                        filtered_data.extend(self.filter_user_data(
                            df, keyword, fields, record_type, category,
                            payment, min_amount, max_amount,
                            start_date, end_date, selected_user))
                    else:
                        for username, file_path in self.ledger_data_files.items():
                            try:
                                df = self._safe_read_excel(file_path)
                                filtered_data.extend(self.filter_user_data(
                                    df, keyword, fields, record_type, category,
                                    payment, min_amount, max_amount,
                                    start_date, end_date, username))
                            except Exception as e:
                                logger.error(
                                    f"搜索用户 {username} 数据失败: {e}")
                else:
                    df = self._safe_read_excel(self.ledger_data_file)
                    filtered_data.extend(self.filter_user_data(
                        df, keyword, fields, record_type, category, payment,
                        min_amount, max_amount, start_date, end_date,
                        self.username))

                return self.sort_advanced_data(filtered_data, sort_by,
                                               sort_order)

            def on_search_completed(result, error):
                if hasattr(self, 'status_label') and self.status_label:
                    try:
                        self.status_label.destroy()
                    except Exception as e:
                        logger.debug(f"销毁状态标签失败: {e}")
                    self.status_label = None

                if error:
                    messagebox.showerror("错误",
                                         f"高级搜索失败: {str(error)}",
                                         parent=self.parent)
                    return

                self.current_data = result
                self.total_records = len(result)
                self.current_page = 1
                self.update_pagination()

                search_conditions = []
                if keyword:
                    search_conditions.append(f"关键词: {keyword}")
                if record_type != "全部":
                    search_conditions.append(f"类型: {record_type}")
                if category != "全部":
                    search_conditions.append(f"分类: {category}")
                if payment != "全部":
                    search_conditions.append(f"支付方式: {payment}")

                search_text = " | ".join(search_conditions)
                self.search_entry.delete(0, tk.END)
                self.search_entry.insert(0, search_text)

            AsyncTask(parent=self.parent, task_func=async_search,
                      callback=on_search_completed,
                      progress_callback=lambda p, s: self.status_var.set(s)
                      ).start()

        except Exception as e:
            logger.error(f"启动高级搜索失败: {e}")
            messagebox.showerror("错误", f"启动高级搜索失败: {str(e)}",
                                 parent=self.parent)

    def filter_user_data(self, df, keyword, fields, record_type, category,
                         payment, min_amount, max_amount, start_date, end_date,
                         username):
        filtered_records = []

        for _, row in df.iterrows():
            if record_type != "全部" and row["类型"] != record_type:
                continue
            if category != "全部" and row["分类"] != category:
                continue
            if payment != "全部" and row["支付方式"] != payment:
                continue

            try:
                amount = float(row["金额"])
            except (ValueError, TypeError):
                continue
            if amount < min_amount or amount > max_amount:
                continue

            record_date = row["日期"]
            if isinstance(record_date, str):
                try:
                    record_date = dt.strptime(record_date,
                                              StyleConfig.DATE_FORMAT)
                except ValueError:
                    continue
            if start_date and record_date < start_date:
                continue
            if end_date and record_date > end_date:
                continue

            if keyword:
                found = False
                for field in fields:
                    field_value = str(row.get(field, ""))
                    if keyword.lower() in field_value.lower():
                        found = True
                        break
                if not found:
                    continue

            if self.is_admin:
                filtered_records.append((
                    row["记录ID"], row["类型"], f"￥{row['金额']:.2f}",
                    row["分类"], row["日期"], row["支付方式"],
                    row["时间"], username, row["创建时间"]))
            else:
                filtered_records.append((
                    row["记录ID"], row["类型"], f"{row['金额']:.2f}元",
                    row["分类"], row["日期"], row["支付方式"],
                    row["时间"], row["创建时间"]))

        return filtered_records

    def sort_advanced_data(self, data, sort_by, sort_order):
        if not data:
            return data

        if self.is_admin:
            columns = ("记录ID", "类型", "金额", "分类", "日期",
                       "支付方式", "时间", "所属用户", "创建时间")
        else:
            columns = ("记录ID", "类型", "金额", "分类", "日期",
                       "支付方式", "时间", "创建时间")

        sort_column_index = columns.index(sort_by)

        def get_sort_key(record):
            value = record[sort_column_index]
            if sort_by == "记录ID":
                return int(value)
            elif sort_by == "金额":
                return float(str(value).replace('￥', '')
                             .replace('元', '').strip() or 0)
            return value

        reverse_order = (sort_order == "降序")
        data.sort(key=get_sort_key, reverse=reverse_order)
        return data

    # ==================== 记录选择 ====================

    def on_record_select(self, event):
        """列表选中记录 - 回填到表单

        ★ 修复10：增加列数校验，避免数据结构异常时 IndexError。
        """
        selected = self.record_tree.selection()
        if not selected:
            return

        item = selected[0]
        values = self.record_tree.item(item, "values")
        if not values or not str(values[0]).strip().isdigit():
            return

        expected_len = 9 if self.is_admin else 8
        if len(values) < expected_len:
            logger.debug(
                f"记录列数不足，跳过回填: 期望 {expected_len}, "
                f"实际 {len(values)}")
            return

        record_id = int(values[0])
        record_owner = None
        if self.is_admin:
            record_owner = values[7]

        if self.is_admin:
            if not record_owner or record_owner not in self.ledger_data_files:
                return
            data_file = self.ledger_data_files[record_owner]
        else:
            data_file = self.ledger_data_file

        def async_load_record():
            try:
                df = self._safe_read_excel(data_file)
                record = df[df["记录ID"] == record_id].iloc[0]
                return record
            except Exception as e:
                raise Exception(f"加载记录详情失败: {str(e)}")

        def on_record_loaded(record, error=None):
            if error:
                logger.error(f"加载记录详情失败: {error}")
                return

            self.type_combo.set(record["类型"])
            self.amount_entry.delete(0, tk.END)
            self.amount_entry.insert(0, str(record["金额"]))
            self.category_combo.set(record["分类"])
            self.date_entry.delete(0, tk.END)
            formatted_date = self._format_date_scalar(record["日期"])
            self.date_entry.insert(0, formatted_date)
            self.payment_combo.set(record["支付方式"])
            self.time_entry.delete(0, tk.END)
            if '时间' in record.index and pd.notna(record.get("时间")):
                self.time_entry.insert(0, str(record["时间"]))
            self.tags_entry.delete(0, tk.END)
            if '标签' in record.index and pd.notna(record.get("标签")):
                self.tags_entry.insert(0, str(record["标签"]))

            if hasattr(self, 'account_combo') and self.account_combo:
                try:
                    account_options = (self._get_account_options(record_owner)
                                       if hasattr(self, '_get_account_options')
                                       else ["未指定"])
                    self.account_combo['values'] = account_options
                    cur_id = ""
                    if ('账户ID' in record.index
                            and pd.notna(record.get("账户ID"))):
                        cur_id = str(record['账户ID']).strip()
                    matched = False
                    for opt in account_options:
                        if cur_id and opt.split(" - ")[0] == cur_id:
                            self.account_combo.set(opt)
                            matched = True
                            break
                    if not matched:
                        self.account_combo.set(account_options[0])
                except Exception as e:
                    logger.debug(f"回填账户失败: {e}")

            self.add_button.config(state=tk.DISABLED)
            self.update_button.config(state=tk.NORMAL)
            if self.is_admin:
                self.delete_button.config(state=tk.NORMAL)

            self.selected_record_id = record_id
            self.selected_record_owner = record_owner

        AsyncTask(parent=self.parent, task_func=async_load_record,
                  callback=on_record_loaded).start()

    def show_record_details(self, event):
        """双击显示记录详情

        ★ 修复10：增加列数校验，避免数据结构异常时 IndexError。
        """
        selected = self.record_tree.selection()
        if not selected:
            return

        item = selected[0]
        values = self.record_tree.item(item, "values")
        if not values or not str(values[0]).strip().isdigit():
            return

        expected_len = 9 if self.is_admin else 8
        if len(values) < expected_len:
            messagebox.showwarning("提示", "记录数据不完整，无法显示详情",
                                   parent=self.parent)
            return

        details_window = tk.Toplevel(self.parent)
        details_window.title("记录详情")
        details_window.geometry("440x560")
        details_window.resizable(False, False)
        details_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
        details_window.transient(self.parent)
        details_window.grab_set()
        self._center_window(details_window, 440, 560)

        card_bg = StyleConfig.CARD_BACKGROUND

        detail_head = tk.Frame(details_window,
                               bg=StyleConfig.BACKGROUND_COLOR)
        detail_head.pack(fill='x', padx=22, pady=(18, 12))
        tk.Label(detail_head, text="记录详情",
                 font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(anchor='w')
        tk.Label(detail_head, text=f"记录 #{values[0]}",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(3, 0))

        detail_buttons = tk.Frame(details_window,
                                  bg=StyleConfig.BACKGROUND_COLOR)
        detail_buttons.pack(side='bottom', fill='x', padx=22, pady=(0, 18))

        details_container = tk.Frame(
            details_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        details_container.pack(fill='both', expand=True, padx=22,
                               pady=(0, 12))

        ModernButton(detail_buttons, text="关闭",
                     command=details_window.destroy,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=20, pady=5).pack(side='right')

        detail_scroll = ScrollFrame(details_container, bg=card_bg)
        detail_scroll.pack(fill='both', expand=True, padx=1, pady=1)
        details_content = tk.Frame(detail_scroll.inner, bg=card_bg)
        details_content.pack(fill='both', expand=True, padx=18, pady=14)

        loading_label = tk.Label(details_content, text="正在加载记录详情...",
                                 font=(StyleConfig.FONT_FAMILY, 10),
                                 bg=card_bg,
                                 fg=StyleConfig.TEXT_TERTIARY)
        loading_label.pack(pady=40)

        record_id = int(values[0])
        record_owner = None
        if self.is_admin:
            record_owner = values[7]

        if self.is_admin:
            if not record_owner or record_owner not in self.ledger_data_files:
                messagebox.showerror("错误", "无法确定记录所属用户",
                                     parent=details_window)
                details_window.destroy()
                return
            data_file = self.ledger_data_files[record_owner]
        else:
            data_file = self.ledger_data_file

        def async_load_record_details():
            try:
                df = self._safe_read_excel(data_file)
                record = df[df["记录ID"] == record_id].iloc[0]

                rows = [
                    ("记录 ID", record['记录ID']),
                    ("类型", record['类型']),
                    ("金额", f"￥{record['金额']:,.2f}"),
                    ("分类", str(record['分类'])),
                    ("日期", self._format_date_scalar(record['日期'])),
                    ("支付方式", str(record['支付方式'])),
                ]

                if ('时间' in record.index and pd.notna(record["时间"])
                        and str(record["时间"]).strip()):
                    rows.append(("时间", record['时间']))
                if ('标签' in record.index and pd.notna(record["标签"])
                        and str(record["标签"]).strip()):
                    rows.append(("标签", record['标签']))
                if ('账户ID' in record.index
                        and pd.notna(record.get("账户ID"))
                        and str(record.get("账户ID")).strip()):
                    rows.append(("账户 ID", record['账户ID']))
                if ('债务ID' in record.index
                        and pd.notna(record.get("债务ID"))
                        and str(record.get("债务ID")).strip()):
                    rows.append(("债务 ID", record['债务ID']))

                if '创建时间' in record.index:
                    rows.append(("创建时间", record['创建时间']))
                elif '添加时间' in record.index:
                    rows.append(("创建时间", record['添加时间']))

                if self.is_admin:
                    rows.append(("所属用户", record_owner))

                return rows
            except Exception as e:
                raise Exception(f"加载记录详情失败: {str(e)}")

        def on_details_loaded(rows, error=None):
            loading_label.destroy()
            if error:
                tk.Label(details_content, text=str(error),
                         font=(StyleConfig.FONT_FAMILY, 10),
                         bg=card_bg,
                         fg=StyleConfig.DANGER_COLOR).pack(pady=20)
                return

            grid = tk.Frame(details_content, bg=card_bg)
            grid.pack(fill='both', expand=True)
            grid.columnconfigure(1, weight=1)

            for i, (key, value) in enumerate(rows):
                tk.Label(grid, text=key,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                         anchor='w').grid(row=i, column=0, sticky='w',
                                          padx=(0, 14), pady=(0, 7))
                tk.Label(grid, text=str(value),
                         font=(StyleConfig.FONT_FAMILY, 10),
                         bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                         anchor='w', justify='left',
                         wraplength=260).grid(row=i, column=1, sticky='w',
                                              pady=(0, 7))

        AsyncTask(parent=self.parent, task_func=async_load_record_details,
                  callback=on_details_loaded).start()

    # ==================== 表单操作 ====================

    def clear_form(self):
        self.type_combo.set('支出')
        self.amount_entry.delete(0, tk.END)
        self.category_combo.set('🍽️ 餐食')
        self.date_entry.delete(0, tk.END)
        self.date_entry.insert(0, dt.now().strftime(StyleConfig.DATE_FORMAT))
        self.payment_combo.set('🟢 微信')
        self.tags_entry.delete(0, tk.END)
        self.time_entry.delete(0, tk.END)

        if hasattr(self, 'account_combo') and self.account_combo:
            try:
                account_options = (self._get_account_options()
                                   if hasattr(self, '_get_account_options')
                                   else ["未指定"])
                self.account_combo['values'] = account_options
                self.account_combo.set(account_options[0])
            except Exception as e:
                logger.debug(f"重置账户失败: {e}")

        if hasattr(self, 'photo_path'):
            self.photo_path.set("")
            self.photo_label.config(text="未选择照片",
                                    fg=StyleConfig.COLORS['text_secondary'])

        self.add_button.config(state=tk.NORMAL)
        self.update_button.config(state=tk.DISABLED)
        if self.is_admin:
            self.delete_button.config(state=tk.DISABLED)

        self.selected_record_id = None
        self.selected_record_owner = None

    def select_photo(self):
        file_path = filedialog.askopenfilename(
            title="选择照片",
            filetypes=[("图片文件", "*.jpg *.jpeg *.png *.bmp *.gif *.webp"),
                       ("所有文件", "*.*")])
        if file_path:
            try:
                photos_dir = getattr(self, 'photos_dir', None)
                if photos_dir and os.path.exists(photos_dir):
                    now = dt.now()
                    date_folder = os.path.join(
                        photos_dir, f"{now.year}",
                        f"{now.month:02d}", f"{now.day:02d}")
                    os.makedirs(date_folder, exist_ok=True)
                    timestamp = int(time.time() * 1000)
                    file_ext = os.path.splitext(file_path)[1]
                    new_file_name = f"photo_{timestamp}{file_ext}"
                    new_file_path = os.path.join(date_folder, new_file_name)
                    shutil.copy2(file_path, new_file_path)
                    self.photo_path.set(new_file_path)
                    file_name = new_file_name
                else:
                    self.photo_path.set(file_path)
                    file_name = os.path.basename(file_path)
                self.photo_label.config(text=file_name,
                                        fg=StyleConfig.COLORS['primary'])
            except Exception as e:
                messagebox.showerror("错误", f"保存照片失败: {str(e)}",
                                     parent=self.parent)

    def clear_photo(self):
        self.photo_path.set("")
        self.photo_label.config(text="未选择照片",
                                fg=StyleConfig.COLORS['text_secondary'])

    def on_date_input(self, event=None):
        widget = event.widget
        value = widget.get().replace("-", "")
        value = ''.join(c for c in value if c.isdigit())
        if len(value) > 8:
            value = value[:8]

        formatted = ""
        if len(value) >= 4:
            formatted += value[:4]
            if len(value) > 4:
                formatted += "-"
                formatted += value[4:6]
                if len(value) > 6:
                    formatted += "-"
                    formatted += value[6:]
        else:
            formatted = value

        widget.delete(0, tk.END)
        widget.insert(0, formatted)

    def validate_date_format(self, event=None):
        widget = event.widget
        date = widget.get().strip()
        if date and date != dt.now().strftime(StyleConfig.DATE_FORMAT):
            fixed_date = self.fix_date_format(date)
            if fixed_date:
                widget.delete(0, tk.END)
                widget.insert(0, fixed_date)

    def validate_time_format(self, event=None):
        pass

    def fix_date_format(self, date_str):
        try:
            common_formats = [
                "%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d",
                "%d/%m/%Y", "%d.%m.%Y", "%m/%d/%Y", "%m.%d.%Y"
            ]
            for fmt in common_formats:
                try:
                    dt_obj = dt.strptime(date_str, fmt)
                    return dt_obj.strftime(StyleConfig.DATE_FORMAT)
                except ValueError:
                    continue

            cleaned = ''.join(c for c in date_str if c.isdigit())

            if len(cleaned) == 8:
                try:
                    dt_obj = dt.strptime(cleaned, "%Y%m%d")
                    return dt_obj.strftime(StyleConfig.DATE_FORMAT)
                except ValueError:
                    if int(cleaned[:2]) <= 31 and int(cleaned[2:4]) <= 12:
                        try:
                            dt_obj = dt.strptime(cleaned, "%d%m%Y")
                            return dt_obj.strftime(StyleConfig.DATE_FORMAT)
                        except ValueError:
                            logger.debug(
                                f"日期解析失败(DDMMYYYY), cleaned={cleaned}")
            elif len(cleaned) == 6:
                try:
                    year = int(cleaned[:2])
                    full_year = 2000 + year if year <= 50 else 1900 + year
                    dt_obj = dt.strptime(
                        f"{full_year}{cleaned[2:4]}{cleaned[4:]}", "%Y%m%d")
                    return dt_obj.strftime("%Y-%m-%d")
                except ValueError:
                    logger.debug(f"日期解析失败(YYMMDD), cleaned={cleaned}")
            elif len(cleaned) == 4:
                try:
                    current_year = dt.now().year
                    dt_obj = dt.strptime(f"{current_year}{cleaned}", "%Y%m%d")
                    return dt_obj.strftime("%Y-%m-%d")
                except ValueError:
                    logger.debug(f"日期解析失败(MMDD), cleaned={cleaned}")
        except Exception as e:
            logger.error(f"日期修复错误: {e}")

        return None

    def _format_date_scalar(self, date_value, fmt=StyleConfig.DATE_FORMAT):
        if not pd.notna(date_value):
            return ""
        try:
            if hasattr(date_value, 'strftime'):
                return date_value.strftime(fmt)
            parsed = pd.to_datetime(date_value, errors='coerce')
            if pd.notna(parsed):
                return parsed.strftime(fmt)
            fixed = self.fix_date_format(str(date_value))
            return fixed if fixed else str(date_value)
        except Exception as e:
            logger.warning(f"日期格式化失败: {str(e)}")
            return str(date_value)

    def _format_date_series(self, dates):
        parsed = pd.to_datetime(dates, errors='coerce')
        formatted = parsed.dt.strftime(StyleConfig.DATE_FORMAT)
        fallback_mask = parsed.isna() & dates.notna()
        if fallback_mask.any():
            for idx in dates.index[fallback_mask]:
                formatted.loc[idx] = self._format_date_scalar(dates.loc[idx])
        return formatted.fillna("")

    def _format_datetime_series(self, values):
        parsed = pd.to_datetime(values, errors='coerce')
        formatted = parsed.dt.strftime(StyleConfig.DATETIME_FORMAT)
        fallback_mask = parsed.isna() & values.notna()
        if fallback_mask.any():
            for idx in values.index[fallback_mask]:
                formatted.loc[idx] = str(values.loc[idx])
        return formatted.fillna("")

    # ==================== 进度控件复用 ====================

    def _ensure_progress_widgets(self):
        parent = self.record_tree.master
        if not getattr(self, 'progress_bar', None) or \
                not self.progress_bar.winfo_exists():
            self.progress_var = tk.DoubleVar()
            self.progress_bar = ttk.Progressbar(
                parent, variable=self.progress_var, maximum=100, length=300)
            self.progress_label = tk.Label(parent, text="")
        try:
            self.progress_label.config(text="准备加载数据...")
        except Exception as e:
            logger.debug(f"重置进度标签失败: {e}")
        self.progress_label.pack(side=tk.BOTTOM, pady=2)
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=5)
        try:
            self.progress_var.set(0)
        except Exception as e:
            logger.debug(f"重置进度条失败: {e}")

    def _hide_progress_widgets(self):
        for w in ('progress_bar', 'progress_label'):
            widget = getattr(self, w, None)
            if widget and widget.winfo_exists():
                try:
                    widget.pack_forget()
                except Exception as e:
                    logger.debug(f"隐藏进度控件失败: {e}")

    # ==================== 数据加载 ====================

    def load_ledger_data(self):
        for item in self.record_tree.get_children():
            self.record_tree.delete(item)

        if self.is_admin:
            self.record_tree.insert('', 'end',
                                    values=("加载中...",) + ("",) * 8)
        else:
            self.record_tree.insert('', 'end',
                                    values=("加载中...",) + ("",) * 7)

        self._ensure_progress_widgets()

        def update_progress(progress, message):
            try:
                if self.progress_var:
                    self.progress_var.set(progress)
                if self.progress_label and self.progress_label.winfo_exists():
                    self.progress_label.config(text=message)
                self.parent.update_idletasks()
            except Exception as e:
                logger.debug(f"更新进度失败: {e}")

        def async_load_data(progress_callback=None):
            all_data = []
            start_time = time.time()

            if self.is_admin:
                total_files = max(1, len(self.ledger_data_files))
            else:
                total_files = 1

            def load_user_data(file_path, username=None):
                try:
                    if not self._data_exists(file_path):
                        logger.warning(f"数据集不存在: {file_path}")
                        return []

                    df = self._safe_read_excel(file_path)
                    if df.empty:
                        return []

                    file_records = len(df)

                    formatted_dates = self._format_date_series(df["日期"])
                    if "创建时间" in df.columns:
                        create_times = self._format_datetime_series(
                            df["创建时间"])
                    else:
                        create_times = pd.Series([""] * file_records,
                                                 index=df.index)

                    if "时间" in df.columns:
                        times_series = df["时间"].fillna("").astype(str)
                    else:
                        times_series = pd.Series([""] * file_records,
                                                 index=df.index)

                    amounts = pd.to_numeric(df["金额"],
                                            errors='coerce').fillna(0)
                    amount_strs = amounts.map(lambda x: f"{x:.2f}元")

                    if username:
                        tuples = list(zip(
                            df["记录ID"], df["类型"], amount_strs,
                            df["分类"], formatted_dates, df["支付方式"],
                            times_series,
                            [username] * file_records,
                            create_times
                        ))
                    else:
                        tuples = list(zip(
                            df["记录ID"], df["类型"], amount_strs,
                            df["分类"], formatted_dates, df["支付方式"],
                            times_series, create_times
                        ))

                    if progress_callback:
                        progress_callback(
                            progress=100,
                            status=f"已加载 {file_records} 条记录")
                    return tuples
                except Exception as e:
                    logger.error(f"加载数据失败: {str(e)}")
                    raise

            if self.is_admin:
                selected_user = (self.user_var.get()
                                 if hasattr(self, 'user_var') else None)
                if (selected_user
                        and selected_user in self.ledger_data_files):
                    if progress_callback:
                        progress_callback(
                            progress=0,
                            status=f"正在加载用户 {selected_user} 的数据...")
                    all_data = load_user_data(
                        self.ledger_data_files[selected_user], selected_user)
                else:
                    def wrapper(username_file):
                        username, file_path = username_file
                        return load_user_data(file_path, username)

                    with concurrent.futures.ThreadPoolExecutor(
                            max_workers=min(4, total_files)) as executor:
                        future_to_user = {
                            executor.submit(wrapper, (username, file_path)):
                            username
                            for username, file_path
                            in self.ledger_data_files.items()}

                        for i, (future, username) in enumerate(
                                future_to_user.items()):
                            try:
                                user_data = future.result()
                                all_data.extend(user_data)
                                if progress_callback:
                                    progress = (i + 1) / total_files * 100
                                    progress_callback(
                                        progress=min(100, progress),
                                        status=f"已加载用户 {username} 的数据...")
                            except Exception as e:
                                logger.error(
                                    f"加载用户 {username} 的数据失败: {e}")
            else:
                if progress_callback:
                    progress_callback(progress=0, status="正在加载数据...")
                all_data = load_user_data(self.ledger_data_file)

            load_time = time.time() - start_time
            logger.info(f"数据加载完成: {len(all_data)} 条记录，"
                        f"耗时 {load_time:.3f}秒")
            if progress_callback:
                progress_callback(progress=100, status="数据加载完成")

            return all_data

        def on_data_loaded(result, error):
            try:
                for item in self.record_tree.get_children():
                    self.record_tree.delete(item)

                self._hide_progress_widgets()

                if error:
                    messagebox.showerror("错误",
                                         f"加载账本数据失败: {str(error)}",
                                         parent=self.parent)
                    return

                all_data = result
                # ★ 修复22：current_data 也使用 list() 副本，
                # 与 original_data 相互独立，避免引用共享。
                self.original_data = list(all_data)
                self.current_data = list(all_data)
                self.total_records = len(all_data)
                self.current_page = 1

                self.sort_records()
                self._page_cache.clear()
                if hasattr(self, '_dates_with_records_key'):
                    del self._dates_with_records_key
                if hasattr(self, '_daily_amounts_key'):
                    del self._daily_amounts_key

                self.update_pagination()
            except Exception as e:
                logger.error(f"处理加载的数据失败: {str(e)}")
                messagebox.showerror("错误",
                                     f"处理加载的数据失败: {str(e)}",
                                     parent=self.parent)
                self._hide_progress_widgets()

        if (hasattr(self, 'current_task') and self.current_task
                and self.current_task.is_running()):
            self.current_task.cancel()

        self.current_task = AsyncTask(
            parent=self.parent,
            task_func=async_load_data,
            callback=on_data_loaded,
            progress_callback=update_progress
        ).start()

    # ==================== 批量操作 ====================

    def batch_delete_records(self):
        try:
            if not self._guard_concurrent():
                return

            selected_items = self.record_tree.selection()
            if not selected_items:
                messagebox.showwarning("警告", "请先选择要删除的记录",
                                       parent=self.parent)
                return

            valid_items = []
            for item in selected_items:
                values = self.record_tree.item(item)["values"]
                if values and str(values[0]).strip().isdigit():
                    valid_items.append(item)
                else:
                    logger.warning(f"跳过非法选中项: {values}")

            if not valid_items:
                messagebox.showwarning("警告", "未选中有效的记录",
                                       parent=self.parent)
                return

            if not messagebox.askyesno(
                    "确认批量删除",
                    f"确定要删除选中的 {len(valid_items)} 条记录吗？\n\n"
                    f"⚠️ 此操作不可撤销！",
                    parent=self.parent, icon='warning'):
                return

            selected_items = valid_items

            if self.is_admin:
                owner_records = {}
                for item in selected_items:
                    values = self.record_tree.item(item)["values"]
                    if (len(values) < 8
                            or not str(values[0]).strip().isdigit()):
                        continue
                    owner = values[7]
                    owner_records.setdefault(owner, []).append(values[0])

                if not owner_records:
                    return

                def async_batch_delete():
                    total_deleted = 0
                    for owner, ids in owner_records.items():
                        if owner not in self.ledger_data_files:
                            logger.warning(f"找不到用户 {owner} 的数据文件")
                            continue
                        df = self._safe_read_excel(
                            self.ledger_data_files[owner])
                        mask = df["记录ID"].isin(ids)
                        deleted = int(mask.sum())
                        if deleted > 0:
                            df = df[~mask].reset_index(drop=True)
                            self._safe_write_excel(
                                df, self.ledger_data_files[owner])
                        total_deleted += deleted
                    return total_deleted

                def on_batch_deleted(result, error):
                    if error:
                        messagebox.showerror(
                            "错误",
                            f"批量删除记录失败: {str(error)}",
                            parent=self.parent)
                        return
                    messagebox.showinfo("成功",
                                        f"成功删除 {result} 条记录！",
                                        parent=self.parent)
                    self.clear_form()
                    self.load_ledger_data()
                    if hasattr(self, 'update_statistics'):
                        self.update_statistics()
                    if hasattr(self, 'update_calendar'):
                        self.update_calendar()
                    self._refresh_related_views()

                self.current_task = AsyncTask(
                    parent=self.parent, task_func=async_batch_delete,
                    callback=on_batch_deleted).start()
            else:
                record_ids = []
                for item in selected_items:
                    values = self.record_tree.item(item)["values"]
                    if (len(values) < 1
                            or not str(values[0]).strip().isdigit()):
                        continue
                    record_ids.append(values[0])
                self._run_batch_delete(self.ledger_data_file, record_ids)

        except Exception as e:
            messagebox.showerror("错误", f"批量删除记录失败: {str(e)}",
                                 parent=self.parent)

    def _run_batch_delete(self, data_file, ids):
        def async_batch_delete():
            df = self._safe_read_excel(data_file)
            mask = df["记录ID"].isin(ids)
            if not mask.any():
                raise Exception("记录不存在")
            deleted = int(mask.sum())
            df = df[~mask].reset_index(drop=True)
            self._safe_write_excel(df, data_file)
            return deleted

        def on_batch_deleted(result, error):
            if error:
                messagebox.showerror("错误",
                                     f"批量删除记录失败: {str(error)}",
                                     parent=self.parent)
                return
            messagebox.showinfo("成功", f"成功删除 {result} 条记录！",
                                parent=self.parent)
            self.clear_form()
            self.load_ledger_data()
            if hasattr(self, 'update_statistics'):
                self.update_statistics()
            if hasattr(self, 'update_calendar'):
                self.update_calendar()
            self._refresh_related_views()

        self.current_task = AsyncTask(
            parent=self.parent, task_func=async_batch_delete,
            callback=on_batch_deleted).start()

    def select_all_records(self):
        try:
            self.parent.config(cursor="wait")
            self.parent.update_idletasks()
            self.record_tree.update_idletasks()
            self.record_tree.config(selectmode="extended")
            all_items = self.record_tree.get_children()
            if all_items:
                self.record_tree.selection_set(all_items)
        except Exception as e:
            messagebox.showerror("错误", f"全选失败: {str(e)}",
                                 parent=self.parent)
        finally:
            try:
                self.parent.config(cursor="")
            except Exception as e:
                logger.debug(f"恢复鼠标样式失败: {e}")

    def deselect_all_records(self):
        try:
            self.parent.config(cursor="wait")
            self.parent.update_idletasks()
            self.record_tree.update_idletasks()
            self.record_tree.selection_remove(self.record_tree.selection())
        except Exception as e:
            messagebox.showerror("错误", f"取消全选失败: {str(e)}",
                                 parent=self.parent)
        finally:
            try:
                self.parent.config(cursor="")
            except Exception as e:
                logger.debug(f"恢复鼠标样式失败: {e}")

    # ==================== 辅助方法 ====================

    def _collect_records(self, predicate=None):
        records = []
        for _username, file_path in self._iter_ledger_files():
            try:
                df = self._safe_read_excel(file_path)
                if df is None or df.empty:
                    continue
                if predicate is not None:
                    df = predicate(df)
                if not df.empty:
                    records.extend(df.to_dict('records'))
            except Exception as e:
                logger.warning(f"读取记录失败 {file_path}: {e}")
                continue
        return records

    def get_records_by_date(self, date_str):
        try:
            return self._collect_records(lambda df: df[df['日期'] == date_str])
        except Exception as e:
            logger.error(f"获取日期记录失败: {e}")
            return []

    def get_all_records(self, record_type=None):
        try:
            if record_type:
                return self._collect_records(
                    lambda df: df[df['类型'] == record_type])
            return self._collect_records()
        except Exception as e:
            logger.error(f"获取所有记录失败: {e}")
            return []

    def quick_add_record_for_date(self, date_str):
        try:
            self.notebook.select(0)
            self.clear_form()
            self.date_entry.delete(0, tk.END)
            self.date_entry.insert(0, date_str)
            self.amount_entry.focus()
            messagebox.showinfo(
                "快速添加",
                f"已为您准备好添加 {date_str} 的记录！\n"
                f"请填写其他信息后点击'添加记录'。",
                parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"快速添加失败: {str(e)}",
                                 parent=self.parent)



