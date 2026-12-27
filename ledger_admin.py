# -*- coding: utf-8 -*-
"""管理员工具 Mixin - 用户管理、登录历史、修改密码、系统统计

★ 本次修改（移除债务档案 / 财务目标）：
  - delete_user() 只清理 _账户数据.xlsx，不再清理 _财务目标.xlsx / _债务档案.xlsx

★ 修复2：重构 update_system_stats 中难以阅读的错误处理 lambda。
★ 修复8：_refresh_user_dropdown 空用户处理，避免触发 on_user_change 崩溃。
"""

import tkinter as tk
from tkinter import messagebox, ttk, filedialog
import pandas as pd
import os
import json
import time
import hashlib
import secrets
import threading
import logging
from datetime import datetime as dt

from config import StyleConfig, DEFAULT_ADMIN_USERNAME
from ledger_base import LedgerBaseMixin
from utils import ErrorHandler, AsyncTask
from widgets import (ModernFrame, ModernLabel, ModernButton, ModernEntry,
                     ModernCombobox, CardFrame, DateRangeSelector, SectionCard,
                     ScrollFrame)

logger = logging.getLogger(__name__)


class LedgerAdminMixin(LedgerBaseMixin):
    """管理员工具 Mixin"""

    # ==================== 管理员工具选项卡 ====================

    def create_admin_tools_tab(self):
        if not self.is_admin:
            return

        admin_tools_frame = ModernFrame(self.notebook,
                                        bg=StyleConfig.BACKGROUND_COLOR)
        self.notebook.add(admin_tools_frame, text="管理员工具")

        card_bg = StyleConfig.CARD_BACKGROUND
        scroll = ScrollFrame(admin_tools_frame,
                             bg=StyleConfig.BACKGROUND_COLOR)
        scroll.pack(fill='both', expand=True)
        container = tk.Frame(scroll.inner, bg=StyleConfig.BACKGROUND_COLOR)
        container.pack(fill='both', expand=True, padx=18, pady=(4, 14))

        # ---------- 系统统计 ----------
        stats_card = SectionCard(container, title="系统统计",
                                 subtitle="用户、账本、登录与备份概览",
                                 icon="chart")
        stats_card.pack(fill='x')

        ModernButton(stats_card.actions, text="刷新",
                     command=self.update_system_stats,
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=10, pady=4).pack(side='right')

        stats_host = tk.Frame(stats_card.content_frame, bg=card_bg)
        stats_host.pack(fill='both', expand=True)
        self._stats_host = stats_host
        stats_host.grid_columnconfigure(0, weight=1, uniform='stats')
        stats_host.grid_columnconfigure(1, weight=1, uniform='stats')

        # ---------- 系统工具 ----------
        tools_card = SectionCard(container, title="系统工具",
                                 subtitle="维护类操作，执行前请确认影响范围",
                                 icon="settings")
        tools_card.pack(fill='x', pady=(12, 0))

        tools_row = tk.Frame(tools_card.content_frame, bg=card_bg)
        tools_row.pack(fill='x')

        ModernButton(tools_row, text="立即备份", command=self.backup_now,
                     variant='soft', bg=StyleConfig.SUCCESS_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=14, pady=5).pack(side='left')

        ModernButton(tools_row, text="清理空数据",
                     command=self.cleanup_empty_data,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.DANGER_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=14, pady=5).pack(side='left', padx=(8, 0))

        tk.Label(tools_row, text="清理不会删除用户与账目，仅移除空记录",
                 font=(StyleConfig.FONT_FAMILY, 8),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='left', padx=(12, 0))

        self.update_system_stats()

    # ==================== 系统统计 ====================

    def _render_admin_stats(self, sections=None, message=None, error=None):
        """把统计结果渲染成 2×2 信息块

        sections: [(标题, [(名称, 数值), ...]), ...]
        """
        host = getattr(self, '_stats_host', None)
        if host is None:
            return
        try:
            if not host.winfo_exists():
                return
        except Exception:
            return

        for child in host.winfo_children():
            child.destroy()

        card_bg = StyleConfig.CARD_BACKGROUND

        if error or message:
            tk.Label(host, text=(error or message),
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg,
                     fg=(StyleConfig.DANGER_COLOR if error
                         else StyleConfig.TEXT_TERTIARY),
                     anchor='w', justify='left', wraplength=860
                     ).grid(row=0, column=0, columnspan=2, sticky='w')
            return

        for index, (title, rows) in enumerate(sections or []):
            row_idx, col_idx = index // 2, index % 2

            block = tk.Frame(host, bg=card_bg)
            block.grid(row=row_idx, column=col_idx, sticky='nw',
                       padx=(0 if col_idx == 0 else 24, 0),
                       pady=(0 if row_idx == 0 else 16, 0))

            tk.Label(block, text=title,
                     font=(StyleConfig.FONT_FAMILY, 10, "bold"),
                     bg=card_bg, fg=StyleConfig.PRIMARY_DARK,
                     anchor='w').pack(anchor='w', pady=(0, 5))

            for key, value in rows:
                line = tk.Frame(block, bg=card_bg)
                line.pack(anchor='w')
                tk.Label(line, text=key,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=card_bg, fg=StyleConfig.TEXT_TERTIARY,
                         anchor='w', width=12).pack(side='left')
                tk.Label(line, text=value,
                         font=(StyleConfig.FONT_FAMILY, 9),
                         bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                         anchor='w').pack(side='left')

    def update_system_stats(self):
        """刷新系统统计信息

        ★ 修复2：将原来内嵌的复杂 lambda 错误处理改为具名函数，
        可读性和可维护性大幅提升。
        """
        if not self.is_admin:
            return

        def _render_stats_error(err):
            """统一的统计错误渲染"""
            self._render_admin_stats(error=str(err))

        def _render_stats_text(text):
            """统一的统计提示渲染"""
            self._render_admin_stats(message=text)

        try:
            def async_generate_system_stats():
                user_df = self._safe_read_excel(self.user_data_file)
                total_users = len(user_df)
                admin_users = len(user_df[user_df["角色"] == "admin"]) \
                    if not user_df.empty and "角色" in user_df.columns else 0
                normal_users = total_users - admin_users

                total_records = 0
                total_income = 0
                total_expense = 0
                for file_path in self.ledger_data_files.values():
                    try:
                        ledger_df = self._safe_read_excel(file_path)
                        if ledger_df.empty:
                            continue
                        ledger_df["金额"] = pd.to_numeric(ledger_df["金额"],
                                                           errors='coerce').fillna(0)
                        total_records += len(ledger_df)
                        total_income += ledger_df[
                            ledger_df["类型"] == "收入"]["金额"].sum()
                        total_expense += ledger_df[
                            ledger_df["类型"] == "支出"]["金额"].sum()
                    except Exception as e:
                        logger.debug(f"统计 {file_path} 失败: {e}")
                        continue

                total_balance = total_income - total_expense

                # ★ 优先走内存缓存，避免延迟写盘导致的"旧数据"
                login_df = None
                if self.db_manager is not None:
                    try:
                        login_df = self.db_manager.get_login_history()
                    except Exception as e:
                        logger.debug(f"从 db_manager 读取登录历史失败: {e}")
                        login_df = None
                if login_df is None or login_df.empty:
                    if self._data_exists(self.login_history_file):
                        login_df = self._safe_read_excel(self.login_history_file)

                if login_df is not None and not login_df.empty:
                    total_logins = len(login_df)
                    successful_logins = len(login_df[login_df["登录状态"] == "成功"]) \
                        if "登录状态" in login_df.columns else 0
                    failed_logins = len(login_df[login_df["登录状态"] == "失败"]) \
                        if "登录状态" in login_df.columns else 0
                else:
                    total_logins = successful_logins = failed_logins = 0

                import storage
                ledger_files = storage.list_datasets("_ledger")

                backup_info = {
                    'exists': os.path.exists(self.backup_state_file),
                    'last_backup_month': '未知',
                    'last_backup_time': '未知',
                    'backup_dir_exists': os.path.exists(self.backup_dir),
                    'backup_folders_count': 0,
                    'latest_backup': None,
                    'backup_size': None
                }

                if os.path.exists(self.backup_state_file):
                    try:
                        with open(self.backup_state_file, 'r',
                                  encoding='utf-8') as f:
                            backup_state = json.load(f)
                        backup_info['last_backup_month'] = backup_state.get(
                            'last_backup_month', '未知')
                        backup_info['last_backup_time'] = backup_state.get(
                            'last_backup_time', '未知')
                    except Exception as e:
                        logger.warning(f"读取备份状态文件失败: {e}")

                if os.path.exists(self.backup_dir):
                    backup_folders = [f for f in os.listdir(self.backup_dir)
                                      if f.startswith("账本备份_")]
                    backup_info['backup_folders_count'] = len(backup_folders)
                    if backup_folders:
                        backup_folders.sort(reverse=True)
                        latest_backup = backup_folders[0]
                        backup_path = os.path.join(self.backup_dir,
                                                   latest_backup)
                        backup_info['latest_backup'] = latest_backup
                        backup_info['backup_size'] = self.get_folder_size(
                            backup_path)

                return {
                    'total_users': total_users,
                    'admin_users': admin_users,
                    'normal_users': normal_users,
                    'total_records': total_records,
                    'total_income': total_income,
                    'total_expense': total_expense,
                    'total_balance': total_balance,
                    'total_logins': total_logins,
                    'successful_logins': successful_logins,
                    'failed_logins': failed_logins,
                    'ledger_files_count': len(ledger_files),
                    'backup_info': backup_info
                }

            def _render_sections(sections):
                self._render_admin_stats(sections=sections)

            def on_system_stats_generated(result):
                bi = result['backup_info']
                data_rows = [
                    ("账本数据文件", f"{result['ledger_files_count']} 个"),
                ]
                if bi['exists']:
                    data_rows.append(("最后备份", str(bi['last_backup_time'])))
                else:
                    data_rows.append(("备份状态", "尚未进行自动备份"))
                if bi['backup_dir_exists']:
                    data_rows.append(
                        ("备份数量", f"{bi['backup_folders_count']} 个"))
                    if bi['latest_backup']:
                        data_rows.append(("最新备份", bi['latest_backup']))
                        data_rows.append(("备份大小", str(bi['backup_size'])))
                else:
                    data_rows.append(("备份目录", "不存在"))

                _render_sections([
                    ("用户统计", [
                        ("总用户数", f"{result['total_users']} 人"),
                        ("管理员", f"{result['admin_users']} 人"),
                        ("普通用户", f"{result['normal_users']} 人"),
                    ]),
                    ("账本统计", [
                        ("总记录数", f"{result['total_records']} 条"),
                        ("总收入", f"{result['total_income']:,.2f} 元"),
                        ("总支出", f"{result['total_expense']:,.2f} 元"),
                        ("总余额", f"{result['total_balance']:,.2f} 元"),
                    ]),
                    ("登录统计", [
                        ("总登录次数", f"{result['total_logins']} 次"),
                        ("成功登录", f"{result['successful_logins']} 次"),
                        ("失败登录", f"{result['failed_logins']} 次"),
                    ]),
                    ("数据与备份", data_rows),
                ])
            def _stats_callback(result, error):
                if error:
                    _render_stats_error(error)
                else:
                    on_system_stats_generated(result)

            # 重置为加载中提示
            _render_stats_text("正在生成系统统计信息...")

            AsyncTask(
                parent=self.parent,
                task_func=async_generate_system_stats,
                callback=_stats_callback,
            ).start()

        except Exception as e:
            _render_stats_error(e)

    # ==================== 立即备份 / 清理 ====================

    def backup_now(self):
        """立即执行备份 - 防呆：防止重复触发"""
        if getattr(self, '_backup_running', False):
            messagebox.showwarning("请稍候", "备份正在进行中，请稍候...",
                                   parent=self.parent)
            return
        self._backup_running = True

        try:
            def do_backup():
                try:
                    success = self.perform_auto_backup()
                    if success:
                        self.parent.after(0, lambda: messagebox.showinfo(
                            "备份成功", "数据备份已完成！", parent=self.parent))
                        self.parent.after(0, self.update_system_stats)
                    else:
                        self.parent.after(0, lambda: messagebox.showerror(
                            "备份失败", "数据备份失败，请检查日志。",
                            parent=self.parent))
                except Exception as exc:
                    err_text = str(exc)

                    def _report_error(msg=err_text):
                        messagebox.showerror(
                            "备份错误", f"备份过程中发生错误: {msg}",
                            parent=self.parent)

                    self.parent.after(0, _report_error)
                finally:
                    self._backup_running = False

            backup_thread = threading.Thread(target=do_backup, daemon=True)
            backup_thread.start()
            messagebox.showinfo("备份开始", "数据备份已开始，请稍候...",
                                parent=self.parent)

        except Exception as e:
            self._backup_running = False
            messagebox.showerror("备份错误", f"启动备份失败: {str(e)}",
                                 parent=self.parent)

    def cleanup_empty_data(self):
        if not self.is_admin:
            return

        try:
            import storage
            cleaned_files = 0
            for username, file_path in list(self.ledger_data_files.items()):
                try:
                    df = self._safe_read_excel(file_path)
                    if df.empty:
                        storage.delete(file_path)
                        del self.ledger_data_files[username]
                        cleaned_files += 1
                        logger.info(f"清理空账本数据集: {file_path}")
                except Exception as e:
                    logger.debug(f"清理 {file_path} 失败: {e}")
                    continue

            messagebox.showinfo("清理完成",
                                f"已清理 {cleaned_files} 个空数据集",
                                parent=self.parent)
            self.update_system_stats()

        except Exception as e:
            messagebox.showerror("错误", f"清理数据失败: {str(e)}",
                                 parent=self.parent)

    # ==================== 修改密码 ====================

    def change_password(self):
        password_window = tk.Toplevel(self.parent)
        password_window.title("修改密码")
        password_window.geometry("420x500")
        password_window.resizable(False, False)
        password_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
        password_window.transient(self.parent)
        password_window.grab_set()

        password_window.update_idletasks()
        x = (password_window.winfo_screenwidth() // 2) - (420 // 2)
        y = (password_window.winfo_screenheight() // 2) - (500 // 2)
        password_window.geometry(f"+{x}+{y}")

        card_bg = StyleConfig.CARD_BACKGROUND

        head = tk.Frame(password_window, bg=StyleConfig.BACKGROUND_COLOR)
        head.pack(fill='x', padx=22, pady=(18, 12))

        tk.Label(head, text="修改密码",
                 font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(anchor='w')

        tk.Label(head, text=f"当前用户：{self.username}",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(3, 0))

        form_container = tk.Frame(
            password_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        form_container.pack(fill='both', expand=True, padx=22, pady=(0, 18))

        button_frame = tk.Frame(form_container, bg=card_bg)
        button_frame.pack(side='bottom', fill='x', padx=18, pady=(0, 16))

        body = tk.Frame(form_container, bg=card_bg)
        body.pack(fill='both', expand=True, padx=18, pady=16)

        def _add_field(label_text):
            tk.Label(body, text=label_text,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     bg=card_bg, fg=StyleConfig.TEXT_SECONDARY,
                     anchor='w').pack(fill='x', pady=(0, 5))

            entry = tk.Entry(body, show="●",
                             font=(StyleConfig.FONT_FAMILY, 10),
                             bd=0, relief='flat', bg=card_bg,
                             fg=StyleConfig.TEXT_PRIMARY,
                             insertbackground=StyleConfig.PRIMARY_COLOR,
                             highlightthickness=1,
                             highlightbackground=StyleConfig.BORDER_COLOR,
                             highlightcolor=StyleConfig.PRIMARY_COLOR)
            entry.pack(fill='x', ipady=7, padx=1, pady=(0, 14))
            return entry

        old_password_entry = _add_field("旧密码")
        new_password_entry = _add_field("新密码")
        confirm_password_entry = _add_field("确认新密码")

        tk.Label(body, text="密码至少 6 个字符",
                 font=(StyleConfig.FONT_FAMILY, 8),
                 bg=card_bg, fg=StyleConfig.WARNING_COLOR,
                 anchor='w').pack(anchor='w')

        def save_new_password(user=None):
            old_password = old_password_entry.get()
            new_password = new_password_entry.get()
            confirm_password = confirm_password_entry.get()

            if not old_password or not new_password or not confirm_password:
                messagebox.showerror("错误", "请填写所有字段",
                                     parent=password_window)
                return

            if len(new_password) < 6:
                messagebox.showerror("错误", "新密码至少需要6个字符",
                                     parent=password_window)
                return

            if new_password != confirm_password:
                messagebox.showerror("错误", "两次输入的新密码不一致",
                                     parent=password_window)
                return

            try:
                if self.db_manager is None:
                    messagebox.showerror("错误", "数据库管理器不可用",
                                         parent=password_window)
                    return

                is_valid, _ = self.db_manager.verify_user(self.username,
                                                           old_password)
                if not is_valid:
                    messagebox.showerror("错误", "旧密码不正确",
                                         parent=password_window)
                    return

                if not self.db_manager.update_password(self.username,
                                                        new_password):
                    messagebox.showerror("错误", "密码更新失败",
                                         parent=password_window)
                    return

                logger.info(f"用户 {self.username} 修改密码成功")
                messagebox.showinfo("成功", "密码修改成功！",
                                    parent=password_window)
                password_window.destroy()

            except Exception as e:
                logger.error(f"用户 {self.username} 修改密码失败: {e}")
                messagebox.showerror("错误", f"修改密码失败: {str(e)}",
                                     parent=password_window)

        ModernButton(button_frame, text="取消",
                     command=password_window.destroy,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=14, pady=5).pack(side='right')

        ModernButton(button_frame, text="保存",
                     command=save_new_password,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=18, pady=5).pack(side='right', padx=(0, 8))

        old_password_entry.focus()

    # ==================== 用户管理 ====================

    def manage_users(self):
        if not self.is_admin:
            messagebox.showwarning("权限不足", "只有管理员可以访问用户管理功能",
                                   parent=self.parent)
            return

        user_manage_window = tk.Toplevel(self.parent)
        user_manage_window.title("用户管理")
        user_manage_window.geometry("760x620")
        user_manage_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
        user_manage_window.transient(self.parent)
        user_manage_window.grab_set()

        user_manage_window.update_idletasks()
        x = (user_manage_window.winfo_screenwidth() // 2) - (760 // 2)
        y = (user_manage_window.winfo_screenheight() // 2) - (620 // 2)
        user_manage_window.geometry(f"+{x}+{y}")

        card_bg = StyleConfig.CARD_BACKGROUND

        head = tk.Frame(user_manage_window,
                        bg=StyleConfig.BACKGROUND_COLOR)
        head.pack(fill='x', padx=22, pady=(18, 12))

        tk.Label(head, text="用户管理",
                 font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(anchor='w')

        tk.Label(head, text="查看账号角色、重置密码或删除用户",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(3, 0))

        list_container = tk.Frame(
            user_manage_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        list_container.pack(fill='both', expand=True, padx=22)

        tree_wrap = tk.Frame(list_container, bg=card_bg)
        tree_wrap.pack(fill='both', expand=True, padx=1, pady=1)

        columns = ("用户名", "角色", "注册时间")
        user_tree = ttk.Treeview(tree_wrap, columns=columns,
                                 show="headings", height=8)

        user_tree.column("用户名", width=200, anchor='w')
        user_tree.column("角色", width=120, anchor='w')
        user_tree.column("注册时间", width=260, anchor='w')

        for col in columns:
            user_tree.heading(col, text=col)

        scrollbar = ttk.Scrollbar(tree_wrap, orient="vertical",
                                  command=user_tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill='y')
        user_tree.configure(yscrollcommand=scrollbar.set)

        user_tree.pack(side='left', fill='both', expand=True)

        button_container = tk.Frame(user_manage_window,
                                    bg=StyleConfig.BACKGROUND_COLOR)
        button_container.pack(fill='x', padx=22, pady=14)

        def _refresh_user_dropdown():
            """同步刷新主界面上的管理员用户下拉框

            ★ 修复8：若列表为空，直接清空记录列表并返回，
            不再触发 on_user_change 以免崩溃。
            """
            try:
                if not self.is_admin:
                    return
                if not hasattr(self, 'user_combo') or self.user_combo is None:
                    return
                if not hasattr(self, 'user_var') or self.user_var is None:
                    return

                # 刷新字典
                if hasattr(self, 'get_all_ledger_data_files'):
                    self.ledger_data_files = self.get_all_ledger_data_files()

                user_list = list(self.ledger_data_files.keys())
                self.user_combo['values'] = user_list

                current = self.user_var.get()
                if current not in user_list:
                    if self.username in user_list:
                        self.user_var.set(self.username)
                    elif user_list:
                        self.user_var.set(user_list[0])
                    else:
                        # ★ 修复8：没有用户时清空下拉框并清空列表
                        self.user_var.set("")
                        try:
                            if hasattr(self, 'record_tree'):
                                for item in self.record_tree.get_children():
                                    self.record_tree.delete(item)
                        except Exception as e:
                            logger.debug(f"清空记录列表失败: {e}")
                        return
                # 数据变化 → 刷新列表
                if hasattr(self, 'on_user_change'):
                    self.on_user_change()
            except Exception as e:
                logger.debug(f"刷新用户下拉框失败: {e}")

        def load_users():
            try:
                for item in user_tree.get_children():
                    user_tree.delete(item)

                df = self._safe_read_excel(self.user_data_file)

                for _, row in df.iterrows():
                    role_text = "管理员" if row["角色"] == "admin" else "普通用户"
                    user_tree.insert("", "end", values=(
                        row["用户名"], role_text, row["注册时间"]))
            except Exception as e:
                messagebox.showerror("错误", f"加载用户数据失败: {str(e)}",
                                     parent=user_manage_window)

        def reset_password(user=None):
            selected = user_tree.selection()
            if not selected:
                messagebox.showwarning("警告", "请先选择一个用户",
                                       parent=user_manage_window)
                return

            username = user_tree.item(selected[0])["values"][0]

            if not messagebox.askyesno(
                    "确认",
                    f"确定要重置用户 '{username}' 的密码吗？\n"
                    f"新密码将设置为: 123456",
                    parent=user_manage_window):
                return

            try:
                df = self._safe_read_excel(self.user_data_file)

                user_row = df[df["用户名"] == username]
                if user_row.empty:
                    messagebox.showerror("错误", "用户不存在",
                                         parent=user_manage_window)
                    return

                salt = user_row.iloc[0]['盐值']
                if pd.isna(salt) or not str(salt).strip():
                    salt = secrets.token_hex(32)
                    df.loc[df["用户名"] == username, "盐值"] = salt

                iterations = 100000
                hashed_password = hashlib.pbkdf2_hmac(
                    'sha256', "123456".encode(), str(salt).encode(),
                    iterations).hex()

                df.loc[df["用户名"] == username, "密码"] = hashed_password
                if '迭代次数' in df.columns:
                    df.loc[df["用户名"] == username, "迭代次数"] = iterations
                else:
                    df['迭代次数'] = None
                    df.loc[df["用户名"] == username, "迭代次数"] = iterations

                self._safe_write_excel(df, self.user_data_file)

                messagebox.showinfo(
                    "成功",
                    f"用户 '{username}' 的密码已重置为: 123456",
                    parent=user_manage_window)

                load_users()
            except Exception as e:
                messagebox.showerror("错误", f"重置密码失败: {str(e)}",
                                     parent=user_manage_window)

        def delete_user():
            selected = user_tree.selection()
            if not selected:
                messagebox.showwarning("警告", "请先选择一个用户",
                                       parent=user_manage_window)
                return

            username = user_tree.item(selected[0])["values"][0]

            if username == self.username:
                messagebox.showwarning("警告", "不能删除当前登录的管理员账号！",
                                       parent=user_manage_window)
                return

            try:
                df_check = self._safe_read_excel(self.user_data_file)
                admin_count = len(df_check[df_check['角色'] == 'admin'])
                user_role = df_check[df_check['用户名'] == username]['角色']
                if (len(user_role) > 0 and user_role.iloc[0] == 'admin'
                        and admin_count <= 1):
                    messagebox.showwarning("警告",
                                           "系统中至少需要保留一个管理员账号！",
                                           parent=user_manage_window)
                    return
            except Exception as e:
                logger.warning(f"验证管理员权限时出错: {e}")

            if not messagebox.askyesno(
                    "确认",
                    f"确定要删除用户 '{username}' 吗？\n"
                    f"此操作将同时删除该用户的所有账本数据！",
                    parent=user_manage_window):
                return

            try:
                logger.info(f"管理员 {self.username} 开始删除用户: {username}")

                df = self._safe_read_excel(self.user_data_file)
                df = df[df["用户名"] != username]
                self._safe_write_excel(df, self.user_data_file)

                import storage
                user_ledger_file = os.path.join(
                    self.data_dir, f"{username}_账本数据.xlsx")
                if storage.delete(user_ledger_file):
                    logger.info(f"已删除用户 {username} 的账本数据集")

                # ★ 本次修改：只清理账户数据
                for suffix in ("_账户数据.xlsx",):
                    path = os.path.join(self.data_dir, f"{username}{suffix}")
                    storage.delete(path)

                if hasattr(self, 'ledger_data_files'):
                    self.ledger_data_files = self.get_all_ledger_data_files()

                logger.info(f"管理员 {self.username} 成功删除用户: {username}")
                messagebox.showinfo("成功", f"用户 '{username}' 已删除",
                                    parent=user_manage_window)

                load_users()
                # ★ 同步刷新主界面下拉框
                _refresh_user_dropdown()
            except Exception as e:
                logger.error(
                    f"管理员 {self.username} 删除用户 {username} 失败: {e}")
                messagebox.showerror("错误", f"删除用户失败: {str(e)}",
                                     parent=user_manage_window)

        ModernButton(button_container, text="关闭",
                     command=user_manage_window.destroy,
                     variant='ghost',
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=14, pady=5).pack(side='right')

        ModernButton(button_container, text="刷新列表",
                     command=load_users,
                     variant='ghost',
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=14, pady=5).pack(side='right', padx=(0, 6))

        ModernButton(button_container, text="删除用户",
                     command=delete_user,
                     variant='ghost',
                     bg=StyleConfig.BACKGROUND_COLOR,
                     fg=StyleConfig.DANGER_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=14, pady=5).pack(side='right', padx=(0, 6))

        ModernButton(button_container, text="重置密码",
                     command=reset_password,
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=14, pady=5).pack(side='right', padx=(0, 6))

        def show_user_context_menu(event):
            try:
                item = user_tree.identify_row(event.y)
                if item:
                    user_tree.selection_set(item)
                user_context_menu.post(event.x_root, event.y_root)
            except Exception as e:
                logger.error(f"显示用户右键菜单失败: {e}")

        def copy_user_info():
            selected = user_tree.selection()
            if not selected:
                messagebox.showwarning("警告", "请先选择一个用户",
                                       parent=user_manage_window)
                return
            values = user_tree.item(selected[0])["values"]
            copy_text = "\t".join([str(v) for v in values])
            user_manage_window.clipboard_clear()
            user_manage_window.clipboard_append(copy_text)
            messagebox.showinfo("成功", "用户信息已复制到剪贴板",
                                parent=user_manage_window)

        user_context_menu = tk.Menu(user_tree, tearoff=0)
        user_context_menu.add_command(label="重置密码",
                                      command=reset_password)
        user_context_menu.add_command(label="删除用户",
                                      command=delete_user)
        user_context_menu.add_separator()
        user_context_menu.add_command(label="复制用户信息",
                                      command=copy_user_info)
        user_context_menu.add_separator()
        user_context_menu.add_command(label="刷新列表", command=load_users)

        user_tree.bind("<Button-3>", show_user_context_menu)

        load_users()

    # ==================== 登录历史 ====================

    def view_login_history(self):
        if not self.is_admin:
            messagebox.showwarning("权限不足", "只有管理员可以查看登录历史",
                                   parent=self.parent)
            return

        history_window = tk.Toplevel(self.parent)
        history_window.title("登录历史")
        history_window.geometry("980x640")
        history_window.configure(bg=StyleConfig.BACKGROUND_COLOR)
        history_window.transient(self.parent)
        history_window.grab_set()

        history_window.update_idletasks()
        x = (history_window.winfo_screenwidth() // 2) - (980 // 2)
        y = (history_window.winfo_screenheight() // 2) - (640 // 2)
        history_window.geometry(f"+{x}+{y}")

        card_bg = StyleConfig.CARD_BACKGROUND

        head = tk.Frame(history_window, bg=StyleConfig.BACKGROUND_COLOR)
        head.pack(fill='x', padx=22, pady=(18, 12))

        tk.Label(head, text="登录历史",
                 font=(StyleConfig.FONT_FAMILY, 16, "bold"),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(anchor='w')

        tk.Label(head, text="按用户、状态与日期筛查登录记录",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=StyleConfig.BACKGROUND_COLOR,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(anchor='w', pady=(3, 0))

        filter_container = tk.Frame(
            history_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        filter_container.pack(fill='x', padx=22, pady=(0, 12))

        filter_content = tk.Frame(filter_container, bg=card_bg)
        filter_content.pack(fill='x', padx=14, pady=12)

        user_filter_frame = tk.Frame(filter_content, bg=card_bg)
        user_filter_frame.pack(fill='x', pady=(0, 8))

        tk.Label(user_filter_frame, text="用户名",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='left', padx=(0, 6))

        self.history_user_var = tk.StringVar(value="全部")
        self.history_user_combo = ModernCombobox(
            user_filter_frame,
            textvariable=self.history_user_var,
            width=14,
            background=card_bg)
        self.history_user_combo.pack(side='left', padx=(0, 18))

        tk.Label(user_filter_frame, text="状态",
                 font=(StyleConfig.FONT_FAMILY, 9),
                 bg=card_bg, fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='left', padx=(0, 6))

        self.history_status_var = tk.StringVar(value="全部")
        status_combo = ModernCombobox(user_filter_frame,
                                       textvariable=self.history_status_var,
                                       values=["全部", "成功", "失败", "异常"],
                                       width=10,
                                       background=card_bg)
        status_combo.pack(side='left')

        date_filter_frame = tk.Frame(filter_content, bg=card_bg)
        date_filter_frame.pack(fill='x')
        self.history_date_range = DateRangeSelector(
            date_filter_frame, label="日期范围", default_days=7)
        self.history_date_range.pack(side='left')

        filter_button_frame = tk.Frame(date_filter_frame, bg=card_bg)
        filter_button_frame.pack(side='right')

        ModernButton(filter_button_frame, text="关闭",
                     command=history_window.destroy,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=10, pady=4).pack(side='right', padx=(6, 0))

        ModernButton(filter_button_frame, text="清空筛选",
                     command=self.clear_login_history_filter,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=10, pady=4).pack(side='right', padx=(6, 0))

        ModernButton(filter_button_frame, text="导出",
                     command=self.export_login_history,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=(StyleConfig.FONT_FAMILY, 9),
                     padx=10, pady=4).pack(side='right', padx=(6, 0))

        ModernButton(filter_button_frame, text="筛选",
                     command=self.filter_login_history,
                     variant='soft', bg=StyleConfig.PRIMARY_COLOR,
                     font=(StyleConfig.FONT_FAMILY, 9, "bold"),
                     padx=12, pady=4).pack(side='right')

        list_container = tk.Frame(
            history_window, bg=card_bg,
            highlightbackground=StyleConfig.BORDER_COLOR,
            highlightthickness=1)
        list_container.pack(fill='both', expand=True, padx=22, pady=(0, 18))

        tree_wrap = tk.Frame(list_container, bg=card_bg)
        tree_wrap.pack(fill='both', expand=True, padx=1, pady=1)

        columns = ("用户名", "登录时间", "登录状态", "IP地址", "设备信息")
        self.history_tree = ttk.Treeview(tree_wrap, columns=columns,
                                          show="headings", height=10,
                                          style="Treeview")

        # 表格样式统一由 ui_theme 提供，这里不再覆盖全局样式

        self.history_tree.column("用户名", width=120, anchor='w')
        self.history_tree.column("登录时间", width=160, anchor='w')
        self.history_tree.column("登录状态", width=90, anchor='w')
        self.history_tree.column("IP地址", width=130, anchor='w')
        self.history_tree.column("设备信息", width=260, anchor='w')

        for col in columns:
            self.history_tree.heading(col, text=col)

        scrollbar = ttk.Scrollbar(tree_wrap, orient="vertical",
                                  command=self.history_tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill='y')
        self.history_tree.configure(yscrollcommand=scrollbar.set)

        self.history_tree.pack(side='left', fill='both', expand=True)

        def show_history_context_menu(event):
            try:
                item = self.history_tree.identify_row(event.y)
                if item:
                    self.history_tree.selection_set(item)
                history_context_menu.post(event.x_root, event.y_root)
            except Exception as e:
                logger.error(f"显示历史记录右键菜单失败: {e}")

        def copy_history_record():
            selected = self.history_tree.selection()
            if not selected:
                messagebox.showwarning("警告", "请先选择一条记录",
                                       parent=history_window)
                return
            values = self.history_tree.item(selected[0])["values"]
            copy_text = "\t".join([str(v) for v in values])
            history_window.clipboard_clear()
            history_window.clipboard_append(copy_text)
            messagebox.showinfo("成功", "记录已复制到剪贴板",
                                parent=history_window)

        def copy_all_history():
            all_items = self.history_tree.get_children()
            if not all_items:
                messagebox.showwarning("警告", "没有记录可复制",
                                       parent=history_window)
                return
            copy_lines = []
            for item in all_items:
                values = self.history_tree.item(item)["values"]
                copy_lines.append("\t".join([str(v) for v in values]))
            copy_text = "\n".join(copy_lines)
            history_window.clipboard_clear()
            history_window.clipboard_append(copy_text)
            messagebox.showinfo("成功",
                                f"已复制 {len(all_items)} 条记录到剪贴板",
                                parent=history_window)

        history_context_menu = tk.Menu(self.history_tree, tearoff=0)
        history_context_menu.add_command(label="复制记录",
                                          command=copy_history_record)
        history_context_menu.add_command(label="复制全部记录",
                                          command=copy_all_history)
        history_context_menu.add_separator()
        history_context_menu.add_command(label="导出",
                                          command=self.export_login_history)
        history_context_menu.add_command(label="刷新",
                                          command=self.load_login_history)

        self.history_tree.bind("<Button-3>", show_history_context_menu)

        self.load_login_history()

    def load_login_history(self):
        for item in self.history_tree.get_children():
            self.history_tree.delete(item)
        self.history_tree.insert("", "end",
                                 values=("加载中...", "", "", "", ""))

        def async_load_history():
            try:
                if self.db_manager:
                    try:
                        df = self.db_manager.get_login_history()
                        if not df.empty:
                            return df
                    except Exception as e:
                        logger.warning(f"从Excel读取登录历史失败: {e}")

                if not self._data_exists(self.login_history_file):
                    return pd.DataFrame(columns=["用户名", "登录时间",
                                                  "登录状态", "IP地址",
                                                  "设备信息"])

                return self._safe_read_excel(self.login_history_file)
            except Exception as e:
                logger.error(f"加载登录历史失败: {e}")
                return pd.DataFrame(columns=["用户名", "登录时间",
                                              "登录状态", "IP地址",
                                              "设备信息"])

        def on_history_loaded(result, error):
            try:
                for item in self.history_tree.get_children():
                    self.history_tree.delete(item)

                if error:
                    messagebox.showerror("错误",
                                         f"加载登录历史失败: {str(error)}",
                                         parent=self.parent)
                    return

                df = result

                if not df.empty:
                    users = ["全部"] + sorted(df["用户名"].unique().tolist())
                    if hasattr(self, 'history_user_combo'):
                        self.history_user_combo['values'] = users

                for _, row in df.iterrows():
                    self.history_tree.insert("", "end", values=(
                        row["用户名"], row["登录时间"], row["登录状态"],
                        row["IP地址"], row["设备信息"]))
            except Exception as e:
                messagebox.showerror("错误",
                                     f"处理登录历史数据失败: {str(e)}",
                                     parent=self.parent)

        AsyncTask(parent=self.parent, task_func=async_load_history,
                  callback=on_history_loaded).start()

    def filter_login_history(self):
        username = self.history_user_var.get()
        status = self.history_status_var.get()
        start_date, end_date = self.history_date_range.get_date_range()

        for item in self.history_tree.get_children():
            self.history_tree.delete(item)
        self.history_tree.insert("", "end",
                                 values=("筛选中...", "", "", "", ""))

        def async_filter_history():
            try:
                if self.db_manager:
                    try:
                        df = self.db_manager.get_login_history()
                        if not df.empty:
                            if username != "全部":
                                df = df[df["用户名"] == username]
                            if status != "全部":
                                df = df[df["登录状态"] == status]
                            if start_date:
                                df = df[df["登录时间"] >= start_date]
                            if end_date:
                                df = df[df["登录时间"] <= end_date + " 23:59:59"]
                            return df
                    except Exception as e:
                        logger.warning(f"从Excel筛选登录历史失败: {e}")

                if not self._data_exists(self.login_history_file):
                    return pd.DataFrame(columns=["用户名", "登录时间",
                                                  "登录状态", "IP地址",
                                                  "设备信息"])

                df = self._safe_read_excel(self.login_history_file)

                if username != "全部":
                    df = df[df["用户名"] == username]
                if status != "全部":
                    df = df[df["登录状态"] == status]
                if start_date:
                    df = df[df["登录时间"] >= start_date]
                if end_date:
                    df = df[df["登录时间"] <= end_date + " 23:59:59"]

                return df
            except Exception as e:
                logger.error(f"筛选登录历史失败: {e}")
                return pd.DataFrame(columns=["用户名", "登录时间",
                                              "登录状态", "IP地址",
                                              "设备信息"])

        def on_filter_completed(result, error):
            try:
                for item in self.history_tree.get_children():
                    self.history_tree.delete(item)

                if error:
                    messagebox.showerror("错误",
                                         f"筛选登录历史失败: {str(error)}",
                                         parent=self.parent)
                    return

                for _, row in result.iterrows():
                    self.history_tree.insert("", "end", values=(
                        row["用户名"], row["登录时间"], row["登录状态"],
                        row["IP地址"], row["设备信息"]))
            except Exception as e:
                messagebox.showerror("错误",
                                     f"处理筛选结果失败: {str(e)}",
                                     parent=self.parent)

        AsyncTask(parent=self.parent, task_func=async_filter_history,
                  callback=on_filter_completed).start()

    def clear_login_history_filter(self):
        self.history_user_var.set("全部")
        self.history_status_var.set("全部")
        self.history_date_range.reset(days=7)
        self.load_login_history()

    def export_login_history(self):
        try:
            file_path = filedialog.asksaveasfilename(
                title="导出登录历史",
                defaultextension=".xlsx",
                filetypes=[("Excel文件", "*.xlsx"), ("CSV文件", "*.csv")])

            if not file_path:
                return

            if not self._data_exists(self.login_history_file):
                messagebox.showwarning("警告", "没有登录历史数据可导出",
                                       parent=self.parent)
                return

            df = self._safe_read_excel(self.login_history_file)

            if file_path.endswith('.xlsx'):
                df.to_excel(file_path, index=False)
            else:
                df.to_csv(file_path, index=False, encoding='utf-8-sig')

            messagebox.showinfo("成功", f"登录历史已导出到: {file_path}",
                                parent=self.parent)

        except Exception as e:
            messagebox.showerror("错误", f"导出登录历史失败: {str(e)}",
                                 parent=self.parent)
