# -*- coding: utf-8 -*-
"""导出增强模块 - 智能 Excel / Markdown / HTML 报表

依赖：
- openpyxl（pandas 已依赖）
- matplotlib（用于生成 HTML 图表 PNG）
"""

import os
import io
import base64
import logging
from datetime import datetime as dt
import tkinter as tk
from tkinter import ttk, messagebox

import pandas as pd

from config import StyleConfig
from widgets import (ModernFrame, ModernLabel, ModernButton,
                     CardFrame, DateRangeSelector)

logger = logging.getLogger(__name__)


# ============================================================
# 导出选项对话框
# ============================================================

class ExportOptionsDialog(tk.Toplevel):
    """导出选项对话框

    result 结构：
    {
        'start_date': 'YYYY-MM-DD' or None,
        'end_date':   'YYYY-MM-DD' or None,
        'record_types': [...] or [],
        'categories':   [...] or [],
        'users':        [...] or [],
        'fields':       [...],
        'include_summary': bool,
        'include_charts':  bool,
        'include_detail':  bool,
        'styled':          bool,
    }
    """

    RECORD_TYPES = ["收入", "支出", "债务", "还款"]
    DEFAULT_FIELDS = ["记录ID", "日期", "类型", "金额", "分类",
                      "支付方式", "时间", "标签", "创建时间"]

    def __init__(self, parent, is_admin=False,
                 all_users=None, all_categories=None):
        super().__init__(parent)
        self.result = None
        self.is_admin = is_admin
        self.all_users = all_users or []
        self.all_categories = all_categories or []

        self.title("📤 导出选项")
        self.configure(bg=StyleConfig.COLORS['light'])
        self.transient(parent)
        self.grab_set()
        self.resizable(False, False)

        self._build_ui()
        self._center(parent, 560, 760)

    # ---------- 工具 ----------

    def _center(self, parent, w, h):
        try:
            parent.update_idletasks()
            x = parent.winfo_rootx() + max(
                0, (parent.winfo_width() - w) // 2)
            y = parent.winfo_rooty() + max(
                0, (parent.winfo_height() - h) // 2)
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            self.geometry(f"{w}x{h}")

    # ---------- UI ----------

    def _build_ui(self):
        outer = tk.Frame(self, bg=StyleConfig.COLORS['light'])
        outer.pack(fill='both', expand=True)

        canvas = tk.Canvas(outer, bg=StyleConfig.COLORS['light'],
                           highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill='y')
        canvas.pack(side='left', fill='both', expand=True)

        body = tk.Frame(canvas, bg=StyleConfig.COLORS['light'])
        canvas.create_window((0, 0), window=body, anchor='nw')
        body.bind("<Configure>",
                  lambda e: canvas.configure(
                      scrollregion=canvas.bbox("all")))

        tk.Label(body, text="📤 导出选项",
                 font=("微软雅黑", 14, "bold"),
                 bg=StyleConfig.COLORS['light'],
                 fg=StyleConfig.COLORS['dark']
                 ).pack(pady=(16, 8), padx=20, anchor='w')

        # 日期范围
        date_card = CardFrame(body, title="📅 日期范围",
                              bg=StyleConfig.COLORS['white'])
        date_card.pack(fill='x', padx=20, pady=6)
        date_inner = tk.Frame(date_card.content_frame,
                              bg=StyleConfig.COLORS['white'])
        date_inner.pack(fill='x', padx=12, pady=10)
        self.date_range = DateRangeSelector(date_inner, label="",
                                            default_days=365)
        self.date_range.pack(fill='x')

        # 记录类型
        type_card = CardFrame(body, title="💰 记录类型（不勾选=全部）",
                              bg=StyleConfig.COLORS['white'])
        type_card.pack(fill='x', padx=20, pady=6)
        type_inner = tk.Frame(type_card.content_frame,
                              bg=StyleConfig.COLORS['white'])
        type_inner.pack(fill='x', padx=12, pady=10)
        self.type_vars = {}
        for t in self.RECORD_TYPES:
            v = tk.BooleanVar(value=True)
            self.type_vars[t] = v
            tk.Checkbutton(type_inner, text=t, variable=v,
                           bg=StyleConfig.COLORS['white'],
                           activebackground=StyleConfig.COLORS['white'],
                           font=("微软雅黑", 10)
                           ).pack(side=tk.LEFT, padx=10)

        # 分类
        cat_card = CardFrame(body, title="📂 分类（不选=全部）",
                             bg=StyleConfig.COLORS['white'])
        cat_card.pack(fill='x', padx=20, pady=6)
        cat_inner = tk.Frame(cat_card.content_frame,
                             bg=StyleConfig.COLORS['white'])
        cat_inner.pack(fill='x', padx=12, pady=10)

        list_row = tk.Frame(cat_inner, bg=StyleConfig.COLORS['white'])
        list_row.pack(fill='x')
        self.cat_listbox = tk.Listbox(list_row, selectmode=tk.MULTIPLE,
                                      height=5, font=("微软雅黑", 10),
                                      exportselection=False)
        cat_sb = ttk.Scrollbar(list_row, orient='vertical',
                               command=self.cat_listbox.yview)
        self.cat_listbox.configure(yscrollcommand=cat_sb.set)
        cat_sb.pack(side='right', fill='y')
        self.cat_listbox.pack(side='left', fill='both', expand=True)
        for c in self.all_categories:
            self.cat_listbox.insert(tk.END, c)

        cbtn = tk.Frame(cat_inner, bg=StyleConfig.COLORS['white'])
        cbtn.pack(fill='x', pady=(6, 0))
        ModernButton(cbtn, text="全选", bg=StyleConfig.COLORS['primary'],
                     font=("微软雅黑", 9), width=6,
                     command=lambda: self.cat_listbox.select_set(0, tk.END)
                     ).pack(side='left', padx=2)
        ModernButton(cbtn, text="清空", bg=StyleConfig.COLORS['neutral'],
                     font=("微软雅黑", 9), width=6,
                     command=lambda: self.cat_listbox.select_clear(0, tk.END)
                     ).pack(side='left', padx=2)

        # 用户（管理员专用）
        self.user_listbox = None
        if self.is_admin and self.all_users:
            user_card = CardFrame(body, title="👤 用户（不选=全部）",
                                  bg=StyleConfig.COLORS['white'])
            user_card.pack(fill='x', padx=20, pady=6)
            user_inner = tk.Frame(user_card.content_frame,
                                  bg=StyleConfig.COLORS['white'])
            user_inner.pack(fill='x', padx=12, pady=10)
            urow = tk.Frame(user_inner, bg=StyleConfig.COLORS['white'])
            urow.pack(fill='x')
            self.user_listbox = tk.Listbox(urow, selectmode=tk.MULTIPLE,
                                           height=4, font=("微软雅黑", 10),
                                           exportselection=False)
            usb = ttk.Scrollbar(urow, orient='vertical',
                                command=self.user_listbox.yview)
            self.user_listbox.configure(yscrollcommand=usb.set)
            usb.pack(side='right', fill='y')
            self.user_listbox.pack(side='left', fill='both', expand=True)
            for u in self.all_users:
                self.user_listbox.insert(tk.END, u)

            ubtn = tk.Frame(user_inner, bg=StyleConfig.COLORS['white'])
            ubtn.pack(fill='x', pady=(6, 0))
            ModernButton(ubtn, text="全选",
                         bg=StyleConfig.COLORS['primary'],
                         font=("微软雅黑", 9), width=6,
                         command=lambda: self.user_listbox.select_set(0, tk.END)
                         ).pack(side='left', padx=2)
            ModernButton(ubtn, text="清空",
                         bg=StyleConfig.COLORS['neutral'],
                         font=("微软雅黑", 9), width=6,
                         command=lambda: self.user_listbox.select_clear(
                             0, tk.END)
                         ).pack(side='left', padx=2)

        # 导出字段
        field_card = CardFrame(body, title="📋 导出字段",
                               bg=StyleConfig.COLORS['white'])
        field_card.pack(fill='x', padx=20, pady=6)
        field_inner = tk.Frame(field_card.content_frame,
                               bg=StyleConfig.COLORS['white'])
        field_inner.pack(fill='x', padx=12, pady=10)
        self.field_vars = {}
        for i, f in enumerate(self.DEFAULT_FIELDS):
            v = tk.BooleanVar(value=True)
            self.field_vars[f] = v
            tk.Checkbutton(field_inner, text=f, variable=v,
                           bg=StyleConfig.COLORS['white'],
                           activebackground=StyleConfig.COLORS['white'],
                           font=("微软雅黑", 9)
                           ).grid(row=i // 3, column=i % 3,
                                  sticky='w', padx=8, pady=2)

        # 附加内容
        opt_card = CardFrame(body, title="⚙️ 附加内容",
                             bg=StyleConfig.COLORS['white'])
        opt_card.pack(fill='x', padx=20, pady=6)
        opt_inner = tk.Frame(opt_card.content_frame,
                             bg=StyleConfig.COLORS['white'])
        opt_inner.pack(fill='x', padx=12, pady=10)
        self.opt_summary = tk.BooleanVar(value=True)
        self.opt_charts = tk.BooleanVar(value=True)
        self.opt_detail = tk.BooleanVar(value=True)
        self.opt_styled = tk.BooleanVar(value=True)
        for var, txt in [(self.opt_summary, "包含汇总"),
                         (self.opt_charts, "包含图表"),
                         (self.opt_detail, "包含明细"),
                         (self.opt_styled, "Excel 带样式")]:
            tk.Checkbutton(opt_inner, text=txt, variable=var,
                           bg=StyleConfig.COLORS['white'],
                           activebackground=StyleConfig.COLORS['white'],
                           font=("微软雅黑", 10)
                           ).pack(side=tk.LEFT, padx=10)

        # 底部按钮
        btn_bar = tk.Frame(self, bg=StyleConfig.COLORS['light'])
        btn_bar.pack(fill='x', pady=12, padx=20)
        ModernButton(btn_bar, text="✅ 确认",
                     bg=StyleConfig.COLORS['success'],
                     width=10, command=self._on_confirm
                     ).pack(side='right', padx=5)
        ModernButton(btn_bar, text="❌ 取消",
                     bg=StyleConfig.COLORS['neutral'],
                     width=10, command=self.destroy
                     ).pack(side='right', padx=5)

    # ---------- 收集结果 ----------

    def _on_confirm(self):
        start, end = self.date_range.get_date_range()
        valid, err = self.date_range.validate_date_range()
        if not valid:
            messagebox.showerror("错误", err, parent=self)
            return

        types = [t for t, v in self.type_vars.items() if v.get()]
        # 全选等于不筛选
        if len(types) == len(self.RECORD_TYPES):
            types = []

        cats = [self.cat_listbox.get(i)
                for i in self.cat_listbox.curselection()]
        users = []
        if self.user_listbox is not None:
            users = [self.user_listbox.get(i)
                     for i in self.user_listbox.curselection()]

        fields = [f for f, v in self.field_vars.items() if v.get()]
        if not fields:
            messagebox.showerror("错误", "至少选择一个导出字段", parent=self)
            return

        self.result = {
            'start_date': start or None,
            'end_date': end or None,
            'record_types': types,
            'categories': cats,
            'users': users,
            'fields': fields,
            'include_summary': self.opt_summary.get(),
            'include_charts': self.opt_charts.get(),
            'include_detail': self.opt_detail.get(),
            'styled': self.opt_styled.get(),
        }
        self.destroy()


# ============================================================
# 数据过滤
# ============================================================

def apply_export_filters(df, opts):
    """根据选项过滤 DataFrame"""
    if df is None or df.empty:
        return df

    df = df.copy()

    # 日期过滤
    if "日期" in df.columns and (opts.get('start_date') or
                                 opts.get('end_date')):
        dt_series = pd.to_datetime(df["日期"], errors='coerce')
        if opts.get('start_date'):
            start = pd.to_datetime(opts['start_date'])
            df = df[dt_series >= start]
            dt_series = dt_series[df.index]
        if opts.get('end_date'):
            end = pd.to_datetime(opts['end_date'])
            df = df[dt_series <= end]

    if opts.get('record_types') and "类型" in df.columns:
        df = df[df["类型"].isin(opts['record_types'])]

    if opts.get('categories') and "分类" in df.columns:
        df = df[df["分类"].isin(opts['categories'])]

    if opts.get('users') and "_所属用户" in df.columns:
        df = df[df["_所属用户"].isin(opts['users'])]

    # 字段选择
    fields = opts.get('fields') or []
    keep = [f for f in fields if f in df.columns]
    if keep:
        df = df[keep]

    return df.reset_index(drop=True)


# ============================================================
# 带样式 Excel 导出
# ============================================================

def export_styled_excel(df, file_path, opts):
    """生成带样式的 Excel 文件"""
    from openpyxl import Workbook
    from openpyxl.styles import (Font, PatternFill, Alignment,
                                 Border, Side)
    from openpyxl.utils import get_column_letter
    from openpyxl.chart import BarChart, Reference

    wb = Workbook()
    ws = wb.active
    ws.title = "账本明细"

    header_fill = PatternFill("solid", fgColor="6366F1")
    header_font = Font(color="FFFFFF", bold=True, name="微软雅黑")
    income_fill = PatternFill("solid", fgColor="D1FAE5")
    expense_fill = PatternFill("solid", fgColor="FEF3C7")
    debt_fill = PatternFill("solid", fgColor="FEE2E2")
    repay_fill = PatternFill("solid", fgColor="E0F2FE")
    summary_fill = PatternFill("solid", fgColor="EEF2FF")
    thin = Side(style="thin", color="E2E8F0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # 表头
    for col_idx, col_name in enumerate(df.columns, 1):
        c = ws.cell(row=1, column=col_idx, value=str(col_name))
        c.fill = header_fill
        c.font = header_font
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border
    ws.freeze_panes = "A2"

    # 数据
    type_col_idx = None
    if "类型" in df.columns:
        type_col_idx = list(df.columns).index("类型") + 1

    for r_idx, row in enumerate(df.itertuples(index=False), start=2):
        for c_idx, value in enumerate(row, start=1):
            # 处理 NaT / NaN
            if pd.isna(value):
                value = ""
            c = ws.cell(row=r_idx, column=c_idx, value=value)
            c.border = border
            if type_col_idx and c_idx == type_col_idx:
                t = str(value)
                if t == "收入":
                    c.fill = income_fill
                elif t == "支出":
                    c.fill = expense_fill
                elif t == "债务":
                    c.fill = debt_fill
                elif t == "还款":
                    c.fill = repay_fill

    # 列宽自适应（中文按 2 宽度估算）
    for col_idx, col_name in enumerate(df.columns, 1):
        max_len = sum(2 if ord(ch) > 127 else 1 for ch in str(col_name))
        sample = df.iloc[:, col_idx - 1].astype(str).head(200)
        for value in sample:
            w = sum(2 if ord(ch) > 127 else 1 for ch in value)
            if w > max_len:
                max_len = w
        ws.column_dimensions[get_column_letter(col_idx)].width = \
            min(max_len + 4, 40)

    # 汇总（SUMIF 公式，实时联动）
    if opts.get('include_summary') and "金额" in df.columns:
        amount_letter = get_column_letter(
            list(df.columns).index("金额") + 1)
        last_row = len(df) + 1
        base = last_row + 2

        title_cell = ws.cell(row=base, column=1, value="汇总")
        title_cell.font = Font(bold=True, size=12, name="微软雅黑")
        title_cell.fill = summary_fill
        ws.cell(row=base, column=2).fill = summary_fill

        items = ["收入", "支出", "债务", "还款"]
        for i, t in enumerate(items):
            r = base + 1 + i
            ws.cell(row=r, column=1, value=t).font = Font(
                name="微软雅黑", bold=True)
            if type_col_idx:
                type_letter = get_column_letter(type_col_idx)
                formula = (
                    f'=SUMIF({type_letter}2:{type_letter}{last_row},'
                    f'"{t}",{amount_letter}2:{amount_letter}{last_row})'
                )
            else:
                formula = 0
            c = ws.cell(row=r, column=2, value=formula)
            c.number_format = '#,##0.00'

        # 结余
        r = base + 1 + len(items)
        ws.cell(row=r, column=1, value="结余").font = Font(
            name="微软雅黑", bold=True)
        c = ws.cell(row=r, column=2,
                    value=f"=B{base + 1}-B{base + 2}")
        c.number_format = '#,##0.00'
        c.font = Font(bold=True, color="4F46E5")

    # 图表
    if opts.get('include_charts') and "日期" in df.columns and \
            "金额" in df.columns and "类型" in df.columns:
        try:
            ws2 = wb.create_sheet("图表数据")
            tmp = df.copy()
            tmp["_月"] = pd.to_datetime(tmp["日期"], errors='coerce') \
                .dt.strftime("%Y-%m")
            monthly = tmp[tmp["类型"] == "支出"].groupby(
                "_月")["金额"].sum().reset_index()
            monthly = monthly.dropna()
            if not monthly.empty:
                ws2.append(["月份", "支出"])
                for _, row in monthly.iterrows():
                    ws2.append([row["_月"], float(row["金额"])])

                chart = BarChart()
                chart.title = "月度支出"
                chart.y_axis.title = "金额"
                chart.x_axis.title = "月份"
                data = Reference(ws2, min_col=2, min_row=1,
                                 max_row=len(monthly) + 1)
                cats = Reference(ws2, min_col=1, min_row=2,
                                 max_row=len(monthly) + 1)
                chart.add_data(data, titles_from_data=True)
                chart.set_categories(cats)
                ws2.add_chart(chart, "D2")
        except Exception as e:
            logger.warning(f"生成 Excel 图表失败: {e}")

    wb.save(file_path)


# ============================================================
# Markdown 导出
# ============================================================

def export_markdown(df, file_path, opts, username=None):
    """生成 Markdown 报表"""
    lines = []
    title_user = username or "全部用户"
    lines.append(f"# 账本报表 - {title_user}")
    lines.append("")
    lines.append(f"> 生成时间：{dt.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
    lines.append(f"> 记录数：{len(df)}")
    lines.append("")

    if df.empty:
        lines.append("_暂无数据_")
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write("\n".join(lines))
        return

    # 汇总
    if opts.get('include_summary') and "金额" in df.columns:
        tmp = df.copy()
        tmp["金额"] = pd.to_numeric(tmp["金额"], errors='coerce').fillna(0)
        income = tmp[tmp["类型"] == "收入"]["金额"].sum()
        expense = tmp[tmp["类型"] == "支出"]["金额"].sum()
        debt = tmp[tmp["类型"] == "债务"]["金额"].sum()
        repay = tmp[tmp["类型"] == "还款"]["金额"].sum()
        balance = income - expense

        lines.append("## 一、汇总")
        lines.append("")
        lines.append("| 项目 | 金额(元) |")
        lines.append("| --- | ---: |")
        lines.append(f"| 总收入 | {income:,.2f} |")
        lines.append(f"| 总支出 | {expense:,.2f} |")
        lines.append(f"| 总债务 | {debt:,.2f} |")
        lines.append(f"| 总还款 | {repay:,.2f} |")
        lines.append(f"| **结余** | **{balance:,.2f}** |")
        lines.append("")

        # 支出 TOP10
        by_cat = tmp[tmp["类型"] == "支出"].groupby("分类")["金额"].sum() \
            .sort_values(ascending=False).head(10)
        if not by_cat.empty:
            total = by_cat.sum()
            lines.append("## 二、支出分类 TOP 10")
            lines.append("")
            lines.append("| 分类 | 金额(元) | 占比 |")
            lines.append("| --- | ---: | ---: |")
            for cat, amt in by_cat.items():
                pct = (amt / total * 100) if total > 0 else 0
                lines.append(f"| {cat} | {amt:,.2f} | {pct:.1f}% |")
            lines.append("")

    # 明细
    if opts.get('include_detail', True):
        lines.append("## 三、明细（前 200 条）")
        lines.append("")
        cols = [c for c in ["记录ID", "日期", "类型", "金额", "分类",
                            "支付方式", "时间", "标签"]
                if c in df.columns]
        if cols:
            lines.append("| " + " | ".join(cols) + " |")
            lines.append("|" + "|".join([" --- "] * len(cols)) + "|")
            for _, row in df.head(200).iterrows():
                cells = []
                for c in cols:
                    v = row.get(c, "")
                    if pd.isna(v):
                        v = ""
                    cells.append(str(v).replace("|", "\\|"))
                lines.append("| " + " | ".join(cells) + " |")

    with open(file_path, 'w', encoding='utf-8') as f:
        f.write("\n".join(lines))


# ============================================================
# HTML 导出
# ============================================================

def export_html(df, file_path, opts, username=None, charts=None):
    """生成自包含 HTML 报表（图表为 base64 内联 PNG）"""
    title_user = username or "全部用户"

    income = expense = debt = repay = balance = 0.0
    if "金额" in df.columns and not df.empty:
        tmp = df.copy()
        tmp["金额"] = pd.to_numeric(tmp["金额"], errors='coerce').fillna(0)
        if "类型" in tmp.columns:
            income = float(tmp[tmp["类型"] == "收入"]["金额"].sum())
            expense = float(tmp[tmp["类型"] == "支出"]["金额"].sum())
            debt = float(tmp[tmp["类型"] == "债务"]["金额"].sum())
            repay = float(tmp[tmp["类型"] == "还款"]["金额"].sum())
        balance = income - expense

    # 图表
    chart_html = ""
    if charts and opts.get('include_charts'):
        for title, png in charts:
            b64 = base64.b64encode(png).decode()
            chart_html += (
                f'<div class="chart"><h3>{title}</h3>'
                f'<img src="data:image/png;base64,{b64}" alt="{title}"/></div>'
            )

    # 明细表
    rows = ""
    if opts.get('include_detail', True) and not df.empty:
        cols = [c for c in ["记录ID", "日期", "类型", "金额", "分类",
                            "支付方式", "时间", "标签"]
                if c in df.columns]
        header_cells = "".join(f"<th>{c}</th>" for c in cols)
        for _, row in df.head(500).iterrows():
            cls = {"收入": "income", "支出": "expense",
                   "债务": "debt", "还款": "repay"}.get(
                str(row.get("类型", "")), "")
            tds = ""
            for c in cols:
                v = row.get(c, "")
                if pd.isna(v):
                    v = ""
                tds += f"<td>{v}</td>"
            rows += f'<tr class="{cls}">{tds}</tr>'
        detail_html = (
            f'<h2>明细（最多 500 条）</h2>'
            f'<table><thead><tr>{header_cells}</tr></thead>'
            f'<tbody>{rows}</tbody></table>'
        )
    else:
        detail_html = ""

    summary_html = ""
    if opts.get('include_summary'):
        summary_html = f"""
        <div class="cards">
          <div class="card income">
            <h3>总收入</h3><div class="v">￥{income:,.2f}</div>
          </div>
          <div class="card expense">
            <h3>总支出</h3><div class="v">￥{expense:,.2f}</div>
          </div>
          <div class="card debt">
            <h3>总债务</h3><div class="v">￥{debt:,.2f}</div>
          </div>
          <div class="card repay">
            <h3>总还款</h3><div class="v">￥{repay:,.2f}</div>
          </div>
          <div class="card">
            <h3>结余</h3><div class="v">￥{balance:,.2f}</div>
          </div>
        </div>
        """

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>账本报表 - {title_user}</title>
<style>
  body{{font-family:"Microsoft YaHei",-apple-system,sans-serif;
       background:#f8fafc;color:#0f172a;padding:24px;
       max-width:1200px;margin:auto;line-height:1.5}}
  h1{{color:#6366f1;margin-bottom:4px}}
  h2{{color:#0f172a;margin-top:32px;font-size:18px}}
  h3{{margin:0 0 8px;font-size:13px;color:#64748b;font-weight:600}}
  .meta{{color:#94a3b8;font-size:12px;margin-bottom:24px}}
  .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));
         gap:16px;margin:20px 0}}
  .card{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;
        padding:16px 20px;box-shadow:0 1px 3px rgba(0,0,0,.04)}}
  .card .v{{font-size:22px;font-weight:700;color:#0f172a}}
  .card.income{{background:#ecfdf5;border-color:#a7f3d0}}
  .card.expense{{background:#fffbeb;border-color:#fde68a}}
  .card.debt{{background:#fef2f2;border-color:#fecaca}}
  .card.repay{{background:#f0f9ff;border-color:#bae6fd}}
  .chart{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;
         padding:16px;margin:16px 0;box-shadow:0 1px 3px rgba(0,0,0,.04)}}
  .chart img{{max-width:100%;height:auto;display:block}}
  table{{width:100%;border-collapse:collapse;background:#fff;
        border-radius:10px;overflow:hidden;
        box-shadow:0 1px 3px rgba(0,0,0,.04)}}
  th,td{{padding:9px 12px;border-bottom:1px solid #f1f5f9;
        font-size:13px;text-align:left}}
  th{{background:#6366f1;color:#fff;font-weight:600}}
  tr.income td{{background:#ecfdf5}}
  tr.expense td{{background:#fffbeb}}
  tr.debt td{{background:#fef2f2}}
  tr.repay td{{background:#f0f9ff}}
  tr:hover td{{background:#eef2ff}}
</style>
</head>
<body>
<h1>📊 账本报表</h1>
<div class="meta">
  用户：{title_user} ｜
  生成时间：{dt.now().strftime('%Y-%m-%d %H:%M:%S')} ｜
  记录数：{len(df)}
</div>
{summary_html}
{chart_html}
{detail_html}
</body>
</html>
"""

    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(html)