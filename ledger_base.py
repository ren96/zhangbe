# -*- coding: utf-8 -*-
"""公共基类 Mixin - 所有功能 Mixin 的父类

集中提供：
- 目标用户解析（管理员选用户 / 普通用户自己）
- 窗口居中
- 账本文件遍历
- 数据读写（SQLite 存储，方法名保留 *_excel 以兼容历史调用）
- 关联视图刷新
- 账户 ID 解析
- 统一账本加载入口 _load_merged_ledger_df
"""

import os
import tkinter as tk
import pandas as pd
import logging

from config import StyleConfig

logger = logging.getLogger(__name__)


class LedgerBaseMixin:
    """所有功能 Mixin 的公共父类"""

    def _current_target_user(self):
        if self.is_admin:
            try:
                selected = self.user_var.get() if hasattr(self, 'user_var') else None
                if selected and selected in self.ledger_data_files:
                    return selected
            except Exception as e:
                logger.debug(f"解析目标用户失败: {e}")
            return None
        return self.username

    def _get_target_data_file(self):
        if self.is_admin:
            user = self._current_target_user()
            if not user or user not in self.ledger_data_files:
                return None
            return self.ledger_data_files[user]
        return self.ledger_data_file

    @staticmethod
    def _center_window(window, width, height):
        try:
            window.update_idletasks()
            sw = window.winfo_screenwidth()
            sh = window.winfo_screenheight()
            x = max(0, (sw - width) // 2)
            y = max(0, (sh - height) // 2)
            window.geometry(f"{width}x{height}+{x}+{y}")
        except Exception as e:
            logger.debug(f"窗口居中失败: {e}")

    def _iter_ledger_files(self):
        if self.is_admin:
            selected = self.user_var.get() if hasattr(self, 'user_var') else None
            if selected and selected in self.ledger_data_files:
                yield selected, self.ledger_data_files[selected]
            else:
                yield from self.ledger_data_files.items()
        else:
            yield None, self.ledger_data_file

    def _safe_read_excel(self, path, force=False):
        """读取数据集（已切换到 SQLite，方法名保持兼容旧代码）"""
        if not path:
            return pd.DataFrame()
        try:
            if self.data_cache is not None:
                df = self.data_cache.get_data(path)
                return df if df is not None else pd.DataFrame()
            import storage
            return storage.read_df(path)
        except Exception as e:
            logger.error(f"读取 {path} 失败: {e}")
            return pd.DataFrame()

    def _safe_write_excel(self, df, path):
        """写入数据集（已切换到 SQLite，方法名保持兼容旧代码）"""
        try:
            import storage
            if df is None:
                df = pd.DataFrame()
            if not storage.write_df(path, df):
                return False
            try:
                if self.data_cache is not None:
                    self.data_cache.invalidate(path)
            except Exception as e:
                logger.debug(f"缓存失效失败: {e}")
            return True
        except Exception as e:
            logger.error(f"保存 {path} 失败: {e}")
            return False

    def _data_exists(self, path):
        """判断数据集是否存在（替代旧版 os.path.exists(数据文件)）"""
        if not path:
            return False
        try:
            import storage
            return storage.exists(path)
        except Exception as e:
            logger.debug(f"判断数据集是否存在失败: {e}")
            return False

    def _load_merged_ledger_df(self, target_user=None):
        from ledger_stats_service import ensure_clean_df

        frames = []

        if target_user and self.is_admin:
            fp = self.ledger_data_files.get(target_user)
            if fp:
                df = self._safe_read_excel(fp)
                if df is not None and not df.empty:
                    frames.append(df)
        else:
            for _u, fp in self._iter_ledger_files():
                try:
                    df = self._safe_read_excel(fp)
                    if df is not None and not df.empty:
                        frames.append(df)
                except Exception as e:
                    logger.debug(f"读取 {fp} 失败: {e}")
                    continue

        if not frames:
            return ensure_clean_df(None)

        merged = pd.concat(frames, ignore_index=True)
        return ensure_clean_df(merged)

    def _refresh_related_views(self):
        """统一刷新账户视图"""
        if hasattr(self, 'load_accounts'):
            try:
                self.load_accounts()
            except Exception as e:
                logger.debug(f"刷新 load_accounts 失败: {e}")

    @staticmethod
    def _parse_account_id(text):
        if not text or text == "未指定":
            return ""
        try:
            return int(str(text).split(" - ")[0])
        except (ValueError, IndexError):
            return ""

    @staticmethod
    def C(key, fallback="#000000"):
        try:
            return StyleConfig.COLORS.get(key, fallback)
        except Exception:
            return fallback