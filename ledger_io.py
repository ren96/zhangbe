# -*- coding: utf-8 -*-
"""导入导出 & 备份恢复 Mixin（含 PDF 报表 + 智能导出）

★ 本次修改（移除债务档案 / 财务目标）：
  - _import_data 的 on_import_complete 不再调用 load_debts
  - execute_restore 不再调用 load_debts / load_goals
"""

import sys
import warnings
import tkinter as tk
from tkinter import messagebox, ttk, filedialog
import pandas as pd
import os
import json
import time
import shutil
import logging
from datetime import datetime as dt

from config import StyleConfig
from ledger_base import LedgerBaseMixin
from utils import AsyncTask, ProgressBar, strip_emoji
from widgets import (ModernFrame, ModernLabel, ModernButton,
                     ModernEntry, CardFrame, SectionCard, Icon, Divider,
                     ScrollFrame)

from ledger_io_enhanced import (
    ExportOptionsDialog, apply_export_filters,
    export_styled_excel, export_markdown, export_html,
)

logger = logging.getLogger(__name__)

# 屏蔽 matplotlib 字体缺失警告
warnings.filterwarnings(
    "ignore",
    message=r".*missing from font.*",
    category=UserWarning,
    module=r"matplotlib\..*",
)

# 恢复时禁止覆盖的系统文件（避免误覆盖账号体系）
_RESTORE_PROTECTED_FILES = {"用户数据.xlsx", "登录历史.xlsx"}


