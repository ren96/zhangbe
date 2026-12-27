# -*- coding: utf-8 -*-
"""账户管理 Mixin - 多账户余额、转账、总资产

说明：账户选项卡已从主界面移除，但账户数据文件读写、
转账记录写入、余额重算等底层逻辑依然保留，供其他模块调用。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
import os
import logging
from datetime import datetime as dt

from config import StyleConfig
from ledger_base import LedgerBaseMixin
from utils import AsyncTask
from widgets import (ModernFrame, ModernLabel, ModernButton, ModernEntry,
                     ModernCombobox, CardFrame)

logger = logging.getLogger(__name__)

ACCOUNT_TYPES = ["💵 现金", "🏦 银行卡", "🔵 支付宝", "🟢 微信",
                 "💳 信用卡", "👛 数字人民币", "📈 投资", "其他"]

BALANCE_SIGN = {"收入": 1, "债务": 1, "支出": -1, "还款": -1}


class LedgerAccountsMixin(LedgerBaseMixin):
    """账户管理功能 Mixin"""

    # ==================== 路径 ====================

    def _get_accounts_file(self, username=None):
        username = username or self._current_target_user()
        if not username:
            return None
        return os.path.join(self.data_dir, f"{username}_账户数据.xlsx")

    def _ensure_accounts_file(self, username=None):
        path = self._get_accounts_file(username)
        if not path:
            return None
        if not self._data_exists(path):
            self._safe_write_excel(pd.DataFrame(columns=[
                "账户ID", "账户名", "类型", "初始余额", "当前余额",
                "图标", "备注", "创建时间"
            ]), path)
        return path

    # ==================== 界面（保留但不在主界面调用） ====================

    def create_accounts_tab(self):
        """创建账户选项卡（当前未被主界面调用，保留供将来启用）"""
        frame = ModernFrame(self.notebook, bg=StyleConfig.COLORS['light'])
        self.notebook.add(frame, text="🏦 账户")

        container = ModernFrame(frame, bg=StyleConfig.COLORS['light'])
        container.pack(fill='both', expand=True, padx=20, pady=20)

        total_card = CardFrame(container, title="💎 总资产",
                               bg=StyleConfig.COLORS['white'])
        total_card.pack(fill='x', pady=(0, 15))
        total_content = ModernFrame(total_card, bg=StyleConfig.COLORS['white'])
        total_content.pack(fill='x', padx=20, pady=20)

        self.total_assets_label = ModernLabel(
            total_content, text="￥0.00",
            font=(StyleConfig.FONTS['title'], 28, "bold"),
            bg=StyleConfig.COLORS['white'],
            fg=StyleConfig.COLORS['primary'])
        self.total_assets_label.pack()

        list_card = CardFrame(container, title="📋 账户列表",
                              bg=StyleConfig.COLORS['white'])
        list_card.pack(fill='both', expand=True, pady=(0, 15))

        list_content = ModernFrame(list_card, bg=StyleConfig.COLORS['white'])
        list_content.pack(fill='both', expand=True, padx=15, pady=15)

        columns = ("账户ID", "账户名", "类型", "初始余额", "当前余额", "备注")
        self.account_tree = ttk.Treeview(list_content, columns=columns,
                                         show="headings", height=10)
        widths = {"账户ID": 60, "账户名": 150, "类型": 120,
                  "初始余额": 100, "当前余额": 100, "备注": 200}
        for col in columns:
            self.account_tree.heading(col, text=col)
            self.account_tree.column(col, width=widths[col], anchor='center')

        sb = ttk.Scrollbar(list_content, orient="vertical",
                           command=self.account_tree.yview)
        sb.pack(side=tk.RIGHT, fill='y')
        self.account_tree.configure(yscrollcommand=sb.set)
        self.account_tree.pack(fill='both', expand=True)

        btn_frame = ModernFrame(container, bg=StyleConfig.COLORS['light'])
        btn_frame.pack(fill='x')

        ModernButton(btn_frame, text="➕ 添加账户",
                     command=self.add_account_dialog,
                     bg=StyleConfig.COLORS['success'], width=12
                     ).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, text="✏️ 编辑",
                     command=self.edit_account_dialog,
                     bg=StyleConfig.COLORS['primary'], width=10
                     ).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, text="🗑️ 删除",
                     command=self.delete_account,
                     bg=StyleConfig.COLORS['danger'], width=10
                     ).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, text="🔁 转账",
                     command=self.transfer_dialog,
                     bg=StyleConfig.COLORS['accent'], width=10
                     ).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, text="🔄 重算余额",
                     command=self.recalculate_accounts,
                     bg=StyleConfig.COLORS['warning'], width=12
                     ).pack(side=tk.LEFT, padx=5)

        self.load_accounts()

    # ==================== 加载 ====================

    def load_accounts(self):
        """加载账户列表（若账户选项卡未创建则静默返回）"""
        # 账户选项卡已被移除：无 UI 组件时直接返回，避免 AttributeError
        if not getattr(self, 'account_tree', None):
            return

        target_user = self._current_target_user()
        if target_user is None:
            try:
                for item in self.account_tree.get_children():
                    self.account_tree.delete(item)
                if getattr(self, 'total_assets_label', None):
                    self.total_assets_label.config(text="请先选择用户")
            except Exception as e:
                logger.debug(f"清空账户列表失败: {e}")
            return

        def task():
            path = self._ensure_accounts_file(target_user)
            if not path or not self._data_exists(path):
                return pd.DataFrame()
            return self._safe_read_excel(path)

        def done(df, error):
            if error:
                messagebox.showerror("错误", f"加载账户失败: {error}",
                                     parent=self.parent)
                return
            self._render_accounts(df)

        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    def _render_accounts(self, df):
        """渲染账户列表（若账户选项卡未创建则静默返回）"""
        # 账户选项卡已被移除：无 UI 组件时直接返回
        if not getattr(self, 'account_tree', None):
            return

        for item in self.account_tree.get_children():
            self.account_tree.delete(item)

        total = 0.0
        if df is not None and not df.empty:
            for _, row in df.iterrows():
                try:
                    init = float(row.get("初始余额", 0) or 0)
                except (ValueError, TypeError):
                    init = 0.0
                try:
                    balance = float(row.get("当前余额", 0) or 0)
                except (ValueError, TypeError):
                    balance = 0.0
                total += balance
                self.account_tree.insert("", "end", values=(
                    row["账户ID"], row["账户名"], row["类型"],
                    f"{init:.2f}", f"{balance:.2f}",
                    row.get("备注", "")))

        if getattr(self, 'total_assets_label', None):
            self.total_assets_label.config(text=f"￥{total:.2f}")

    # ==================== 增删改 ====================

    def add_account_dialog(self):
        self._account_form_dialog(mode="add")

    def edit_account_dialog(self):
        if not getattr(self, 'account_tree', None):
            return
        sel = self.account_tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先选择一个账户",
                                   parent=self.parent)
            return
        values = self.account_tree.item(sel[0])["values"]
        self._account_form_dialog(mode="edit", account_id=values[0])

    def _account_form_dialog(self, mode="add", account_id=None):
        target_user = self._current_target_user()
        if target_user is None:
            messagebox.showwarning("提示", "请先在“账本管理”选项卡中选择用户",
                                   parent=self.parent)
            return

        win = tk.Toplevel(self.parent)
        win.title("添加账户" if mode == "add" else "编辑账户")
        win.geometry("420x420")
        win.configure(bg=StyleConfig.COLORS['light'])
        win.transient(self.parent)
        win.grab_set()
        self._center_window(win, 420, 420)

        card = CardFrame(win, bg=StyleConfig.COLORS['white'])
        card.pack(fill='both', expand=True, padx=20, pady=20)
        content = ModernFrame(card, bg=StyleConfig.COLORS['white'])
        content.pack(fill='both', expand=True, padx=20, pady=20)

        fields = {}
        for label, key, values in [
            ("账户名", "name", None),
            ("类型", "type", ACCOUNT_TYPES),
            ("初始余额", "init", None),
            ("图标(emoji)", "icon", None),
            ("备注", "note", None),
        ]:
            row = ModernFrame(content, bg=StyleConfig.COLORS['white'])
            row.pack(fill='x', pady=6)
            tk.Label(row, text=label, width=10, anchor='w',
                     bg=StyleConfig.COLORS['white'],
                     fg=StyleConfig.COLORS['text']).pack(side=tk.LEFT)
            if values:
                w = ModernCombobox(row, values=values, width=20)
                w.set(values[0])
            else:
                w = ModernEntry(row, width=22)
            w.pack(side=tk.LEFT, fill='x', expand=True)
            fields[key] = w

        if mode == "edit":
            path = self._ensure_accounts_file(target_user)
            if path and self._data_exists(path):
                df = self._safe_read_excel(path)
                row = df[df["账户ID"] == account_id]
                if not row.empty:
                    r = row.iloc[0]
                    fields["name"].insert(0, str(r["账户名"]))
                    fields["type"].set(str(r["类型"]))
                    fields["init"].insert(0, str(r["初始余额"]))
                    fields["icon"].insert(0, str(r.get("图标", "")))
                    fields["note"].insert(0, str(r.get("备注", "")))

        def save():
            name = fields["name"].get().strip()
            if not name:
                messagebox.showerror("错误", "账户名不能为空", parent=win)
                return
            try:
                init = float(fields["init"].get().strip() or 0)
            except ValueError:
                messagebox.showerror("错误", "初始余额必须是数字", parent=win)
                return

            path = self._ensure_accounts_file(target_user)
            if not path:
                messagebox.showerror("错误", "无法创建账户文件", parent=win)
                return
            df = self._safe_read_excel(path)

            if mode == "add":
                new_id = 1 if df.empty else int(df["账户ID"].max()) + 1
                new_row = pd.DataFrame([{
                    "账户ID": new_id, "账户名": name,
                    "类型": fields["type"].get(),
                    "初始余额": init, "当前余额": init,
                    "图标": fields["icon"].get().strip(),
                    "备注": fields["note"].get().strip(),
                    "创建时间": dt.now().strftime(StyleConfig.DATETIME_FORMAT)
                }])
                df = pd.concat([df, new_row], ignore_index=True)
            else:
                mask = df["账户ID"] == account_id
                df.loc[mask, "账户名"] = name
                df.loc[mask, "类型"] = fields["type"].get()
                df.loc[mask, "初始余额"] = init
                df.loc[mask, "图标"] = fields["icon"].get().strip()
                df.loc[mask, "备注"] = fields["note"].get().strip()

            self._safe_write_excel(df, path)
            win.destroy()
            self.recalculate_accounts()

        ModernButton(content, text="💾 保存", command=save,
                     bg=StyleConfig.COLORS['success'], width=12
                     ).pack(pady=15)

    def delete_account(self):
        if not getattr(self, 'account_tree', None):
            return
        target_user = self._current_target_user()
        if target_user is None:
            return
        sel = self.account_tree.selection()
        if not sel:
            messagebox.showwarning("提示", "请先选择账户", parent=self.parent)
            return
        account_id = self.account_tree.item(sel[0])["values"][0]
        if not messagebox.askyesno(
                "确认",
                f"确定删除账户 ID={account_id}？\n"
                f"关联记录不会被删除，但账户字段会变空。",
                parent=self.parent):
            return
        path = self._ensure_accounts_file(target_user)
        if not path:
            return
        df = self._safe_read_excel(path)
        df = df[df["账户ID"] != account_id].reset_index(drop=True)
        self._safe_write_excel(df, path)
        self.load_accounts()

    # ==================== 转账 ====================

    def transfer_dialog(self):
        target_user = self._current_target_user()
        if target_user is None:
            messagebox.showwarning("提示", "请先在“账本管理”选项卡中选择用户",
                                   parent=self.parent)
            return
        path = self._ensure_accounts_file(target_user)
        if not path:
            return
        df = self._safe_read_excel(path)
        if len(df) < 2:
            messagebox.showwarning("提示", "至少需要两个账户才能转账",
                                   parent=self.parent)
            return
        names = [f"{r['账户ID']} - {r['账户名']}" for _, r in df.iterrows()]

        win = tk.Toplevel(self.parent)
        win.title("账户转账")
        win.geometry("420x320")
        win.configure(bg=StyleConfig.COLORS['light'])
        win.transient(self.parent)
        win.grab_set()
        self._center_window(win, 420, 320)

        card = CardFrame(win, bg=StyleConfig.COLORS['white'])
        card.pack(fill='both', expand=True, padx=20, pady=20)
        content = ModernFrame(card, bg=StyleConfig.COLORS['white'])
        content.pack(fill='both', expand=True, padx=20, pady=20)

        tk.Label(content, text="转出账户", bg=StyleConfig.COLORS['white']
                 ).pack(anchor='w')
        src = ModernCombobox(content, values=names, width=30)
        src.set(names[0]); src.pack(fill='x', pady=5)

        tk.Label(content, text="转入账户", bg=StyleConfig.COLORS['white']
                 ).pack(anchor='w')
        dst = ModernCombobox(content, values=names, width=30)
        dst.set(names[1]); dst.pack(fill='x', pady=5)

        tk.Label(content, text="金额", bg=StyleConfig.COLORS['white']
                 ).pack(anchor='w')
        amt = ModernEntry(content, width=30); amt.pack(fill='x', pady=5)

        def do_transfer():
            try:
                amount = float(amt.get().strip())
                if amount <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("错误", "金额必须是正数", parent=win)
                return
            src_id = int(src.get().split(" - ")[0])
            dst_id = int(dst.get().split(" - ")[0])
            if src_id == dst_id:
                messagebox.showerror("错误", "转出和转入不能是同一账户",
                                     parent=win)
                return
            self._write_transfer_records(src_id, dst_id, amount, df, target_user)
            win.destroy()
            self.recalculate_accounts()
            messagebox.showinfo("成功", "转账完成", parent=self.parent)

        ModernButton(content, text="✅ 确认转账", command=do_transfer,
                     bg=StyleConfig.COLORS['success'], width=15
                     ).pack(pady=15)

    def _write_transfer_records(self, src_id, dst_id, amount, accounts_df,
                                target_user=None):
        """写入转账记录到账本（底层逻辑保留）"""
        target_user = target_user or self._current_target_user()
        if self.is_admin:
            if not target_user or target_user not in self.ledger_data_files:
                return
            data_file = self.ledger_data_files[target_user]
        else:
            data_file = self.ledger_data_file

        ledger = self._safe_read_excel(data_file)
        if ledger.empty:
            ledger = pd.DataFrame(columns=[
                "记录ID", "类型", "金额", "分类", "日期",
                "支付方式", "时间", "创建时间", "用户名",
                "标签", "照片", "账户ID", "债务ID"])

        for col, default in [("账户ID", ""), ("债务ID", "")]:
            if col not in ledger.columns:
                ledger[col] = default

        next_id = 1 if ledger.empty else int(ledger["记录ID"].max()) + 1
        now = dt.now()

        rows = []
        for acct_id, rtype in [(src_id, "支出"), (dst_id, "收入")]:
            rows.append({
                "记录ID": next_id, "类型": rtype, "金额": amount,
                "分类": "🔁 转账", "日期": now.strftime(StyleConfig.DATE_FORMAT),
                "支付方式": "转账", "时间": "",
                "创建时间": now.strftime(StyleConfig.DATETIME_FORMAT),
                "用户名": target_user or self.username, "标签": "转账",
                "照片": "", "账户ID": acct_id, "债务ID": ""
            })
            next_id += 1
        ledger = pd.concat([ledger, pd.DataFrame(rows)], ignore_index=True)
        self._safe_write_excel(ledger, data_file)

        try:
            if hasattr(self, 'load_ledger_data'):
                self.load_ledger_data()
        except Exception as e:
            logger.debug(f"刷新列表失败: {e}")

    # ==================== 余额重算 ====================

    def recalculate_accounts(self):
        """重算账户余额（底层逻辑保留；若 UI 未创建则仅静默重算并写回文件）"""
        target_user = self._current_target_user()
        if target_user is None:
            return

        # 判断当前是否有账户 UI 显示，决定是否需要渲染
        has_ui = bool(getattr(self, 'account_tree', None))

        def task():
            path = self._ensure_accounts_file(target_user)
            if not path:
                return pd.DataFrame()
            accounts = self._safe_read_excel(path)
            if accounts.empty:
                return accounts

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

            if ledger.empty or "账户ID" not in ledger.columns:
                accounts["当前余额"] = accounts["初始余额"]
                self._safe_write_excel(accounts, path)
                return accounts

            ledger["账户ID"] = pd.to_numeric(ledger["账户ID"], errors='coerce')
            ledger = ledger.dropna(subset=["账户ID"])
            ledger["金额"] = pd.to_numeric(ledger["金额"],
                                           errors='coerce').fillna(0)
            ledger["_sign"] = ledger["类型"].map(BALANCE_SIGN).fillna(0)
            ledger["_delta"] = ledger["金额"] * ledger["_sign"]

            grouped = ledger.groupby("账户ID")["_delta"].sum().to_dict()

            def calc(row):
                try:
                    init = float(row.get("初始余额", 0) or 0)
                except (ValueError, TypeError):
                    init = 0.0
                try:
                    aid = int(row["账户ID"])
                except (ValueError, TypeError):
                    return init
                delta = grouped.get(aid, 0.0)
                return round(init + delta, 2)

            accounts["当前余额"] = accounts.apply(calc, axis=1)
            self._safe_write_excel(accounts, path)
            return accounts

        def done(df, error):
            if error:
                logger.error(f"重算账户余额失败: {error}")
                return
            # 只有在账户 UI 存在时才渲染
            if has_ui:
                self._render_accounts(df)

        AsyncTask(parent=self.parent, task_func=task, callback=done).start()

    # ==================== 记账集成 ====================

    def _get_account_options(self, username=None):
        """返回账户选项列表，支持指定用户（供债务还款弹窗使用）"""
        username = username or self._current_target_user()
        if not username:
            return ["未指定"]
        path = self._ensure_accounts_file(username)
        if not path or not self._data_exists(path):
            return ["未指定"]
        df = self._safe_read_excel(path)
        if df.empty:
            return ["未指定"]
        return ["未指定"] + [
            f"{r['账户ID']} - {r['账户名']}" for _, r in df.iterrows()
        ]