# database.py
"""用户数据 / 登录历史 / 主题管理

数据存储统一走 SQLite（见 storage.py），本模块不再直接读写 Excel；
「用户数据.xlsx」「登录历史.xlsx」现在只是数据集名称，不再是真实文件。
"""
import os
import copy
import json
import logging
import hashlib
import secrets
import datetime
import traceback
from datetime import datetime as dt
import time
import threading
import atexit
import pandas as pd
from tkinter import messagebox
from config import (StyleConfig, get_app_path, get_data_dir,
                    DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD, APP_VERSION)

logger = logging.getLogger(__name__)


class ThemeManager:
    def __init__(self, app=None):
        self.app = app
        self.themes_dir = os.path.join(get_data_dir(), "themes")
        os.makedirs(self.themes_dir, exist_ok=True)

        self.default_theme = {
            "name": "默认主题",
            "colors": {
                "primary": StyleConfig.PRIMARY_COLOR,
                "primary_light": StyleConfig.PRIMARY_LIGHT,
                "primary_dark": StyleConfig.PRIMARY_DARK,
                "secondary": StyleConfig.SECONDARY_COLOR,
                "accent": StyleConfig.ACCENT_COLOR,
                "success": StyleConfig.SUCCESS_COLOR,
                "warning": StyleConfig.WARNING_COLOR,
                "error": StyleConfig.ERROR_COLOR,
                "light": StyleConfig.BACKGROUND_COLOR,
                "white": StyleConfig.CARD_BACKGROUND,
                "dark": StyleConfig.TEXT_PRIMARY,
                "text": StyleConfig.TEXT_PRIMARY,
                "text_secondary": StyleConfig.TEXT_SECONDARY,
                "text_tertiary": StyleConfig.TEXT_TERTIARY,
                "border": StyleConfig.BORDER_COLOR,
                "border_light": StyleConfig.BORDER_LIGHT,
                "light_hover": '#e2e8f0',
                "gray": StyleConfig.TEXT_SECONDARY,
                "neutral": '#6c757d',
                "success_light": '#d1fae5',
                "danger_light": '#fee2e2',
                "warning_light": '#fef3c7',
                "info_light": '#cffafe'
            },
            "gradient": {
                "start": StyleConfig.PRIMARY_COLOR,
                "end": StyleConfig.SECONDARY_COLOR
            },
            "fonts": {
                "family": StyleConfig.FONT_FAMILY
            }
        }

        self.current_theme = copy.deepcopy(self.default_theme)
        self.load_theme()

    def load_theme(self):
        theme_file = os.path.join(self.themes_dir, "current_theme.json")
        if os.path.exists(theme_file):
            try:
                with open(theme_file, 'r', encoding='utf-8') as f:
                    theme_data = json.load(f)
                    self.current_theme = self._merge_themes(self.default_theme, theme_data)
                    self.apply_theme_to_style_config()
            except Exception as e:
                logger.error(f"加载主题失败: {e}")
                self.current_theme = copy.deepcopy(self.default_theme)

    def save_theme(self):
        theme_file = os.path.join(self.themes_dir, "current_theme.json")
        try:
            with open(theme_file, 'w', encoding='utf-8') as f:
                json.dump(self.current_theme, f, ensure_ascii=False, indent=2)
            logger.info("主题保存成功")
        except Exception as e:
            logger.error(f"保存主题失败: {e}")
            messagebox.showerror("错误", f"保存主题失败: {e}")

    def _merge_themes(self, default, custom):
        result = copy.deepcopy(default)
        if isinstance(custom, dict):
            for key, value in custom.items():
                if (key in result and isinstance(result[key], dict)
                        and isinstance(value, dict)):
                    result[key] = self._merge_themes(result[key], value)
                else:
                    result[key] = value
        return result

    def apply_theme_to_style_config(self):
        StyleConfig.PRIMARY_COLOR = self.current_theme["colors"]["primary"]
        StyleConfig.PRIMARY_LIGHT = self.current_theme["colors"]["primary_light"]
        StyleConfig.PRIMARY_DARK = self.current_theme["colors"]["primary_dark"]
        StyleConfig.SECONDARY_COLOR = self.current_theme["colors"]["secondary"]
        if "accent" in self.current_theme["colors"]:
            StyleConfig.ACCENT_COLOR = self.current_theme["colors"]["accent"]
        StyleConfig.SUCCESS_COLOR = self.current_theme["colors"]["success"]
        StyleConfig.WARNING_COLOR = self.current_theme["colors"]["warning"]
        StyleConfig.ERROR_COLOR = self.current_theme["colors"]["error"]
        StyleConfig.BACKGROUND_COLOR = self.current_theme["colors"]["light"]
        StyleConfig.CARD_BACKGROUND = self.current_theme["colors"]["white"]
        StyleConfig.TEXT_PRIMARY = self.current_theme["colors"]["text"]
        StyleConfig.TEXT_SECONDARY = self.current_theme["colors"]["text_secondary"]
        if "text_tertiary" in self.current_theme["colors"]:
            StyleConfig.TEXT_TERTIARY = self.current_theme["colors"]["text_tertiary"]
        StyleConfig.BORDER_COLOR = self.current_theme["colors"]["border"]
        if "border_light" in self.current_theme["colors"]:
            StyleConfig.BORDER_LIGHT = self.current_theme["colors"]["border_light"]

        StyleConfig.COLORS['primary'] = self.current_theme["colors"]["primary"]
        StyleConfig.COLORS['primary_light'] = self.current_theme["colors"]["primary_light"]
        StyleConfig.COLORS['primary_dark'] = self.current_theme["colors"]["primary_dark"]
        StyleConfig.COLORS['secondary'] = self.current_theme["colors"]["secondary"]
        if "accent" in self.current_theme["colors"]:
            StyleConfig.COLORS['accent'] = self.current_theme["colors"]["accent"]
            StyleConfig.COLORS['info'] = self.current_theme["colors"]["accent"]
        StyleConfig.COLORS['success'] = self.current_theme["colors"]["success"]
        StyleConfig.COLORS['warning'] = self.current_theme["colors"]["warning"]
        StyleConfig.COLORS['error'] = self.current_theme["colors"]["error"]
        StyleConfig.COLORS['light'] = self.current_theme["colors"]["light"]
        StyleConfig.COLORS['light_hover'] = self.current_theme["colors"]["light_hover"]
        StyleConfig.COLORS['white'] = self.current_theme["colors"]["white"]
        StyleConfig.COLORS['dark'] = self.current_theme["colors"]["dark"]
        StyleConfig.COLORS['text'] = self.current_theme["colors"]["text"]
        StyleConfig.COLORS['text_secondary'] = self.current_theme["colors"]["text_secondary"]
        if "text_tertiary" in self.current_theme["colors"]:
            StyleConfig.COLORS['text_tertiary'] = self.current_theme["colors"]["text_tertiary"]
        StyleConfig.COLORS['border'] = self.current_theme["colors"]["border"]
        if "border_light" in self.current_theme["colors"]:
            StyleConfig.COLORS['border_light'] = self.current_theme["colors"]["border_light"]
        StyleConfig.COLORS['gray'] = self.current_theme["colors"]["gray"]
        StyleConfig.COLORS['neutral'] = self.current_theme["colors"]["neutral"]
        StyleConfig.COLORS['success_light'] = self.current_theme["colors"]["success_light"]
        StyleConfig.COLORS['danger_light'] = self.current_theme["colors"]["danger_light"]
        if "warning_light" in self.current_theme["colors"]:
            StyleConfig.COLORS['warning_light'] = self.current_theme["colors"]["warning_light"]
        if "info_light" in self.current_theme["colors"]:
            StyleConfig.COLORS['info_light'] = self.current_theme["colors"]["info_light"]

        if 'card' not in StyleConfig.COLORS:
            StyleConfig.COLORS['card'] = StyleConfig.CARD_BACKGROUND
        if 'background' not in StyleConfig.COLORS:
            StyleConfig.COLORS['background'] = StyleConfig.BACKGROUND_COLOR
        if 'surface' not in StyleConfig.COLORS:
            StyleConfig.COLORS['surface'] = StyleConfig.CARD_BACKGROUND

        if "fonts" in self.current_theme and "family" in self.current_theme["fonts"]:
            StyleConfig.FONT_FAMILY = self.current_theme["fonts"]["family"]
            StyleConfig.FONT_SMALL = (StyleConfig.FONT_FAMILY, 9)
            StyleConfig.FONT_REGULAR = (StyleConfig.FONT_FAMILY, 10)
            StyleConfig.FONT_MEDIUM = (StyleConfig.FONT_FAMILY, 11)
            StyleConfig.FONT_LARGE = (StyleConfig.FONT_FAMILY, 12, "bold")
            StyleConfig.FONT_XLARGE = (StyleConfig.FONT_FAMILY, 14, "bold")
            StyleConfig.FONT_XXLARGE = (StyleConfig.FONT_FAMILY, 20, "bold")

    def update_theme(self, theme_data, silent=False):
        self.current_theme = self._merge_themes(self.current_theme, theme_data)
        self.apply_theme_to_style_config()
        self.save_theme()
        if self.app:
            self.app.update_all_widgets_style(silent=silent)

    def reset_theme(self, silent=False):
        self.current_theme = copy.deepcopy(self.default_theme)
        self.apply_theme_to_style_config()
        self.save_theme()
        if self.app:
            self.app.update_all_widgets_style(silent=silent)

    def export_theme(self, file_path):
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(self.current_theme, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            logger.error(f"导出主题失败: {e}")
            messagebox.showerror("错误", f"导出主题失败: {e}")
            return False

    def import_theme(self, file_path):
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                theme_data = json.load(f)
            if "colors" in theme_data:
                self.current_theme = self._merge_themes(self.default_theme, theme_data)
                self.apply_theme_to_style_config()
                self.save_theme()
                if self.app:
                    self.app.update_all_widgets_style()
                return True
            else:
                messagebox.showerror("错误", "主题文件格式不正确")
                return False
        except Exception as e:
            logger.error(f"导入主题失败: {e}")
            messagebox.showerror("错误", f"导入主题失败: {e}")
            return False

    def get_theme(self):
        return self.current_theme


class DatabaseManager:
    """用户 / 登录历史数据管理器（SQLite）

    数据统一存放在 ``账本管理系统数据/ledger.db``：
    - 用户数据 → 数据集「用户数据」
    - 登录历史 → 数据集「登录历史」（超过上限自动裁剪旧记录）

    所有方法返回的 DataFrame 均为副本，调用方可以安全修改。
    """

    _LOGIN_HISTORY_MAX_ROWS = 1000
    _USER_COLUMNS = ['用户名', '密码', '角色', '注册时间', '盐值', '迭代次数']
    _LOGIN_COLUMNS = ['用户名', '登录时间', '登录状态', 'IP地址', '设备信息']

    def __init__(self, user_data_file=None, login_history_file=None):
        logger.info("开始初始化DatabaseManager类（SQLite）")
        self.base_dir = get_app_path()
        data_dir = get_data_dir()
        self.user_data_file = user_data_file or os.path.join(
            data_dir, '用户数据.xlsx')
        self.login_history_file = login_history_file or os.path.join(
            data_dir, '登录历史.xlsx')
        self._user_data_cache = None
        self._user_data_cache_version = None
        self._lock = threading.RLock()

        logger.info(f"用户数据存储: {self.user_data_file}")
        logger.info(f"登录历史存储: {self.login_history_file}")

        try:
            self.init_data_files()
            logger.info("DatabaseManager初始化完成")
        except Exception as e:
            logger.error(f"DatabaseManager初始化失败: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")
            raise

    # ==================== 内部工具 ====================

    @staticmethod
    def _store():
        import storage
        return storage

    def _read(self, path_or_key, columns):
        try:
            df = self._store().read_df(path_or_key)
        except Exception as e:
            logger.error(f"读取数据失败: {e}")
            df = None
        if df is None or df.empty:
            if df is None or not len(df.columns):
                return pd.DataFrame(columns=columns)
        return df

    def _write(self, path_or_key, df):
        ok = self._store().write_df(path_or_key, df)
        if ok:
            self._user_data_cache = None
            self._user_data_cache_version = None
        return ok

    # ==================== 初始化 ====================

    def init_data_files(self):
        store = self._store()
        with self._lock:
            if not store.exists(self.user_data_file):
                admin_salt = secrets.token_hex(32)
                admin_iterations = 100000
                admin_password_hash = hashlib.pbkdf2_hmac(
                    'sha256', DEFAULT_ADMIN_PASSWORD.encode(),
                    admin_salt.encode(), admin_iterations).hex()
                df = pd.DataFrame([{
                    '用户名': DEFAULT_ADMIN_USERNAME,
                    '密码': admin_password_hash,
                    '角色': 'admin',
                    '注册时间': dt.now().strftime(StyleConfig.DATETIME_FORMAT),
                    '盐值': admin_salt,
                    '迭代次数': admin_iterations,
                }], columns=self._USER_COLUMNS)
                if not store.write_df(self.user_data_file, df):
                    raise RuntimeError("创建默认管理员失败")

            if not store.exists(self.login_history_file):
                store.write_df(self.login_history_file,
                               pd.DataFrame(columns=self._LOGIN_COLUMNS))

    # ==================== 用户数据 ====================

    def get_user_data(self, force_excel=False):
        """读取用户数据（带版本缓存，返回副本）"""
        with self._lock:
            store = self._store()
            version = store.revision(self.user_data_file)
            if (not force_excel and self._user_data_cache is not None
                    and self._user_data_cache_version == version):
                return self._user_data_cache.copy()
            df = self._read(self.user_data_file, self._USER_COLUMNS)
            df = self._upgrade_legacy_passwords(df)
            self._user_data_cache = df
            self._user_data_cache_version = store.revision(self.user_data_file)
            return df.copy()

    def _upgrade_legacy_passwords(self, df):
        """把旧版明文 / 无盐密码升级为 PBKDF2 哈希（迁移遗留数据）"""
        if df is None or df.empty:
            return df
        if '盐值' not in df.columns or '密码' not in df.columns:
            return df
        changed = False
        if '迭代次数' not in df.columns:
            df['迭代次数'] = None
            changed = True
        for index, row in df.iterrows():
            salt = row.get('盐值', '')
            password = row.get('密码', '')
            if pd.isna(salt) or str(salt).strip() == '':
                salt = secrets.token_hex(32)
                df.at[index, '盐值'] = salt
                changed = True
            if isinstance(password, str) and 0 < len(password) < 50:
                iterations = 100000
                df.at[index, '密码'] = hashlib.pbkdf2_hmac(
                    'sha256', password.encode(), str(salt).encode(),
                    iterations).hex()
                df.at[index, '迭代次数'] = iterations
                changed = True
        if changed:
            self._write(self.user_data_file, df)
        return df

    def save_user_data(self, df):
        return self._write(self.user_data_file, df)

    def user_exists(self, username):
        df = self.get_user_data()
        return username in df['用户名'].values

    def add_user(self, username, password, role="user", registration_date=None):
        try:
            with self._lock:
                df = self.get_user_data()
                if username in df['用户名'].values:
                    return False
                salt = secrets.token_hex(32)
                iterations = 100000
                password_hash = hashlib.pbkdf2_hmac(
                    'sha256', password.encode(), salt.encode(),
                    iterations).hex()
                if not registration_date:
                    registration_date = dt.now().strftime(
                        StyleConfig.DATETIME_FORMAT)
                new_row = pd.DataFrame([{
                    '用户名': username, '密码': password_hash, '角色': role,
                    '注册时间': registration_date, '盐值': salt,
                    '迭代次数': iterations,
                }])
                df = pd.concat([df, new_row], ignore_index=True)
                if self.save_user_data(df):
                    logger.info(f"添加用户成功: {username}")
                    return True
                logger.error("添加用户失败: 写入数据失败")
                return False
        except Exception as e:
            logger.error(f"添加用户错误: {e}")
            return False

    def verify_user(self, username, password):
        try:
            df = self.get_user_data()
            if '盐值' not in df.columns or '密码' not in df.columns:
                logger.error("用户数据缺少必要字段")
                return False, None
            user_df = df[df['用户名'] == username]
            if user_df.empty:
                return False, None
            user = user_df.iloc[0]
            stored_hash = user['密码']
            role = user['角色']
            salt = user['盐值']
            if pd.isna(salt) or salt is None or str(salt).strip() == '':
                logger.error(f"用户 {username} 没有盐值")
                return False, None
            iterations = 100000
            if '迭代次数' in df.columns and pd.notna(user.get('迭代次数')):
                try:
                    iterations = int(user['迭代次数'])
                except (TypeError, ValueError):
                    iterations = 100000
            hashed_password = hashlib.pbkdf2_hmac(
                'sha256', password.encode(), str(salt).encode(),
                iterations).hex()
            if hashed_password == stored_hash:
                return True, role
            # 兼容旧版 sha256(密码 + 盐) 方案
            legacy_hash = hashlib.sha256(
                (password + str(salt)).encode()).hexdigest()
            if legacy_hash == stored_hash:
                return True, role
            # 密码不匹配时不返回角色信息，避免信息泄露
            return False, None
        except Exception as e:
            logger.error(f"验证用户时出错: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")
            return False, None

    def update_password(self, username, new_password):
        try:
            with self._lock:
                df = self.get_user_data()
                if '盐值' not in df.columns:
                    logger.error("用户数据中缺少'盐值'列")
                    return False
                user_index = df[df['用户名'] == username].index
                if user_index.empty:
                    return False
                if '迭代次数' not in df.columns:
                    df['迭代次数'] = None
                salt = secrets.token_hex(32)
                iterations = 100000
                new_hash = hashlib.pbkdf2_hmac(
                    'sha256', new_password.encode(), salt.encode(),
                    iterations).hex()
                df.loc[user_index, '密码'] = new_hash
                df.loc[user_index, '盐值'] = salt
                df.loc[user_index, '迭代次数'] = iterations
                if self.save_user_data(df):
                    logger.info(f"更新密码成功: {username}")
                    return True
                logger.error("更新密码失败: 写入数据失败")
                return False
        except Exception as e:
            logger.error(f"更新密码错误: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")
            return False

    def get_users(self):
        df = self.get_user_data()
        return df[['用户名', '角色', '注册时间']].values.tolist()

    def get_user_info(self, username):
        df = self.get_user_data()
        user_df = df[df['用户名'] == username]
        if user_df.empty:
            return None
        return user_df.iloc[0].to_dict()

    # ==================== 登录历史 ====================

    def get_login_history(self, force_excel=False):
        df = self._read(self.login_history_file, self._LOGIN_COLUMNS)
        return df

    def add_login_history(self, username, login_time, login_status,
                          ip_address, device_info):
        try:
            with self._lock:
                df = self.get_login_history()
                new_record = pd.DataFrame([{
                    '用户名': username, '登录时间': login_time,
                    '登录状态': login_status, 'IP地址': ip_address,
                    '设备信息': device_info,
                }])
                df = pd.concat([df, new_record], ignore_index=True)
                if len(df) > self._LOGIN_HISTORY_MAX_ROWS:
                    df = df.tail(
                        self._LOGIN_HISTORY_MAX_ROWS).reset_index(drop=True)
                ok = self._store().write_df(self.login_history_file, df)
                if ok:
                    logger.debug(f"添加登录历史: {username} - {login_status}")
                return ok
        except Exception as e:
            logger.error(f"添加登录历史错误: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")
            return False

    def flush_login_history(self):
        """SQLite 写入即时落盘，保留该方法只为兼容旧调用"""
        return True

    def save_login_history(self, df):
        try:
            return self._store().write_df(self.login_history_file, df)
        except Exception as e:
            logger.error(f"保存登录历史失败: {e}")
            return False
