# -*- coding: utf-8 -*-
"""现代化 UI 组件库（v24 · 圆角卡片版）

设计语言
--------
- 面：页面底色浅灰、卡片纯白、1px 轻描边（``BORDER_SOFT``），
  用圆角（14px）与留白制造层次，不再依赖粗线框与彩色标题条。
- 字：标题 11–13pt 粗体、正文 10pt、说明 9pt、弱提示 8pt，
  颜色只用「主 / 次 / 弱」三档。
- 色：主色 indigo，语义色仅用于状态；强调色一律以浅底 + 深字出现。
- 动：悬停 / 按下 / 聚焦都有明确反馈，但只用换色，不做位移。

实现要点
--------
Tk 没有真正的圆角容器，这里用 :class:`RoundedBox` 实现：
容器内的子控件照常 ``pack`` 到 ``.inner``，四个角上各覆盖一块
``radius × radius`` 的 Canvas，画「扇形填充 + 圆弧描边」，
把方角“啃”成圆角，同时保留 1px 描边。开销小、可动态改色。

组件清单
--------
基础：ModernFrame / ModernLabel / Divider / Icon / RoundedBox / Badge
操作：ModernButton（Canvas 圆角按钮）/ IconButton
输入：ModernEntry / ModernCombobox
容器：SectionCard / CardFrame / SoftCard / IconBadge / StatCard
导航：PageHost / SegmentedTabs / NavRail
其他：ScrollFrame / EmptyState / BarList / DateRangeSelector / UIFactory

兼容约定
--------
- 全部旧类名、构造参数、属性（``content_frame`` / ``actions`` /
  ``value_label`` / ``inner`` …）保持不变，页面代码无需改动。
- 颜色仍从 ``StyleConfig`` 取值，主题切换后重建界面即可跟随。
"""

import datetime
import logging
import math
import re
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime as dt
from tkinter import ttk

from config import StyleConfig

logger = logging.getLogger(__name__)


# ============================================================
# 设计常量
# ============================================================

BG           = StyleConfig.BACKGROUND_COLOR
CARD         = StyleConfig.CARD_BACKGROUND
SURFACE      = getattr(StyleConfig, "SURFACE_MUTED", "#f7f9fc")
BORDER       = StyleConfig.BORDER_COLOR
BORDER_SOFT  = getattr(StyleConfig, "BORDER_SOFT", "#eceff5")
TEXT         = StyleConfig.TEXT_PRIMARY
TEXT_2       = StyleConfig.TEXT_SECONDARY
TEXT_3       = StyleConfig.TEXT_TERTIARY
PRIMARY      = StyleConfig.PRIMARY_COLOR
PRIMARY_DK   = StyleConfig.PRIMARY_DARK
PRIMARY_SOFT = StyleConfig.PRIMARY_50
SUCCESS      = StyleConfig.SUCCESS_COLOR
WARNING      = StyleConfig.WARNING_COLOR
DANGER       = StyleConfig.DANGER_COLOR
INFO         = StyleConfig.INFO_COLOR
HOVER        = StyleConfig.BORDER_LIGHT

FONT = StyleConfig.FONT_FAMILY

RADIUS_CARD    = getattr(StyleConfig, "RADIUS_CARD", 14)
RADIUS_CONTROL = getattr(StyleConfig, "RADIUS_CONTROL", 10)
RADIUS_CHIP    = getattr(StyleConfig, "RADIUS_CHIP", 9)


# ============================================================
# 导出清单（保持各页面 from widgets import * 的兼容性）
# ============================================================
__all__ = [
    "logger",
    "BG", "CARD", "SURFACE", "BORDER", "BORDER_SOFT",
    "TEXT", "TEXT_2", "TEXT_3",
    "PRIMARY", "PRIMARY_DK", "PRIMARY_SOFT",
    "SUCCESS", "WARNING", "DANGER", "INFO", "HOVER", "FONT",
    "RADIUS_CARD", "RADIUS_CONTROL", "RADIUS_CHIP",
    "_hex_to_rgb", "_rgb_to_hex", "_shade", "_mix", "_lighten",
    "_darken", "_is_light", "_alpha", "_EMOJI_RE", "strip_emoji",
    "_safe_config", "_bg_of", "_surface_of",
    "Icon", "RoundedBox", "RoundFrame", "Badge", "CircleAvatar",
    "ModernFrame", "Divider", "ModernLabel",
    "ModernButton", "RoundedButton", "IconButton",
    "ModernEntry", "ModernCombobox",
    "GradientFrame", "_TITLE_ICONS", "_guess_icon",
    "SectionCard", "CardFrame", "SoftCard", "IconBadge", "StatCard",
    "PageHost", "SegmentedTabs", "NavRail",
    "ScrollFrame", "EmptyState", "BarList",
    "DateRangeSelector", "UIFactory",
]


# ============================================================
# 颜色 / 文本工具
# ============================================================

def _hex_to_rgb(hex_color):
    """#RRGGBB 或 #RGB → (r, g, b)"""
    h = str(hex_color).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    """(r, g, b) → #RRGGBB，自动裁剪到 0-255"""
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def _shade(hex_color, factor):
    """按亮度因子调整颜色（factor > 1 变亮，< 1 变暗）"""
    try:
        if not isinstance(hex_color, str) or not hex_color.startswith("#"):
            return hex_color
        r, g, b = _hex_to_rgb(hex_color)
        return _rgb_to_hex((r * factor, g * factor, b * factor))
    except (ValueError, IndexError):
        return hex_color


def _mix(hex1, hex2, ratio):
    """两色线性插值：ratio=0 → hex1，ratio=1 → hex2"""
    try:
        r1, g1, b1 = _hex_to_rgb(hex1)
        r2, g2, b2 = _hex_to_rgb(hex2)
        return _rgb_to_hex((
            r1 + (r2 - r1) * ratio,
            g1 + (g2 - g1) * ratio,
            b1 + (b2 - b1) * ratio,
        ))
    except (ValueError, IndexError):
        return hex1


def _lighten(hex_color, amount=0.15):
    return _mix(hex_color, "#ffffff", amount)


def _darken(hex_color, amount=0.15):
    return _mix(hex_color, "#000000", amount)


def _alpha(color, surface, ratio):
    """把 color 以 ratio 的浓度“叠”到 surface 上（模拟透明度）"""
    return _mix(surface, color, max(0.0, min(1.0, ratio)))


def _is_light(hex_color):
    """判断颜色是否偏亮（用于决定悬停时加深还是提亮）"""
    try:
        r, g, b = _hex_to_rgb(hex_color)
        return (r * 299 + g * 587 + b * 114) / 1000 > 186
    except Exception:
        return True


_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF"
    "\U00002B00-\U00002BFF\U0000FE0F\U0000200D\U00002B50\U0000203C]+"
)


def strip_emoji(text):
    """去掉字符串里的 emoji（本地实现，避免与 utils 互相依赖）"""
    try:
        return _EMOJI_RE.sub("", str(text)).strip()
    except Exception:
        return str(text)


def _safe_config(widget, **kwargs):
    try:
        widget.configure(**kwargs)
    except Exception:
        pass


def _bg_of(widget, default=CARD):
    try:
        return widget.cget('bg')
    except Exception:
        return default


def _surface_of(widget, default=None):
    """取一个稳定的“背后底色”：优先父控件的实际底色"""
    if widget is None:
        return default or CARD
    try:
        master = widget.master if hasattr(widget, 'master') else None
    except Exception:
        master = None
    if master is not None:
        bg = _bg_of(master, None)
        if bg:
            return bg
    return _bg_of(widget, default or CARD)


def _font_spec(size=10, weight=None, family=None):
    family = family or StyleConfig.FONT_FAMILY
    return (family, size, weight) if weight else (family, size)


# ============================================================
# 图标
# ============================================================