class LedgerIOMixin(LedgerBaseMixin):

    # ==================== 文件工具 ====================

    def get_folder_size(self, folder_path):
        try:
            total_size = 0
            for dirpath, dirnames, filenames in os.walk(folder_path):
                for filename in filenames:
                    filepath = os.path.join(dirpath, filename)
                    total_size += os.path.getsize(filepath)
            return self.format_file_size(total_size)
        except Exception:
            return "未知"

    def format_file_size(self, size_bytes):
        try:
            for unit in ['B', 'KB', 'MB', 'GB']:
                if size_bytes < 1024.0:
                    return f"{size_bytes:.2f} {unit}"
                size_bytes /= 1024.0
            return f"{size_bytes:.2f} TB"
        except Exception:
            return "未知"

    # ==================== 界面创建 ====================

    def _action_tile(self, parent, icon, title, desc, command,
                     accent=None):
        """操作磁贴：图标芯片 + 名称 + 说明，整块可点击"""
        from widgets import _mix
        card_bg = StyleConfig.CARD_BACKGROUND
        accent = accent or StyleConfig.PRIMARY_COLOR
        border = StyleConfig.BORDER_COLOR

        tile = tk.Frame(parent, bg=card_bg,
                        highlightbackground=border,
                        highlightthickness=1, cursor='hand2')
        inner = tk.Frame(tile, bg=card_bg)
        inner.pack(fill='both', expand=True, padx=11, pady=9)

        chip_bg = _mix(accent, "#ffffff", 0.88)
        chip = tk.Frame(inner, bg=chip_bg, width=30, height=30)
        chip.pack(side='left')
        chip.pack_propagate(False)
        Icon(chip, name=icon, size=16, color=accent, bg=chip_bg
             ).place(relx=0.5, rely=0.5, anchor='center')

        box = tk.Frame(inner, bg=card_bg)
        box.pack(side='left', padx=(9, 0), fill='x', expand=True)

        title_lbl = tk.Label(box, text=title,
                             font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                             bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                             anchor='w')
        title_lbl.pack(anchor='w')
        tk.Label(box, text=desc, font=(StyleConfig.FONT_FAMILY, 8),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w')

        def enter(_e=None):
            try:
                tile.configure(highlightbackground=accent)
            except tk.TclError:
                pass

        def leave(_e=None):
            try:
                tile.configure(highlightbackground=border)
            except tk.TclError:
                pass

        def click(_e=None):
            try:
                command()
            except Exception as e:
                logger.debug(f"操作磁贴执行失败: {e}")

        for w in (tile, inner, chip, box, title_lbl):
            w.bind("<Button-1>", click)
            w.bind("<Enter>", enter, add="+")
            w.bind("<Leave>", leave, add="+")
        return tile

    def create_import_export_tab(self):
        """导入导出页：三张卡片，每张内部是操作磁贴网格"""
        import_export_frame = ModernFrame(self.notebook,
                                          bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(import_export_frame, text="📁 导入导出")

        # 内容可纵向滚动：窗口偏矮时不会把底部卡片裁掉
        scroll = ScrollFrame(import_export_frame,
                             bg=StyleConfig.BACKGROUND_COLOR)
        scroll.pack(fill='both', expand=True)

        io_container = tk.Frame(scroll.inner, bg=StyleConfig.BACKGROUND_COLOR)
        io_container.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        # ---------- 导出 ----------
        export_card = SectionCard(
            io_container, title="导出数据",
            subtitle="Excel / CSV / JSON / PDF，或生成排版好的报表",
            icon="download", accent=StyleConfig.SUCCESS_COLOR)
        export_card.pack(fill='x', pady=(0, 12))

        export_grid = export_card.content_frame
        for col in range(4):
            export_grid.grid_columnconfigure(col, weight=1)

        export_items = [
            ("grid", "Excel", "标准表格，兼容 WPS", self.export_to_excel),
            ("list", "CSV", "纯文本，方便导入", self.export_to_csv),
            ("save", "JSON", "结构化数据备份", self.export_to_json),
            ("info", "PDF", "适合打印存档", self.export_to_pdf),
            ("trend", "智能 Excel",
             "带汇总与样式", lambda: self.export_with_options('styled_excel')),
            ("edit", "Markdown",
             "写报告用", lambda: self.export_with_options('markdown')),
            ("chart", "HTML 报表",
             "浏览器直接看", lambda: self.export_with_options('html')),
        ]
        for i, (icon, title, desc, cmd) in enumerate(export_items):
            tile = self._action_tile(export_grid, icon, title, desc, cmd,
                                     accent=StyleConfig.PRIMARY_COLOR)
            tile.grid(row=i // 4, column=i % 4, sticky='ew',
                      padx=(0 if i % 4 == 0 else 6, 0),
                      pady=(0 if i < 4 else 8, 0))

        # ---------- 导入 ----------
        import_card = SectionCard(
            io_container, title="导入数据",
            subtitle="导入前建议先备份，避免覆盖现有记录",
            icon="upload", accent=StyleConfig.INFO_COLOR)
        import_card.pack(fill='x', pady=(0, 12))

        import_grid = import_card.content_frame
        for col in range(3):
            import_grid.grid_columnconfigure(col, weight=1)

        import_items = [
            ("grid", "从 Excel 导入", "支持 .xlsx / .xls",
             self.import_from_excel),
            ("list", "从 CSV 导入", "UTF-8 编码",
             self.import_from_csv),
            ("save", "从 JSON 导入", "保留字段结构",
             self.import_from_json),
        ]
        for i, (icon, title, desc, cmd) in enumerate(import_items):
            tile = self._action_tile(import_grid, icon, title, desc, cmd,
                                     accent=StyleConfig.INFO_COLOR)
            tile.grid(row=0, column=i, sticky='ew',
                      padx=(0 if i == 0 else 6, 0))

        # ---------- 备份 ----------
        backup_card = SectionCard(
            io_container, title="数据备份",
            subtitle="整库打包，可随时回滚",
            icon="shield", accent=StyleConfig.WARNING_COLOR)
        backup_card.pack(fill='x')

        backup_grid = backup_card.content_frame
        for col in range(3):
            backup_grid.grid_columnconfigure(col, weight=1)

        backup_items = [
            ("save", "立即备份", "打包当前数据目录", self.backup_data),
            ("refresh", "从备份恢复", "选择备份文件还原",
             self.restore_from_backup),
        ]
        for i, (icon, title, desc, cmd) in enumerate(backup_items):
            tile = self._action_tile(backup_grid, icon, title, desc, cmd,
                                     accent=StyleConfig.WARNING_COLOR)
            tile.grid(row=0, column=i, sticky='ew',
                      padx=(0 if i == 0 else 6, 0))

    # ==================== 导出数据 ====================

    def _export_data(self, file_type):
        """导出数据到 Excel / CSV / JSON"""
        try:
            if file_type == 'excel':
                title, extension = "导出为Excel", ".xlsx"
                filetypes = [("Excel文件", "*.xlsx")]
            elif file_type == 'csv':
                title, extension = "导出为CSV", ".csv"
                filetypes = [("CSV文件", "*.csv")]
            else:
                title, extension = "导出为JSON", ".json"
                filetypes = [("JSON文件", "*.json")]

            file_path = filedialog.asksaveasfilename(
                title=title, defaultextension=extension, filetypes=filetypes)
            if not file_path:
                return

            self.status_var.set("正在导出数据...")
            if hasattr(self, 'loading_label') and self.loading_label:
                self.loading_label.config(text="正在导出数据...")
                self.loading_label.pack()

            def async_export_data():
                if file_type == 'excel':
                    if self.is_admin:
                        selected_user = self._current_target_user()
                        if selected_user and selected_user in self.ledger_data_files:
                            df = self._safe_read_excel(
                                self.ledger_data_files[selected_user])
                            if df is None or df.empty:
                                raise ValueError("当前用户没有可导出的数据")
                            df.to_excel(file_path, index=False)
                        else:
                            wrote_any = False
                            with pd.ExcelWriter(file_path) as writer:
                                for username, src in self.ledger_data_files.items():
                                    try:
                                        df = self._safe_read_excel(src)
                                        if df is None or df.empty:
                                            continue
                                        sheet_name = username[:31]
                                        df.to_excel(writer, sheet_name=sheet_name,
                                                    index=False)
                                        wrote_any = True
                                    except Exception as e:
                                        logger.error(
                                            f"导出用户 {username} 数据失败: {e}")
                            if not wrote_any:
                                raise ValueError("没有可导出的数据")
                    else:
                        df = self._safe_read_excel(self.ledger_data_file)
                        if df is None or df.empty:
                            raise ValueError("账本数据为空，无法导出")
                        df.to_excel(file_path, index=False)
                    return file_path

                elif file_type == 'csv':
                    exported_files = []
                    if self.is_admin:
                        selected_user = self._current_target_user()
                        if selected_user and selected_user in self.ledger_data_files:
                            df = self._safe_read_excel(
                                self.ledger_data_files[selected_user])
                            if df is None or df.empty:
                                raise ValueError("当前用户没有可导出的数据")
                            df.to_csv(file_path, index=False, encoding='utf-8-sig')
                            exported_files.append(file_path)
                        else:
                            base_path = file_path.replace('.csv', '')
                            for username, src in self.ledger_data_files.items():
                                try:
                                    df = self._safe_read_excel(src)
                                    if df is None or df.empty:
                                        continue
                                    user_file_path = f"{base_path}_{username}.csv"
                                    df.to_csv(user_file_path, index=False,
                                              encoding='utf-8-sig')
                                    exported_files.append(user_file_path)
                                except Exception as e:
                                    logger.error(
                                        f"导出用户 {username} 数据失败: {e}")
                            if not exported_files:
                                raise ValueError("没有可导出的数据")
                    else:
                        df = self._safe_read_excel(self.ledger_data_file)
                        if df is None or df.empty:
                            raise ValueError("账本数据为空，无法导出")
                        df.to_csv(file_path, index=False, encoding='utf-8-sig')
                        exported_files.append(file_path)
                    return exported_files

                else:
                    exported_files = []
                    if self.is_admin:
                        selected_user = self._current_target_user()
                        if selected_user and selected_user in self.ledger_data_files:
                            df = self._safe_read_excel(
                                self.ledger_data_files[selected_user])
                            if df is None or df.empty:
                                raise ValueError("当前用户没有可导出的数据")
                            records = df.to_dict('records')
                            with open(file_path, 'w', encoding='utf-8') as f:
                                json.dump(records, f, ensure_ascii=False, indent=2)
                            exported_files.append(file_path)
                        else:
                            base_path = file_path.replace('.json', '')
                            for username, src in self.ledger_data_files.items():
                                try:
                                    df = self._safe_read_excel(src)
                                    if df is None or df.empty:
                                        continue
                                    user_file_path = f"{base_path}_{username}.json"
                                    records = df.to_dict('records')
                                    with open(user_file_path, 'w',
                                              encoding='utf-8') as f:
                                        json.dump(records, f, ensure_ascii=False,
                                                  indent=2)
                                    exported_files.append(user_file_path)
                                except Exception as e:
                                    logger.error(
                                        f"导出用户 {username} 数据失败: {e}")
                            if not exported_files:
                                raise ValueError("没有可导出的数据")
                    else:
                        df = self._safe_read_excel(self.ledger_data_file)
                        if df is None or df.empty:
                            raise ValueError("账本数据为空，无法导出")
                        records = df.to_dict('records')
                        with open(file_path, 'w', encoding='utf-8') as f:
                            json.dump(records, f, ensure_ascii=False, indent=2)
                        exported_files.append(file_path)
                    return exported_files

            def on_export_complete(result):
                self.status_var.set("导出完成")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()

                if file_type == 'excel':
                    messagebox.showinfo("成功", f"数据已导出到: {result}",
                                        parent=self.parent)
                else:
                    if len(result) == 1:
                        messagebox.showinfo("成功", f"数据已导出到: {result[0]}",
                                            parent=self.parent)
                    else:
                        messagebox.showinfo(
                            "成功",
                            "数据已导出到多个文件:\n" + "\n".join(result),
                            parent=self.parent)

            def on_export_error(error):
                self.status_var.set("导出失败")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()
                messagebox.showerror("错误", f"导出数据失败: {str(error)}",
                                     parent=self.parent)

            AsyncTask(
                parent=self.parent,
                task_func=async_export_data,
                callback=lambda r, e: on_export_complete(r) if not e
                else on_export_error(e)
            ).start()

        except Exception as e:
            logger.error(f"启动导出失败: {e}")
            messagebox.showerror("错误", f"启动导出失败: {str(e)}",
                                 parent=self.parent)

    def export_to_excel(self):
        self._export_data('excel')

    def export_to_csv(self):
        self._export_data('csv')

    def export_to_json(self):
        self._export_data('json')

    # ==================== 智能导出（选项对话框） ====================

    def export_with_options(self, fmt):
        """统一导出入口（带选项对话框）

        fmt: 'styled_excel' | 'markdown' | 'html'
        """
        try:
            # 1) 收集数据源
            all_df = []
            for u, fp in self._iter_ledger_files():
                try:
                    df = self._safe_read_excel(fp)
                    if df is None or df.empty:
                        continue
                    df = df.copy()
                    df["_所属用户"] = u or self.username
                    all_df.append(df)
                except Exception as e:
                    logger.warning(f"读取 {fp} 失败: {e}")
                    continue

            if not all_df:
                messagebox.showwarning("提示", "没有可导出的数据",
                                       parent=self.parent)
                return

            df_all = pd.concat(all_df, ignore_index=True)

            # 2) 弹选项对话框
            all_users = list(self.ledger_data_files.keys()) \
                if self.is_admin else []
            all_categories = []
            if "分类" in df_all.columns:
                all_categories = sorted(
                    df_all["分类"].dropna().astype(str).unique().tolist())

            dlg = ExportOptionsDialog(
                self.parent, self.is_admin, all_users, all_categories)
            self.parent.wait_window(dlg)
            if not dlg.result:
                return
            opts = dlg.result

            # 3) 过滤
            df = apply_export_filters(df_all, opts)
            if df.empty:
                messagebox.showinfo("提示", "根据当前筛选条件没有匹配的数据",
                                    parent=self.parent)
                return

            # 4) 保存路径
            ext_map = {'styled_excel': '.xlsx',
                       'markdown': '.md',
                       'html': '.html'}
            ft_map = {'styled_excel': [("Excel 文件", "*.xlsx")],
                      'markdown': [("Markdown 文件", "*.md")],
                      'html': [("HTML 文件", "*.html")]}
            file_path = filedialog.asksaveasfilename(
                title="选择保存位置",
                defaultextension=ext_map[fmt],
                filetypes=ft_map[fmt])
            if not file_path:
                return

            # 5) 图表 PNG（必须在主线程生成）
            charts = []
            if fmt == 'html' and opts.get('include_charts'):
                charts = self._generate_report_charts(df)

            # 6) 异步写文件
            username = self.username

            def task():
                if fmt == 'styled_excel':
                    export_styled_excel(df, file_path, opts)
                elif fmt == 'markdown':
                    export_markdown(df, file_path, opts, username)
                elif fmt == 'html':
                    export_html(df, file_path, opts, username, charts)
                return file_path

            def done(result, error):
                if error:
                    messagebox.showerror(
                        "导出失败", f"导出失败：{error}",
                        parent=self.parent)
                    return
                messagebox.showinfo(
                    "导出成功", f"已导出到：\n{result}",
                    parent=self.parent)
                try:
                    if sys.platform.startswith('win'):
                        os.startfile(os.path.dirname(result))
                except Exception:
                    pass

            AsyncTask(parent=self.parent, task_func=task,
                      callback=done).start()

        except Exception as e:
            logger.error(f"启动智能导出失败: {e}")
            messagebox.showerror("错误", f"启动导出失败：{e}",
                                 parent=self.parent)

    def _generate_report_charts(self, df):
        """生成报表图表 PNG（必须在主线程调用）"""
        from io import BytesIO
        from matplotlib.figure import Figure

        charts = []
        try:
            df = df.copy()
            if "金额" in df.columns:
                df["金额"] = pd.to_numeric(df["金额"],
                                            errors='coerce').fillna(0)

            # ---------- 月度收支柱状图 ----------
            if "日期" in df.columns and "类型" in df.columns:
                tmp = df.copy()
                tmp["_月"] = pd.to_datetime(
                    tmp["日期"], errors='coerce').dt.strftime("%Y-%m")
                monthly = tmp.dropna(subset=["_月"]).groupby(
                    ["_月", "类型"])["金额"].sum().unstack(fill_value=0)
                if not monthly.empty:
                    months = monthly.index.tolist()
                    inc = monthly["收入"].tolist() \
                        if "收入" in monthly.columns else [0] * len(months)
                    exp = monthly["支出"].tolist() \
                        if "支出" in monthly.columns else [0] * len(months)

                    fig = Figure(figsize=(9, 4), facecolor='white')
                    ax = fig.add_subplot(111)
                    x = range(len(months))
                    w = 0.38
                    ax.bar([i - w / 2 for i in x], inc, w,
                           label="收入", color="#10b981")
                    ax.bar([i + w / 2 for i in x], exp, w,
                           label="支出", color="#ef4444")
                    ax.set_xticks(list(x))
                    ax.set_xticklabels(months, rotation=45,
                                        ha='right', fontsize=8)
                    ax.set_title("月度收支")
                    ax.legend()
                    ax.grid(True, alpha=0.3)
                    fig.tight_layout()

                    buf = BytesIO()
                    fig.savefig(buf, format='png', dpi=100,
                                bbox_inches='tight')
                    buf.seek(0)
                    charts.append(("月度收支", buf.getvalue()))

            # ---------- 支出分类饼图 ----------
            if "类型" in df.columns and "分类" in df.columns:
                exp_df = df[df["类型"] == "支出"]
                if not exp_df.empty:
                    cat = exp_df.groupby("分类")["金额"].sum() \
                        .sort_values(ascending=False).head(8)
                    labels = [strip_emoji(str(x)) for x in cat.index]

                    fig = Figure(figsize=(6, 4), facecolor='white')
                    ax = fig.add_subplot(111)
                    ax.pie(cat.values, labels=labels,
                           autopct='%1.1f%%', startangle=90)
                    ax.set_title("支出分类 TOP 8")
                    fig.tight_layout()

                    buf = BytesIO()
                    fig.savefig(buf, format='png', dpi=100,
                                bbox_inches='tight')
                    buf.seek(0)
                    charts.append(("支出分类 TOP 8", buf.getvalue()))
        except Exception as e:
            logger.error(f"生成报表图表失败: {e}")
        return charts

    # ==================== PDF 导出 ====================

    def export_to_pdf(self):
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib import colors
            from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
            from reportlab.platypus import (SimpleDocTemplate, Paragraph,
                                            Spacer, Table, TableStyle)
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.ttfonts import TTFont
        except ImportError:
            messagebox.showerror(
                "缺少依赖",
                "PDF 导出需要 reportlab，请运行：\npip install reportlab",
                parent=self.parent)
            return

        font_name = "Helvetica"
        try:
            font_path = os.path.join(os.environ.get("WINDIR", "C:\\Windows"),
                                     "Fonts", "msyh.ttc")
            if os.path.exists(font_path):
                pdfmetrics.registerFont(TTFont("MSYH", font_path))
                font_name = "MSYH"
        except Exception as e:
            logger.warning(f"注册中文字体失败: {e}")

        file_path = filedialog.asksaveasfilename(
            title="导出 PDF 报表", defaultextension=".pdf",
            filetypes=[("PDF 文件", "*.pdf")])
        if not file_path:
            return

        def task():
            all_records = []
            for _u, fp in self._iter_ledger_files():
                try:
                    df = self._safe_read_excel(fp)
                    if df is not None and not df.empty:
                        all_records.append(df)
                except Exception as e:
                    logger.debug(f"读取 {fp} 失败: {e}")
                    continue
            ledger = pd.concat(all_records, ignore_index=True) \
                if all_records else pd.DataFrame()

            if ledger.empty:
                raise ValueError("没有可导出的数据")

            ledger["金额"] = pd.to_numeric(ledger["金额"],
                                           errors='coerce').fillna(0)
            income = float(ledger[ledger["类型"] == "收入"]["金额"].sum())
            expense = float(ledger[ledger["类型"] == "支出"]["金额"].sum())
            debt = float(ledger[ledger["类型"] == "债务"]["金额"].sum())
            repay = float(ledger[ledger["类型"] == "还款"]["金额"].sum())
            balance = income - expense

            by_cat = ledger[ledger["类型"] == "支出"].groupby(
                "分类")["金额"].sum().sort_values(ascending=False)

            doc = SimpleDocTemplate(file_path, pagesize=A4,
                                    leftMargin=40, rightMargin=40,
                                    topMargin=40, bottomMargin=40)
            styles = getSampleStyleSheet()
            title_style = ParagraphStyle(
                "Title", parent=styles["Title"],
                fontName=font_name, fontSize=20)
            h2 = ParagraphStyle(
                "H2", parent=styles["Heading2"],
                fontName=font_name, fontSize=14)
            normal = ParagraphStyle(
                "Normal", parent=styles["Normal"],
                fontName=font_name, fontSize=10)

            story = []
            story.append(Paragraph("个人账本管理系统 - 财务报表", title_style))
            story.append(Spacer(1, 12))
            story.append(Paragraph(
                f"用户: {self.username} | 生成时间: "
                f"{dt.now().strftime(StyleConfig.DATETIME_FORMAT)}", normal))
            story.append(Spacer(1, 20))

            story.append(Paragraph("一、汇总", h2))
            summary_data = [
                ["项目", "金额(元)"],
                ["总收入", f"{income:.2f}"],
                ["总支出", f"{expense:.2f}"],
                ["总债务", f"{debt:.2f}"],
                ["总还款", f"{repay:.2f}"],
                ["余额", f"{balance:.2f}"],
            ]
            t = Table(summary_data, colWidths=[200, 200])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#6366f1")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
            ]))
            story.append(t)
            story.append(Spacer(1, 20))

            if not by_cat.empty:
                story.append(Paragraph("二、支出分类 TOP 10", h2))
                rows = [["分类", "金额(元)", "占比"]]
                total_exp = by_cat.sum()
                for cat, amt in by_cat.head(10).items():
                    rows.append([str(cat), f"{amt:.2f}",
                                 f"{amt / total_exp * 100:.1f}%"])
                t2 = Table(rows, colWidths=[200, 120, 80])
                t2.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0),
                     colors.HexColor("#10b981")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, -1), font_name),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ]))
                story.append(t2)

            doc.build(story)
            return file_path

        def done(result, error):
            if error:
                messagebox.showerror("错误", f"PDF 导出失败: {error}",
                                     parent=self.parent)
                return
            messagebox.showinfo("成功", f"PDF 已导出到:\n{result}",
                                parent=self.parent)

        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    # ==================== 导入数据 ====================

    def _import_data(self, file_type):
        try:
            if file_type == 'excel':
                title = "从Excel导入"
                filetypes = [("Excel文件", "*.xlsx"), ("Excel文件", "*.xls")]
            elif file_type == 'json':
                title = "从JSON导入"
                filetypes = [("JSON文件", "*.json")]
            else:
                title = "从CSV导入"
                filetypes = [("CSV文件", "*.csv")]

            file_path = filedialog.askopenfilename(title=title,
                                                   filetypes=filetypes)
            if not file_path:
                return

            self.status_var.set("正在导入数据...")
            if hasattr(self, 'loading_label') and self.loading_label:
                self.loading_label.config(text="正在导入数据...")
                self.loading_label.pack()

            def async_import_data():
                if file_type == 'excel':
                    df = pd.read_excel(file_path)
                elif file_type == 'json':
                    with open(file_path, 'r', encoding='utf-8') as f:
                        records = json.load(f)
                    df = pd.DataFrame(records)
                else:
                    df = pd.read_csv(file_path, encoding='utf-8-sig')

                required_columns = ["记录ID", "类型", "金额", "分类", "日期",
                                    "支付方式", "时间"]
                missing_columns = [col for col in required_columns
                                   if col not in df.columns]
                if missing_columns:
                    raise ValueError(
                        f"文件缺少必要的列: {', '.join(missing_columns)}")

                if "添加时间" in df.columns:
                    if "创建时间" not in df.columns:
                        df.rename(columns={"添加时间": "创建时间"}, inplace=True)
                    else:
                        df.drop(columns=["添加时间"], inplace=True)

                if self.is_admin:
                    selected_user = self._current_target_user()
                    if not selected_user:
                        raise ValueError("请先选择用户")
                    data_file = self.ledger_data_files[selected_user]
                else:
                    data_file = self.ledger_data_file

                existing_df = self._safe_read_excel(data_file)
                combined_df = pd.concat([existing_df, df], ignore_index=True)
                combined_df = combined_df.drop_duplicates(subset=["记录ID"])
                self._safe_write_excel(combined_df, data_file)
                return len(df)

            def on_import_complete(imported_count):
                self.status_var.set("导入完成")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()
                messagebox.showinfo("成功", f"成功导入 {imported_count} 条记录",
                                    parent=self.parent)
                self.load_ledger_data()
                if hasattr(self, 'recalculate_accounts'):
                    self.recalculate_accounts()

            def on_import_error(error):
                self.status_var.set("导入失败")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()
                messagebox.showerror("错误", f"导入数据失败: {str(error)}",
                                     parent=self.parent)

            AsyncTask(
                parent=self.parent,
                task_func=async_import_data,
                callback=lambda r, e: on_import_complete(r) if not e
                else on_import_error(e)
            ).start()

        except Exception as e:
            logger.error(f"启动导入失败: {e}")
            messagebox.showerror("错误", f"启动导入失败: {str(e)}",
                                 parent=self.parent)

    def import_from_excel(self):
        self._import_data('excel')

    def import_from_json(self):
        self._import_data('json')

    def import_from_csv(self):
        self._import_data('csv')

    # ==================== 批量导出 ====================

    def batch_export_records(self):
        try:
            selected_items = self.record_tree.selection()
            if not selected_items:
                messagebox.showwarning("警告", "请先选择要导出的记录",
                                       parent=self.parent)
                return

            file_path = filedialog.asksaveasfilename(
                title="批量导出记录",
                defaultextension=".xlsx",
                filetypes=[("Excel文件", "*.xlsx"), ("CSV文件", "*.csv")])
            if not file_path:
                return

            try:
                directory = os.path.dirname(file_path) or '.'
                if not os.access(directory, os.W_OK):
                    raise OSError(f"目录没有写入权限: {directory}")
            except (OSError, IOError) as e:
                messagebox.showerror("错误",
                                     f"文件路径无效或无写入权限: {str(e)}",
                                     parent=self.parent)
                return

            count = len(selected_items)
            progress_bar = ProgressBar(self.parent, "批量导出记录",
                                        max_value=count)

            def export_task(progress_callback=None):
                try:
                    if progress_callback:
                        progress_callback(progress=0, status="准备导出...")

                    records_data = []
                    for i, item in enumerate(selected_items):
                        values = self.record_tree.item(item, 'values')
                        if values:
                            records_data.append(values)
                        progress = int(((i + 1) / count) * 100)
                        if progress_callback:
                            progress_callback(
                                progress=progress,
                                status=f"准备数据 {i + 1}/{count}")

                    if self.is_admin:
                        columns = ["记录ID", "类型", "金额", "分类", "日期",
                                   "支付方式", "时间", "所属用户", "创建时间"]
                    else:
                        columns = ["记录ID", "类型", "金额", "分类", "日期",
                                   "支付方式", "时间", "创建时间"]

                    normalized = []
                    for row in records_data:
                        row_list = list(row)
                        if len(row_list) < len(columns):
                            row_list += [""] * (len(columns) - len(row_list))
                        elif len(row_list) > len(columns):
                            row_list = row_list[:len(columns)]
                        normalized.append(row_list)

                    df = pd.DataFrame(normalized, columns=columns)

                    if file_path.endswith('.xlsx'):
                        with pd.ExcelWriter(file_path, engine='openpyxl',
                                            mode='w') as writer:
                            df.to_excel(writer, index=False)
                    else:
                        df.to_csv(file_path, index=False, encoding='utf-8-sig')

                    if progress_callback:
                        progress_callback(progress=100, status="导出完成！")

                    return file_path, len(records_data)
                except Exception as e:
                    logger.error(f"批量导出失败: {str(e)}")
                    raise

            def on_task_complete(result, error):
                try:
                    progress_bar.close()
                    if error:
                        messagebox.showerror("导出失败",
                                             f"导出记录失败: {str(error)}",
                                             parent=self.parent)
                    else:
                        exported_path, exported_count = result
                        messagebox.showinfo(
                            "成功",
                            f"记录已成功导出到:\n{exported_path}\n\n"
                            f"共导出 {exported_count} 条记录",
                            parent=self.parent)
                except Exception as e:
                    logger.error(f"处理批量导出结果出错: {str(e)}")
                    messagebox.showerror("错误",
                                         f"处理导出结果时出错: {str(e)}",
                                         parent=self.parent)

            self.current_task = AsyncTask(
                parent=self.parent,
                task_func=export_task,
                callback=on_task_complete,
                progress_callback=progress_bar.update_progress
            ).start()

        except Exception as e:
            logger.error(f"批量导出初始化失败: {str(e)}")
            messagebox.showerror("错误", f"批量导出记录失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 备份数据 ====================

    def backup_data(self):
        try:
            backup_dir = self.backup_dir
            os.makedirs(backup_dir, exist_ok=True)

            self.status_var.set("正在备份数据...")
            if hasattr(self, 'loading_label') and self.loading_label:
                self.loading_label.config(text="正在备份数据...")
                self.loading_label.pack()

            def async_backup_data():
                backup_time = dt.now().strftime("%Y%m%d_%H%M%S")
                backup_path = os.path.join(backup_dir,
                                           f"账本备份_{backup_time}")
                os.makedirs(backup_path, exist_ok=True)

                import storage
                files_to_backup = []
                backup_count = 0
                incremental_count = 0

                # 1) SQLite 一致性快照（恢复时优先使用）
                db_snapshot = os.path.join(backup_path, storage.DB_FILE_NAME)
                if not storage.backup_to(db_snapshot):
                    raise RuntimeError("数据库快照失败")
                files_to_backup.append(storage.DB_FILE_NAME)
                backup_count += 1

                # 2) Excel 可读快照（方便直接查看 / 迁移到别处）
                for name in storage.snapshot_excel(backup_path):
                    files_to_backup.append(name)
                    backup_count += 1

                backup_info = {
                    'backup_time': dt.now().isoformat(),
                    'backup_count': backup_count,
                    'incremental_count': incremental_count,
                    'files_backup': files_to_backup,
                    'format': 'sqlite',
                }
                with open(os.path.join(backup_path, 'backup_info.json'),
                          'w', encoding='utf-8') as f:
                    json.dump(backup_info, f, ensure_ascii=False, indent=2)

                return (backup_path, files_to_backup, backup_count,
                        incremental_count)

            def on_backup_complete(result):
                backup_path, files_to_backup, backup_count, incremental_count = result
                self.status_var.set("备份完成")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()

                message = f"成功备份 {backup_count} 个文件到:\n{backup_path}\n\n"
                if incremental_count > 0:
                    message += f"其中 {incremental_count} 个文件是增量备份\n\n"
                message += "备份的文件:\n" + "\n".join(files_to_backup)
                messagebox.showinfo("备份成功", message, parent=self.parent)

            def on_backup_error(error):
                self.status_var.set("备份失败")
                if hasattr(self, 'loading_label') and self.loading_label:
                    self.loading_label.pack_forget()
                messagebox.showerror("备份错误",
                                     f"备份数据失败: {str(error)}",
                                     parent=self.parent)

            AsyncTask(
                parent=self.parent,
                task_func=async_backup_data,
                callback=lambda r, e: on_backup_complete(r) if not e
                else on_backup_error(e)
            ).start()

        except Exception as e:
            self.status_var.set("备份失败")
            if hasattr(self, 'loading_label') and self.loading_label:
                self.loading_label.pack_forget()
            messagebox.showerror("错误", f"启动备份失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 从备份恢复 ====================

    def restore_from_backup(self):
        try:
            if not os.path.exists(self.backup_dir):
                messagebox.showerror("错误", "备份目录不存在",
                                     parent=self.parent)
                return

            backup_folders = [f for f in os.listdir(self.backup_dir)
                              if f.startswith("账本备份_")]
            if not backup_folders:
                messagebox.showinfo("信息", "没有找到备份文件",
                                    parent=self.parent)
                return

            backup_folders.sort(reverse=True)

            card_bg = StyleConfig.CARD_BACKGROUND

            backup_window = tk.Toplevel(self.parent)
            backup_window.title("选择备份版本")
            backup_window.geometry("620x520")
            backup_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
            backup_window.transient(self.parent)
            backup_window.grab_set()
            self._center_window(backup_window, 620, 520)

            backup_head = tk.Frame(backup_window,
                                   bg=StyleConfig.BACKGROUND_COLOR)
            backup_head.pack(fill='x', padx=22, pady=(18, 12))
            tk.Label(backup_head, text="选择备份版本",
                     font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_PRIMARY,
                     anchor='w').pack(anchor='w')
            tk.Label(backup_head, text="恢复会覆盖当前数据，请先确认所选版本",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_TERTIARY,
                     anchor='w').pack(anchor='w', pady=(3, 0))

            list_frame = tk.Frame(
                backup_window, bg=card_bg,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightthickness=1)

            backup_buttons = tk.Frame(backup_window,
                                      bg=StyleConfig.BACKGROUND_COLOR)
            backup_buttons.pack(side='bottom', fill='x', padx=22,
                                pady=(0, 18))

            list_frame.pack(fill='both', expand=True, padx=22,
                            pady=(0, 12))

            list_content = tk.Frame(list_frame, bg=card_bg)
            list_content.pack(fill='both', expand=True, padx=16, pady=14)

            list_wrap = tk.Frame(list_content, bg=card_bg)
            list_wrap.pack(fill='both', expand=True)

            backup_listbox = tk.Listbox(
                list_wrap, font=(StyleConfig.FONT_FAMILY, 10),
                selectmode=tk.SINGLE, height=9,
                bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                relief='flat', bd=0, highlightthickness=1,
                highlightbackground=StyleConfig.BORDER_COLOR,
                highlightcolor=StyleConfig.PRIMARY_COLOR,
                selectbackground=StyleConfig.PRIMARY_50,
                selectforeground=StyleConfig.PRIMARY_DARK,
                activestyle='none')
            sb = ttk.Scrollbar(list_wrap, orient="vertical",
                               command=backup_listbox.yview)
            backup_listbox.configure(yscrollcommand=sb.set)

            backup_info_dict = {}
            for folder in backup_folders:
                backup_path = os.path.join(self.backup_dir, folder)
                info_file = os.path.join(backup_path, 'backup_info.json')
                if os.path.exists(info_file):
                    try:
                        with open(info_file, 'r', encoding='utf-8') as f:
                            backup_info = json.load(f)
                        backup_info_dict[folder] = backup_info
                        backup_time = str(backup_info.get('backup_time', '未知'))
                        backup_count = backup_info.get('backup_count', 0)
                        incremental_count = backup_info.get(
                            'incremental_count', 0)
                        stamp = backup_time.replace('T', ' ')[:16]
                        display_text = (
                            f"{folder} - {stamp} - "
                            f"{backup_count} 个文件"
                            f"（增量 {incremental_count}）")
                    except Exception as e:
                        logger.debug(f"读取备份信息失败: {e}")
                        display_text = folder
                else:
                    display_text = folder
                backup_listbox.insert(tk.END, display_text)

            backup_listbox.pack(side=tk.LEFT, fill='both', expand=True)
            sb.pack(side=tk.RIGHT, fill='y')

            if backup_folders:
                backup_listbox.selection_set(0)

            detail_frame = tk.Frame(list_content, bg=card_bg)
            detail_frame.pack(fill='x', pady=(12, 0))

            tk.Label(detail_frame, text="备份详情",
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                     anchor='w').pack(anchor='w', pady=(0, 5))

            detail_text = tk.Text(detail_frame, height=4,
                                  font=(StyleConfig.FONT_FAMILY, 9),
                                  wrap=tk.WORD,
                                  bg=StyleConfig.BACKGROUND_COLOR,
                                  fg=StyleConfig.TEXT_SECONDARY,
                                  relief='flat', bd=0,
                                  padx=10, pady=8,
                                  highlightthickness=0)
            detail_text.pack(fill='x')

            def on_select(event):
                selection = backup_listbox.curselection()
                if selection:
                    display_text = backup_listbox.get(selection[0])
                    folder_name = display_text.split(' - ')[0]
                    if folder_name in backup_info_dict:
                        info = backup_info_dict[folder_name]
                        t = f"备份时间: {info.get('backup_time', '未知')}\n"
                        t += f"备份文件数: {info.get('backup_count', 0)}\n"
                        t += f"增量备份数: {info.get('incremental_count', 0)}\n"
                        t += f"之前备份: {info.get('previous_backup', '无')}\n"
                        t += "备份文件:\n"
                        for file in info.get('files_backup', []):
                            t += f"  - {file}\n"
                    else:
                        t = "无详细信息"
                    detail_text.delete(1.0, tk.END)
                    detail_text.insert(tk.END, t)

            backup_listbox.bind('<<ListboxSelect>>', on_select)
            if backup_folders:
                on_select(None)

            button_frame = backup_buttons

            def confirm_restore():
                selection = backup_listbox.curselection()
                if not selection:
                    messagebox.showwarning("警告", "请选择一个备份版本",
                                           parent=backup_window)
                    return
                selected_backup = backup_listbox.get(selection[0])
                backup_window.destroy()
                self.execute_restore(selected_backup)

            ModernButton(button_frame, text="取消",
                         command=backup_window.destroy,
                         variant='ghost',
                         bg=StyleConfig.BACKGROUND_COLOR,
                         fg=StyleConfig.TEXT_SECONDARY,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         padx=16, pady=5).pack(side='right')

            ModernButton(button_frame, text="确认恢复",
                         command=confirm_restore,
                         bg=StyleConfig.DANGER_COLOR, fg='white',
                         font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                         padx=18, pady=5).pack(side='right', padx=(0, 8))

        except Exception as e:
            messagebox.showerror("恢复失败", f"数据恢复失败: {str(e)}",
                                 parent=self.parent)

    def execute_restore(self, selected_backup):
        """从备份恢复数据

        ★ 修复：跳过 用户数据.xlsx / 登录历史.xlsx
        ★ 本次修改：不再调用 load_debts / load_goals
        """
        try:
            folder_name = selected_backup.split(' - ')[0]
            backup_path = os.path.join(self.backup_dir, folder_name)
            if not os.path.exists(backup_path):
                messagebox.showerror("错误", "选择的备份不存在",
                                     parent=self.parent)
                return

            protected = "、".join(sorted(_RESTORE_PROTECTED_FILES))
            if not messagebox.askyesno(
                    "确认恢复",
                    f"确定要从备份 '{folder_name}' 恢复数据吗？\n\n"
                    f"⚠️ 这将覆盖当前的账本/账户数据！\n"
                    f"（系统文件 {protected} 不会被覆盖，以保证账号安全）",
                    parent=self.parent, icon='warning'):
                return

            import storage

            restored_files = []
            skipped_files = []
            db_snapshot = os.path.join(backup_path, storage.DB_FILE_NAME)

            if os.path.exists(db_snapshot):
                # 新版备份：直接从 SQLite 快照恢复（结构完整、速度最快）
                restored = storage.restore_from(db_snapshot)
                if not restored:
                    raise RuntimeError("备份文件中没有可恢复的数据集")
                restored_files = [
                    f"{storage.display_name(name)}（数据库）"
                    for name in restored]
            else:
                # 兼容旧版备份：只有 xlsx 文件
                for file in sorted(os.listdir(backup_path)):
                    if not file.lower().endswith(('.xlsx', '.xls')):
                        continue
                    key = storage.dataset_key(file)
                    if (file in _RESTORE_PROTECTED_FILES
                            or key in ("users", "login_history")):
                        skipped_files.append(file)
                        continue
                    source_file = os.path.join(backup_path, file)
                    try:
                        df = pd.read_excel(source_file, engine='openpyxl',
                                           keep_default_na=False)
                    except Exception as e:
                        logger.error(f"读取备份文件 {file} 失败: {e}")
                        continue
                    if storage.write_df(key, df):
                        restored_files.append(file)

            msg = f"数据恢复完成！\n恢复了 {len(restored_files)} 项:\n" \
                  + "\n".join(restored_files)
            if skipped_files:
                msg += ("\n\n为保护账号安全，以下系统文件已跳过：\n"
                        + "\n".join(skipped_files))
            messagebox.showinfo("恢复成功", msg, parent=self.parent)

            try:
                self.data_cache.invalidate()
            except Exception as e:
                logger.debug(f"失效缓存失败: {e}")
            self.ledger_data_files = self.get_all_ledger_data_files()
            self.load_ledger_data()
            if hasattr(self, 'recalculate_accounts'):
                self.recalculate_accounts()
            if hasattr(self, 'load_accounts'):
                self.load_accounts()

        except Exception as e:
            messagebox.showerror("恢复失败", f"数据恢复失败: {str(e)}",
                                 parent=self.parent)

    def restore_data(self):
        try:
            backup_dir = self.backup_dir
            if not os.path.exists(backup_dir):
                messagebox.showerror("错误", "备份目录不存在",
                                     parent=self.parent)
                return

            if not messagebox.askyesno("确认恢复",
                                       "确定要恢复数据吗？\n这将覆盖当前的所有数据！",
                                       parent=self.parent):
                return

            import storage

            restored_files = []
            skipped_files = []

            db_snapshot = os.path.join(backup_dir, storage.DB_FILE_NAME)
            if os.path.exists(db_snapshot):
                restored = storage.restore_from(db_snapshot)
                restored_files = [
                    f"{storage.display_name(name)}（数据库）"
                    for name in restored]
            else:
                for filename in sorted(os.listdir(backup_dir)):
                    if not filename.lower().endswith(('.xlsx', '.xls')):
                        continue
                    key = storage.dataset_key(filename)
                    if key in ("users", "login_history"):
                        skipped_files.append(filename)
                        continue
                    try:
                        df = pd.read_excel(
                            os.path.join(backup_dir, filename),
                            engine='openpyxl', keep_default_na=False)
                    except Exception as e:
                        logger.error(f"读取备份文件 {filename} 失败: {e}")
                        continue
                    if storage.write_df(key, df):
                        restored_files.append(f"{key}")

            msg = f"数据恢复完成！\n\n恢复的内容:\n" + "\n".join(restored_files)
            if skipped_files:
                msg += "\n\n为保护账号安全，以下文件已跳过：\n" + "\n".join(skipped_files)
            messagebox.showinfo("恢复成功", msg, parent=self.parent)

            if hasattr(self, 'ledger_data_files'):
                self.ledger_data_files = self.get_all_ledger_data_files()

            try:
                self.data_cache.invalidate()
            except Exception as e:
                logger.debug(f"失效缓存失败: {e}")
            self.load_ledger_data()
            if hasattr(self, 'update_statistics'):
                self.update_statistics()
            if hasattr(self, 'update_calendar'):
                self.update_calendar()

        except Exception as e:
            messagebox.showerror("错误", f"恢复数据失败: {str(e)}",
                                 parent=self.parent)