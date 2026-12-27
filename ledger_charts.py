# -*- coding: utf-8 -*-
"""图表分析 Mixin - 11 种图表类型

线程安全策略：后台线程只准备 numpy/pandas 数据；主线程根据数据创建 Figure 并绘图。

★ 修复6：generate_chart 增加控件存在性检查，
  避免图表选项卡未创建时 AttributeError。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import numpy as np
import pandas as pd
import logging
from datetime import datetime as dt

import matplotlib
matplotlib.use('TkAgg')
from matplotlib.figure import Figure
import matplotlib.pyplot as plt
import matplotlib.cm as cm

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

from config import StyleConfig
from ledger_base import LedgerBaseMixin
from utils import AsyncTask, strip_emoji
from widgets import (ModernFrame, ModernLabel, ModernButton, ModernCombobox,
                     CardFrame, SectionCard)

logger = logging.getLogger(__name__)


class LedgerChartsMixin(LedgerBaseMixin):
    """图表分析功能 Mixin"""

    def create_charts_tab(self):
        """图表分析页：顶部紧凑工具条 + 整块图表卡"""
        charts_frame = ModernFrame(self.notebook, bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(charts_frame, text="📊 图表分析")

        charts_container = tk.Frame(charts_frame,
                                    bg=StyleConfig.BACKGROUND_COLOR)
        charts_container.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        # ---------- 工具条 ----------
        toolbar = tk.Frame(charts_container, bg=StyleConfig.BACKGROUND_COLOR)
        toolbar.pack(fill='x', pady=(0, 12))

        tk.Label(toolbar, text="图表类型", font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 6))

        self.chart_type_var = tk.StringVar(value="月度收支趋势")
        chart_types = [
            "月度收支趋势", "支出分类柱形图", "收入分类条形图", "年度对比",
            "支付方式支出分布", "支付方式收入分布", "月度收支对比折线图",
            "分类趋势图", "周度收支分析", "债务趋势图", "还款趋势图"
        ]
        chart_type_combo = ModernCombobox(toolbar,
                                          textvariable=self.chart_type_var,
                                          values=chart_types, width=18)
        chart_type_combo.pack(side='left', padx=(0, 14))

        tk.Label(toolbar, text="年份", font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left', padx=(0, 6))

        self.chart_year_var = tk.StringVar(value=str(dt.now().year))
        years = [str(y) for y in range(dt.now().year - 5, dt.now().year + 1)]
        chart_year_combo = ModernCombobox(toolbar,
                                          textvariable=self.chart_year_var,
                                          values=years, width=7)
        chart_year_combo.pack(side='left', padx=(0, 12))

        ModernButton(toolbar, text="生成图表", command=self.generate_chart,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=14, pady=5).pack(side='left')

        ModernButton(toolbar, text="导出图片",
                     variant='ghost',
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9), padx=12, pady=5,
                     command=self.export_chart_image).pack(side='left',
                                                           padx=(8, 0))

        self.chart_hint = tk.Label(
            toolbar, text="切换类型后点击生成，图表自动适配窗口",
            font=(StyleConfig.FONT_FAMILY, 8),
            bg=StyleConfig.BACKGROUND_COLOR,
            fg=StyleConfig.TEXT_TERTIARY)
        self.chart_hint.pack(side='right')

        # ---------- 图表卡 ----------
        chart_display_frame = SectionCard(
            charts_container, title="图表展示",
            subtitle="数据来自当前账本，含收入 / 支出 / 债务 / 还款四类",
            icon="chart", accent=StyleConfig.PRIMARY_COLOR,
            padding=12)
        chart_display_frame.pack(fill='both', expand=True)

        self.chart_canvas_frame = tk.Frame(
            chart_display_frame.content_frame,
            bg=StyleConfig.CARD_BACKGROUND)
        self.chart_canvas_frame.pack(fill='both', expand=True)

        # 首次进入自动出图，避免空白页
        try:
            self.parent.after(1200, lambda: self.generate_chart(silent=True))
        except Exception:
            pass

    # ---------- 图表外观统一 ----------

    _COLOR_MAP = {
        '#27ae60': '#34d399', 'green': '#34d399', '#2ecc71': '#34d399',
        '#1abc9c': '#2dd4bf',
        '#e74c3c': '#f87171', 'red': '#f87171', '#c0392b': '#ef4444',
        'blue': '#60a5fa', '#3498db': '#60a5fa', '#2980b9': '#3b82f6',
        'orange': '#fbbf24', '#e67e22': '#fbbf24', '#f39c12': '#fbbf24',
        'purple': '#a78bfa', '#9b59b6': '#a78bfa',
        '#6366f1': '#6366f1',
    }

    def _soften_colors(self, ax):
        """把旧代码里的高饱和绿色/红色替换为柔和主题色"""
        def to_hex(color):
            try:
                r, g, b = color[:3]
                return "#{:02x}{:02x}{:02x}".format(
                    int(r * 255), int(g * 255), int(b * 255))
            except Exception:
                return None

        for patch in ax.patches:
            try:
                hex_color = to_hex(patch.get_facecolor())
                if patch.get_facecolor()[3] < 0.05:
                    continue
                new = self._COLOR_MAP.get(hex_color)
                if new:
                    patch.set_facecolor(new)
                    patch.set_edgecolor(new)
                    patch.set_alpha(0.95)
            except Exception:
                continue
        for line in ax.get_lines():
            try:
                hex_color = to_hex(line.get_color())
                new = self._COLOR_MAP.get(hex_color)
                if new:
                    line.set_color(new)
            except Exception:
                continue

    def _style_figure(self, fig, ax):
        """统一图表外观：白底、淡网格、去上右轴、左对齐标题"""
        try:
            fig.patch.set_facecolor('#ffffff')
            ax.set_facecolor('#ffffff')
            for name in ('top', 'right'):
                if name in ax.spines:
                    ax.spines[name].set_visible(False)
            for name in ('left', 'bottom'):
                if name in ax.spines:
                    ax.spines[name].set_color('#e2e8f0')
                    ax.spines[name].set_linewidth(1)
            ax.tick_params(colors='#64748b', labelsize=9, length=0)
            try:
                aspect = ax.get_aspect()
            except Exception:
                aspect = 'auto'
            if aspect != 1.0:
                ax.grid(True, color='#eef2f7', linewidth=0.9, axis='both')
                ax.set_axisbelow(True)

            self._soften_colors(ax)

            title = ax.get_title()
            if title:
                # matplotlib 的 center / left 标题是两套 artist，先清掉居中那套
                ax.set_title('')
                ax.set_title(title, fontsize=12, color='#0f172a',
                             loc='left', pad=12)

            legend = ax.get_legend()
            if legend is not None:
                legend.set_frame_on(False)
                for text_item in legend.get_texts():
                    text_item.set_color('#475569')
                    text_item.set_fontsize(9)
            fig.tight_layout()
        except Exception as e:
            logger.debug(f"统一图表样式失败: {e}")

    def export_chart_image(self):
        """把当前图表导出为 PNG"""
        try:
            fig = getattr(self, '_current_figure', None)
            if fig is None:
                messagebox.showinfo("提示", "请先生成图表", parent=self.parent)
                return
            from tkinter import filedialog
            path = filedialog.asksaveasfilename(
                parent=self.parent, title="导出图表",
                defaultextension=".png",
                filetypes=[("PNG 图片", "*.png")])
            if not path:
                return
            fig.savefig(path, dpi=200, facecolor='#ffffff',
                        bbox_inches='tight')
            messagebox.showinfo("完成", "图表已导出", parent=self.parent)
        except Exception as e:
            messagebox.showerror("错误", f"导出失败: {e}",
                                 parent=self.parent)

    def generate_chart(self, silent=False):
        """生成图表 - 异步数据准备 + 主线程绘图

        ★ 修复6：图表控件未就绪时提示并返回，避免 AttributeError。
        """
        def _notify(kind, msg):
            """静默模式下只写日志，避免自动出图时弹窗打扰"""
            if silent:
                logger.info(msg)
                return
            if kind == "error":
                messagebox.showerror("错误", msg, parent=self.parent)
            else:
                messagebox.showwarning("提示", msg, parent=self.parent)

        try:
            # ★ 修复6：控件存在性检查
            if (not hasattr(self, 'chart_canvas_frame')
                    or not self.chart_canvas_frame):
                _notify("warning", "图表选项卡尚未就绪")
                return

            try:
                if not self.chart_canvas_frame.winfo_exists():
                    _notify("warning", "图表选项卡已关闭")
                    return
            except Exception as e:
                logger.debug(f"检查图表控件失败: {e}")
                return

            if (not hasattr(self, 'chart_type_var')
                    or not hasattr(self, 'chart_year_var')):
                _notify("warning", "图表选项尚未就绪")
                return

            for widget in self.chart_canvas_frame.winfo_children():
                widget.destroy()

            loading_label = tk.Label(self.chart_canvas_frame,
                                     text="正在生成图表…",
                                     font=(StyleConfig.FONT_FAMILY, 10),
                                     bg=StyleConfig.CARD_BACKGROUND,
                                     fg=StyleConfig.TEXT_TERTIARY)
            loading_label.pack(expand=True)

            # ★ 统一用 _current_target_user() 解析目标用户
            if self.is_admin:
                target_user = self._current_target_user()
                if not target_user:
                    _notify("error", "请先选择用户")
                    loading_label.destroy()
                    return
                if target_user not in self.ledger_data_files:
                    _notify("error", f"用户 {target_user} 的数据文件不存在")
                    loading_label.destroy()
                    return
                data_file = self.ledger_data_files[target_user]
            else:
                data_file = self.ledger_data_file

            chart_type = self.chart_type_var.get()
            year = int(self.chart_year_var.get())

            def prepare_data():
                """后台线程：仅准备数据，不做任何 matplotlib 操作"""
                df = self._safe_read_excel(data_file)
                if df is None:
                    df = pd.DataFrame()
                df = df.copy()

                if df.empty:
                    return {'empty': True, 'chart_type': chart_type,
                            'year': year, 'df': df}

                if '日期' in df.columns:
                    df['日期'] = df['日期'].astype(str).str.strip()
                    valid_mask = df['日期'].str.match(r'^\d{4}-\d{2}-\d{2}$')
                    df = df[valid_mask].copy().reset_index(drop=True)

                if '金额' in df.columns:
                    df['金额'] = pd.to_numeric(df['金额'],
                                               errors='coerce').fillna(0)

                if '类型' in df.columns:
                    df['类型'] = df['类型'].astype(str).str.strip()
                    valid_types = ['收入', '支出', '债务', '还款']
                    df = df[df['类型'].isin(valid_types)].copy().reset_index(drop=True)

                return {'empty': False, 'chart_type': chart_type,
                        'year': year, 'df': df}

            def on_chart_completed(result, error):
                try:
                    loading_label.destroy()
                except Exception as e:
                    logger.debug(f"销毁加载标签失败: {e}")

                if error:
                    _notify("error", f"生成图表失败: {error}")
                    return

                try:
                    fig = Figure(figsize=(10, 6), dpi=100,
                                 facecolor="#ffffff")
                    ax = fig.add_subplot(111)

                    if result.get('empty', False):
                        ax.text(0.5, 0.5, '暂无数据', ha='center', va='center',
                                transform=ax.transAxes, fontsize=14)
                    else:
                        df = result['df']
                        year = result['year']
                        ct = result['chart_type']
                        try:
                            if ct == "月度收支趋势":
                                self.create_monthly_trend_chart(df, year, fig, ax)
                            elif ct == "支出分类柱形图":
                                self.create_expense_bar_chart(df, year, fig, ax)
                            elif ct == "收入分类条形图":
                                self.create_income_bar_chart(df, year, fig, ax)
                            elif ct == "年度对比":
                                self.create_year_comparison_chart(df, fig, ax)
                            elif ct == "支付方式支出分布":
                                self.create_payment_expense_chart(df, year, fig, ax)
                            elif ct == "支付方式收入分布":
                                self.create_payment_income_chart(df, year, fig, ax)
                            elif ct == "月度收支对比折线图":
                                self.create_monthly_income_expense_line_chart(df, year, fig, ax)
                            elif ct == "分类趋势图":
                                self.create_category_trend_chart(df, year, fig, ax)
                            elif ct == "周度收支分析":
                                self.create_weekly_analysis_chart(df, year, fig, ax)
                            elif ct == "债务趋势图":
                                self.create_debt_trend_chart(df, year, fig, ax)
                            elif ct == "还款趋势图":
                                self.create_repayment_trend_chart(df, year, fig, ax)
                        except Exception as e:
                            logger.error(f"绘制图表失败: {e}")
                            ax.text(0.5, 0.5, f'绘制失败: {e}',
                                    ha='center', va='center',
                                    transform=ax.transAxes, fontsize=12)

                    self._style_figure(fig, ax)
                    self._current_figure = fig

                    if FigureCanvasTkAgg is not None:
                        canvas = FigureCanvasTkAgg(fig, self.chart_canvas_frame)
                        canvas.draw()
                        canvas.get_tk_widget().pack(fill='both', expand=True)
                    else:
                        error_label = tk.Label(
                            self.chart_canvas_frame,
                            text="图表功能不可用（matplotlib 后端未正确加载）",
                            font=(StyleConfig.FONT_FAMILY, 10),
                            bg=StyleConfig.CARD_BACKGROUND,
                            fg=StyleConfig.DANGER_COLOR)
                        error_label.pack(expand=True)
                except Exception as e:
                    logger.error(f"渲染图表失败: {e}")
                    _notify("error", f"渲染图表失败: {e}")

            AsyncTask(
                parent=self.parent,
                task_func=prepare_data,
                callback=on_chart_completed
            ).start()

        except Exception as e:
            _notify("error", f"生成图表失败: {e}")

    # ==================== 各图表实现 ====================
    # 以下各绘图方法保持原样，未做修改

    def create_monthly_trend_chart(self, df, year, fig, ax):
        if df.empty or '日期' not in df.columns:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年月度收支趋势')
            return

        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year))
        monthly_data = df[mask]
        if monthly_data.empty:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年月度收支趋势')
            return

        mask_month = monthly_data['日期'].str.slice(5, 7).notna()
        monthly_data_with_month = monthly_data[mask_month]
        if monthly_data_with_month.empty:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年月度收支趋势')
            return

        monthly_trend = monthly_data_with_month.groupby(
            [monthly_data_with_month['日期'].str.slice(5, 7).astype(int), '类型']
        )['金额'].sum().unstack(fill_value=0)

        months = range(1, 13)
        income = [monthly_trend.loc[m, '收入']
                  if '收入' in monthly_trend.columns and m in monthly_trend.index
                  else 0 for m in months]
        expense = [monthly_trend.loc[m, '支出']
                   if '支出' in monthly_trend.columns and m in monthly_trend.index
                   else 0 for m in months]

        width = 0.35
        x = np.arange(len(months))

        ax.bar(x - width / 2, income, width, label='收入',
               color='#27ae60', alpha=0.8)
        ax.bar(x + width / 2, expense, width, label='支出',
               color='#e74c3c', alpha=0.8)

        ax.set_xlabel('月份')
        ax.set_ylabel('金额 (元)')
        ax.set_title(f'{year}年月度收支趋势')
        ax.set_xticks(x)
        ax.set_xticklabels([f'{m}月' for m in months])
        ax.legend()
        ax.grid(True, alpha=0.3)

        max_val = max(max(income), max(expense)) if (income or expense) else 0
        for i, v in enumerate(income):
            if v > 0 and max_val > 0:
                ax.text(i - width / 2, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        for i, v in enumerate(expense):
            if v > 0 and max_val > 0:
                ax.text(i + width / 2, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        fig.tight_layout()

    def create_expense_bar_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year)
                & (df['类型'] == '支出'))
        expense_data = df[mask]
        if expense_data.empty:
            ax.text(0.5, 0.5, f'{year}年无支出数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年支出分类分布')
            return

        category_expense = expense_data.groupby('分类')['金额'].sum().sort_values(
            ascending=False)
        category_expense.index = [strip_emoji(x) for x in category_expense.index]

        total_expense = category_expense.sum()
        percentages = [(amount / total_expense * 100)
                       for amount in category_expense.values]

        categories = category_expense.index
        amounts = category_expense.values

        bars = ax.bar(range(len(categories)), amounts,
                      color=cm.Set3(np.linspace(0, 1, len(categories))))

        ax.set_xticks(range(len(categories)))
        ax.set_xticklabels(categories, rotation=45, ha='right')

        for i, (bar, amount, percentage) in enumerate(
                zip(bars, amounts, percentages)):
            height = bar.get_height()
            ax.text(i, height + 5, f'￥{amount:.2f}\n({percentage:.1f}%)',
                    ha='center', va='bottom', fontsize=9, fontweight='bold')

        ax.set_ylabel('金额 (元)')
        ax.set_title(f'{year}年支出分类分布')
        ax.grid(True, alpha=0.3, axis='y')
        fig.tight_layout()

    def create_income_bar_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year)
                & (df['类型'] == '收入'))
        income_data = df[mask]
        if income_data.empty:
            ax.text(0.5, 0.5, f'{year}年无收入数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年收入分类分布')
            return

        category_income = income_data.groupby('分类')['金额'].sum().sort_values(
            ascending=False)
        category_income.index = [strip_emoji(x) for x in category_income.index]

        total_income = category_income.sum()
        percentages = [(amount / total_income * 100)
                       for amount in category_income.values]

        categories = category_income.index
        amounts = category_income.values

        ax.barh(range(len(categories)), amounts,
                color=cm.Pastel1(np.linspace(0, 1, len(categories))))

        ax.set_yticks(range(len(categories)))
        ax.set_yticklabels(categories)

        max_amount = max(amounts) if len(amounts) else 0
        for i, (amount, percentage) in enumerate(zip(amounts, percentages)):
            x_pos = amount + (max_amount * 0.01 if max_amount > 0 else 0)
            ax.text(x_pos, i, f'{amount:.2f}元\n({percentage:.1f}%)',
                    va='center', fontsize=9, fontweight='bold')

        ax.set_xlabel('金额 (元)')
        ax.set_title(f'{year}年收入分类分布')
        ax.grid(True, alpha=0.3, axis='x')
        fig.tight_layout()

    def create_year_comparison_chart(self, df, fig, ax):
        year_strings = df['日期'].str.slice(0, 4).dropna()
        if year_strings.empty:
            ax.text(0.5, 0.5, '数据不足，需要至少两年的数据',
                    ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title('年度收支对比')
            return

        years = sorted(year_strings.unique().astype(int))
        if len(years) < 2:
            ax.text(0.5, 0.5, '数据不足，需要至少两年的数据',
                    ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title('年度收支对比')
            return

        year_data = []
        for year in years:
            year_df = df[df['日期'].str.slice(0, 4).astype(int) == year]
            income = year_df[year_df['类型'] == '收入']['金额'].sum()
            expense = year_df[year_df['类型'] == '支出']['金额'].sum()
            year_data.append({'year': year, 'income': income,
                              'expense': expense, 'balance': income - expense})

        year_data = pd.DataFrame(year_data)

        x = np.arange(len(years))
        width = 0.25

        ax.bar(x - width, year_data['income'], width, label='收入',
               color='#27ae60', alpha=0.8)
        ax.bar(x, year_data['expense'], width, label='支出',
               color='#e74c3c', alpha=0.8)
        ax.bar(x + width, year_data['balance'], width, label='结余',
               color='#4a6baf', alpha=0.8)

        ax.set_xlabel('年份')
        ax.set_ylabel('金额 (元)')
        ax.set_title('年度收支对比')
        ax.set_xticks(x)
        ax.set_xticklabels([f'{year}年' for year in years])
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()

    def create_payment_expense_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year)
                & (df['类型'] == '支出'))
        expense_data = df[mask]
        if expense_data.empty:
            ax.text(0.5, 0.5, f'{year}年无支出数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年支付方式支出分布')
            return

        payment_expense = expense_data.groupby('支付方式')['金额'].sum().sort_values(
            ascending=False)
        payment_expense.index = [strip_emoji(x) for x in payment_expense.index]

        colors = cm.Set3(np.linspace(0, 1, len(payment_expense)))
        wedges, texts, autotexts = ax.pie(
            payment_expense.values, labels=payment_expense.index,
            autopct='%1.1f%%', startangle=90, colors=colors)

        for autotext in autotexts:
            autotext.set_color('white')
            autotext.set_fontweight('bold')

        ax.set_title(f'{year}年支付方式支出分布', fontsize=14, fontweight='bold')

        ax.legend(wedges,
                  [f'{label}: ￥{value:.2f}'
                   for label, value in zip(payment_expense.index,
                                           payment_expense.values)],
                  title="支付方式", loc="center left",
                  bbox_to_anchor=(1, 0, 0.5, 1))
        fig.tight_layout()

    def create_payment_income_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year)
                & (df['类型'] == '收入'))
        income_data = df[mask]
        if income_data.empty:
            ax.text(0.5, 0.5, f'{year}年无收入数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年支付方式收入分布')
            return

        payment_income = income_data.groupby('支付方式')['金额'].sum().sort_values(
            ascending=False)
        payment_income.index = [strip_emoji(x) for x in payment_income.index]

        colors = cm.Pastel1(np.linspace(0, 1, len(payment_income)))
        wedges, texts, autotexts = ax.pie(
            payment_income.values, labels=payment_income.index,
            autopct='%1.1f%%', startangle=90, colors=colors)

        for autotext in autotexts:
            autotext.set_color('black')
            autotext.set_fontweight('bold')

        ax.set_title(f'{year}年支付方式收入分布', fontsize=14, fontweight='bold')

        ax.legend(wedges,
                  [f'{label}: {value:.2f}元'
                   for label, value in zip(payment_income.index,
                                           payment_income.values)],
                  title="支付方式", loc="center left",
                  bbox_to_anchor=(1, 0, 0.5, 1))
        fig.tight_layout()

    def create_monthly_income_expense_line_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year))
        monthly_data = df[mask]
        if monthly_data.empty:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年月度收支对比')
            return

        mask_month = monthly_data['日期'].str.slice(5, 7).notna()
        monthly_data_with_month = monthly_data[mask_month]
        if monthly_data_with_month.empty:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年月度收支对比')
            return

        monthly_trend = monthly_data_with_month.groupby(
            [monthly_data_with_month['日期'].str.slice(5, 7).astype(int), '类型']
        )['金额'].sum().unstack(fill_value=0)

        months = list(range(1, 13))
        income = [monthly_trend.loc[m, '收入']
                  if '收入' in monthly_trend.columns and m in monthly_trend.index
                  else 0 for m in months]
        expense = [monthly_trend.loc[m, '支出']
                   if '支出' in monthly_trend.columns and m in monthly_trend.index
                   else 0 for m in months]

        ax.plot(months, income, marker='o', linestyle='-', linewidth=2,
                color='#27ae60', label='收入')
        ax.plot(months, expense, marker='s', linestyle='-', linewidth=2,
                color='#e74c3c', label='支出')

        ax.set_xlabel('月份')
        ax.set_ylabel('金额 (元)')
        ax.set_title(f'{year}年月度收支对比')
        ax.set_xticks(months)
        ax.set_xticklabels([f'{m}月' for m in months])
        ax.legend()
        ax.grid(True, alpha=0.3)

        max_val = max(max(income), max(expense)) if (income or expense) else 0
        for i, v in enumerate(income):
            if v > 0 and max_val > 0:
                ax.text(i + 1, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        for i, v in enumerate(expense):
            if v > 0 and max_val > 0:
                ax.text(i + 1, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        fig.tight_layout()

    def create_category_trend_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year)
                & (df['类型'] == '支出'))
        expense_data = df[mask]
        if expense_data.empty:
            ax.text(0.5, 0.5, f'{year}年无支出数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年分类趋势')
            return

        mask_month = expense_data['日期'].str.slice(5, 7).notna()
        expense_data_with_month = expense_data[mask_month]
        if expense_data_with_month.empty:
            ax.text(0.5, 0.5, f'{year}年无支出数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年分类趋势')
            return

        top_categories = expense_data_with_month.groupby('分类')['金额'].sum(
        ).sort_values(ascending=False).head(5).index

        months = list(range(1, 13))
        colors = cm.Set1(np.linspace(0, 1, len(top_categories)))

        for i, category in enumerate(top_categories):
            category_data = expense_data_with_month[
                expense_data_with_month['分类'] == category]
            monthly_category = category_data.groupby(
                category_data['日期'].str.slice(5, 7).astype(int))['金额'].sum()
            category_amounts = [monthly_category.loc[m]
                                if m in monthly_category.index else 0
                                for m in months]
            ax.plot(months, category_amounts, marker='o', linestyle='-',
                    linewidth=2, color=colors[i], label=strip_emoji(category))

        ax.set_xlabel('月份')
        ax.set_ylabel('金额 (元)')
        ax.set_title(f'{year}年支出分类趋势（前5类）')
        ax.set_xticks(months)
        ax.set_xticklabels([f'{m}月' for m in months])
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()

    def create_weekly_analysis_chart(self, df, year, fig, ax):
        mask = (df['日期'].str.slice(0, 4).notna()
                & (df['日期'].str.slice(0, 4).astype(int) == year))
        yearly_data = df[mask].copy()
        if yearly_data.empty:
            ax.text(0.5, 0.5, f'{year}年无数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年周度收支分析')
            return

        def parse_date(date_str):
            try:
                return pd.to_datetime(date_str)
            except Exception as e:
                logger.debug(f"日期解析失败 {date_str}: {e}")
                return pd.NaT

        yearly_data['date'] = yearly_data['日期'].apply(parse_date)
        yearly_data = yearly_data.dropna(subset=['date'])

        if yearly_data.empty:
            ax.text(0.5, 0.5, f'{year}年无有效日期数据', ha='center',
                    va='center', transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年周度收支分析')
            return

        yearly_data['week'] = yearly_data['date'].dt.isocalendar().week
        weekly_data = yearly_data.groupby(
            ['week', '类型'])['金额'].sum().unstack(fill_value=0)

        weeks = list(range(1, 54))
        income = [weekly_data.loc[w, '收入']
                  if '收入' in weekly_data.columns and w in weekly_data.index
                  else 0 for w in weeks]
        expense = [weekly_data.loc[w, '支出']
                   if '支出' in weekly_data.columns and w in weekly_data.index
                   else 0 for w in weeks]

        width = 0.8
        x = np.arange(len(weeks))

        ax.bar(x, income, width, label='收入', color='#27ae60', alpha=0.8)
        ax.bar(x, expense, width, label='支出', color='#e74c3c', alpha=0.8,
               bottom=income)

        ax.set_xlabel('周数')
        ax.set_ylabel('金额 (元)')
        ax.set_title(f'{year}年周度收支分析')
        ax.set_xticks(x[::4])
        ax.set_xticklabels([f'第{w}周' for w in weeks[::4]])
        ax.legend()
        ax.grid(True, alpha=0.3)
        fig.tight_layout()

    def create_debt_trend_chart(self, df, year, fig, ax):
        df_filtered = df.dropna(subset=['日期', '类型'])
        df_filtered = df_filtered[
            df_filtered['日期'].astype(str).str.match(r'^\d{4}-\d{2}-\d{2}')]
        if df_filtered.empty:
            ax.text(0.5, 0.5, f'{year}年无债务数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年债务趋势')
            return

        mask = ((df_filtered['日期'].astype(str).str.slice(0, 4).astype(int) == year)
                & (df_filtered['类型'] == '债务'))
        debt_data = df_filtered[mask]
        if debt_data.empty:
            ax.text(0.5, 0.5, f'{year}年无债务数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年债务趋势')
            return

        mask_month = debt_data['日期'].astype(str).str.slice(5, 7).notna()
        debt_data_with_month = debt_data[mask_month]
        if debt_data_with_month.empty:
            ax.text(0.5, 0.5, f'{year}年无债务数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年债务趋势')
            return

        monthly_debt = debt_data_with_month.groupby(
            debt_data_with_month['日期'].astype(str).str.slice(5, 7).astype(int)
        )['金额'].sum()

        months = list(range(1, 13))
        debt_amounts = [monthly_debt.loc[m] if m in monthly_debt.index else 0
                        for m in months]

        ax.plot(months, debt_amounts, marker='o', linestyle='-',
                linewidth=2, color='#9b59b6')

        ax.set_xlabel('月份')
        ax.set_ylabel('债务金额 (元)')
        ax.set_title(f'{year}年债务趋势')
        ax.set_xticks(months)
        ax.set_xticklabels([f'{m}月' for m in months])
        ax.grid(True, alpha=0.3)

        max_val = max(debt_amounts) if debt_amounts else 0
        for i, v in enumerate(debt_amounts):
            if v > 0 and max_val > 0:
                ax.text(i + 1, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        fig.tight_layout()

    def create_repayment_trend_chart(self, df, year, fig, ax):
        df_filtered = df.dropna(subset=['日期', '类型'])
        df_filtered = df_filtered[
            df_filtered['日期'].astype(str).str.match(r'^\d{4}-\d{2}-\d{2}')]
        if df_filtered.empty:
            ax.text(0.5, 0.5, f'{year}年无还款数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年还款趋势')
            return

        mask = ((df_filtered['日期'].astype(str).str.slice(0, 4).astype(int) == year)
                & (df_filtered['类型'] == '还款'))
        repayment_data = df_filtered[mask]
        if repayment_data.empty:
            ax.text(0.5, 0.5, f'{year}年无还款数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年还款趋势')
            return

        mask_month = repayment_data['日期'].astype(str).str.slice(5, 7).notna()
        repayment_data_with_month = repayment_data[mask_month]
        if repayment_data_with_month.empty:
            ax.text(0.5, 0.5, f'{year}年无还款数据', ha='center', va='center',
                    transform=ax.transAxes, fontsize=14)
            ax.set_title(f'{year}年还款趋势')
            return

        monthly_repayment = repayment_data_with_month.groupby(
            repayment_data_with_month['日期'].astype(str).str.slice(5, 7).astype(int)
        )['金额'].sum()

        months = list(range(1, 13))
        repayment_amounts = [monthly_repayment.loc[m]
                             if m in monthly_repayment.index else 0
                             for m in months]

        ax.plot(months, repayment_amounts, marker='o', linestyle='-',
                linewidth=2, color='#27ae60')

        ax.set_xlabel('月份')
        ax.set_ylabel('还款金额 (元)')
        ax.set_title(f'{year}年还款趋势')
        ax.set_xticks(months)
        ax.set_xticklabels([f'{m}月' for m in months])
        ax.grid(True, alpha=0.3)

        max_val = max(repayment_amounts) if repayment_amounts else 0
        for i, v in enumerate(repayment_amounts):
            if v > 0 and max_val > 0:
                ax.text(i + 1, v + max_val * 0.01, f'{v:.0f}',
                        ha='center', va='bottom', fontsize=8)
        fig.tight_layout()
