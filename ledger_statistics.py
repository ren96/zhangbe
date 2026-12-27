# -*- coding: utf-8 -*-
"""统计信息 Mixin - 顶部统计卡片、分类统计、支付方式统计、月/年/日总结

★ 第 3 批重构：
  - 核心计算全部走 ledger_stats_service（summarize / summarize_period /
    monthly_totals），消除大量重复的 pandas 过滤+groupby 代码
  - update_statistics / update_monthly_summary / update_yearly_summary /
    update_daily_summary 均改为「一次加载 + 一次 groupby」模式
  - 新增 _format_breakdown 统一分类明细格式化
  - 统计卡片增加悬停高亮（边框变主色、数值微调）
  - 保留 _safe_set_text，避免控件未就绪时崩溃
  - 保留 create_payment_stats_tab / create_category_stats_tab 等 UI 方法
  - 保留 update_payment_stats / update_category_stats / update_top_stats /
    update_quick_stats 兼容接口

★ 修复23（第 3 批）：
  - _create_stat_card 移除硬编码 white / #e2e8f0 / #64748b，
    改为从 StyleConfig.COLORS 取值，主题切换后卡片颜色正确跟随。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
import logging
from datetime import datetime as dt

from config import StyleConfig
from ledger_base import LedgerBaseMixin
from utils import AsyncTask
from widgets import *  # noqa: F401,F403  (ModernFrame/ModernLabel/... 全量导出)
from widgets import _darken

from ledger_stats_service import (
    summarize, summarize_period, monthly_totals, filter_by_period,
)

logger = logging.getLogger(__name__)


class LedgerStatisticsMixin(LedgerBaseMixin):
    """统计信息功能 Mixin"""

    # ==================== 通用辅助 ====================

    def _safe_set_text(self, widget_attr, text):
        """安全写入 Text 控件，并按行套用统一排版标签

        首行 → 标题；「─」行 → 分隔线；「·」行 → 明细；其余 → 小标题。
        """
        try:
            widget = getattr(self, widget_attr, None)
            if widget is None:
                return
            if not widget.winfo_exists():
                return
            widget.delete("1.0", tk.END)
            widget.insert("1.0", text)
            if not isinstance(widget, tk.Text):
                return
            for i, line in enumerate(str(text).split("\n"), start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                if i == 1:
                    tag = "title"
                elif stripped.startswith("─"):
                    tag = "rule"
                elif stripped.startswith("·"):
                    tag = "row"
                else:
                    tag = "sub"
                widget.tag_add(tag, f"{i}.0", f"{i}.end")
        except Exception as e:
            logger.debug(f"写入 {widget_attr} 失败: {e}")

    @staticmethod
    def _format_breakdown(title, series, total, unit="元",
                          indent="", top_n=None):
        """统一的分类明细格式化（无 emoji，靠「·」与制表位排版）

        参数：
            title:   小标题（如 "收入分类"）
            series:  已排序的 Series（分类 -> 金额）
            total:   合计金额，用于计算占比；<=0 时跳过百分比
            unit:    单位
            top_n:   仅显示前 N 项
        返回：
            list[str]（含小标题行，可直接 join）
        """
        lines = ["", title]
        if series is None or series.empty:
            lines.append("· 暂无记录")
            return lines

        items = series.head(top_n) if top_n else series
        for cat, amt in items.items():
            name = strip_emoji(cat) or "未分类"
            if total and total > 0:
                pct = amt / total * 100
                lines.append(
                    f"· {name}\t{amt:,.2f} {unit}（{pct:.1f}%）")
            else:
                lines.append(f"· {name}\t{amt:,.2f} {unit}")
        return lines

    # ==================== 顶部卡片 ====================

    def _create_stat_card(self, parent, title, icon, color_key,
                          soft_bg, value_attr_name):
        """创建单张指标卡（指标卡新版：图标芯片 + 标题 + 数值 + 说明）

        保留旧签名以便兼容；颜色仍从 StyleConfig 取值。
        """
        accent = StyleConfig.COLORS.get(color_key, PRIMARY)
        card = StatCard(parent, title=title, icon=icon, color=accent,
                        value="￥0.00")
        setattr(self, value_attr_name, card.value_label)
        return card

    # ==================== 界面创建 ====================

    def create_statistics_tab(self):
        """创建统计信息选项卡：KPI 行 + 明细卡（分段页签）"""
        page = ModernFrame(self.notebook, bg=BG)
        self.notebook.add(page, text="📈 统计信息")

        root = tk.Frame(page, bg=BG)
        root.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        # ---------- 5 张指标卡 ----------
        kpi_row = tk.Frame(root, bg=BG)
        kpi_row.pack(fill='x', pady=(0, 14))

        card_configs = [
            ("总收入", "wallet", "success", "income_label", "本期入账"),
            ("支出", "trend", "warning", "expense_label", "本期支出"),
            ("余额", "money", "primary", "balance_label", "收入 - 支出"),
            ("债务", "list", "danger", "debt_label", "待偿还"),
            ("还款", "check", "info", "repayment_label", "已偿还"),
        ]
        for i, (title, icon, color_key, attr, hint) in enumerate(card_configs):
            accent = StyleConfig.COLORS.get(color_key, PRIMARY)
            card = StatCard(kpi_row, title=title, icon=icon, color=accent,
                            value="￥0.00", hint=hint)
            card.pack(side='left', fill='both', expand=True,
                      padx=(0 if i == 0 else 5,
                            0 if i == len(card_configs) - 1 else 5))
            setattr(self, attr, card.value_label)

        # ---------- 明细卡 ----------
        detail = SectionCard(
            root, title="统计明细",
            subtitle="按分类、时间或支付方式查看收支结构",
            icon="chart", accent=StyleConfig.COLORS.get('primary', PRIMARY))
        detail.pack(fill='both', expand=True)

        ModernButton(detail.actions, text="刷新", variant='soft',
                     bg=StyleConfig.COLORS['primary'],
                     font=(FONT, 9), padx=12, pady=4,
                     command=self.update_statistics).pack(side='right')

        self.stats_tabs = SegmentedTabs(detail.content_frame,
                                        bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.pack(fill='both', expand=True)

        category_frame = tk.Frame(self.stats_tabs,
                                  bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.add(category_frame, text="分类统计")

        monthly_frame = tk.Frame(self.stats_tabs,
                                 bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.add(monthly_frame, text="月度总结")

        yearly_frame = tk.Frame(self.stats_tabs,
                                bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.add(yearly_frame, text="年度总结")

        daily_frame = tk.Frame(self.stats_tabs,
                               bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.add(daily_frame, text="每日总结")

        payment_frame = tk.Frame(self.stats_tabs,
                                 bg=StyleConfig.CARD_BACKGROUND)
        self.stats_tabs.add(payment_frame, text="支付方式")

        self.create_category_stats_tab(category_frame)
        self.create_monthly_summary_tab(monthly_frame)
        self.create_yearly_summary_tab(yearly_frame)
        self.create_daily_summary_tab(daily_frame)
        self.create_payment_stats_tab(payment_frame)

        self.update_statistics()

    # ---------- 文本面板通用实现 ----------

    def _make_stats_text(self, parent, attr_name):
        """创建统一样式的报表文本区（白底无边框 + 细滚动条）"""
        wrap = tk.Frame(parent, bg=StyleConfig.CARD_BACKGROUND)
        wrap.pack(fill='both', expand=True)

        text = tk.Text(
            wrap, font=(FONT, 10), wrap='word',
            bg=StyleConfig.CARD_BACKGROUND,
            fg=StyleConfig.TEXT_PRIMARY,
            relief='flat', bd=0, highlightthickness=0,
            padx=2, pady=2, spacing1=2, spacing3=2,
            tabs=("240",), cursor='arrow')
        scrollbar = ttk.Scrollbar(wrap, orient="vertical",
                                  command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y', padx=(6, 0))
        text.pack(side='left', fill='both', expand=True)

        text.tag_configure('title', font=(FONT, 12, "bold"),
                           foreground=StyleConfig.TEXT_PRIMARY,
                           spacing1=2, spacing3=6)
        text.tag_configure('rule', foreground=StyleConfig.BORDER_COLOR)
        text.tag_configure('sub', font=(FONT, 10, "bold"),
                           foreground=StyleConfig.TEXT_SECONDARY,
                           spacing1=10, spacing3=4)
        text.tag_configure('row', foreground=StyleConfig.TEXT_SECONDARY,
                           lmargin1=2, lmargin2=2)
        text.tag_configure('muted', foreground=StyleConfig.TEXT_TERTIARY)

        setattr(self, attr_name, text)
        return text

    def _text_toolbar(self, parent):
        bar = tk.Frame(parent, bg=StyleConfig.CARD_BACKGROUND)
        bar.pack(fill='x', pady=(0, 8))
        return bar

    def _toolbar_label(self, parent, text):
        return tk.Label(parent, text=text, font=(FONT, 9),
                        bg=StyleConfig.CARD_BACKGROUND,
                        fg=StyleConfig.TEXT_TERTIARY)

    def _toolbar_button(self, parent, text, command):
        return ModernButton(parent, text=text, variant='soft',
                            bg=StyleConfig.COLORS['primary'],
                            font=(FONT, 9), padx=12, pady=4,
                            command=command)

    def create_payment_stats_tab(self, parent):
        """创建支付方式统计面板"""
        self._make_stats_text(parent, 'payment_stats_text')

    def create_category_stats_tab(self, parent):
        """创建分类统计面板"""
        self._make_stats_text(parent, 'category_stats_text')

    def create_monthly_summary_tab(self, parent):
        """创建月度总结面板"""
        bar = self._text_toolbar(parent)
        self._toolbar_label(bar, "年月").pack(side='left', padx=(0, 6))

        current_year = dt.now().year
        years = [str(year) for year in range(current_year - 5,
                                             current_year + 1)]
        self.monthly_year_var = tk.StringVar(value=str(current_year))
        ModernCombobox(bar, textvariable=self.monthly_year_var,
                       values=years, width=7).pack(side='left', padx=(0, 6))

        months = [f"{month:02d}" for month in range(1, 13)]
        self.monthly_month_var = tk.StringVar(
            value=f"{dt.now().month:02d}")
        ModernCombobox(bar, textvariable=self.monthly_month_var,
                       values=months, width=5).pack(side='left', padx=(0, 8))

        self._toolbar_button(bar, "查看", self.update_monthly_summary
                             ).pack(side='left')

        self._make_stats_text(parent, 'monthly_stats_text')

    def create_yearly_summary_tab(self, parent):
        """创建年度总结面板"""
        bar = self._text_toolbar(parent)
        self._toolbar_label(bar, "年份").pack(side='left', padx=(0, 6))

        current_year = dt.now().year
        years = [str(year) for year in range(current_year - 5,
                                             current_year + 1)]
        self.yearly_year_var = tk.StringVar(value=str(current_year))
        ModernCombobox(bar, textvariable=self.yearly_year_var,
                       values=years, width=7).pack(side='left', padx=(0, 8))

        self._toolbar_button(bar, "查看", self.update_yearly_summary
                             ).pack(side='left')

        self._make_stats_text(parent, 'yearly_stats_text')

    def create_daily_summary_tab(self, parent):
        """创建每日总结面板"""
        import calendar

        bar = self._text_toolbar(parent)
        self._toolbar_label(bar, "日期").pack(side='left', padx=(0, 6))

        current_year = dt.now().year
        current_month = dt.now().month
        years = [str(year) for year in range(current_year - 5,
                                             current_year + 1)]
        self.daily_year_var = tk.StringVar(value=str(current_year))
        ModernCombobox(bar, textvariable=self.daily_year_var,
                       values=years, width=7).pack(side='left', padx=(0, 5))

        months = [f"{month:02d}" for month in range(1, 13)]
        self.daily_month_var = tk.StringVar(value=f"{current_month:02d}")
        ModernCombobox(bar, textvariable=self.daily_month_var,
                       values=months, width=5).pack(side='left', padx=(0, 5))

        days_in_month = calendar.monthrange(current_year, current_month)[1]
        days = [f"{day:02d}" for day in range(1, days_in_month + 1)]
        self.daily_day_var = tk.StringVar(value=f"{dt.now().day:02d}")
        daily_combo = ModernCombobox(bar, textvariable=self.daily_day_var,
                                     values=days, width=5)
        daily_combo.pack(side='left', padx=(0, 8))

        self._toolbar_button(bar, "查看", self.update_daily_summary
                             ).pack(side='left')

        self._make_stats_text(parent, 'daily_stats_text')

        def update_days(*args):
            try:
                year = int(self.daily_year_var.get())
                month = int(self.daily_month_var.get())
            except (ValueError, AttributeError):
                return
            days_in_month = calendar.monthrange(year, month)[1]
            days = [f"{day:02d}" for day in range(1, days_in_month + 1)]
            daily_combo['values'] = days
            try:
                current_day = int(self.daily_day_var.get())
            except (ValueError, AttributeError):
                current_day = 1
            if current_day > days_in_month:
                self.daily_day_var.set(days[-1])
            else:
                self.daily_day_var.set(f"{current_day:02d}")

        self.daily_year_var.trace_add('write', update_days)
        self.daily_month_var.trace_add('write', update_days)

    # ==================== 顶层统计（重写） ====================

    def update_statistics(self):
        """更新所有统计信息（顶部卡片 + 分类 / 支付方式 Text）"""
        try:
            target_user = self._current_target_user()
            if self.is_admin and not target_user:
                # 管理员未选用户：不阻塞 UI，仅清空
                self._render_top_cards_empty()
                self._safe_set_text("category_stats_text", "请先选择用户")
                self._safe_set_text("payment_stats_text", "请先选择用户")
                return

            def async_calculate():
                df = self._load_merged_ledger_df(target_user)
                return summarize(df)

            def on_done(s, error):
                if error:
                    messagebox.showerror(
                        "错误", f"更新统计信息失败: {error}",
                        parent=self.parent)
                    return
                if s.is_empty:
                    self._render_top_cards_empty()
                    self._safe_set_text("category_stats_text", "暂无数据")
                    self._safe_set_text("payment_stats_text", "暂无数据")
                else:
                    self._render_top_cards(s)
                    self._render_category_stats(s)
                    self._render_payment_stats(s)

            AsyncTask(parent=self.parent, task_func=async_calculate,
                      callback=on_done).start()

        except Exception as e:
            messagebox.showerror("错误", f"更新统计信息失败: {str(e)}",
                                 parent=self.parent)

    # ---------- 卡片渲染 ----------

    def _render_top_cards_empty(self):
        for attr in ("income_label", "expense_label", "balance_label",
                     "debt_label", "repayment_label"):
            lbl = getattr(self, attr, None)
            if lbl is not None:
                try:
                    lbl.config(text="￥0.00")
                except Exception:
                    pass

    def _render_top_cards(self, s):
        mapping = [
            ("income_label", s.total_income),
            ("expense_label", s.total_expense),
            ("balance_label", s.balance),
            ("debt_label", s.total_debt),
            ("repayment_label", s.total_repayment),
        ]
        for attr, val in mapping:
            lbl = getattr(self, attr, None)
            if lbl is not None:
                try:
                    if val < 0:
                        text = f"-￥{abs(val):,.2f}"
                    else:
                        text = f"￥{val:,.2f}"
                    lbl.config(text=text)
                except Exception:
                    pass

    # ---------- 分类统计 Text 渲染 ----------

    def _render_category_stats(self, s):
        if not (hasattr(self, 'category_stats_text')
                and self.category_stats_text):
            return
        lines = ["分类统计",
                 f"总收入　¥{s.total_income:,.2f}"
                 f"　　总支出　¥{s.total_expense:,.2f}"]
        lines += self._format_breakdown(
            "收入分类", s.income_by_category, s.total_income)
        lines += self._format_breakdown(
            "支出分类", s.expense_by_category, s.total_expense)

        lines.append("")
        lines.append("支出集中度")
        if s.expense_by_category is not None and not s.expense_by_category.empty:
            top_cat = s.expense_by_category.index[0]
            top_amt = float(s.expense_by_category.iloc[0])
            top_pct = (top_amt / s.total_expense * 100
                       if s.total_expense > 0 else 0)
            lines.append(f"· 最大支出项　{top_cat}　{top_pct:.1f}%")
            for i, (cat, amt) in enumerate(
                    s.expense_by_category.head(5).items(), 1):
                pct = (amt / s.total_expense * 100
                       if s.total_expense > 0 else 0)
                lines.append(
                    f"· 第{i}名　{cat}\t{amt:,.2f} 元（{pct:.1f}%）")
        else:
            lines.append("· 暂无支出数据")

        self._safe_set_text("category_stats_text", "\n".join(lines))

    # ---------- 支付方式 Text 渲染 ----------

    def _render_payment_stats(self, s):
        if not (hasattr(self, 'payment_stats_text')
                and self.payment_stats_text):
            return
        lines = ["支付方式统计",
                 f"总收入　¥{s.total_income:,.2f}"
                 f"　　总支出　¥{s.total_expense:,.2f}"]
        lines += self._format_breakdown(
            "收入 · 支付方式", s.income_by_payment, s.total_income)
        lines += self._format_breakdown(
            "支出 · 支付方式", s.expense_by_payment, s.total_expense)
        lines += self._format_breakdown(
            "债务 · 支付方式", s.debt_by_payment, s.total_debt)
        lines += self._format_breakdown(
            "还款 · 支付方式", s.repayment_by_payment, s.total_repayment)

        lines.append("")
        lines.append("支付方式使用频次")
        if s.payment_frequency is not None and not s.payment_frequency.empty:
            total = s.record_count or 1
            for i, (pay, cnt) in enumerate(
                    s.payment_frequency.head(8).items(), 1):
                pct = cnt / total * 100
                lines.append(f"· {pay}\t{cnt} 次（{pct:.1f}%）")
        else:
            lines.append("· 暂无数据")

        self._safe_set_text("payment_stats_text", "\n".join(lines))

    # ==================== 月度总结（重写） ====================

    def update_monthly_summary(self):
        try:
            year = int(self.monthly_year_var.get())
            month = int(self.monthly_month_var.get())
        except (ValueError, AttributeError):
            return

        target_user = self._current_target_user()

        def task():
            df = self._load_merged_ledger_df(target_user)
            period_df = filter_by_period(df, year=year, month=month)
            return year, month, summarize(period_df)

        def done(result, error):
            if error:
                self._safe_set_text('monthly_stats_text',
                                    f"生成月度总结失败: {error}")
                return
            year, month, s = result
            if s.is_empty:
                self._safe_set_text(
                    'monthly_stats_text',
                    f"{year}年{month:02d}月暂无数据")
                return

            lines = [
                f"{year} 年 {month:02d} 月收支总结",
                f"· 总收入\t{s.total_income:,.2f} 元",
                f"· 总支出\t{s.total_expense:,.2f} 元",
                f"· 总债务\t{s.total_debt:,.2f} 元",
                f"· 总还款\t{s.total_repayment:,.2f} 元",
                f"· 月结余\t{s.balance:,.2f} 元",
            ]
            lines += self._format_breakdown(
                "收入分类", s.income_by_category, s.total_income)
            lines += self._format_breakdown(
                "支出分类", s.expense_by_category, s.total_expense)
            lines += self._format_breakdown(
                "债务分类", s.debt_by_category, s.total_debt)
            lines += self._format_breakdown(
                "还款分类", s.repayment_by_category, s.total_repayment)

            self._safe_set_text('monthly_stats_text', "\n".join(lines))

        self._safe_set_text('monthly_stats_text',
                            f"正在生成{year}年{month:02d}月总结...")
        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    # ==================== 年度总结（重写） ====================

    def update_yearly_summary(self):
        try:
            year = int(self.yearly_year_var.get())
        except (ValueError, AttributeError):
            return

        target_user = self._current_target_user()

        def task():
            df = self._load_merged_ledger_df(target_user)
            period_df = filter_by_period(df, year=year)
            return year, summarize(period_df), monthly_totals(df, year)

        def done(result, error):
            if error:
                self._safe_set_text('yearly_stats_text',
                                    f"生成年度总结失败: {error}")
                return
            year, s, monthly = result
            if s.is_empty:
                self._safe_set_text('yearly_stats_text', f"{year}年暂无数据")
                return

            lines = [
                f"{year} 年收支总结",
                f"· 年收入\t{s.total_income:,.2f} 元",
                f"· 年支出\t{s.total_expense:,.2f} 元",
                f"· 年债务\t{s.total_debt:,.2f} 元",
                f"· 年还款\t{s.total_repayment:,.2f} 元",
                f"· 年结余\t{s.balance:,.2f} 元",
                "",
                "月度明细",
            ]
            for st in monthly:
                lines.append(
                    f"· {st['month']} 月\t"
                    f"收入 {st['income']:,.2f}　"
                    f"支出 {st['expense']:,.2f}　"
                    f"结余 {st['balance']:,.2f}")

            lines += self._format_breakdown(
                "收入分类", s.income_by_category, s.total_income)
            lines += self._format_breakdown(
                "支出分类", s.expense_by_category, s.total_expense)

            self._safe_set_text('yearly_stats_text', "\n".join(lines))

        self._safe_set_text('yearly_stats_text',
                            f"正在生成{year}年总结...")
        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    # ==================== 每日总结（重写） ====================

    def update_daily_summary(self):
        try:
            year = int(self.daily_year_var.get())
            month = int(self.daily_month_var.get())
            day = int(self.daily_day_var.get())
        except (ValueError, AttributeError):
            return
        date_str = f"{year}-{month:02d}-{day:02d}"

        target_user = self._current_target_user()

        def task():
            df = self._load_merged_ledger_df(target_user)
            period_df = filter_by_period(df, year=year, month=month, day=day)
            return date_str, summarize(period_df, by_payment=False), period_df

        def done(result, error):
            if error:
                self._safe_set_text('daily_stats_text',
                                    f"生成每日总结失败: {error}")
                return
            date_str, s, period_df = result
            if s.is_empty:
                self._safe_set_text('daily_stats_text',
                                    f"{date_str} 暂无数据")
                return

            lines = [
                f"{date_str} 收支总结",
                f"· 日收入\t{s.total_income:,.2f} 元",
                f"· 日支出\t{s.total_expense:,.2f} 元",
                f"· 日债务\t{s.total_debt:,.2f} 元",
                f"· 日还款\t{s.total_repayment:,.2f} 元",
                f"· 日结余\t{s.balance:,.2f} 元",
                "",
            ]

            def _append_records(title, rtype):
                lines.append(title)
                sub = period_df[period_df["类型"] == rtype] \
                    if "类型" in period_df.columns else pd.DataFrame()
                if sub.empty:
                    lines.append("· 暂无记录")
                else:
                    for _, row in sub.iterrows():
                        tm = row.get("时间", "")
                        suffix = (f"　{tm}"
                                  if tm and str(tm).strip() else "")
                        lines.append(
                            f"· {row['分类']}\t"
                            f"{row['金额']:,.2f} 元{suffix}")
                lines.append("")

            _append_records("收入记录", "收入")
            _append_records("支出记录", "支出")
            _append_records("债务记录", "债务")
            _append_records("还款记录", "还款")

            self._safe_set_text('daily_stats_text', "\n".join(lines))

        self._safe_set_text('daily_stats_text',
                            f"正在生成{date_str}总结...")
        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    # ==================== 兼容接口（保留） ====================

    def update_payment_stats(self, df):
        """更新支付方式统计（保留兼容）"""
        try:
            s = summarize(df, by_category=False, by_payment=True)
            self._render_payment_stats(s)
        except Exception as e:
            self._safe_set_text('payment_stats_text',
                                f"支付方式统计失败: {e}")

    def update_category_stats(self, df):
        """更新分类统计（保留兼容）"""
        try:
            s = summarize(df, by_category=True, by_payment=False)
            self._render_category_stats(s)
        except Exception as e:
            self._safe_set_text('category_stats_text',
                                f"分类统计失败: {e}")

    def update_top_stats(self):
        """更新顶部统计卡片（保留兼容，同步版本）"""
        try:
            target_user = self._current_target_user()
            df = self._load_merged_ledger_df(target_user)
            s = summarize(df, by_category=False, by_payment=False)
            if s.is_empty:
                self._render_top_cards_empty()
            else:
                self._render_top_cards(s)
        except Exception as e:
            logger.error(f"更新顶部统计失败: {e}")

    def update_quick_stats(self):
        """更新快速统计（保留兼容）"""
        try:
            total_income = 0.0
            total_expense = 0.0
            for record in self.current_data:
                amount_str = record[2]
                amount = float(str(amount_str).replace('￥', '')
                               .replace('元', '').strip() or 0)
                if record[1] == "收入":
                    total_income += amount
                else:
                    total_expense += amount
            balance = total_income - total_expense
            stats_text = f"💰 总收入: {total_income:.2f} 元\n"
            stats_text += f"💸 总支出: {total_expense:.2f} 元\n"
            stats_text += f"💎 余额: {balance:.2f} 元"
            if hasattr(self, 'quick_stats_label'):
                self.quick_stats_label.config(text=stats_text)
        except Exception as e:
            logger.error(f"更新快速统计失败: {e}")