class Icon(tk.Canvas):
    """矢量线性图标

    全部用 Canvas 图元绘制，避免 emoji 在 Windows 上被渲染成
    彩色/缺字方块。坐标基于 24×24 网格，按 size 等比缩放。
    """

    _DRAWERS = {}

    def __init__(self, master=None, name="dot", size=18, color=None,
                 bg=None, thickness=1.7, **kwargs):
        self._bg = bg or _bg_of(master, CARD)
        kwargs.setdefault('width', size)
        kwargs.setdefault('height', size)
        kwargs.setdefault('bg', self._bg)
        kwargs.setdefault('highlightthickness', 0)
        kwargs.setdefault('bd', 0)
        super().__init__(master, **kwargs)
        self.name = name
        self.size = size
        self.color = color or TEXT_2
        self.thickness = thickness
        self.redraw()

    # ---------- 对外 ----------

    def set_color(self, color):
        self.color = color
        self.redraw()

    def set_bg(self, bg):
        self._bg = bg
        try:
            self.configure(bg=bg)
        except tk.TclError:
            pass
        self.redraw()

    def set_name(self, name):
        self.name = name
        self.redraw()

    # ---------- 绘制 ----------

    def redraw(self):
        self.delete("all")
        try:
            self._draw()
        except Exception as e:
            logger.debug(f"图标绘制失败 {self.name}: {e}")

    def _p(self, v):
        """24 网格 → 实际像素"""
        return v * self.size / 24.0

    def _line(self, *coords, **kw):
        pts = []
        for i in range(0, len(coords), 2):
            pts.append(self._p(coords[i]))
            pts.append(self._p(coords[i + 1]))
        self.create_line(*pts, fill=self.color,
                         width=max(1, self.thickness * self.size / 18.0),
                         capstyle=kw.get('capstyle', 'round'),
                         joinstyle=kw.get('joinstyle', 'round'),
                         smooth=kw.get('smooth', False))

    def _rect(self, x1, y1, x2, y2, outline=True, fill=False, width=None):
        self.create_rectangle(
            self._p(x1), self._p(y1), self._p(x2), self._p(y2),
            outline=self.color if outline else '',
            fill=self.color if fill else '',
            width=(width or max(1, self.thickness * self.size / 18.0)))

    def _oval(self, x1, y1, x2, y2, fill=False, width=None):
        self.create_oval(
            self._p(x1), self._p(y1), self._p(x2), self._p(y2),
            outline=self.color if not fill else '',
            fill=self.color if fill else '',
            width=(width or max(1, self.thickness * self.size / 18.0)))

    def _poly(self, points, fill=False):
        pts = []
        for x, y in points:
            pts.append(self._p(x))
            pts.append(self._p(y))
        self.create_polygon(*pts,
                            outline=self.color if not fill else '',
                            fill=self.color if fill else '',
                            width=max(1, self.thickness * self.size / 18.0))

    def _arc(self, x1, y1, x2, y2, start, extent):
        self.create_arc(
            self._p(x1), self._p(y1), self._p(x2), self._p(y2),
            start=start, extent=extent, style='arc',
            outline=self.color,
            width=max(1, self.thickness * self.size / 18.0))

    def _draw(self):
        n = self.name
        if n == "dot":
            self._oval(9, 9, 15, 15, fill=True)
        elif n == "ledger":
            self._rect(3.5, 4.5, 20.5, 19.5)
            self._line(8.5, 4.5, 8.5, 19.5)
            self._line(12, 9, 17, 9)
            self._line(12, 12.5, 17, 12.5)
            self._line(12, 16, 15.5, 16)
        elif n == "list":
            for y in (6, 12, 18):
                self._oval(3.2, y - 1.2, 5.6, y + 1.2, fill=True)
                self._line(8, y, 20, y)
        elif n == "chart":
            self._line(4, 19.5, 21, 19.5)
            self._line(6.5, 19.5, 6.5, 12)
            self._line(12, 19.5, 12, 7)
            self._line(17.5, 19.5, 17.5, 14.5)
        elif n == "pie":
            self._oval(3.5, 3.5, 20.5, 20.5)
            self._line(12, 12, 12, 3.8)
            self._line(12, 12, 18.8, 16.2)
        elif n == "folder":
            self._poly([(3, 6.5), (9.5, 6.5), (11.5, 9), (21, 9),
                        (21, 19.5), (3, 19.5)], fill=False)
        elif n == "calendar":
            self._rect(3.5, 5.5, 20.5, 20.5)
            self._line(3.5, 10, 20.5, 10)
            self._line(8, 3.5, 8, 7.5)
            self._line(16, 3.5, 16, 7.5)
            self._oval(7, 13, 9, 15, fill=True)
            self._oval(11.5, 13, 13.5, 15, fill=True)
            self._oval(16, 13, 18, 15, fill=True)
        elif n == "settings":
            self._oval(8.5, 8.5, 15.5, 15.5)
            for i in range(8):
                a = math.radians(i * 45)
                x1 = 12 + 6.2 * math.cos(a)
                y1 = 12 + 6.2 * math.sin(a)
                x2 = 12 + 9.0 * math.cos(a)
                y2 = 12 + 9.0 * math.sin(a)
                self._line(x1, y1, x2, y2)
        elif n == "info":
            self._oval(3.5, 3.5, 20.5, 20.5)
            self._line(12, 11, 12, 16.5)
            self._oval(11.1, 7.2, 12.9, 9.0, fill=True)
        elif n == "shield":
            self._poly([(12, 3.2), (20, 6.5), (20, 12), (12, 20.8),
                        (4, 12), (4, 6.5)])
            self._line(9, 12, 11.3, 14.3)
            self._line(11.3, 14.3, 15.3, 9.8)
        elif n == "search":
            self._oval(4.5, 4.5, 15.5, 15.5)
            self._line(14.5, 14.5, 20, 20)
        elif n == "plus":
            self._line(12, 5.5, 12, 18.5)
            self._line(5.5, 12, 18.5, 12)
        elif n == "edit":
            self._line(4, 20, 8, 19)
            self._line(6.5, 17.5, 17.5, 6.5)
            self._line(15.5, 4.5, 19.5, 8.5)
            self._line(4, 20, 5, 16)
        elif n == "trash":
            self._line(4.5, 6.5, 19.5, 6.5)
            self._line(9, 6.5, 9.5, 3.8)
            self._line(15, 6.5, 14.5, 3.8)
            self._line(9.5, 3.8, 14.5, 3.8)
            self._poly([(6.5, 6.5), (7.6, 20.3), (16.4, 20.3),
                        (17.5, 6.5)])
            self._line(10.5, 10, 10.8, 16.8)
            self._line(13.5, 10, 13.2, 16.8)
        elif n == "refresh":
            self._arc(4, 4, 20, 20, 30, 130)
            self._arc(4, 4, 20, 20, 210, 130)
            self._poly([(18.6, 3.2), (19.6, 8.4), (14.6, 7.1)], fill=True)
            self._poly([(5.4, 20.8), (4.4, 15.6), (9.4, 16.9)], fill=True)
        elif n == "check":
            self._line(5, 12.5, 10, 17.5)
            self._line(10, 17.5, 19, 6.5)
        elif n == "close":
            self._line(6.5, 6.5, 17.5, 17.5)
            self._line(17.5, 6.5, 6.5, 17.5)
        elif n in ("left", "chevron-left"):
            self._line(14.5, 5.5, 8, 12)
            self._line(8, 12, 14.5, 18.5)
        elif n in ("right", "chevron-right"):
            self._line(9.5, 5.5, 16, 12)
            self._line(16, 12, 9.5, 18.5)
        elif n in ("down", "chevron-down"):
            self._line(5.5, 9.5, 12, 16)
            self._line(12, 16, 18.5, 9.5)
        elif n in ("up", "chevron-up"):
            self._line(5.5, 14.5, 12, 8)
            self._line(12, 8, 18.5, 14.5)
        elif n == "download":
            self._line(12, 4, 12, 15)
            self._line(7.5, 10.5, 12, 15)
            self._line(16.5, 10.5, 12, 15)
            self._poly([(4, 14.5), (4, 19.5), (20, 19.5), (20, 14.5)])
        elif n == "upload":
            self._line(12, 15.5, 12, 4.5)
            self._line(7.5, 9, 12, 4.5)
            self._line(16.5, 9, 12, 4.5)
            self._poly([(4, 14.5), (4, 19.5), (20, 19.5), (20, 14.5)])
        elif n == "wallet":
            self._poly([(3.5, 7), (3.5, 19.5), (20.5, 19.5), (20.5, 7)])
            self._line(3.5, 7, 17, 4.5)
            self._line(17, 4.5, 20.5, 7)
            self._oval(15.2, 11.4, 18.2, 14.4)
        elif n == "user":
            self._oval(8.5, 4, 15.5, 11)
            self._arc(4.5, 12.5, 19.5, 25.5, 0, 180)
        elif n == "users":
            self._oval(4.5, 5, 10.5, 11)
            self._arc(1.5, 12.5, 13.5, 24, 0, 180)
            self._oval(14, 5, 20, 11)
            self._arc(11.5, 12.5, 22.5, 24, 0, 180)
        elif n == "lock":
            self._rect(5, 10.5, 19, 20)
            self._arc(8, 3.5, 16, 13, 0, 180)
            self._oval(11, 14, 13, 16, fill=True)
        elif n == "eye":
            self._arc(2.5, 6.5, 21.5, 19.5, 200, 140)
            self._arc(2.5, 6.5, 21.5, 19.5, 20, 140)
            self._oval(9.5, 9.5, 14.5, 14.5)
        elif n == "eye-off":
            self._arc(2.5, 6.5, 21.5, 19.5, 200, 140)
            self._line(4, 20, 20, 4)
        elif n == "clock":
            self._oval(3.5, 3.5, 20.5, 20.5)
            self._line(12, 7, 12, 12)
            self._line(12, 12, 16, 14)
        elif n == "logout":
            self._poly([(10, 4), (4.5, 4), (4.5, 20), (10, 20)])
            self._line(9, 12, 20, 12)
            self._line(16, 8, 20, 12)
            self._line(16, 16, 20, 12)
        elif n == "save":
            self._poly([(4, 4), (17, 4), (20, 7), (20, 20), (4, 20)])
            self._rect(8, 4, 16, 9)
            self._rect(7, 13, 17, 20)
        elif n == "filter":
            self._line(3.5, 5.5, 20.5, 5.5)
            self._line(6.5, 12, 17.5, 12)
            self._line(10, 18.5, 14, 18.5)
        elif n == "money":
            self._oval(3.5, 3.5, 20.5, 20.5)
            self._line(8.6, 7.5, 12, 12)
            self._line(15.4, 7.5, 12, 12)
            self._line(12, 12, 12, 17.5)
            self._line(9, 12.6, 15, 12.6)
            self._line(9, 15, 15, 15)
        elif n == "grid":
            for x in (4, 13.5):
                for y in (4, 13.5):
                    self._rect(x, y, x + 6.5, y + 6.5)
        elif n == "trend":
            self._line(4, 18, 9.5, 12.5)
            self._line(9.5, 12.5, 13, 15.5)
            self._line(13, 15.5, 20, 7.5)
            self._line(15.5, 7.5, 20, 7.5)
            self._line(20, 7.5, 20, 12)
        elif n == "tag":
            self._poly([(4, 11), (11, 4), (20, 4), (20, 13),
                        (13, 20)])
            self._oval(15.6, 7.4, 17.8, 9.6, fill=True)
        elif n == "database":
            self._arc(4, 3, 20, 8, 0, 360)
            self._line(4, 5.5, 4, 18.5)
            self._line(20, 5.5, 20, 18.5)
            self._arc(4, 16, 20, 21, 0, 360)
            self._arc(4, 9.5, 20, 14.5, 180, 180)
        elif n == "bell":
            self._line(5.5, 17.5, 18.5, 17.5)
            self._arc(6.5, 4, 17.5, 15, 0, 180)
            self._line(6.5, 12.5, 6.5, 17.5)
            self._line(17.5, 12.5, 17.5, 17.5)
            self._arc(9.5, 17.5, 14.5, 22, 180, 180)
        elif n == "star":
            self._poly([(12, 3.5), (14.6, 9.2), (20.8, 10), (16.2, 14.4),
                        (17.4, 20.6), (12, 17.6), (6.6, 20.6),
                        (7.8, 14.4), (3.2, 10), (9.4, 9.2)])
        else:
            self._oval(9, 9, 15, 15, fill=True)


# ============================================================
# 圆角容器
# ============================================================

