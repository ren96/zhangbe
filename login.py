# -*- coding: utf-8 -*-
"""登录 / 注册 / 忘记密码 - 主入口界面

★ 本次修改（移除债务档案 / 财务目标）：
  - register() 中不再创建 _财务目标.xlsx / _债务档案.xlsx

★ 修复13：_on_window_close 生命周期保护，
  避免 ledger_interface 为 None 或已销毁时崩溃。
"""

import tkinter as tk
from tkinter import messagebox, ttk
import pandas as pd
import os
import hashlib
import secrets
from datetime import datetime as dt
import threading
import socket
import json
import base64
import traceback
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import logging

from config import (StyleConfig, get_app_path, get_data_dir,
                    get_resource_path, set_window_icon, PIL_AVAILABLE,
                    DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD,
                    APP_VERSION)
from utils import ErrorHandler, IconManager, SplashScreen, Scheduler
from database import DatabaseManager
from widgets import *
from ledger_ui import LedgerManagementInterface

logger = logging.getLogger(__name__)

try:
    if PIL_AVAILABLE:
        from PIL import Image, ImageTk
except ImportError as e:
    logger.warning(f"PIL Image/ImageTk 导入失败: {e}")


class LoginSystem:
    def __init__(self):
        logger.info("开始初始化LoginSystem类")
        self.root = tk.Tk()
        # 按 DPI 缩放登录窗口，保证高分屏下文字清晰、窗口比例不变
        self._ui_scale = self._detect_ui_scale()
        self.root.geometry(self._fit_window_size(600, 600))
        self.root.resizable(False, False)
        self.root.configure(bg=StyleConfig.PRIMARY_600)
        self.root.withdraw()
        logger.info("主窗口创建完成")

        self.ledger_interface = None
        self.ledger_management_window = None

        self._icon_cache = {}

        self.scheduler = Scheduler()
        self.scheduler.set_app_instance(self)
        logger.info("调度器初始化完成")

        logger.info("显示启动画面")
        self.splash = SplashScreen(parent=self.root,
                                    on_close=self.on_splash_close)

        self.root.mainloop()

    # ==================== 图标加载辅助 ====================

    def _detect_ui_scale(self):
        """保留接口：当前不启用 DPI 感知，固定 1.0（布局按 96 DPI 设计）"""
        return 1.0

    def _fit_window_size(self, width, height):
        """按 DPI 缩放窗口尺寸，并保证不超出屏幕（小屏笔记本友好）"""
        scale = getattr(self, '_ui_scale', 1.0)
        w, h = int(width * scale), int(height * scale)
        try:
            screen_w = self.root.winfo_screenwidth()
            screen_h = self.root.winfo_screenheight()
            w = min(w, screen_w - 60)
            h = min(h, screen_h - 100)
        except Exception:
            pass
        return f"{w}x{h}"

    def _load_icon_photoimage(self, size):
        cache_key = f"npg_{size}"
        if cache_key in self._icon_cache:
            return self._icon_cache[cache_key]

        if not PIL_AVAILABLE:
            return None

        try:
            icon_paths = [
                get_resource_path("tb/npg.png"),
                os.path.join(get_app_path(), "tb", "npg.png"),
                os.path.join(get_app_path(), "npg.png"),
                "tb/npg.png",
                "npg.png",
            ]
            for p in icon_paths:
                if os.path.exists(p):
                    pil_img = Image.open(p)
                    if pil_img.mode != 'RGBA':
                        pil_img = pil_img.convert('RGBA')
                    pil_img = pil_img.resize((size, size),
                                              Image.Resampling.LANCZOS)
                    photo = ImageTk.PhotoImage(pil_img)
                    self._icon_cache[cache_key] = photo
                    logger.debug(f"✓ 加载图标图片成功: {p} ({size}x{size})")
                    return photo
        except Exception as e:
            logger.warning(f"加载图标图片失败: {e}")
        return None

    def _setup_canvas_icon(self, canvas, size, fallback_drawer=None):
        img = self._load_icon_photoimage(size)
        if img is not None:
            try:
                canvas.delete("all")
                canvas.create_image(size // 2, size // 2, image=img)
                canvas.image = img
                return True
            except Exception as e:
                logger.warning(f"canvas 绘制图片失败: {e}")

        if fallback_drawer is not None:
            try:
                fallback_drawer(canvas, 0, 0, size)
            except Exception as e:
                logger.debug(f"回退绘制失败: {e}")
        return False

    # ==================== 启动流程 ====================

    def on_splash_close(self):
        logger.info("启动画面关闭，初始化系统")

        self.time_label = tk.Label(self.root, text="", font=("黑体", 12),
                                   fg="white",
                                   bg=StyleConfig.PRIMARY_COLOR)
        self.time_label.place(x=480, y=10)
        self.update_time()
        logger.info("时间组件创建完成")

        app_path = get_app_path()

        def setup_icon():
            try:
                icon_set = False

                if PIL_AVAILABLE:
                    png_paths = [
                        get_resource_path("tb/npg.png"),
                        os.path.join(app_path, "tb", "npg.png"),
                        os.path.join(app_path, "npg.png"),
                        "tb/npg.png",
                        "npg.png"
                    ]

                    for png_path in png_paths:
                        if os.path.exists(png_path):
                            try:
                                img = Image.open(png_path)
                                icon_sizes = [256, 128, 64, 48, 32, 16]
                                icons = []
                                for size in icon_sizes:
                                    resized = img.resize(
                                        (size, size),
                                        Image.Resampling.LANCZOS)
                                    icons.append(ImageTk.PhotoImage(resized))
                                self.root.iconphoto(True, *icons)
                                self.root.icon_list = icons
                                logger.info(
                                    f"窗口图标设置成功（使用PNG），"
                                    f"文件: {png_path}")
                                icon_set = True
                                break
                            except Exception as e:
                                logger.warning(
                                    f"PNG图标设置失败，尝试ICO: {e}")

                if not icon_set:
                    ico_paths = [
                        get_resource_path("tb/npg.ico"),
                        os.path.join(app_path, "tb", "npg.ico"),
                        os.path.join(app_path, "npg.ico"),
                        "tb/npg.ico",
                        "npg.ico"
                    ]

                    for icon_path in ico_paths:
                        if os.path.exists(icon_path):
                            self.root.iconbitmap(icon_path)
                            hwnd = self.root.winfo_id()
                            set_window_icon(hwnd, icon_path)
                            logger.info(
                                f"窗口图标设置成功（使用ICO），"
                                f"文件: {icon_path}")
                            icon_set = True
                            break

                if not icon_set:
                    logger.warning("未找到可用的图标文件，跳过设置窗口图标")

            except Exception as e:
                logger.warning(f"窗口图标设置失败: {e}")

        self.root.after(100, setup_icon)
        logger.info(f"应用程序路径: {app_path}")

        self.data_dir = get_data_dir()
        os.makedirs(self.data_dir, exist_ok=True)
        self.user_data_file = os.path.join(self.data_dir, "用户数据.xlsx")
        self.login_history_file = os.path.join(self.data_dir, "登录历史.xlsx")
        self.config_file = os.path.join(self.data_dir, "config.json")

        logger.info(f"数据目录: {self.data_dir}")

        self.current_user = None
        self.current_role = None

        self.db_manager = None

        self.remember_me = tk.BooleanVar()
        self.saved_username = ""
        self.saved_password = ""

        self.root.deiconify()

        self.create_login_frame()

        def background_init():
            try:
                logger.info("开始初始化DatabaseManager")
                self.db_manager = DatabaseManager(
                    user_data_file=self.user_data_file,
                    login_history_file=self.login_history_file
                )
                logger.info("DatabaseManager初始化成功")

                self.aes_key_file = os.path.join(self.data_dir,
                                                  "encryption_key.json")
                self.aes_key, self.aes_iv = self._load_or_generate_aes_key()
                logger.info("AES加密配置完成")

                self.ensure_data_file()
                self.migrate_data_if_needed()

                self.load_remembered_password()

                self.root.after(0, self.on_background_init_complete)

            except Exception as e:
                logger.error(f"后台初始化失败: {e}")
                logger.error(f"错误堆栈: {traceback.format_exc()}")
                # 注意：except 结束后 e 会被删除，lambda 必须用默认参数捕获
                self.root.after(0, lambda err=e: ErrorHandler.handle_error(
                    err, "系统初始化失败"))

        init_thread = threading.Thread(target=background_init, daemon=True)
        init_thread.start()

    def on_background_init_complete(self):
        logger.info("后台初始化完成")
        self.scheduler.start()
        logger.info("调度器启动成功")

        if (hasattr(self, 'username_entry')
                and hasattr(self, 'password_entry')):
            if self.saved_username:
                self.username_entry.delete(0, tk.END)
                self.username_entry.insert(0, self.saved_username)
                self.username_entry.config(fg=StyleConfig.TEXT_PRIMARY,
                                            font=("微软雅黑", 11))
            if self.saved_password:
                self.password_entry.delete(0, tk.END)
                self.password_entry.insert(0, self.saved_password)
                self.password_entry.config(fg=StyleConfig.TEXT_PRIMARY,
                                            show="●",
                                            font=("微软雅黑", 11))
                self._draw_eye_icon(False)

        self.root.after(2000, self._check_default_admin_password)

    def _check_default_admin_password(self):
        try:
            if self.db_manager is None:
                return
            users = self.db_manager.get_users()
            if not any(u[0] == DEFAULT_ADMIN_USERNAME for u in users):
                return
            is_valid, _ = self.db_manager.verify_user(
                DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD)
            if is_valid:
                messagebox.showwarning(
                    "安全提示",
                    f"检测到管理员仍使用默认密码 {DEFAULT_ADMIN_PASSWORD}，\n"
                    "请尽快登录后修改，避免数据泄露风险。",
                    parent=self.root)
        except Exception as e:
            logger.debug(f"默认密码检测失败: {e}")

    def update_time(self):
        try:
            if self.time_label and self.time_label.winfo_exists():
                current_time = dt.now().strftime("%Y-%m-%d %H:%M:%S")
                self.time_label.config(text=current_time)
                self.root.after(1000, self.update_time)
        except (tk.TclError, AttributeError) as e:
            logger.debug(f"时间标签更新失败: {e}")

    def _load_or_generate_aes_key(self):
        try:
            if os.path.exists(self.aes_key_file):
                with open(self.aes_key_file, 'r', encoding='utf-8') as f:
                    key_data = json.load(f)
                if 'key' in key_data:
                    key = bytes.fromhex(key_data['key'])
                    old_iv = (bytes.fromhex(key_data['iv'])
                              if 'iv' in key_data else None)
                    return key, old_iv
                elif 'aes_key' in key_data:
                    key = base64.b64decode(key_data['aes_key'])
                    old_iv = (base64.b64decode(key_data['aes_iv'])
                              if 'aes_iv' in key_data else None)
                    return key, old_iv
                else:
                    raise ValueError("密钥文件格式不正确")
            else:
                key = secrets.token_bytes(16)
                key_data = {
                    'key': key.hex(),
                    'generated_at': dt.now().strftime(
                        StyleConfig.DATETIME_FORMAT),
                    'iv_dynamic': True
                }
                os.makedirs(os.path.dirname(self.aes_key_file), exist_ok=True)
                with open(self.aes_key_file, 'w', encoding='utf-8') as f:
                    json.dump(key_data, f, ensure_ascii=False, indent=2)
                logger.info("生成并保存新的AES密钥")
                return key, None
        except Exception as e:
            logger.error(f"AES密钥管理失败: {e}")
            key = secrets.token_bytes(16)
            try:
                key_data = {
                    'key': key.hex(),
                    'generated_at': dt.now().strftime(
                        StyleConfig.DATETIME_FORMAT),
                    'iv_dynamic': True
                }
                os.makedirs(os.path.dirname(self.aes_key_file), exist_ok=True)
                with open(self.aes_key_file, 'w', encoding='utf-8') as f:
                    json.dump(key_data, f, ensure_ascii=False, indent=2)
            except Exception as e2:
                logger.error(f"保存新AES密钥失败: {e2}")
            return key, None

    def migrate_data_if_needed(self):
        try:
            users = self.db_manager.get_users()
            if users:
                logger.info(f"用户数据中已存在 {len(users)} 个用户")
            else:
                logger.info("用户数据为空，确保默认管理员账户已创建")
                self.ensure_data_file()
        except Exception as e:
            logger.error(f"检查用户数据状态时出错: {e}")

    def ensure_data_file(self):
        try:
            os.makedirs(self.data_dir, exist_ok=True)
            logger.info(f"数据目录已创建/存在: {self.data_dir}")

            self.photos_dir = os.path.join(self.data_dir, "photos")
            os.makedirs(self.photos_dir, exist_ok=True)
            logger.info(f"照片目录已创建/存在: {self.photos_dir}")

            self.db_manager.init_data_files()

            users = self.db_manager.get_users()
            user_count = len(users)

            if user_count == 0:
                logger.info("创建默认管理员账户...")
                admin_password = DEFAULT_ADMIN_PASSWORD
                register_time = dt.now().strftime(
                    StyleConfig.DATETIME_FORMAT)
                success = self.db_manager.add_user(
                    DEFAULT_ADMIN_USERNAME, admin_password, "admin",
                    register_time)
                if success:
                    logger.info(
                        f"默认管理员账户已创建: "
                        f"用户名: {DEFAULT_ADMIN_USERNAME}")
                else:
                    logger.error("创建默认管理员账户失败")
            else:
                logger.info(
                    f"用户数据文件中已有 {user_count} 个用户，"
                    f"跳过创建默认管理员")

            self.auto_clean_login_history()
        except Exception as e:
            ErrorHandler.handle_error(e, "初始化数据时出错", show_message=False)
            messagebox.showerror("初始化数据失败", f"错误信息: {str(e)}")

    def auto_clean_login_history(self):
        """使用副本，绝不污染 DatabaseManager 内部缓存"""
        try:
            current_time = dt.now()
            cutoff_date = current_time.replace(day=1, hour=0, minute=0,
                                                second=0, microsecond=0)
            cutoff_date_str = cutoff_date.strftime(
                StyleConfig.DATETIME_FORMAT)
            logger.info(f"清理登录历史，只保留 {cutoff_date_str} 之后的数据")

            df = self.db_manager.get_login_history()
            if df is None:
                df = pd.DataFrame(columns=['用户名', '登录时间', '登录状态',
                                            'IP地址', '设备信息'])
            df = df.copy()

            if not df.empty and '登录时间' in df.columns:
                df['登录时间_解析'] = pd.to_datetime(
                    df['登录时间'], format=StyleConfig.DATETIME_FORMAT,
                    errors='coerce')

                valid_mask = df['登录时间_解析'].notna()
                valid_records = df[valid_mask].copy()
                invalid_records = df[~valid_mask].copy()

                old_records_mask = valid_records['登录时间_解析'] < cutoff_date
                old_records = valid_records[old_records_mask]
                deleted_count = len(old_records)

                if deleted_count > 0:
                    new_valid_records = valid_records[~old_records_mask].copy()
                    new_valid_records = new_valid_records.drop(
                        columns=['登录时间_解析'])

                    if not invalid_records.empty:
                        invalid_records = invalid_records.drop(
                            columns=['登录时间_解析'])
                        new_df = pd.concat([new_valid_records, invalid_records],
                                           ignore_index=True)
                    else:
                        new_df = new_valid_records

                    if self.db_manager.save_login_history(new_df):
                        logger.info(
                            f"登录历史清理成功: 删除了 {deleted_count} 条")
                    else:
                        logger.error("保存登录历史失败")
                else:
                    logger.info("没有需要清理的登录历史记录")
            else:
                logger.warning("登录历史为空或数据格式错误")

        except Exception as e:
            logger.error(f"自动清理登录历史失败: {e}")
            logger.error(f"错误堆栈: {traceback.format_exc()}")

    def hash_password(self, password, salt=None):
        if salt is None:
            salt = secrets.token_hex(32)
        iterations = 100000
        hashed_password = hashlib.pbkdf2_hmac(
            'sha256', password.encode(), salt.encode(), iterations).hex()
        return hashed_password, salt, iterations

    def encrypt_password(self, password):
        try:
            iv = secrets.token_bytes(16)
            cipher = AES.new(self.aes_key, AES.MODE_CBC, iv)
            encrypted = cipher.encrypt(pad(password.encode(), AES.block_size))
            combined = iv + encrypted
            return base64.b64encode(combined).decode('utf-8')
        except Exception as e:
            logger.error(f"密码加密失败: {e}")
            return password

    def decrypt_password(self, encrypted_password):
        try:
            combined = base64.b64decode(encrypted_password.encode('utf-8'))
            iv = combined[:16]
            encrypted = combined[16:]
            cipher = AES.new(self.aes_key, AES.MODE_CBC, iv)
            return unpad(cipher.decrypt(encrypted),
                          AES.block_size).decode('utf-8')
        except Exception as e:
            logger.warning(f"新格式密码解密失败，尝试旧格式: {e}")
            if self.aes_iv is not None:
                try:
                    encrypted = base64.b64decode(
                        encrypted_password.encode('utf-8'))
                    cipher = AES.new(self.aes_key, AES.MODE_CBC, self.aes_iv)
                    return unpad(cipher.decrypt(encrypted),
                                  AES.block_size).decode('utf-8')
                except Exception as e2:
                    logger.error(f"旧格式密码解密也失败: {e2}")
            return ""

    def get_client_info(self):
        try:
            hostname = socket.gethostname()
            ip_address = socket.gethostbyname(hostname)
            return hostname, ip_address
        except Exception:
            return "未知设备", "未知IP"

    def record_login_history(self, username, status):
        try:
            device_info, ip_address = self.get_client_info()
            login_time = dt.now().strftime(StyleConfig.DATETIME_FORMAT)
            self.db_manager.add_login_history(
                username, login_time, status, ip_address, device_info)
            logger.info(f"登录历史记录已保存: {username} - {status}")
        except Exception as e:
            logger.error(f"记录登录历史失败: {e}")
            traceback.print_exc()

    def load_remembered_password(self):
        try:
            os.makedirs(os.path.dirname(self.config_file), exist_ok=True)

            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    content = f.read().strip()
                    if content:
                        config = json.loads(content)
                        if config.get('remember_me', False):
                            self.remember_me.set(True)
                            self.saved_username = config.get('username', '')
                            encrypted_password = config.get('password', '')
                            self.saved_password = self.decrypt_password(
                                encrypted_password)
                            logger.info(
                                f"已加载记住的密码: "
                                f"用户名 - {self.saved_username}")
        except json.JSONDecodeError as e:
            logger.error(f"配置文件格式错误: {e}")
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump({'remember_me': False, 'username': '',
                           'password': ''}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"加载记住的密码失败: {e}")

    def save_remembered_password(self, username, password, remember):
        try:
            os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
            config = {
                'remember_me': remember,
                'username': username if remember else '',
                'password': (self.encrypt_password(password)
                             if remember else '')
            }
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
            if remember:
                logger.info(f"已保存记住的密码: 用户名 - {username}")
            else:
                logger.info("已清除记住的密码")
        except Exception as e:
            logger.error(f"保存记住的密码失败: {e}")

    # ==================== 登录界面 ====================

    # ==================== 登录 / 注册 共用骨架 ====================

    def _build_auth_shell(self):
        """左右分栏骨架：左侧渐变品牌面板，右侧表单容器"""
        self.clear_frame()

        self.root.geometry(self._fit_window_size(920, 640))
        self.root.configure(bg='#ffffff')

        wrap = tk.Frame(self.root, bg='#ffffff')
        wrap.pack(fill='both', expand=True)

        # ---------- 左：品牌（渐变 + 装饰圆，全部画在 Canvas 上） ----------
        brand = GradientFrame(wrap, color1=StyleConfig.PRIMARY_DARK,
                              color2="#7c3aed", direction="vertical",
                              width=372, bg=StyleConfig.PRIMARY_DARK)
        brand.pack(side='left', fill='y')
        brand.pack_propagate(False)
        self._brand_canvas = brand
        brand.bind('<Configure>',
                   lambda e: self._draw_brand_panel(), add='+')
        self.root.after(80, self._draw_brand_panel)

        # ---------- 右：表单 ----------
        right = tk.Frame(wrap, bg='#ffffff')
        right.pack(side='left', fill='both', expand=True)

        form = tk.Frame(right, bg='#ffffff')
        form.pack(fill='both', expand=True, padx=56, pady=26)
        return form

    def _draw_brand_panel(self):
        """绘制左侧品牌面板（尺寸变化时重绘）"""
        cv = getattr(self, '_brand_canvas', None)
        if cv is None or not cv.winfo_exists():
            return
        try:
            w, h = cv.winfo_width(), cv.winfo_height()
        except tk.TclError:
            return
        if w < 20 or h < 20:
            return

        try:
            from ui_theme import round_rect
        except Exception:
            round_rect = None

        cv.delete('brand')
        # 装饰圆（低对比，制造光晕）
        cv.create_oval(w - 130, -90, w + 110, 150, fill="#6355e0",
                       outline="", tags="brand")
        cv.create_oval(-110, h - 240, 130, h + 40, fill="#594bdc",
                       outline="", tags="brand")
        cv.create_oval(w - 150, h - 130, w + 70, h + 130, fill="#6a58ee",
                       outline="", tags="brand")

        x = 38
        # logo 底板
        if round_rect:
            round_rect(cv, x, 48, x + 46, 94, 12, fill="#ffffff", outline="",
                       tags=("brand",))
        img = self._load_icon_photoimage(28)
        if img is not None:
            cv.create_image(x + 23, 71, image=img, tags="brand")
        else:
            cv.create_text(x + 23, 71, text="账", fill=StyleConfig.PRIMARY_DARK,
                           font=("微软雅黑", 15, "bold"), tags="brand")

        cv.create_text(x, 128, text="个人账本管理系统", anchor='w',
                       fill="#ffffff", font=("微软雅黑", 19, "bold"),
                       tags="brand")
        cv.create_text(x, 158, text="本地优先的个人财务管理工具", anchor='w',
                       fill="#d5dafd", font=("微软雅黑", 10), tags="brand")

        feats = ("收支记录 · 分类统计 · 月度汇总",
                 "图表分析 · 日历视图 · 批量导入导出",
                 "数据只存本机，支持一键备份与恢复")
        for i, text in enumerate(feats):
            y = 232 + i * 32
            cv.create_oval(x, y - 3, x + 6, y + 3, fill="#c7d2fe",
                           outline="", tags="brand")
            cv.create_text(x + 16, y, text=text, anchor='w', fill="#e4e7ff",
                           font=("微软雅黑", 9), tags="brand")

        cv.create_text(x, h - 34,
                       text=f"v{APP_VERSION} · 数据不出本机", anchor='w',
                       fill="#b3bbf2", font=("微软雅黑", 8), tags="brand")

    def _auth_field(self, parent, label_text, placeholder, entry_attr,
                    password=False, eye_canvas_attr=None,
                    eye_cmd=None, eye_button_attr=None):
        """带标题的输入框（圆角描边 + 聚焦变主色）；password 附带眼睛按钮"""
        surface = _bg_of(parent, '#ffffff')
        field_bg = '#f8f9fc'

        tk.Label(parent, text=label_text, font=("微软雅黑", 9),
                 bg=surface, fg=StyleConfig.TEXT_SECONDARY,
                 anchor='w').pack(fill='x', pady=(0, 5))

        box = RoundedBox(parent, radius=10, outer_bg=surface,
                         fill=field_bg, border=StyleConfig.BORDER_SOFT)
        box.pack(fill='x', pady=(0, 14))

        entry = tk.Entry(box.inner, font=("微软雅黑", 11), bd=0,
                         relief='flat', bg=field_bg,
                         fg=StyleConfig.TEXT_TERTIARY,
                         insertbackground=StyleConfig.PRIMARY_COLOR,
                         highlightthickness=0)
        entry.pack(side='left', fill='x', expand=True,
                   padx=(13, 6), ipady=9)
        entry.insert(0, placeholder)
        setattr(self, entry_attr, entry)

        def _on_focus(_event=None):
            box.set_border(StyleConfig.PRIMARY_COLOR)
            box.set_fill('#ffffff')
            entry.config(bg='#ffffff')

        def _on_blur(_event=None):
            box.set_border(StyleConfig.BORDER_SOFT)
            box.set_fill(field_bg)
            entry.config(bg=field_bg)

        entry.bind('<FocusIn>', _on_focus, add='+')
        entry.bind('<FocusOut>', _on_blur, add='+')

        def _first_key(_event=None):
            if entry.get() == placeholder:
                entry.delete(0, tk.END)
                entry.config(fg=StyleConfig.TEXT_PRIMARY)
                if password:
                    entry.config(show="●")
                    canvas_attr = eye_canvas_attr
                    if getattr(self, canvas_attr, None):
                        IconManager.draw_eye_off_icon(
                            getattr(self, canvas_attr), 0, 0, 18)
        entry.bind('<Key>', _first_key)

        if password and eye_cmd is not None:
            btn = tk.Button(box.inner, text="", bg=field_bg,
                            relief='flat', bd=0, cursor='hand2',
                            activebackground=field_bg,
                            highlightthickness=0)
            btn.pack(side='right', padx=(0, 10))
            canvas = tk.Canvas(btn, width=18, height=18, bg=field_bg,
                               highlightthickness=0, cursor='hand2')
            canvas.pack()
            canvas.bind('<Button-1>', lambda e: eye_cmd())
            IconManager.draw_eye_icon(canvas, 0, 0, 18)
            if eye_button_attr:
                setattr(self, eye_button_attr, btn)
            if eye_canvas_attr:
                setattr(self, eye_canvas_attr, canvas)

        return entry

    # ==================== 登录 ====================

    def create_login_frame(self):
        self.root.title("个人账本管理系统 · 登录")
        form = self._build_auth_shell()

        tk.Label(form, text="欢迎回来",
                 font=("微软雅黑", 21, "bold"),
                 bg='#ffffff', fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(fill='x', pady=(30, 4))

        tk.Label(form, text="登录后继续管理你的账目与资产",
                 font=("微软雅黑", 9), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(fill='x', pady=(0, 26))

        self.username_entry = self._auth_field(
            form, "用户名", "请输入用户名", 'username_entry')
        if self.saved_username:
            self.username_entry.delete(0, tk.END)
            self.username_entry.insert(0, self.saved_username)
            self.username_entry.config(fg=StyleConfig.TEXT_PRIMARY)
        self.username_entry.bind(
            '<Return>', lambda e: self.password_entry.focus())

        self.password_entry = self._auth_field(
            form, "密码", "请输入密码", 'password_entry',
            password=True,
            eye_canvas_attr='password_visibility_canvas',
            eye_button_attr='password_visibility_button',
            eye_cmd=self.toggle_password_visibility)

        if self.saved_password:
            self.password_entry.delete(0, tk.END)
            self.password_entry.insert(0, self.saved_password)
            self.password_entry.config(fg=StyleConfig.TEXT_PRIMARY,
                                       show="●")
            self._draw_eye_icon(False)

        self.password_entry.bind('<Return>', lambda e: self.login())

        remember_row = tk.Frame(form, bg='#ffffff')
        remember_row.pack(fill='x', pady=(0, 20))

        tk.Checkbutton(remember_row, text="记住密码",
                       variable=self.remember_me,
                       bg='#ffffff', fg=StyleConfig.TEXT_SECONDARY,
                       font=("微软雅黑", 9),
                       selectcolor=StyleConfig.PRIMARY_50,
                       activebackground='#ffffff',
                       activeforeground=StyleConfig.PRIMARY_COLOR,
                       bd=0, highlightthickness=0).pack(side='left')

        forgot = tk.Label(remember_row, text="忘记密码?",
                          font=("微软雅黑", 9),
                          bg='#ffffff',
                          fg=StyleConfig.PRIMARY_COLOR,
                          cursor='hand2')
        forgot.pack(side='right')
        forgot.bind('<Button-1>',
                    lambda e: self.show_forgot_password_window())

        ModernButton(form, text="登 录", command=self.login,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=("微软雅黑", 11, "bold"),
                     height=46, pady=8).pack(fill='x')

        link_row = tk.Frame(form, bg='#ffffff')
        link_row.pack(pady=(16, 0))

        tk.Label(link_row, text="还没有账号?",
                 font=("微软雅黑", 9), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left')

        register_link = tk.Label(link_row, text="立即注册",
                                 font=("微软雅黑", 9, "bold"),
                                 bg='#ffffff',
                                 fg=StyleConfig.PRIMARY_COLOR,
                                 cursor='hand2')
        register_link.pack(side='left', padx=(4, 0))
        register_link.bind('<Button-1>',
                           lambda e: self.create_register_frame())

        tk.Label(form, text=f"版本 {APP_VERSION} · 数据仅保存在本机",
                 font=("微软雅黑", 8), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='bottom', pady=(0, 4))

        self.username_entry.focus_set()
        if not self.username_entry.get():
            self.username_entry.insert(0, "请输入用户名")
            self.username_entry.config(fg=StyleConfig.TEXT_TERTIARY)

    def _draw_eye_icon(self, visible=True):
        if hasattr(self, 'password_visibility_canvas'):
            if visible:
                IconManager.draw_eye_icon(self.password_visibility_canvas,
                                          0, 0, 20)
            else:
                IconManager.draw_eye_off_icon(
                    self.password_visibility_canvas, 0, 0, 20)

    def toggle_password_visibility(self, entry_widget=None,
                                    button_widget=None):
        if entry_widget is None:
            entry_widget = self.password_entry

        is_hidden = entry_widget.cget('show') == "●"

        if is_hidden:
            entry_widget.config(show="")
            visible = True
        else:
            entry_widget.config(show="●")
            visible = False

        if entry_widget == self.password_entry:
            self._draw_eye_icon(visible)
        elif (hasattr(self, 'forgot_new_password_entry')
              and entry_widget == self.forgot_new_password_entry
              and button_widget):
            button_widget.config(text="👁️" if visible else "🙈")
        elif (hasattr(self, 'forgot_confirm_password_entry')
              and entry_widget == self.forgot_confirm_password_entry
              and button_widget):
            button_widget.config(text="👁️" if visible else "🙈")

    def _draw_reg_eye_icon(self, field_type, visible=True):
        if (field_type == "password"
                and hasattr(self, 'reg_password_visibility_canvas')):
            if visible:
                IconManager.draw_eye_icon(
                    self.reg_password_visibility_canvas, 0, 0, 20)
            else:
                IconManager.draw_eye_off_icon(
                    self.reg_password_visibility_canvas, 0, 0, 20)
        elif (field_type == "confirm"
              and hasattr(self, 'reg_confirm_visibility_canvas')):
            if visible:
                IconManager.draw_eye_icon(
                    self.reg_confirm_visibility_canvas, 0, 0, 20)
            else:
                IconManager.draw_eye_off_icon(
                    self.reg_confirm_visibility_canvas, 0, 0, 20)

    def toggle_register_password_visibility(self, field_type):
        if field_type == "password":
            entry = self.reg_password_entry
        elif field_type == "confirm":
            entry = self.reg_confirm_entry
        else:
            return

        if entry.cget('show') == "●":
            entry.config(show="")
            self._draw_reg_eye_icon(field_type, True)
        else:
            entry.config(show="●")
            self._draw_reg_eye_icon(field_type, False)

    # ==================== 注册界面 ====================

    # ==================== 注册 ====================

    def create_register_frame(self):
        self.root.title("个人账本管理系统 · 注册")
        form = self._build_auth_shell()

        tk.Label(form, text="创建账号",
                 font=("微软雅黑", 21, "bold"),
                 bg='#ffffff', fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(fill='x', pady=(18, 4))

        tk.Label(form, text="新建一个本地账号，数据保存在这台电脑",
                 font=("微软雅黑", 9), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(fill='x', pady=(0, 22))

        self.reg_username_entry = self._auth_field(
            form, "用户名", "请输入用户名", 'reg_username_entry')
        self.reg_username_entry.bind(
            '<Return>', lambda e: self.reg_password_entry.focus())

        self.reg_password_entry = self._auth_field(
            form, "密码", "请输入密码", 'reg_password_entry',
            password=True,
            eye_canvas_attr='reg_password_visibility_canvas',
            eye_button_attr='reg_password_visibility_button',
            eye_cmd=lambda: self.toggle_register_password_visibility(
                "password"))
        self.reg_password_entry.bind(
            '<Return>', lambda e: self.reg_confirm_entry.focus())

        self.reg_confirm_entry = self._auth_field(
            form, "确认密码", "请再次输入密码", 'reg_confirm_entry',
            password=True,
            eye_canvas_attr='reg_confirm_visibility_canvas',
            eye_button_attr='reg_confirm_visibility_button',
            eye_cmd=lambda: self.toggle_register_password_visibility(
                "confirm"))
        self.reg_confirm_entry.bind('<Return>', lambda e: self.register())

        tk.Label(form, text="密码要求：至少 6 个字符",
                 font=("微软雅黑", 8), bg='#ffffff',
                 fg=StyleConfig.WARNING_COLOR,
                 anchor='w').pack(fill='x', pady=(0, 16))

        ModernButton(form, text="注 册", command=self.register,
                     bg=StyleConfig.SUCCESS_COLOR, fg='white',
                     font=("微软雅黑", 11, "bold"),
                     height=46, pady=8).pack(fill='x')

        link_row = tk.Frame(form, bg='#ffffff')
        link_row.pack(pady=(16, 0))

        tk.Label(link_row, text="已有账号?",
                 font=("微软雅黑", 9), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY).pack(side='left')

        login_link = tk.Label(link_row, text="返回登录",
                              font=("微软雅黑", 9, "bold"),
                              bg='#ffffff',
                              fg=StyleConfig.PRIMARY_COLOR,
                              cursor='hand2')
        login_link.pack(side='left', padx=(4, 0))
        login_link.bind('<Button-1>',
                        lambda e: self.create_login_frame())

        tk.Label(form, text="注册即表示同意服务条款与隐私政策",
                 font=("微软雅黑", 8), bg='#ffffff',
                 fg=StyleConfig.TEXT_TERTIARY
                 ).pack(side='bottom', pady=(0, 4))

        self.reg_username_entry.focus_set()
        if not self.reg_username_entry.get():
            self.reg_username_entry.insert(0, "请输入用户名")
            self.reg_username_entry.config(fg=StyleConfig.TEXT_TERTIARY)

    # ==================== 忘记密码 ====================

    def show_forgot_password_window(self):
        win = tk.Toplevel(self.root)
        self.forgot_password_window = win
        win.title("重置密码")
        win.resizable(False, False)
        win.configure(bg='#ffffff')
        win.transient(self.root)

        w, h = 460, 540
        win.update_idletasks()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        card_bg = '#ffffff'
        body = tk.Frame(win, bg=card_bg)
        body.pack(fill='both', expand=True, padx=34, pady=26)

        tk.Label(body, text="重置密码",
                 font=("微软雅黑", 18, "bold"),
                 bg=card_bg, fg=StyleConfig.TEXT_PRIMARY,
                 anchor='w').pack(fill='x')

        tk.Label(body, text="验证用户名后设置新密码",
                 font=("微软雅黑", 9), bg=card_bg,
                 fg=StyleConfig.TEXT_TERTIARY,
                 anchor='w').pack(fill='x', pady=(4, 20))

        self.forgot_username_entry = self._auth_field(
            body, "用户名", "请输入用户名", 'forgot_username_entry')
        self.forgot_username_entry.bind(
            '<Return>',
            lambda e: self.forgot_new_password_entry.focus())

        self.forgot_new_password_entry = self._auth_field(
            body, "新密码", "请输入新密码", 'forgot_new_password_entry',
            password=True,
            eye_canvas_attr='forgot_new_password_canvas',
            eye_button_attr='forgot_new_password_visibility_button',
            eye_cmd=lambda: self._toggle_forgot_eye(
                'forgot_new_password_entry',
                'forgot_new_password_canvas',
                'forgot_new_password_visibility_button'))
        self.forgot_new_password_entry.bind(
            '<Return>',
            lambda e: self.forgot_confirm_password_entry.focus())

        self.forgot_confirm_password_entry = self._auth_field(
            body, "确认新密码", "请确认新密码", 'forgot_confirm_password_entry',
            password=True,
            eye_canvas_attr='forgot_confirm_password_canvas',
            eye_button_attr='forgot_confirm_password_visibility_button',
            eye_cmd=lambda: self._toggle_forgot_eye(
                'forgot_confirm_password_entry',
                'forgot_confirm_password_canvas',
                'forgot_confirm_password_visibility_button'))
        self.forgot_confirm_password_entry.bind(
            '<Return>', lambda e: self.reset_password())

        tk.Label(body, text="密码要求：至少 6 个字符",
                 font=("微软雅黑", 8), bg=card_bg,
                 fg=StyleConfig.WARNING_COLOR,
                 anchor='w').pack(fill='x', pady=(0, 16))

        btn_row = tk.Frame(body, bg=card_bg)
        btn_row.pack(fill='x')

        ModernButton(btn_row, text="重置密码",
                     command=self.reset_password,
                     bg=StyleConfig.PRIMARY_COLOR, fg='white',
                     font=("微软雅黑", 10, "bold"),
                     pady=6).pack(side='left', fill='x', expand=True)

        ModernButton(btn_row, text="取消",
                     command=self.forgot_password_window.destroy,
                     variant='ghost', bg=card_bg,
                     fg=StyleConfig.TEXT_SECONDARY,
                     font=("微软雅黑", 10),
                     pady=6).pack(side='left', padx=(10, 0))

    def _toggle_forgot_eye(self, entry_attr, canvas_attr, button_attr):
        """忘密窗的眼睛按钮：切换显示并重绘图标"""
        entry = getattr(self, entry_attr, None)
        canvas = getattr(self, canvas_attr, None)
        if entry is None or canvas is None:
            return
        is_hidden = entry.cget('show') == "●"
        if is_hidden:
            entry.config(show="")
            IconManager.draw_eye_icon(canvas, 0, 0, 18)
        else:
            entry.config(show="●")
            IconManager.draw_eye_off_icon(canvas, 0, 0, 18)

    def reset_password(self):
        username = self.forgot_username_entry.get().strip()
        new_password = self.forgot_new_password_entry.get().strip()
        confirm_password = self.forgot_confirm_password_entry.get().strip()

        if not username or username == "请输入用户名":
            ErrorHandler.handle_error(ValueError("请输入用户名"),
                                       "密码重置失败",
                                       show_message=True,
                                       parent=self.forgot_password_window)
            return

        if not new_password or new_password == "请输入新密码":
            ErrorHandler.handle_error(ValueError("请输入新密码"),
                                       "密码重置失败",
                                       show_message=True,
                                       parent=self.forgot_password_window)
            return

        if not confirm_password or confirm_password == "请确认新密码":
            ErrorHandler.handle_error(ValueError("请确认新密码"),
                                       "密码重置失败",
                                       show_message=True,
                                       parent=self.forgot_password_window)
            return

        if new_password != confirm_password:
            ErrorHandler.handle_error(
                ValueError("两次输入的密码不一致，请重新输入"),
                "密码重置失败", show_message=True,
                parent=self.forgot_password_window)
            return

        if len(new_password) < 6:
            ErrorHandler.handle_error(
                ValueError("密码长度不能少于6个字符"),
                "密码重置失败", show_message=True,
                parent=self.forgot_password_window)
            return

        try:
            if self.db_manager.update_password(username, new_password):
                ErrorHandler.handle_success("密码重置成功，请使用新密码登录",
                                             show_message=True,
                                             parent=self.forgot_password_window)
                self.forgot_password_window.destroy()
            else:
                ErrorHandler.handle_error(ValueError("用户名不存在"),
                                           "密码重置失败",
                                           show_message=True,
                                           parent=self.forgot_password_window)
        except Exception as e:
            ErrorHandler.handle_error(e, "密码重置失败", show_message=True,
                                       parent=self.forgot_password_window)

    def clear_frame(self):
        for widget in self.root.winfo_children():
            widget.destroy()

    # ==================== 登录 / 注册 ====================

    def login(self):
        """前置检查 db_manager 是否已就绪"""
        if getattr(self, 'db_manager', None) is None:
            messagebox.showinfo(
                "请稍候",
                "系统正在初始化，请稍候片刻再试。",
                parent=self.root)
            return

        username = self.username_entry.get().strip()
        password = self.password_entry.get()

        if not ErrorHandler.validate_input(username and password,
                                            "请输入用户名和密码"):
            return

        try:
            is_valid, stored_role = self.db_manager.verify_user(username,
                                                                 password)

            if not is_valid:
                self.record_login_history(username, "失败")
                ErrorHandler.handle_warning("用户名或密码错误",
                                             show_message=True)
                return

            self.current_user = username
            self.current_role = stored_role
            role_text = "管理员" if self.current_role == "admin" else "普通用户"

            self.record_login_history(username, "成功")

            self.save_remembered_password(username, password,
                                           self.remember_me.get())

            is_default_password = False
            if (username == DEFAULT_ADMIN_USERNAME
                    and password == DEFAULT_ADMIN_PASSWORD):
                is_default_password = True

            if is_default_password:
                warning_msg = (
                    "⚠️ 安全警告！\n\n"
                    "您正在使用默认管理员账户和密码！\n\n"
                    f"用户名: {DEFAULT_ADMIN_USERNAME}\n"
                    f"密码: {DEFAULT_ADMIN_PASSWORD}\n\n"
                    "这存在严重的安全风险，请立即修改密码！"
                )
                messagebox.showwarning("安全警告", warning_msg)

            welcome_msg = f"欢迎回来，{username}！\n您的角色: {role_text}"
            if is_default_password:
                welcome_msg += "\n\n⚠️ 请记得修改默认密码！"
            ErrorHandler.handle_success(welcome_msg, show_message=True)
            self.open_ledger_management()

        except Exception as e:
            self.record_login_history(username, "异常")
            ErrorHandler.handle_error(e, "登录失败")

    def register(self):
        """注册新用户（一律为普通用户）

        ★ 本次修改：只创建 _账本数据.xlsx 和 _账户数据.xlsx，
        不再创建 _财务目标.xlsx / _债务档案.xlsx
        """
        username = self.reg_username_entry.get().strip()
        password = self.reg_password_entry.get()
        confirm_password = self.reg_confirm_entry.get()

        logger.info(f"尝试注册 - 用户名: {username}, 密码长度: {len(password)}")

        if not username or not password or not confirm_password:
            ErrorHandler.handle_error(ValueError("请填写所有字段"),
                                       "注册失败", show_message=True)
            return

        if len(username) < 3:
            ErrorHandler.handle_error(ValueError("用户名至少需要3个字符"),
                                       "注册失败", show_message=True)
            return

        if len(password) < 6:
            ErrorHandler.handle_error(ValueError("密码至少需要6个字符"),
                                       "注册失败", show_message=True)
            return

        if password != confirm_password:
            ErrorHandler.handle_error(ValueError("两次输入的密码不一致"),
                                       "注册失败", show_message=True)
            return

        if getattr(self, 'db_manager', None) is None:
            ErrorHandler.handle_error(ValueError("系统正在初始化，请稍候再试"),
                                       "注册失败", show_message=True)
            return

        try:
            if self.db_manager.user_exists(username):
                ErrorHandler.handle_error(ValueError("用户名已存在"),
                                           "注册失败", show_message=True)
                return

            role = "user"
            registration_date = dt.now().strftime(
                StyleConfig.DATETIME_FORMAT)

            if self.db_manager.add_user(username, password, role,
                                         registration_date):
                logger.info("用户数据保存成功")
            else:
                ErrorHandler.handle_error(ValueError("用户数据保存失败"),
                                           "注册失败", show_message=True)
                return

            # 创建用户账本数据集（SQLite）
            # 账户选项卡已从主界面移除，注册时不再创建 _账户数据 数据集
            import storage
            user_ledger_data_file = os.path.join(
                self.data_dir, f"{username}_账本数据.xlsx")
            if not storage.exists(user_ledger_data_file):
                storage.ensure_dataset(user_ledger_data_file, [
                    "记录ID", "类型", "金额", "分类", "日期",
                    "支付方式", "时间", "创建时间", "用户名",
                    "标签", "照片"])
                logger.info(f"用户账本数据集已创建: {user_ledger_data_file}")

            ErrorHandler.handle_success("注册成功！请返回登录页面",
                                         show_message=True)
            self.create_login_frame()

        except Exception as e:
            ErrorHandler.handle_error(e, "注册失败", show_message=True)

    # ==================== 账本管理 ====================

    def open_ledger_management(self):
        self.root.withdraw()

        self.ledger_management_window = tk.Toplevel(self.root)

        if self.current_role == "admin":
            self.ledger_management_window.title(
                f"💰 个人账本管理系统 - {self.current_user} (管理员)")
        else:
            self.ledger_management_window.title(
                f"💰 个人账本管理系统 - {self.current_user}")

        self.ledger_management_window.geometry(
            self._fit_window_size(1450, 850))
        self.ledger_management_window.configure(
            bg=StyleConfig.BACKGROUND_COLOR)
        self.ledger_management_window.resizable(True, True)
        self.ledger_management_window.state('zoomed')

        app_path = get_app_path()

        def setup_ledger_icon():
            try:
                icon_paths = [
                    get_resource_path("tb/npg.ico"),
                    os.path.join(app_path, "tb", "npg.ico"),
                    os.path.join(app_path, "npg.ico"),
                    "tb/npg.ico",
                    "npg.ico"
                ]
                for icon_path in icon_paths:
                    if os.path.exists(icon_path):
                        try:
                            self.ledger_management_window.iconbitmap(
                                icon_path)
                        except Exception as e:
                            logger.debug(f"iconbitmap 失败: {e}")
                        hwnd = self.ledger_management_window.winfo_id()
                        set_window_icon(hwnd, icon_path)
                        logger.info(
                            f"账本管理窗口图标设置成功，"
                            f"使用文件: {icon_path}")
                        break
            except Exception as e:
                logger.warning(f"账本管理窗口图标设置失败: {e}")

        self.ledger_management_window.after(100, setup_ledger_icon)

        self.ledger_management_window.protocol("WM_DELETE_WINDOW",
                                                self._on_window_close)

        self.configure_styles()

        self.ledger_interface = LedgerManagementInterface(
            self.ledger_management_window, self.current_user,
            self.current_role, self.data_dir, self.user_data_file,
            self.login_history_file, self.db_manager, self.photos_dir
        )

    def configure_styles(self):
        # 统一 ttk 主题（表格 / 标签页 / 滚动条 / 输入框 / 进度条）
        try:
            import ui_theme
            ui_theme.apply(self.root if hasattr(self, 'root') else None,
                           force=True)
        except Exception as e:
            logger.debug(f"应用统一主题失败: {e}")

        style = ttk.Style()
        style.theme_use('clam')

        style.configure("TCombobox",
                        fieldbackground=StyleConfig.CARD_BACKGROUND,
                        background=StyleConfig.CARD_BACKGROUND,
                        foreground=StyleConfig.TEXT_PRIMARY,
                        arrowcolor=StyleConfig.TEXT_SECONDARY)

        style.map("TCombobox",
                  fieldbackground=[('readonly',
                                    StyleConfig.CARD_BACKGROUND)],
                  selectbackground=[('readonly',
                                     StyleConfig.PRIMARY_COLOR)],
                  selectforeground=[('readonly', 'white')])

    def _on_window_close(self):
        """账本窗口关闭事件

        ★ 修复13：增加完整的生命周期保护
        """
        try:
            iface = getattr(self, 'ledger_interface', None)
            if iface is not None:
                try:
                    if not hasattr(iface, 'parent'):
                        raise RuntimeError("账本界面已失效")

                    has_running = False
                    if hasattr(iface, '_has_running_tasks'):
                        try:
                            has_running = bool(iface._has_running_tasks())
                        except Exception as e:
                            logger.debug(
                                f"调用 _has_running_tasks 失败: {e}")
                    else:
                        task = getattr(iface, 'current_task', None)
                        if (task and hasattr(task, 'is_running')
                                and task.is_running()):
                            has_running = True
                        if getattr(iface, '_backup_running', False):
                            has_running = True

                    if has_running:
                        parent_win = getattr(
                            self, 'ledger_management_window', None)
                        if not messagebox.askyesno(
                                "操作进行中",
                                "有数据操作正在进行，退出可能丢失数据。\n"
                                "确定退出吗？",
                                parent=parent_win, icon='warning'):
                            return

                        task = getattr(iface, 'current_task', None)
                        if task:
                            try:
                                task.cancel()
                            except Exception as e:
                                logger.debug(f"取消任务失败: {e}")

                    try:
                        if hasattr(iface, 'save_ledger_state'):
                            iface.save_ledger_state()
                    except Exception as e:
                        logger.debug(f"保存状态失败: {e}")
                except Exception as e:
                    logger.debug(f"检查账本窗口任务失败: {e}")

            if hasattr(self, 'current_user') and self.current_user:
                ledger_file = os.path.join(
                    self.data_dir, f"{self.current_user}_账本数据.xlsx")
                import storage
                if storage.exists(ledger_file):
                    logger.info(
                        f"用户 {self.current_user} 关闭窗口，状态已保存")
        except Exception as e:
            logger.error(f"保存状态时出错: {e}")
        finally:
            try:
                import matplotlib.pyplot as plt
                plt.close('all')
            except Exception as e:
                logger.debug(f"清理matplotlib图形失败: {e}")
            try:
                if getattr(self, 'ledger_management_window', None):
                    self.ledger_management_window.destroy()
            except Exception as e:
                logger.debug(f"销毁账本管理窗口失败: {e}")
            try:
                if getattr(self, 'root', None) and self.root.winfo_exists():
                    self.root.quit()
                    self.root.destroy()
            except Exception as e:
                logger.debug(f"销毁主窗口失败: {e}")

    def run(self):
        try:
            self.root.eval('tk::PlaceWindow . center')
            self.root.mainloop()
        except KeyboardInterrupt:
            logger.info("程序被用户中断")
            self.root.destroy()
        except Exception as e:
            logger.error(f"程序运行异常: {e}")
            self.root.destroy()