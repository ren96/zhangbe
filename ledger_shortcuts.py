# -*- coding: utf-8 -*-
"""键盘快捷键 Mixin

统一管理所有全局/局部快捷键。
在 LedgerManagementInterface.create_interface() 末尾调用 bind_shortcuts()。
"""

import sys
import logging
import tkinter as tk
from tkinter import ttk, messagebox

from config import StyleConfig

logger = logging.getLogger(__name__)


class LedgerShortcutsMixin:
    """键盘快捷键功能 Mixin"""

    # ==================== 工具 ====================

    @staticmethod
    def _is_input_widget(widget):
        """判断是否为输入类控件（避免在输入时误触发）"""
        return isinstance(widget, (tk.Entry, ttk.Entry,
                                    ttk.Combobox, tk.Text))

    def _current_focus_is_input(self):
        try:
            return self._is_input_widget(self.parent.focus_get())
        except Exception:
            return False

    def _get_topmost_toplevel(self):
        """返回当前最上层的 Toplevel（用于 Esc 关闭）"""
        try:
            current = self.parent.grab_current()
            if current and isinstance(current, tk.Toplevel) \
                    and current.winfo_exists():
                return current

            toplevels = [w for w in self.parent.winfo_children()
                         if isinstance(w, tk.Toplevel) and w.winfo_exists()]
            return toplevels[-1] if toplevels else None
        except Exception:
            return None

    # ==================== 绑定入口 ====================

    def bind_shortcuts(self):
        """在界面创建完成后调用一次"""
        b = self.parent.bind

        # 全局（输入框里也生效）
        b('<F1>', self._on_shortcut_help, add='+')
        b('<Escape>', self._on_escape, add='+')
        for i in range(1, 10):
            b(f'<Control-Key-{i}>',
              lambda e, idx=i - 1: self._switch_tab(idx), add='+')

        # 账本管理页
        b('<Control-n>', self._shortcut_new, add='+')
        b('<Control-s>', self._shortcut_save, add='+')
        b('<Control-f>', self._shortcut_search, add='+')
        b('<Control-d>', self._shortcut_dup, add='+')
        b('<Control-e>', self._shortcut_edit, add='+')

        # 翻页（从 ledger_records.py 迁移过来）
        b('<Control-Left>', lambda e: self.go_to_previous_page(), add='+')
        b('<Control-Right>', lambda e: self.go_to_next_page(), add='+')
        b('<Control-Home>', lambda e: self.go_to_first_page(), add='+')
        b('<Control-End>', lambda e: self.go_to_last_page(), add='+')

        # 列表聚焦时的 Delete
        if hasattr(self, 'record_tree') and self.record_tree is not None:
            try:
                self.record_tree.configure(takefocus=True)
                self.record_tree.bind(
                    '<Delete>', lambda e: self._shortcut_delete(), add='+')
            except Exception as e:
                logger.debug(f"绑定 Delete 失败: {e}")

        logger.info("键盘快捷键绑定完成")

    # ==================== 各快捷键 ====================

    def _on_shortcut_help(self, event=None):
        """F1：快捷键帮助"""
        win = tk.Toplevel(self.parent)
        win.title("⌨️ 快捷键帮助")
        win.geometry("540x620")
        win.configure(bg=StyleConfig.COLORS['light'])
        win.transient(self.parent)
        win.grab_set()
        try:
            self._center_window(win, 540, 620)
        except Exception:
            pass

        tk.Label(win, text="⌨️ 键盘快捷键",
                 font=("微软雅黑", 16, "bold"),
                 bg=StyleConfig.COLORS['light'],
                 fg=StyleConfig.COLORS['dark']).pack(pady=20)

        groups = [
            ("📝 记账操作", [
                ("Ctrl + N", "新建记录（聚焦类型）"),
                ("Ctrl + S", "保存当前表单"),
                ("Ctrl + D", "复制选中记录到表单"),
                ("Ctrl + E", "编辑选中记录"),
                ("Delete",   "删除选中记录"),
            ]),
            ("🔍 搜索与导航", [
                ("Ctrl + F",    "聚焦搜索框"),
                ("Ctrl + ←",    "上一页"),
                ("Ctrl + →",    "下一页"),
                ("Ctrl + Home", "首页"),
                ("Ctrl + End",  "末页"),
            ]),
            ("🗂️ 通用", [
                ("Ctrl + 1~9", "切换到第 N 个选项卡"),
                ("Esc",        "清空表单 / 关闭弹窗"),
                ("F1",         "显示本帮助"),
            ]),
        ]

        body = tk.Frame(win, bg=StyleConfig.COLORS['light'])
        body.pack(fill='both', expand=True, padx=30)

        for title, items in groups:
            tk.Label(body, text=title, font=("微软雅黑", 12, "bold"),
                     bg=StyleConfig.COLORS['light'],
                     fg=StyleConfig.COLORS['primary']
                     ).pack(anchor='w', pady=(12, 4))
            for key, desc in items:
                row = tk.Frame(body, bg=StyleConfig.COLORS['light'])
                row.pack(fill='x', pady=2)
                tk.Label(row, text=key, font=("Consolas", 10, "bold"),
                         bg=StyleConfig.COLORS['white'],
                         fg=StyleConfig.COLORS['text'],
                         width=14, anchor='w', relief='solid', bd=1
                         ).pack(side=tk.LEFT, padx=(0, 10))
                tk.Label(row, text=desc, font=("微软雅黑", 10),
                         bg=StyleConfig.COLORS['light'],
                         fg=StyleConfig.COLORS['text']
                         ).pack(side=tk.LEFT)

        tk.Button(win, text="关闭", command=win.destroy,
                  bg=StyleConfig.COLORS['primary'], fg="white",
                  relief='flat', bd=0, font=("微软雅黑", 10),
                  width=10, height=1).pack(pady=16)

    def _on_escape(self, event=None):
        """Esc：优先关闭弹窗，其次清空表单"""
        top = self._get_topmost_toplevel()
        if top:
            try:
                top.destroy()
                return "break"
            except Exception as e:
                logger.debug(f"关闭弹窗失败: {e}")

        if hasattr(self, 'clear_form'):
            try:
                has_content = bool(
                    self.type_combo.get() or
                    self.amount_entry.get() or
                    self.category_combo.get()
                )
                if has_content:
                    self.clear_form()
                    return "break"
            except Exception:
                pass
        return None

    def _switch_tab(self, idx):
        try:
            tabs = self.notebook.tabs()
            if 0 <= idx < len(tabs):
                self.notebook.select(tabs[idx])
        except Exception as e:
            logger.debug(f"切换选项卡失败: {e}")

    def _shortcut_new(self, event=None):
        if self._current_focus_is_input():
            return None
        try:
            self.notebook.select(0)
            self.clear_form()
            self.type_combo.focus_set()
            return "break"
        except Exception as e:
            logger.debug(f"新建记录失败: {e}")

    def _shortcut_save(self, event=None):
        if self._current_focus_is_input():
            return None
        try:
            if getattr(self, 'selected_record_id', None):
                self.update_record()
            else:
                self.add_record()
            return "break"
        except Exception as e:
            logger.debug(f"保存失败: {e}")

    def _shortcut_search(self, event=None):
        try:
            self.notebook.select(0)
            self.search_entry.focus_set()
            self.search_entry.select_range(0, tk.END)
            return "break"
        except Exception as e:
            logger.debug(f"聚焦搜索框失败: {e}")

    def _shortcut_dup(self, event=None):
        if self._current_focus_is_input():
            return None
        if not getattr(self, 'selected_record_id', None):
            messagebox.showinfo("提示", "请先选择一条记录",
                                parent=self.parent)
            return "break"
        try:
            # 保留表单内容，但解除"编辑模式" → 变成"新建"
            self.selected_record_id = None
            self.selected_record_owner = None
            self.add_button.config(state=tk.NORMAL)
            self.update_button.config(state=tk.DISABLED)
            if getattr(self, 'is_admin', False) and \
                    getattr(self, 'delete_button', None):
                self.delete_button.config(state=tk.DISABLED)
            self.type_combo.focus_set()
            return "break"
        except Exception as e:
            logger.debug(f"复制记录失败: {e}")

    def _shortcut_edit(self, event=None):
        if self._current_focus_is_input():
            return None
        try:
            sel = self.record_tree.selection()
            if sel:
                values = self.record_tree.item(sel[0])["values"]
                self.edit_record_by_id(values[0], values[4], self.parent)
            return "break"
        except Exception as e:
            logger.debug(f"编辑记录失败: {e}")

    def _shortcut_delete(self, event=None):
        try:
            if getattr(self, 'selected_record_id', None):
                self.delete_record()
            return "break"
        except Exception as e:
            logger.debug(f"删除记录失败: {e}")