class RoundedBox(tk.Frame):
    """圆角面板（子控件放进 ``.inner``）

    原理：面板本体仍是普通 Frame，只在四个角上覆盖
    ``radius × radius`` 的 Canvas —— 用背景色画出“角外区域”，
    再用卡片色画一个扇形，视觉上就是圆角；底部再描一条圆弧，
    让 1px 描边跟着弯。

    用法::

        box = RoundedBox(parent, radius=14, fill=CARD, border=BORDER_SOFT)
        tk.Label(box.inner, text="hi").pack(padx=16, pady=12)
    """

    def __init__(self, master=None, radius=RADIUS_CARD, outer_bg=None,
                 fill=None, border=None, border_width=1, **kwargs):
        outer_bg = outer_bg or _bg_of(master, BG)
        fill = fill or CARD
        for key in ('bd', 'relief', 'highlightthickness',
                    'highlightbackground', 'highlightcolor'):
            kwargs.pop(key, None)
        super().__init__(master, bg=outer_bg, bd=0, highlightthickness=0,
                         **kwargs)

        self._radius = int(max(0, radius))
        self._outer_bg = outer_bg
        self._fill = fill
        self._border = border
        self._border_width = border_width if border else 0
        self._corners = []

        self.inner = tk.Frame(self, bg=fill, bd=0,
                              highlightthickness=self._border_width,
                              highlightbackground=border or fill,
                              highlightcolor=border or fill)
        self.inner.pack(fill='both', expand=True)

        if self._radius > 1:
            for _ in range(4):
                cv = tk.Canvas(self, width=self._radius, height=self._radius,
                               bg=outer_bg, bd=0, highlightthickness=0,
                               takefocus=0)
                self._corners.append(cv)
            self.bind('<Configure>', self._layout_corners, add='+')
            self.after_idle(self._layout_corners)

    # ---------- 布局 / 绘制 ----------

    def _layout_corners(self, _event=None):
        if not self._corners:
            return
        try:
            w = self.winfo_width()
            h = self.winfo_height()
        except tk.TclError:
            return
        if w <= 2 or h <= 2:
            return
        r = self._radius
        if w < 2 * r or h < 2 * r:
            r = max(1, min(w, h) // 2 - 1)
        positions = ((0, 0), (w - r, 0), (0, h - r), (w - r, h - r))
        for cv, (x, y) in zip(self._corners, positions):
            cv.configure(width=r, height=r)
            cv.place(x=x, y=y)
            self._draw_corner(cv, r)
            # Canvas.lift 是“抬起画布内图元”，这里要抬的是控件本身
            tk.Misc.lift(cv)

    def _draw_corner(self, canvas, r):
        canvas.delete('all')
        d = 2 * r
        # 每个角：扇形覆盖的 bbox 与起始角度
        geo = {
            0: ((0, 0, d, d), 90),          # 左上
            1: ((-r, 0, r, d), 0),          # 右上
            2: ((0, -r, d, r), 180),        # 左下
            3: ((-r, -r, r, r), 270),       # 右下
        }
        idx = self._corners.index(canvas)
        (x0, y0, x1, y1), start = geo[idx]
        try:
            canvas.configure(bg=self._outer_bg)
        except tk.TclError:
            return
        canvas.create_arc(x0, y0, x1, y1, start=start, extent=90,
                          style='pieslice', fill=self._fill, outline='')
        if self._border:
            canvas.create_arc(x0, y0, x1, y1, start=start, extent=90,
                              style='arc', outline=self._border,
                              width=self._border_width)

    def set_fill(self, color):
        """换底色（悬停 / 选中态）"""
        self._fill = color
        _safe_config(self.inner, bg=color)
        for cv in self._corners:
            self._draw_corner(cv, int(cv.cget('width')))

    def set_border(self, color):
        self._border = color
        self._border_width = 1 if color else 0
        _safe_config(self.inner, highlightthickness=self._border_width,
                     highlightbackground=color or self._fill,
                     highlightcolor=color or self._fill)
        for cv in self._corners:
            self._draw_corner(cv, int(cv.cget('width')))

    def set_outer_bg(self, color):
        self._outer_bg = color
        _safe_config(self, bg=color)
        for cv in self._corners:
            tk.Misc.lift(cv)
            self._draw_corner(cv, int(cv.cget('width')))

    @property
    def fill(self):
        return self._fill


# 语义化别名：页面里需要“圆角面板”时更直白
RoundFrame = RoundedBox


class Badge(tk.Frame):
    """小徽标 / 状态胶囊（浅底深字，圆角）"""

    def __init__(self, master, text="", color=None, bg=None, icon=None,
                 size=9, radius=None, padx=10, pady=3, **kwargs):
        color = color or PRIMARY
        outer = _bg_of(master, CARD)
        super().__init__(master, bg=outer, bd=0, highlightthickness=0,
                         **kwargs)
        radius = RADIUS_CHIP if radius is None else radius
        box = RoundedBox(self, radius=radius, outer_bg=outer,
                         fill=bg or _alpha(color, "#ffffff", 0.12))
        box.pack(fill='both', expand=True)
        row = tk.Frame(box.inner, bg=box.fill)
        row.pack(padx=padx, pady=pady)
        self._box = box
        self._row = row
        self.label = tk.Label(row, text=strip_emoji(text),
                              font=(FONT, size), bg=box.fill, fg=color)
        if icon:
            Icon(row, name=icon, size=size + 4, color=color,
                 bg=box.fill).pack(side='left', padx=(0, 4))
        self.label.pack(side='left')
        self.icon = None

    def set_text(self, text):
        _safe_config(self.label, text=strip_emoji(text))

    def set_color(self, color, bg=None):
        fill = bg or _alpha(color, "#ffffff", 0.12)
        self._box.set_fill(fill)
        _safe_config(self.label, fg=color, bg=fill)
        _safe_config(self._row, bg=fill)


# ============================================================
# 基础框架 / 标签
# ============================================================

class ModernFrame(tk.Frame):
    """现代化框架样式"""

    def __init__(self, master=None, **kwargs):
        defaults = {
            'bg': StyleConfig.BACKGROUND_COLOR,
            'relief': 'flat',
            'bd': 0,
            'highlightthickness': 0,
        }
        defaults.update(kwargs)
        super().__init__(master, **defaults)


class Divider(tk.Frame):
    """1px 分隔线"""

    def __init__(self, master=None, color=None, thickness=1, **kwargs):
        super().__init__(master, bg=color or kwargs.pop('bg', BORDER_SOFT),
                         height=thickness, **kwargs)


class ModernLabel(tk.Label):
    """现代化标签样式"""

    def __init__(self, master=None, style="regular", **kwargs):
        defaults = {
            'bg': StyleConfig.BACKGROUND_COLOR,
            'fg': StyleConfig.TEXT_PRIMARY,
            'bd': 0,
            'highlightthickness': 0,
        }
        styles = {
            'small':   {'font': StyleConfig.FONT_SMALL,
                        'fg': StyleConfig.TEXT_SECONDARY},
            'regular': {'font': StyleConfig.FONT_REGULAR},
            'medium':  {'font': StyleConfig.FONT_MEDIUM},
            'large':   {'font': StyleConfig.FONT_LARGE},
            'xlarge':  {'font': StyleConfig.FONT_XLARGE},
            'xxlarge': {'font': StyleConfig.FONT_XXLARGE},
            'display': {'font': StyleConfig.FONT_DISPLAY},
        }
        if style in styles:
            defaults.update(styles[style])
        defaults.update(kwargs)
        super().__init__(master, **defaults)


# ============================================================
# 按钮
# ============================================================

class RoundedButton(tk.Canvas):
    """Canvas 圆角按钮

    变体（variant）：
    - ``solid``   主色实底白字，页面主操作
    - ``soft``    主色 12% 浅底 + 深字，次要操作
    - ``ghost``   透明底 + 灰字，悬停出现浅灰底
    - ``outline`` 透明底 + 主色描边
    - ``danger``  危险色实底

    ``bg`` 语义与旧版一致：按钮“填充色”。当需要贴在有底色的容器上时，
    画布自身的底色会自动取父容器的实际底色，所以圆角外侧不会露出色块。
    """

    _BLOCKED_KWARGS = {
        'activebackground', 'activeforeground', 'disabledforeground',
        'relief', 'overrelief', 'offrelief', 'borderwidth', 'bd',
        'highlightthickness', 'highlightbackground', 'highlightcolor',
        'indicatoron', 'default', 'default_state', 'repeatdelay',
        'repeatinterval', 'selectimage', 'compound', 'image',
        'underline', 'wraplength', 'justify', 'anchor', 'bitmap',
        'troughcolor', 'elementborderwidth', 'autofill',
    }

    def __init__(self, master=None, text="", command=None, variant="solid",
                 bg=None, fg=None, font=None, padx=15, pady=8, width=None,
                 height=None, radius=None, state="normal", cursor="hand2",
                 takefocus=True, **kwargs):
        for key in list(kwargs):
            if key in self._BLOCKED_KWARGS:
                kwargs.pop(key)
        kwargs.pop('highlightthickness', None)
        kwargs.pop('bd', None)

        self._surface = _bg_of(master, BG)
        self.text = "" if text is None else str(text)
        self.command = command
        self.variant = variant
        self._font_spec = font or (StyleConfig.FONT_FAMILY, 10)
        self._padx = int(padx)
        self._pady = int(pady)
        self._radius = RADIUS_CONTROL if radius is None else int(radius)
        self._state = self._norm_state(state)
        self._user_fill = bg
        self._user_fg = fg
        self._focused = False
        self._pressed = False
        self._hover = False

        self._fill, self._fg, self._border = self._resolve_colors()

        try:
            fm = tkfont.Font(font=self._font_spec)
            text_w = fm.measure(self.text) if self.text else 0
            text_h = fm.metrics('linespace')
        except Exception:
            text_w, text_h = 8 * len(self.text), 14

        w = width if width else max(56, text_w + 2 * self._padx)
        h = height if height else max(26, text_h + 2 * self._pady)

        super().__init__(master, width=w, height=h, bg=self._surface,
                         bd=0, highlightthickness=0, takefocus=takefocus,
                         cursor=cursor if self._state == 'normal' else 'arrow',
                         **kwargs)

        self.bind('<Configure>', lambda e: self._redraw(), add='+')
        self.bind('<Enter>', self._on_enter, add='+')
        self.bind('<Leave>', self._on_leave, add='+')
        self.bind('<Button-1>', self._on_press, add='+')
        self.bind('<ButtonRelease-1>', self._on_release, add='+')
        self.bind('<FocusIn>', self._on_focus_in, add='+')
        self.bind('<FocusOut>', self._on_focus_out, add='+')
        self.bind('<Return>', lambda e: self.invoke(), add='+')
        self.bind('<space>', lambda e: self.invoke(), add='+')

        self.after_idle(self._redraw)

    # ---------- 颜色 ----------

    @staticmethod
    def _norm_state(state):
        s = str(state).lower()
        if s in ('disabled', 'disable', '0'):
            return 'disabled'
        return 'normal'

    def _resolve_colors(self):
        accent = self._user_fill or PRIMARY
        surface = self._surface
        variant = self.variant
        if variant == 'soft':
            # 主色 12% 浅底 + 同色系深字
            fill = _mix(surface, accent, 0.12)
            fg = self._user_fg or _darken(accent, 0.20)
            border = None
        elif variant == 'ghost':
            # 未指定底色时完全透明；指定了就是“彩色浅底胶囊”
            fill = self._user_fill if self._user_fill else surface
            fg = self._user_fg or TEXT_2
            border = None
        elif variant == 'outline':
            fill = self._user_fill if self._user_fill else surface
            fg = self._user_fg or PRIMARY
            border = self._user_fg or PRIMARY
        elif variant == 'danger':
            fill = self._user_fill or DANGER
            fg = self._user_fg or "#ffffff"
            border = None
        else:
            fill = accent
            fg = self._user_fg or "#ffffff"
            border = None
        return fill, fg, border

    def _hover_colors(self):
        fill = self._fill
        if self.variant in ('ghost', 'outline'):
            return _mix(fill, TEXT_3, 0.12), self._fg
        if _is_light(fill):
            return _darken(fill, 0.05), self._fg
        return _lighten(fill, 0.10), self._fg

    def _disabled_colors(self):
        if self.variant in ('ghost', 'outline'):
            return self._surface, TEXT_3
        # 实底按钮禁用：浅同色底 + 灰字，避免“白字压在浅底上”看不见
        return _mix(self._fill, "#ffffff", 0.80), TEXT_3

    # ---------- 绘制 ----------

    def _redraw(self, _event=None):
        try:
            w = self.winfo_width()
            h = self.winfo_height()
            if w <= 1 or h <= 1:
                w = int(self.cget('width'))
                h = int(self.cget('height'))
            self.delete('all')

            fill, fg = self._fill, self._fg
            if self._state == 'disabled':
                fill, fg = self._disabled_colors()
            elif self._pressed:
                fill, fg = self._darken(self._fill, 0.12), self._fg
            elif self._hover:
                fill, fg = self._hover_colors()

            border = self._border
            if self._state == 'disabled' and border:
                border = _mix(border, "#ffffff", 0.5)
            if self._focused and self._state == 'normal' and not border:
                border = _mix(fill, "#ffffff", 0.45)

            # 画布底色 = 容器底色，圆角以外的四角自然“透明”
            # 注意：必须直接调 tk.Canvas.configure，走本类重载的
            # configure 会把 bg 当成“按钮填充色”从而冲掉主色底。
            tk.Canvas.configure(self, bg=self._surface)
            r = min(self._radius, max(0, (h - 2) // 2))
            from ui_theme import round_rect
            if r > 1:
                round_rect(self, 0.5, 0.5, w - 0.5, h - 0.5, r,
                           fill=fill, outline=border or '', width=1)
            else:
                self.create_rectangle(0.5, 0.5, w - 0.5, h - 0.5, fill=fill,
                                      outline=border or '', width=1)

            self.create_text(w / 2, h / 2, text=self.text, fill=fg,
                             font=self._font_spec, anchor='center')
        except tk.TclError:
            pass
        except Exception as e:
            logger.debug(f"按钮绘制失败 {self.text}: {e}")

    # ---------- 事件 ----------

    def _on_enter(self, _e=None):
        if self._state != 'normal':
            return
        self._hover = True
        self._redraw()

    def _on_leave(self, _e=None):
        self._hover = False
        self._pressed = False
        self._redraw()

    def _on_press(self, _e=None):
        if self._state != 'normal':
            return
        self._pressed = True
        self._redraw()

    def _on_release(self, _e=None):
        if self._state != 'normal':
            return
        was_pressed = self._pressed
        self._pressed = False
        self._hover = True
        self._redraw()
        if was_pressed:
            self.invoke()

    def _on_focus_in(self, _e=None):
        self._focused = True
        self._redraw()

    def _on_focus_out(self, _e=None):
        self._focused = False
        self._redraw()

    # ---------- 兼容 tk.Button 的接口 ----------

    def invoke(self):
        if self._state != 'normal':
            return None
        if callable(self.command):
            try:
                return self.command()
            except Exception as e:
                logger.error(f"按钮命令执行失败 {self.text}: {e}")
        return None

    def configure(self, cnf=None, **kwargs):
        if isinstance(cnf, dict):
            kwargs = {**cnf, **kwargs}
        elif isinstance(cnf, str):
            return self.cget(cnf)

        changed = False
        if 'text' in kwargs:
            self.text = str(kwargs.pop('text') or "")
            changed = True
        if 'state' in kwargs:
            self.set_state(kwargs.pop('state'))
            changed = True
        if 'command' in kwargs:
            self.command = kwargs.pop('command')
        if 'font' in kwargs:
            self._font_spec = kwargs.pop('font')
            changed = True
        if 'bg' in kwargs:
            self._user_fill = kwargs.pop('bg')
            if self._user_fill is not None:
                self._fill, self._fg, self._border = self._resolve_colors()
            changed = True
        if 'fg' in kwargs:
            self._user_fg = kwargs.pop('fg')
            self._fill, self._fg, self._border = self._resolve_colors()
            changed = True
        if 'padx' in kwargs:
            self._padx = int(kwargs.pop('padx'))
            changed = True
        if 'pady' in kwargs:
            self._pady = int(kwargs.pop('pady'))
            changed = True
        for key in ('width', 'height'):
            if key in kwargs:
                try:
                    tk.Canvas.configure(self, **{key: int(kwargs.pop(key))})
                except Exception:
                    kwargs.pop(key)
                changed = True

        rest = {k: v for k, v in kwargs.items()
                if k not in self._BLOCKED_KWARGS}
        if rest:
            try:
                tk.Canvas.configure(self, **rest)
            except tk.TclError as e:
                logger.debug(f"按钮样式设置失败: {e}")
        if changed:
            self._redraw()
        return None

    config = configure

    def set_state(self, state):
        self._state = self._norm_state(state)
        try:
            self.configure(cursor='hand2' if self._state == 'normal' else 'arrow')
        except tk.TclError:
            pass
        self._redraw()

    def cget(self, key):
        key = str(key)
        if key == 'state':
            return self._state
        if key == 'text':
            return self.text
        if key == 'bg':
            return self._fill
        if key == 'fg':
            return self._fg
        if key == 'font':
            return self._font_spec
        if key == 'command':
            return self.command
        return tk.Canvas.cget(self, key)

    def __getitem__(self, key):
        return self.cget(key)

    def __setitem__(self, key, value):
        self.configure(**{key: value})


# 旧名字继续可用
ModernButton = RoundedButton


class IconButton(tk.Frame):
    """图标按钮（方形，悬停浅色底，可附 tooltip 文案）"""

    def __init__(self, master=None, icon="dot", command=None, size=32,
                 icon_size=17, color=None, bg=None, tooltip=None,
                 radius=RADIUS_CHIP, **kwargs):
        base_bg = bg or _bg_of(master, CARD)
        for key in ('bd', 'relief', 'highlightthickness'):
            kwargs.pop(key, None)
        super().__init__(master, bg=base_bg, width=size, height=size,
                         highlightthickness=0, bd=0, **kwargs)
        self.pack_propagate(False)
        self.command = command
        self._base_bg = base_bg
        self._hover_bg = _mix(base_bg, TEXT_3, 0.12)
        self._enabled = True
        self._box = RoundedBox(self, radius=radius, outer_bg=base_bg,
                               fill=base_bg)
        self._box.pack(fill='both', expand=True)
        self.icon = Icon(self._box.inner, name=icon, size=icon_size,
                         bg=base_bg, color=color or TEXT_2)
        self.icon.place(relx=0.5, rely=0.5, anchor='center')
        self.configure(cursor='hand2')
        for w in (self, self._box, self._box.inner, self.icon):
            w.bind("<Button-1>", self._on_click)
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
        self._tooltip_text = tooltip

    def _on_click(self, _e=None):
        if self._enabled and callable(self.command):
            self.command()

    def _on_enter(self, _e=None):
        if not self._enabled:
            return
        self._box.set_fill(self._hover_bg)
        self.icon.set_bg(self._hover_bg)

    def _on_leave(self, _e=None):
        self._box.set_fill(self._base_bg)
        self.icon.set_bg(self._base_bg)

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(cursor='hand2' if enabled else 'arrow')
        self.icon.set_color(TEXT_2 if enabled else TEXT_3)


# ============================================================
# 输入框 / 下拉框
# ============================================================

class ModernEntry(tk.Entry):
    """现代化输入框

    1px 浅描边 + 聚焦变主色；支持 placeholder。
    圆角由外层容器负责（本控件只做“框内”部分），
    因此可以单独使用，也可以塞进 RoundedBox。
    """

    def __init__(self, master=None, **kwargs):
        self.placeholder = kwargs.pop('placeholder', '')
        self.placeholder_color = kwargs.pop(
            'placeholder_color', StyleConfig.TEXT_TERTIARY)
        self.default_fg = kwargs.get('fg', StyleConfig.TEXT_PRIMARY)

        defaults = {
            'font': (StyleConfig.FONT_FAMILY, 10),
            'relief': 'flat',
            'bd': 0,
            'highlightthickness': 1,
            'highlightcolor': StyleConfig.PRIMARY_COLOR,
            'highlightbackground': BORDER_SOFT,
            'bg': StyleConfig.CARD_BACKGROUND,
            'fg': StyleConfig.TEXT_PRIMARY,
            'insertbackground': StyleConfig.PRIMARY_COLOR,
            'selectbackground': StyleConfig.PRIMARY_LIGHT,
            'selectforeground': 'white',
            'disabledbackground': StyleConfig.INPUT_BACKGROUND,
            'disabledforeground': StyleConfig.TEXT_TERTIARY,
        }
        defaults.update(kwargs)
        super().__init__(master, **defaults)

        self.default_bg = defaults['bg']
        self.default_highlightbackground = defaults['highlightbackground']

        self.bind('<FocusIn>', self.on_focus_in, add="+")
        self.bind('<FocusOut>', self.on_focus_out, add="+")
        self.bind('<Enter>', self.on_enter, add="+")
        self.bind('<Leave>', self.on_leave, add="+")

        if self.placeholder:
            self.set_placeholder()
            self.bind('<Key>', self.on_key_press, add="+")
            self.bind('<KeyRelease>', self.on_key_release, add="+")

    def on_focus_in(self, event):
        self.clear_placeholder()
        try:
            tk.Entry.configure(self,
                               highlightbackground=StyleConfig.PRIMARY_COLOR)
        except tk.TclError:
            pass

    def on_focus_out(self, event):
        self.set_placeholder()
        try:
            tk.Entry.configure(
                self, highlightbackground=self.default_highlightbackground)
        except tk.TclError:
            pass

    def on_enter(self, event):
        try:
            if str(self['state']) == 'normal' and self.focus_get() != self:
                tk.Entry.configure(self,
                                   highlightbackground=StyleConfig.PRIMARY_300)
        except tk.TclError:
            pass

    def on_leave(self, event):
        try:
            if str(self['state']) == 'normal' and self.focus_get() != self:
                tk.Entry.configure(
                    self,
                    highlightbackground=self.default_highlightbackground)
        except tk.TclError:
            pass

    def set_placeholder(self):
        if not self.get() and self.placeholder:
            try:
                tk.Entry.configure(self, fg=self.placeholder_color)
            except tk.TclError:
                pass
            self.delete(0, tk.END)
            self.insert(0, self.placeholder)

    def clear_placeholder(self):
        if self.placeholder and self.get() == self.placeholder:
            try:
                tk.Entry.configure(self, fg=self.default_fg)
            except tk.TclError:
                pass
            self.delete(0, tk.END)

    def on_key_press(self, event):
        self.clear_placeholder()

    def on_key_release(self, event):
        if not self.get():
            self.set_placeholder()

    def configure(self, cnf=None, **kwargs):
        if cnf is not None:
            if isinstance(cnf, dict):
                kwargs = {**cnf, **kwargs}
            else:
                return tk.Entry.configure(self, cnf, **kwargs)

        if 'placeholder' in kwargs:
            self.placeholder = kwargs.pop('placeholder')
            if self.get() == self.placeholder or not self.get():
                self.set_placeholder()
        if 'placeholder_color' in kwargs:
            self.placeholder_color = kwargs.pop('placeholder_color')
            if self.get() == self.placeholder:
                try:
                    tk.Entry.configure(self, fg=self.placeholder_color)
                except tk.TclError:
                    pass

        return tk.Entry.configure(self, **kwargs)

    config = configure


class ModernCombobox(ttk.Combobox):
    """现代化下拉框

    ttk 原生箭头在 clam 主题下是一个灰色方块，很“系统味”。
    这里把 downarrow 元素从布局里摘掉，用 :class:`Icon` 自绘一个
    chevron，点击即可展开列表。
    """

    _style_initialized = False

    def __init__(self, master=None, **kwargs):
        if not ModernCombobox._style_initialized:
            self._init_style()
            ModernCombobox._style_initialized = True

        defaults = {
            'style': 'Modern.TCombobox',
            'state': 'readonly',
            'font': (StyleConfig.FONT_FAMILY, 10),
        }
        defaults.update(kwargs)
        super().__init__(master, **defaults)

        self._arrow = None
        try:
            field_bg = (kwargs.get('background')
                        or StyleConfig.CARD_BACKGROUND)
            self._arrow = Icon(self, name="chevron-down", size=13,
                               color=StyleConfig.TEXT_TERTIARY,
                               bg=field_bg, thickness=1.9)
            self._arrow.place(relx=1.0, rely=0.5, x=-10, anchor='e')
            self._arrow.bind('<Button-1>', self._open_popup)
            self._arrow.bind('<Enter>', lambda e: self._arrow.set_color(
                StyleConfig.PRIMARY_COLOR))
            self._arrow.bind('<Leave>', lambda e: self._arrow.set_color(
                StyleConfig.TEXT_TERTIARY))
        except Exception as e:
            logger.debug(f"下拉框自绘箭头失败: {e}")

    def _open_popup(self, _event=None):
        try:
            self.tk.call('ttk::combobox::Post', str(self))
        except Exception:
            try:
                self.event_generate('<Button-1>')
            except Exception:
                pass

    @staticmethod
    def _init_style():
        try:
            style = ttk.Style()
            style.configure(
                'Modern.TCombobox',
                font=(StyleConfig.FONT_FAMILY, 10),
                background=StyleConfig.CARD_BACKGROUND,
                fieldbackground=StyleConfig.CARD_BACKGROUND,
                foreground=StyleConfig.TEXT_PRIMARY,
                selectbackground=StyleConfig.CARD_BACKGROUND,
                selectforeground=StyleConfig.TEXT_PRIMARY,
                arrowcolor=StyleConfig.TEXT_SECONDARY,
                bordercolor=BORDER_SOFT,
                lightcolor=BORDER_SOFT,
                darkcolor=BORDER_SOFT,
                padding=(10, 6, 26, 6),
            )
            style.map(
                'Modern.TCombobox',
                fieldbackground=[('readonly', StyleConfig.CARD_BACKGROUND),
                                 ('disabled', StyleConfig.INPUT_BACKGROUND)],
                background=[('readonly', StyleConfig.CARD_BACKGROUND),
                            ('active', StyleConfig.CARD_BACKGROUND)],
                foreground=[('readonly', StyleConfig.TEXT_PRIMARY),
                            ('disabled', StyleConfig.TEXT_TERTIARY)],
                arrowcolor=[('active', StyleConfig.PRIMARY_COLOR)],
                bordercolor=[('focus', StyleConfig.PRIMARY_COLOR),
                             ('hover', StyleConfig.PRIMARY_300)],
                lightcolor=[('focus', StyleConfig.PRIMARY_COLOR)],
                darkcolor=[('focus', StyleConfig.PRIMARY_COLOR)],
            )
            # 去掉原生箭头方块，只保留输入区（箭头由 Icon 自绘）
            style.layout('Modern.TCombobox', [
                ('Combobox.field', {
                    'children': [
                        ('Combobox.padding', {
                            'children': [('Combobox.textarea',
                                          {'sticky': 'nswe'})],
                            'expand': '1', 'sticky': 'nswe'})],
                    'sticky': 'nswe'})])
        except Exception as e:
            logger.debug(f"ModernCombobox 样式初始化失败: {e}")

    @classmethod
    def refresh_style(cls):
        """主题切换时重新配置 ttk.Style"""
        cls._init_style()
        cls._style_initialized = True


# ============================================================
# 渐变背景
# ============================================================

class GradientFrame(tk.Canvas):
    """渐变背景框架（vertical / horizontal）"""

    def __init__(self, parent, color1=None, color2=None,
                 direction="vertical", **kwargs):
        self.color1 = color1 or StyleConfig.PRIMARY_COLOR
        self.color2 = color2 or StyleConfig.SECONDARY_COLOR
        self.direction = direction
        self._cached_w = 0
        self._cached_h = 0

        canvas_kwargs = {
            'bg': self.color1,
            'bd': 0,
            'highlightthickness': 0,
        }
        canvas_kwargs.update(kwargs)
        tk.Canvas.__init__(self, parent, **canvas_kwargs)

        self.bind("<Configure>", self._on_configure)

        try:
            self._c1 = _hex_to_rgb(self.color1)
            self._c2 = _hex_to_rgb(self.color2)
        except (ValueError, IndexError):
            self._c1 = (255, 255, 255)
            self._c2 = (255, 255, 255)

    def _on_configure(self, event=None):
        w, h = self.winfo_width(), self.winfo_height()
        if abs(w - self._cached_w) < 2 and abs(h - self._cached_h) < 2:
            return
        self._draw_gradient()

    def _draw_gradient(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1:
            return
        self._cached_w, self._cached_h = w, h
        self.delete("gradient")

        vertical = (self.direction == "vertical")
        total = h if vertical else w
        MAX_BANDS = 120
        step = max(1, total // MAX_BANDS)
        denom = max(total - 1, 1)

        for i in range(0, total, step):
            ratio = i / denom
            r = int(self._c1[0] + (self._c2[0] - self._c1[0]) * ratio)
            g = int(self._c1[1] + (self._c2[1] - self._c1[1]) * ratio)
            b = int(self._c1[2] + (self._c2[2] - self._c1[2]) * ratio)
            color = f"#{r:02x}{g:02x}{b:02x}"
            end = min(i + step, total)
            if vertical:
                self.create_rectangle(0, i, w, end, fill=color,
                                      outline="", tags=("gradient",))
            else:
                self.create_rectangle(i, 0, end, h, fill=color,
                                      outline="", tags=("gradient",))

        self.tag_lower("gradient")


# ============================================================
# 卡片
# ============================================================

_TITLE_ICONS = (
    ("添加", "plus"), ("新增", "plus"), ("记录列表", "list"),
    ("记录", "list"), ("搜索", "search"), ("显示控制", "filter"),
    ("统计", "chart"), ("图表", "pie"), ("日历", "calendar"),
    ("导入", "download"), ("导出", "upload"), ("备份", "save"),
    ("设置", "settings"), ("主题", "settings"), ("颜色", "settings"),
    ("关于", "info"), ("账户", "wallet"), ("用户", "user"),
    ("管理员", "shield"), ("详情", "info"), ("总结", "trend"),
    ("支付", "money"), ("标签", "tag"), ("数据", "database"),
)


def _guess_icon(title):
    for key, icon in _TITLE_ICONS:
        if key in title:
            return icon
    return "grid"


class SectionCard(tk.Frame):
    """圆角卡片容器

    结构::

        ┌────────────────────────────────┐
        │ [icon] 标题   副标题       操作 │   ← 可选 header
        ├────────────────────────────────┤
        │  content_frame                 │
        └────────────────────────────────┘
    """

    def __init__(self, master=None, title="", subtitle="", icon=None,
                 accent=None, padding=18, bg=None, header=True,
                 radius=None, **kwargs):
        for key in ("relief", "bd", "shadow", "width", "height",
                    "highlightthickness", "highlightbackground",
                    "highlightcolor", "borderwidth"):
            kwargs.pop(key, None)
        outer_bg = kwargs.pop('outer_bg', None) or _bg_of(
            master, StyleConfig.BACKGROUND_COLOR)
        card_bg = bg or CARD
        self._card_bg = card_bg
        self._accent = accent or PRIMARY
        self._pad = padding

        super().__init__(master, bg=outer_bg, bd=0, highlightthickness=0)

        self.box = RoundedBox(
            self, radius=RADIUS_CARD if radius is None else radius,
            outer_bg=outer_bg, fill=card_bg, border=BORDER_SOFT)
        self.box.pack(fill='both', expand=True)
        self.body_card = self.box.inner

        self.title = strip_emoji(title) if title else ""
        self._head = None
        self.actions = None

        if self.title and header:
            self._head = tk.Frame(self.body_card, bg=card_bg)
            self._head.pack(fill='x')

            inner = tk.Frame(self._head, bg=card_bg)
            inner.pack(fill='x', padx=18, pady=(15, 12))

            icon_name = icon or _guess_icon(self.title)
            chip_bg = _alpha(self._accent, card_bg, 0.10)
            chip = RoundedBox(inner, radius=RADIUS_CHIP - 2, outer_bg=card_bg,
                              fill=chip_bg)
            chip.pack(side='left')
            chip.configure(width=32, height=32)
            chip.pack_propagate(False)
            Icon(chip.inner, name=icon_name, size=14, color=self._accent,
                 bg=chip_bg).place(relx=0.5, rely=0.5, anchor='center')

            text_box = tk.Frame(inner, bg=card_bg)
            text_box.pack(side='left', padx=(10, 0))
            tk.Label(text_box, text=self.title,
                     font=(FONT, 11, "bold"),
                     bg=card_bg, fg=TEXT, anchor='w'
                     ).pack(anchor='w')
            if subtitle:
                self.subtitle_label = tk.Label(
                    text_box, text=subtitle,
                    font=(FONT, 8), bg=card_bg, fg=TEXT_3, anchor='w')
                self.subtitle_label.pack(anchor='w', pady=(2, 0))

            self.actions = tk.Frame(inner, bg=card_bg)
            self.actions.pack(side='right')

            Divider(self.body_card, color=BORDER_SOFT).pack(fill='x')

        self.content_frame = tk.Frame(self.body_card, bg=card_bg)
        top_pad = 16 if self.title else padding
        self.content_frame.pack(fill='both', expand=True,
                                padx=padding, pady=(top_pad, padding))

    def set_subtitle(self, text):
        try:
            if getattr(self, 'subtitle_label', None):
                self.subtitle_label.config(text=text)
        except Exception:
            pass

    def set_border(self, color):
        self.box.set_border(color)


class CardFrame(SectionCard):
    """兼容旧 API 的卡片容器（title / accent / content_frame）"""

    def __init__(self, master=None, title="", accent=None, **kwargs):
        kwargs.setdefault('icon', None)
        super().__init__(master, title=title,
                         accent=accent or PRIMARY, **kwargs)


class SoftCard(tk.Frame):
    """柔和阴影卡片（兼容旧 API；v24 起用圆角 + 轻描边实现）"""

    def __init__(self, master=None, title="", accent=None,
                 padding=18, shadow_color=None, bg=None, **kwargs):
        outer_bg = _bg_of(master, StyleConfig.BACKGROUND_COLOR)
        for key in ('relief', 'bd', 'highlightthickness'):
            kwargs.pop(key, None)
        super().__init__(master, bg=outer_bg, bd=0, highlightthickness=0)

        bg_card = bg or CARD
        self._accent = accent
        clean_title = strip_emoji(title) if title else ""

        self.box = RoundedBox(self, radius=RADIUS_CARD, outer_bg=outer_bg,
                              fill=bg_card, border=BORDER_SOFT)
        self.box.pack(fill='both', expand=True)
        self.card = self.box.inner

        if clean_title:
            title_bar = tk.Frame(self.card, bg=bg_card)
            title_bar.pack(fill='x')
            tk.Label(title_bar, text=clean_title,
                     font=(FONT, 11, "bold"),
                     bg=bg_card, fg=TEXT, anchor='w'
                     ).pack(side='left', padx=(18, 0), pady=(14, 12))
            if accent:
                tk.Frame(title_bar, bg=accent, width=3, height=14
                         ).pack(side='left', padx=(6, 0))
            Divider(self.card, color=BORDER_SOFT).pack(fill='x')

        self.content_frame = tk.Frame(self.card, bg=bg_card)
        self.content_frame.pack(fill='both', expand=True, padx=padding,
                                pady=(14 if clean_title else padding,
                                      padding))


class IconBadge(tk.Frame):
    """圆角图标徽章（浅色底 + 图标）"""

    def __init__(self, master, icon="wallet", bg=None, fg=None,
                 size=40, radius=None, **kwargs):
        outer_bg = _bg_of(master, CARD)
        for key in ('bd', 'relief', 'highlightthickness'):
            kwargs.pop(key, None)
        super().__init__(master, bg=outer_bg, width=size, height=size,
                         **kwargs)
        self.pack_propagate(False)
        color = fg or PRIMARY
        fill = bg or _alpha(color, "#ffffff", 0.12)
        box = RoundedBox(self, radius=RADIUS_CHIP if radius is None else radius,
                         outer_bg=outer_bg, fill=fill)
        box.pack(fill='both', expand=True)
        if isinstance(icon, str) and icon and not icon.isascii():
            tk.Label(box.inner, text=icon, font=(FONT, int(size * 0.42)),
                     bg=fill, fg=color).place(relx=0.5, rely=0.5,
                                              anchor='center')
        else:
            Icon(box.inner, name=icon or "dot", size=int(size * 0.52),
                 color=color, bg=fill).place(relx=0.5, rely=0.5,
                                             anchor='center')


class CircleAvatar(tk.Canvas):
    """圆形头像：整块画布绘制圆形底 + 居首字母

    （RoundedBox 用四角覆盖实现圆角，尺寸接近正圆时会盖住中间内容，
    所以正圆头像单独用画布实现）
    """

    def __init__(self, master=None, text="?", size=28, fill=None,
                 fg=None, bg=None, font_size=None):
        base = bg or _bg_of(master, CARD)
        super().__init__(master, width=size, height=size, bg=base, bd=0,
                         highlightthickness=0, takefocus=0)
        self._size = size
        self._fill = fill or PRIMARY_SOFT
        self._fg = fg or PRIMARY
        self._text = text
        self._font_size = font_size or max(8, int(size * 0.38))
        self.redraw()

    def redraw(self):
        self.delete('all')
        s = self._size
        self.create_oval(0.5, 0.5, s - 0.5, s - 0.5,
                         fill=self._fill, outline='')
        if self._text:
            self.create_text(s / 2.0, s / 2.0, text=self._text,
                             fill=self._fg,
                             font=(FONT, self._font_size, 'bold'))

    def set_text(self, text):
        self._text = text
        self.redraw()

    def set_colors(self, fill=None, fg=None):
        if fill:
            self._fill = fill
        if fg:
            self._fg = fg
        self.redraw()


class StatCard(tk.Frame):
    """指标卡片（收入 / 支出 / 余额 …）

    版式：图标芯片 + 指标名 → 大号数值 → 说明文字，
    悬停时描边变成指标色，形成“可关注的卡片”。
    """

    def __init__(self, master, title="", value="—", icon="money",
                 color=None, hint="", bg=None, **kwargs):
        outer_bg = _bg_of(master, StyleConfig.BACKGROUND_COLOR)
        for key in ('bd', 'relief', 'highlightthickness'):
            kwargs.pop(key, None)
        super().__init__(master, bg=outer_bg, bd=0, highlightthickness=0)

        accent = color or PRIMARY
        card_bg = bg or CARD
        self.accent = accent

        self.box = RoundedBox(self, radius=RADIUS_CARD, outer_bg=outer_bg,
                              fill=card_bg, border=BORDER_SOFT)
        self.box.pack(fill='both', expand=True)
        self.card = self.box.inner

        inner = tk.Frame(self.card, bg=card_bg)
        inner.pack(fill='both', expand=True, padx=15, pady=13)

        top = tk.Frame(inner, bg=card_bg)
        top.pack(fill='x')

        chip_bg = _alpha(accent, card_bg, 0.12)
        chip = RoundedBox(top, radius=RADIUS_CHIP - 2, outer_bg=card_bg,
                          fill=chip_bg)
        chip.pack(side='left')
        chip.configure(width=32, height=32)
        chip.pack_propagate(False)
        Icon(chip.inner, name=icon, size=14, color=accent,
             bg=chip_bg).place(relx=0.5, rely=0.5, anchor='center')

        tk.Label(top, text=strip_emoji(title), font=(FONT, 9),
                 bg=card_bg, fg=TEXT_2, anchor='w'
                 ).pack(side='left', padx=(9, 0))

        self.value_label = tk.Label(
            inner, text=value, font=(FONT, 17, "bold"),
            bg=card_bg, fg=TEXT, anchor='w')
        self.value_label.pack(fill='x', pady=(9, 0))

        self.hint_label = tk.Label(
            inner, text=hint, font=(FONT, 8),
            bg=card_bg, fg=TEXT_3, anchor='w')
        if hint:
            self.hint_label.pack(fill='x', pady=(1, 0))

        for w in self._all_children(self):
            w.bind("<Enter>", self._on_enter, add="+")
            w.bind("<Leave>", self._on_leave, add="+")

    @staticmethod
    def _all_children(widget):
        yield widget
        for child in widget.winfo_children():
            yield from StatCard._all_children(child)

    def _on_enter(self, _e=None):
        self.box.set_border(_mix(self.accent, "#ffffff", 0.55))

    def _on_leave(self, _e=None):
        self.box.set_border(BORDER_SOFT)

    def set_value(self, text):
        try:
            self.value_label.config(text=text)
        except Exception:
            pass

    def set_hint(self, text):
        try:
            self.hint_label.config(text=text)
            if text and not self.hint_label.winfo_ismapped():
                self.hint_label.pack(fill='x', pady=(1, 0))
        except Exception:
            pass


# ============================================================
# 页面容器
# ============================================================

class PageHost(tk.Frame):
    """页面容器：兼容 ttk.Notebook 的常用接口

    页面以自身为父容器创建，通过 add() 注册、select() 切换。
    同一时间只显示一个页面。
    """

    def __init__(self, master=None, bg=None, **kwargs):
        super().__init__(master, bg=bg or StyleConfig.BACKGROUND_COLOR,
                         bd=0, highlightthickness=0, **kwargs)
        self._pages = []
        self._ids = []
        self._current = None
        self._listeners = []
        self._add_listeners = []

    # ---------- 注册 / 切换 ----------

    def add(self, page, text="", **kwargs):
        page_id = f"page{len(self._pages)}"
        self._pages.append(page)
        self._ids.append(page_id)
        page._nav_text = strip_emoji(text)
        page._nav_icon = kwargs.get('icon')
        if self._current is None:
            self.select(page_id)
        for cb in self._add_listeners:
            try:
                cb(len(self._pages) - 1)
            except Exception as e:
                logger.debug(f"页面注册回调失败: {e}")
        return page_id

    def tabs(self):
        return list(self._ids)

    def index(self, target):
        try:
            if isinstance(target, int):
                return target
            if target in self._ids:
                return self._ids.index(target)
            if isinstance(target, str) and target.startswith(".!frame"):
                for i, page in enumerate(self._pages):
                    if str(page) == target:
                        return i
        except Exception:
            pass
        return None

    def select(self, target, notify=True):
        idx = self.index(target)
        if idx is None or idx < 0 or idx >= len(self._pages):
            return
        if self._current == idx:
            return
        for page in self._pages:
            try:
                page.pack_forget()
            except Exception:
                pass
        self._current = idx
        try:
            self._pages[idx].pack(fill='both', expand=True)
        except Exception as e:
            logger.debug(f"切换页面失败: {e}")
        if notify:
            for cb in self._listeners:
                try:
                    cb(idx)
                except Exception as e:
                    logger.debug(f"页面切换回调失败: {e}")

    def current_page(self):
        if self._current is None:
            return None
        return self._pages[self._current]

    def current_index(self):
        return self._current

    def on_change(self, callback):
        self._listeners.append(callback)

    def on_add(self, callback):
        self._add_listeners.append(callback)

    def page_meta(self, idx):
        try:
            page = self._pages[idx]
            return (getattr(page, '_nav_text', ''),
                    getattr(page, '_nav_icon', None))
        except Exception:
            return ("", None)

    # ---------- 兼容 Notebook 的空接口 ----------

    def enable_traversal(self, *args, **kwargs):
        return None

    def forget(self, target):
        idx = self.index(target)
        if idx is None:
            return
        try:
            self._pages[idx].pack_forget()
        except Exception:
            pass


class SegmentedTabs(PageHost):
    """分段控件（二级页签）

    浅灰轨道 + 白色药丸选中态，替代 ttk.Notebook 的方角页签。
    """

    def __init__(self, master=None, bg=None, on_change=None, **kwargs):
        base_bg = bg or StyleConfig.BACKGROUND_COLOR
        super().__init__(master, bg=base_bg, **kwargs)
        self._bar = tk.Frame(self, bg=base_bg)
        self._bar.pack(fill='x', pady=(0, 12))

        self._track = RoundedBox(self._bar, radius=RADIUS_CONTROL,
                                 outer_bg=base_bg,
                                 fill=_mix(base_bg, TEXT_3, 0.08))
        self._track.pack(side='left')
        self._buttons = []
        self._on_change = on_change
        self._track_bg = _mix(base_bg, TEXT_3, 0.08)
        self._pill_bg = base_bg

    def add(self, page, text="", **kwargs):
        page_id = super().add(page, text=text, **kwargs)
        label = strip_emoji(text)
        box = RoundedBox(self._track.inner, radius=RADIUS_CONTROL - 2,
                         outer_bg=self._track_bg, fill=self._track_bg)
        box.pack(side='left', padx=3, pady=3)
        btn = tk.Label(box.inner, text=label, font=(FONT, 9),
                       bg=self._track_bg, fg=TEXT_2, padx=11, pady=5,
                       cursor='hand2')
        btn.pack()
        for w in (box, box.inner, btn):
            w.bind("<Button-1>", lambda e, pid=page_id: self.select(pid))
        self._buttons.append((page_id, box, btn))
        if self._current == len(self._pages) - 1:
            self._refresh_buttons()
        return page_id

    def select(self, target, notify=True):
        idx = self.index(target)
        super().select(target, notify=notify)
        self._refresh_buttons()
        if notify and callable(self._on_change):
            try:
                self._on_change(idx)
            except Exception as e:
                logger.debug(f"分段标签回调失败: {e}")

    def _refresh_buttons(self):
        for page_id, box, btn in self._buttons:
            active = (self.index(page_id) == self._current)
            fill = self._pill_bg if active else self._track_bg
            box.set_fill(fill)
            box.set_border(BORDER_SOFT if active else None)
            _safe_config(btn, bg=fill,
                         fg=PRIMARY if active else TEXT_2,
                         font=(FONT, 9, "bold") if active else (FONT, 9))


class NavRail(tk.Frame):
    """左侧导航栏

    items: [(key, label, icon_name)]，key 为 '---' 时渲染分组分隔线。
    """

    def __init__(self, master=None, width=208, on_select=None, bg=None,
                 **kwargs):
        rail_bg = bg or CARD
        super().__init__(master, bg=rail_bg, width=width, **kwargs)
        self.pack_propagate(False)
        self._bg = rail_bg
        self._on_select = on_select
        self._items = {}
        self._order = []
        self._current = None
        self._footer = tk.Frame(self, bg=rail_bg)
        self._footer.pack(side='bottom', fill='x', pady=(0, 16))

    def build(self, items):
        for child in self.winfo_children():
            if child is not self._footer:
                child.destroy()
        self._items.clear()
        self._order.clear()

        tk.Label(self, text="导 航", font=(FONT, 8),
                 bg=self._bg, fg=TEXT_3, anchor='w'
                 ).pack(fill='x', padx=22, pady=(4, 10))

        for key, label, icon in items:
            if key == '---':
                Divider(self, color=BORDER_SOFT).pack(fill='x', padx=18,
                                                      pady=10)
                continue
            row = self._make_item(key, label, icon)
            self._items[key] = row
            self._order.append(key)

    def _make_item(self, key, label, icon):
        box = RoundedBox(self, radius=RADIUS_CONTROL, outer_bg=self._bg,
                         fill=self._bg)
        box.pack(fill='x', padx=10, pady=1)

        inner = tk.Frame(box.inner, bg=self._bg)
        inner.pack(fill='both', expand=True, padx=(10, 8), pady=8)

        icon_w = Icon(inner, name=icon or "dot", size=17, bg=self._bg,
                      color=TEXT_2)
        icon_w.pack(side='left')

        text_w = tk.Label(inner, text=label, font=(FONT, 10),
                          bg=self._bg, fg=TEXT_2, anchor='w')
        text_w.pack(side='left', fill='x', expand=True, padx=(10, 0))

        box.widgets = (box, inner, icon_w, text_w)
        box.key = key

        def enter(_e=None, b=box, k=key):
            if self._current == k:
                return
            fill = _mix(self._bg, TEXT_3, 0.07)
            b.set_fill(fill)
            _safe_config(b.widgets[1], bg=fill)
            b.widgets[2].set_bg(fill)
            _safe_config(b.widgets[3], bg=fill)

        def leave(_e=None, b=box, k=key):
            if self._current == k:
                return
            b.set_fill(self._bg)
            _safe_config(b.widgets[1], bg=self._bg)
            b.widgets[2].set_bg(self._bg)
            _safe_config(b.widgets[3], bg=self._bg)

        def click(_e=None, k=key):
            if callable(self._on_select):
                self._on_select(k)

        for w in (box, inner, icon_w, text_w):
            w.bind("<Enter>", enter, add="+")
            w.bind("<Leave>", leave, add="+")
            w.bind("<Button-1>", click, add="+")
        return box

    def select(self, key):
        self._current = key
        for k, row in self._items.items():
            active = (k == key)
            fill = PRIMARY_SOFT if active else self._bg
            row.set_fill(fill)
            _safe_config(row.widgets[1], bg=fill)
            row.widgets[2].set_bg(fill)
            row.widgets[2].set_color(PRIMARY if active else TEXT_2)
            _safe_config(row.widgets[3], bg=fill,
                         fg=PRIMARY if active else TEXT_2,
                         font=(FONT, 10, "bold") if active else (FONT, 10))

    def set_bg(self, color):
        """主题切换后整体换底色"""
        self._bg = color
        _safe_config(self, bg=color)
        _safe_config(self._footer, bg=color)
        for child in self.winfo_children():
            if isinstance(child, tk.Label):
                _safe_config(child, bg=color)
        for key, row in self._items.items():
            fill = PRIMARY_SOFT if key == self._current else color
            row.set_outer_bg(color)
            row.set_fill(fill)
            _safe_config(row.widgets[1], bg=fill)
            row.widgets[2].set_bg(fill)
            _safe_config(row.widgets[3], bg=fill)


class ScrollFrame(tk.Frame):
    """垂直滚动容器（内容放在 .inner 中）"""

    def __init__(self, master=None, bg=None, **kwargs):
        base_bg = bg or StyleConfig.BACKGROUND_COLOR
        super().__init__(master, bg=base_bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=base_bg, bd=0,
                                highlightthickness=0)
        self.vbar = ttk.Scrollbar(self, orient='vertical',
                                  command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.vbar.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)

        self.inner = tk.Frame(self.canvas, bg=base_bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner,
                                              anchor='nw')

        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", self._on_canvas)
        self.bind("<Enter>", self._bind_wheel)
        self.bind("<Leave>", self._unbind_wheel)

    def _on_inner(self, _e=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self._sync_bar()

    def _on_canvas(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)
        self._sync_bar()

    def _sync_bar(self):
        """内容超出时才显示滚动条，避免空白页面右侧挂一条灰条"""
        try:
            need = (self.inner.winfo_reqheight()
                    > self.canvas.winfo_height() + 1)
            mapped = bool(self.vbar.winfo_ismapped())
            if need and not mapped:
                self.vbar.pack(side='right', fill='y')
            elif not need and mapped:
                self.vbar.pack_forget()
        except Exception:
            pass

    def _bind_wheel(self, _e=None):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _e=None):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, event):
        try:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")
        except Exception:
            pass

    def scroll_to_top(self):
        try:
            self.canvas.yview_moveto(0)
        except Exception:
            pass


class EmptyState(tk.Frame):
    """空状态占位：浅色圆底图标 + 标题 + 说明"""

    def __init__(self, master, title="暂无数据", hint="",
                 icon="info", bg=None, **kwargs):
        base_bg = bg or CARD
        super().__init__(master, bg=base_bg, **kwargs)
        circle = RoundedBox(self, radius=26, outer_bg=base_bg,
                            fill=_mix(base_bg, TEXT_3, 0.06))
        circle.pack(pady=(24, 12))
        circle.configure(width=52, height=52)
        circle.pack_propagate(False)
        Icon(circle.inner, name=icon, size=24,
             color=StyleConfig.TEXT_TERTIARY,
             bg=_mix(base_bg, TEXT_3, 0.06)).place(relx=0.5, rely=0.5,
                                                  anchor='center')
        tk.Label(self, text=title, font=(FONT, 10, "bold"),
                 bg=base_bg, fg=TEXT_2).pack()
        if hint:
            tk.Label(self, text=hint, font=(FONT, 9),
                     bg=base_bg, fg=TEXT_3).pack(pady=(4, 0))


class _RoundedBar(tk.Canvas):
    """圆角进度条（Canvas 绘制，随宽度自适应）"""

    def __init__(self, master, bg, track, fill, height=8, radius=4):
        super().__init__(master, height=height, bg=bg, bd=0,
                         highlightthickness=0)
        self._track = track
        self._fill = fill
        self._ratio = 0.0
        self._h = height
        self._r = radius
        self.bind('<Configure>', lambda e: self._redraw())

    def set_ratio(self, ratio):
        self._ratio = max(0.0, min(1.0, ratio))
        self._redraw()

    def _redraw(self):
        try:
            w = self.winfo_width()
            if w <= 1:
                return
        except tk.TclError:
            return
        self.delete('all')
        from ui_theme import round_rect
        h = self._h
        round_rect(self, 0, 0, w, h, h / 2, fill=self._track, outline='')
        fw = int(w * self._ratio)
        if fw >= h:
            round_rect(self, 0, 0, fw, h, h / 2, fill=self._fill, outline='')
        elif fw > 0:
            self.create_oval(0, 0, h, h, fill=self._fill, outline='')


class BarList(tk.Frame):
    """占比条形列表

    set_items([(label, value_text, ratio, color), ...])
    """

    def __init__(self, master, bg=None, row_height=46,
                 label_width=120, **kwargs):
        base_bg = bg or CARD
        super().__init__(master, bg=base_bg, **kwargs)
        self._bg = base_bg
        self.row_height = row_height
        self.label_width = label_width
        self._rows = []
        self._empty = None

    def set_items(self, items):
        for child in self.winfo_children():
            child.destroy()
        self._rows = []

        if not items:
            self._empty = EmptyState(self, "暂无统计数据",
                                     "记录数据后即可看到分类占比", "chart",
                                     bg=self._bg)
            self._empty.pack(fill='both', expand=True)
            return

        max_ratio = max([abs(float(i[2])) for i in items] + [1e-9])
        # 传入的 ratio 已经是 0–1 的占比，只有当某项超过 1 才按最大值归一
        scale = 1.0 if max_ratio <= 1.0 else max_ratio
        for label, value_text, ratio, color in items:
            row = tk.Frame(self, bg=self._bg)
            row.pack(fill='x', pady=(0, 2))

            head = tk.Frame(row, bg=self._bg)
            head.pack(fill='x')
            tk.Label(head, text=label, font=(FONT, 10),
                     bg=self._bg, fg=TEXT, anchor='w'
                     ).pack(side='left')
            tk.Label(head, text=value_text, font=(FONT, 10),
                     bg=self._bg, fg=TEXT_2, anchor='e'
                     ).pack(side='right')

            track = _RoundedBar(row, self._bg,
                                _mix(self._bg, TEXT_3, 0.12),
                                color or PRIMARY, height=8)
            track.pack(fill='x', pady=(7, 10))
            track.set_ratio(abs(float(ratio)) / scale)
            self._rows.append((track, ratio))


# ============================================================
# 日期范围选择器
# ============================================================

class DateRangeSelector(ModernFrame):
    """通用日期范围选择器组件"""

    def __init__(self, master=None, label="日期范围:",
                 default_days=30, **kwargs):
        defaults = {'bg': StyleConfig.CARD_BACKGROUND}
        defaults.update(kwargs)
        super().__init__(master, **defaults)
        self.default_days = default_days
        self._create_widgets(strip_emoji(label))

    def _create_widgets(self, label):
        bg = self.cget('bg')

        self.label = tk.Label(self, text=label,
                              font=(FONT, 9),
                              bg=bg, fg=TEXT_2)
        if label:
            self.label.pack(side=tk.LEFT, padx=(0, 8))

        date_subframe = ModernFrame(self, bg=bg)
        date_subframe.pack(side=tk.LEFT, fill='x', expand=True)

        self.start_date = ModernEntry(date_subframe, width=12, bg=bg)
        self.start_date.pack(side=tk.LEFT, ipady=4)
        default_start = (dt.now() - datetime.timedelta(days=self.default_days)
                         ).strftime(StyleConfig.DATE_FORMAT)
        self.start_date.insert(0, default_start)

        self.separator_label = tk.Label(
            date_subframe, text="至", font=(FONT, 9),
            bg=bg, fg=TEXT_3)
        self.separator_label.pack(side=tk.LEFT, padx=6)

        self.end_date = ModernEntry(date_subframe, width=12, bg=bg)
        self.end_date.pack(side=tk.LEFT, ipady=4)
        self.end_date.insert(0, dt.now().strftime(StyleConfig.DATE_FORMAT))

    def get_start_date(self):
        return self.start_date.get().strip()

    def get_end_date(self):
        return self.end_date.get().strip()

    def get_date_range(self):
        return (self.get_start_date(), self.get_end_date())

    def validate_date_range(self):
        start_date = self.get_start_date()
        end_date = self.get_end_date()

        if not start_date and not end_date:
            return True, None
        try:
            start_obj = (dt.strptime(start_date, StyleConfig.DATE_FORMAT)
                         if start_date else None)
            end_obj = (dt.strptime(end_date, StyleConfig.DATE_FORMAT)
                       if end_date else None)
            if start_obj and end_obj and start_obj > end_obj:
                return False, "开始日期不能晚于结束日期"
            return True, None
        except ValueError:
            return False, f"日期格式不正确，请使用 {StyleConfig.DATE_FORMAT} 格式"

    def reset(self, days=None):
        days = days if days is not None else self.default_days
        self.start_date.delete(0, tk.END)
        default_start = (dt.now() - datetime.timedelta(days=days)
                         ).strftime(StyleConfig.DATE_FORMAT)
        self.start_date.insert(0, default_start)

        self.end_date.delete(0, tk.END)
        self.end_date.insert(0, dt.now().strftime(StyleConfig.DATE_FORMAT))

    def set_date_range(self, start_date, end_date):
        self.start_date.delete(0, tk.END)
        self.start_date.insert(0, start_date)
        self.end_date.delete(0, tk.END)
        self.end_date.insert(0, end_date)


# ============================================================
# 登录页组件工厂
# ============================================================

class UIFactory:
    """UI 组件工厂（用于登录 / 注册页）"""

    @staticmethod
    def create_gradient_background(parent, color1="#818cf8", color2="#8b5cf6",
                                   width=500, height=500,
                                   direction="vertical"):
        return GradientFrame(parent, color1=color1, color2=color2,
                             width=width, height=height,
                             direction=direction)

    @staticmethod
    def create_main_container(parent, width=420, height=520, bg="white"):
        container = CardFrame(parent, bg=bg)
        container.place(relx=0.5, rely=0.5, anchor='center',
                        width=width, height=height)
        return container

    @staticmethod
    def create_header(parent, icon_text, title_text, subtitle_text, bg="white"):
        header_frame = ModernFrame(parent, bg=bg)
        header_frame.pack(fill='x', pady=(30, 18))

        icon_label = tk.Label(header_frame, text=icon_text,
                              font=(FONT, 30), bg=bg,
                              fg=StyleConfig.PRIMARY_COLOR)
        icon_label.pack(pady=(0, 10))

        title_label = tk.Label(header_frame, text=title_text,
                               font=(FONT, 19, "bold"),
                               bg=bg, fg=StyleConfig.TEXT_PRIMARY)
        title_label.pack(pady=(0, 6))

        subtitle_label = tk.Label(header_frame, text=subtitle_text,
                                  font=(FONT, 9), bg=bg,
                                  fg=StyleConfig.TEXT_SECONDARY)
        subtitle_label.pack()
        return header_frame

    @staticmethod
    def create_input_container(parent, bg="white"):
        input_container = ModernFrame(parent, bg=bg)
        input_container.pack(fill='x', padx=40, pady=16)
        return input_container

    @staticmethod
    def create_text_input(frame, icon_text, placeholder, width=25,
                          show="", variable=None, on_focus_in=None,
                          on_focus_out=None, on_return=None,
                          is_password=False):
        input_frame = ModernFrame(frame, bg=_bg_of(frame, CARD))
        input_frame.pack(fill='x', pady=9)
        surface = _bg_of(input_frame, CARD)

        icon_frame = RoundedBox(input_frame, radius=RADIUS_CHIP,
                                outer_bg=surface,
                                fill=_alpha(PRIMARY, surface, 0.12))
        icon_frame.pack(side=tk.LEFT, padx=(0, 10))
        icon_frame.configure(width=38, height=38)
        icon_frame.pack_propagate(False)

        tk.Label(icon_frame.inner, text=icon_text, font=(FONT, 13),
                 bg=icon_frame.fill, fg=StyleConfig.PRIMARY_COLOR
                 ).place(relx=0.5, rely=0.5, anchor='center')

        if is_password:
            password_input_frame = ModernFrame(input_frame, bg=surface)
            password_input_frame.pack(side=tk.LEFT, fill='x', expand=True)
            entry = ModernEntry(password_input_frame, width=width,
                                bg=surface, font=(FONT, 11), show=show)
            entry.pack(side=tk.LEFT, fill='x', expand=True, ipady=4,
                       padx=(2, 4))
            visibility_button = tk.Label(
                password_input_frame, text="显示",
                bg=surface, fg=StyleConfig.PRIMARY_COLOR,
                font=(FONT, 9), cursor='hand2')
            visibility_button.pack(side=tk.RIGHT, padx=(4, 2))
            return input_frame, entry, visibility_button

        entry = ModernEntry(input_frame, width=width, bg=surface,
                            font=(FONT, 11))
        entry.pack(side=tk.LEFT, fill='x', expand=True, ipady=4, padx=(2, 4))

        if placeholder:
            entry.config(placeholder=placeholder,
                         placeholder_color=StyleConfig.TEXT_TERTIARY)
            entry.set_placeholder()
        if on_focus_in:
            entry.bind('<FocusIn>', on_focus_in)
        if on_focus_out:
            entry.bind('<FocusOut>', on_focus_out)
        if on_return:
            entry.bind('<Return>', on_return)

        return input_frame, entry

    @staticmethod
    def create_button_container(parent, bg="white", height=92):
        container = ModernFrame(parent, bg=bg, height=height)
        container.pack(fill='x', padx=30, pady=(4, 6))
        container.pack_propagate(False)

        button_frame = ModernFrame(container, bg=bg)
        button_frame.place(relx=0.5, rely=0.5, anchor='center',
                           width=320, height=52)
        return container, button_frame

    @staticmethod
    def create_action_button(frame, text, command, bg, fg, width=150,
                             height=45, font=None):
        return ModernButton(frame, text=text, command=command, bg=bg, fg=fg,
                            width=width, height=height,
                            font=font or (FONT, 11, "bold"))

    @staticmethod
    def create_bottom_info(parent, version=None,
                           info="轻松管理您的个人财务", bg="white"):
        if version is None:
            try:
                from config import APP_VERSION as version
            except ImportError:
                version = "24.0.0"

        bottom_frame = ModernFrame(parent, bg=bg)
        bottom_frame.pack(side=tk.BOTTOM, fill='x', pady=10)

        tk.Label(bottom_frame, text=f"版本 {version}",
                 font=(FONT, 8), bg=bg,
                 fg=StyleConfig.TEXT_TERTIARY).pack(pady=(0, 4))

        tk.Label(bottom_frame, text=info,
                 font=(FONT, 9), bg=bg,
                 fg=StyleConfig.TEXT_SECONDARY).pack()
        return bottom_frame
