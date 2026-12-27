# -*- coding: utf-8 -*-
"""统一设计令牌与 ttk 主题（v24）

职责
----
1. 设计令牌：把颜色、圆角、间距、字号收拢到一处（:data:`TOKENS`），
   任何界面代码只从这里取值，避免满项目散落魔法数字。
2. ttk 样式：Treeview / Scrollbar / Notebook / Entry / Combobox 统一外观，
   登录页与主界面共用，主题切换后只需重新调用 :func:`apply`。
3. 绘图工具：:func:`round_rect` 生成圆角路径，供 Canvas 组件复用。

对外主要接口
------------
- :func:`apply`              应用 / 刷新全局 ttk 样式（幂等）
- :func:`configure_treeview` 单独配置某个 Treeview 风格
- :func:`round_rect`         Canvas 圆角矩形
- :func:`mix` / :func:`on_primary` / :func:`soft`  颜色工具
- :data:`TOKENS`             设计令牌快照
"""

import logging
from tkinter import ttk

from config import StyleConfig

logger = logging.getLogger(__name__)


# ============================================================
# 颜色工具
# ============================================================

def _color(name, default):
    """从 StyleConfig.COLORS 取色，缺失时回退默认值"""
    try:
        return StyleConfig.COLORS.get(name, default)
    except Exception:
        return default


def _hex_to_rgb(color):
    h = str(color).lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def mix(color1, color2, ratio=0.5):
    """按比例混合两个十六进制颜色（ratio 为 color1 的占比）"""
    try:
        c1, c2 = _hex_to_rgb(color1), _hex_to_rgb(color2)
        return _rgb_to_hex(tuple(
            c1[i] * ratio + c2[i] * (1 - ratio) for i in range(3)))
    except Exception:
        return color1


def on_primary(color, amount=0.14):
    """在 primary 背景上做“半透明”效果：向黑色 / 白色微调"""
    primary = _color('primary', '#4f46e5')
    if amount >= 0:
        return mix(primary, '#000000', 1 - amount)
    return mix(primary, '#ffffff', 1 + amount)


def soft(color, amount=0.9):
    """把强调色淡化成浅底色（用于图标底、标签底）"""
    return mix(color, '#ffffff', 1 - amount)


# ============================================================
# 设计令牌
# ============================================================

def _build_tokens():
    """生成设计令牌快照（每次调用都重新取值，跟随主题配置）"""
    return {
        # 颜色
        "bg": StyleConfig.BACKGROUND_COLOR,
        "surface": StyleConfig.CARD_BACKGROUND,
        "surface_muted": getattr(StyleConfig, "SURFACE_MUTED",
                                 _color('light', '#f8fafc')),
        "border": getattr(StyleConfig, "BORDER_SOFT",
                          _color('border', '#e2e8f0')),
        "border_strong": _color('border', '#cbd5e1'),
        "text": StyleConfig.TEXT_PRIMARY,
        "text_2": StyleConfig.TEXT_SECONDARY,
        "text_3": StyleConfig.TEXT_TERTIARY,
        "primary": StyleConfig.PRIMARY_COLOR,
        "primary_dark": StyleConfig.PRIMARY_DARK,
        "primary_soft": StyleConfig.PRIMARY_50,
        # 圆角
        "radius_card": getattr(StyleConfig, "RADIUS_CARD", 14),
        "radius_control": getattr(StyleConfig, "RADIUS_CONTROL", 10),
        "radius_chip": getattr(StyleConfig, "RADIUS_CHIP", 9),
        "radius_pill": 999,
        # 间距
        "space_xs": StyleConfig.SPACE_XS,
        "space_sm": StyleConfig.SPACE_SM,
        "space_md": StyleConfig.SPACE_MD,
        "space_lg": StyleConfig.SPACE_LG,
        "space_xl": StyleConfig.SPACE_XL,
        # 字体
        "font": StyleConfig.FONT_FAMILY,
    }


TOKENS = _build_tokens()


def tokens():
    """取最新令牌（主题切换后调用可拿到新值）"""
    global TOKENS
    TOKENS = _build_tokens()
    return TOKENS


def round_rect(canvas, x1, y1, x2, y2, radius=10, **kwargs):
    """在 Canvas 上画圆角矩形（返回 item id 列表）

    Tk 没有原生圆角，这里用「两条直线 + 四个扇形」拼出平滑圆角。
    kwargs 透传给 create_arc / create_line（fill / outline / width / tags）。
    """
    r = max(0, min(int(radius), int((x2 - x1) / 2), int((y2 - y1) / 2)))
    fill = kwargs.get("fill", "")
    outline = kwargs.get("outline", "")
    width = kwargs.get("width", 1)
    tags = kwargs.get("tags", ())

    if r <= 1:
        return [canvas.create_rectangle(x1, y1, x2, y2, **kwargs)]

    base = {"fill": fill, "outline": "", "tags": tags}
    ids = []
    # 中间两块矩形（避免圆角处露出底色）
    ids.append(canvas.create_rectangle(x1 + r, y1, x2 - r, y2,
                                       **base))
    ids.append(canvas.create_rectangle(x1, y1 + r, x2, y2 - r,
                                       **base))
    # 四个扇形
    arcs = (
        (x1, y1, x1 + 2 * r, y1 + 2 * r, 90),
        (x2 - 2 * r, y1, x2, y1 + 2 * r, 0),
        (x1, y2 - 2 * r, x1 + 2 * r, y2, 180),
        (x2 - 2 * r, y2 - 2 * r, x2, y2, 270),
    )
    for x0, y0, x3, y3, start in arcs:
        ids.append(canvas.create_arc(x0, y0, x3, y3, start=start, extent=90,
                                     style="pieslice", **base))
    if outline:
        line_ids = [
            canvas.create_line(x1 + r, y1, x2 - r, y1, fill=outline,
                               width=width, tags=tags),
            canvas.create_line(x2, y1 + r, x2, y2 - r, fill=outline,
                               width=width, tags=tags),
            canvas.create_line(x1 + r, y2, x2 - r, y2, fill=outline,
                               width=width, tags=tags),
            canvas.create_line(x1, y1 + r, x1, y2 - r, fill=outline,
                               width=width, tags=tags),
        ]
        for x0, y0, x3, y3, start in arcs:
            line_ids.append(canvas.create_arc(
                x0, y0, x3, y3, start=start, extent=90, style="arc",
                outline=outline, width=width, tags=tags))
        ids.extend(line_ids)
    return ids


# ============================================================
# 字体
# ============================================================

# StyleConfig.FONTS 里存的是字体族名，字号要单独给，否则会拼出
# ("微软雅黑", "微软雅黑") 这种非法字体规格，ttk 直接不渲染文字。
_FONT_SIZES = {
    'body': 10,
    'small': 9,
    'title': 12,
    'large': 12,
}


def _font(name, default=("微软雅黑", 10), weight=None):
    try:
        family = StyleConfig.FONT_FAMILY
        size = _FONT_SIZES.get(name, 10)
        return (family, size, weight) if weight else (family, size)
    except Exception:
        return default


# ============================================================
# 表格
# ============================================================

def configure_treeview(style, name="Treeview", header_bg=None,
                       header_fg=None, row_height=40):
    """配置表格样式：浅色表头 + 无边框 + 宽松行高"""
    card = _color('white', '#ffffff')
    text = _color('dark', '#1e293b')
    text_secondary = _color('text_secondary', '#475569')
    primary_50 = _color('primary_50', '#eef2ff')
    primary_dark = _color('primary_dark', '#3730a3')

    header_bg = header_bg or _color('light', '#f8fafc')
    header_fg = header_fg or text_secondary

    style.configure(
        name,
        background=card,
        fieldbackground=card,
        foreground=text,
        rowheight=row_height,
        font=_font('body'),
        borderwidth=0,
        relief='flat',
    )
    style.map(
        name,
        background=[('selected', primary_50)],
        foreground=[('selected', primary_dark)],
    )

    heading = f"{name}.Heading"
    style.configure(
        heading,
        background=header_bg,
        foreground=header_fg,
        relief='flat',
        borderwidth=0,
        font=(StyleConfig.FONT_FAMILY, 9, 'bold'),
        padding=(14, 11),
    )
    style.map(
        heading,
        background=[('active', primary_50)],
        foreground=[('active', primary_dark)],
    )

    # 去掉 Treeview 自带的边框，视觉上更接近“卡片里的表格”
    try:
        style.layout(name, [('Treeview.treearea', {'sticky': 'nswe'})])
    except Exception as e:
        logger.debug(f"Treeview 布局设置失败: {e}")


# ============================================================
# 滚动条 / 标签页 / 输入框 / 进度条
# ============================================================

def _configure_scrollbar(style):
    bg = _color('light', '#f8fafc')
    thumb = _color('border', '#cbd5e1')
    thumb_hover = _color('text_tertiary', '#94a3b8')
    primary = _color('primary', '#4f46e5')

    for orient, element in (("Vertical", "Vertical.Scrollbar"),
                            ("Horizontal", "Horizontal.Scrollbar")):
        name = f"{orient}.TScrollbar"
        style.configure(
            name,
            gripcount=0,
            background=thumb,
            darkcolor=thumb,
            lightcolor=thumb,
            troughcolor=bg,
            bordercolor=bg,
            arrowcolor=thumb,
            relief='flat',
            borderwidth=0,
            width=9,
        )
        style.map(
            name,
            background=[('pressed', primary), ('active', thumb_hover)],
            darkcolor=[('pressed', primary), ('active', thumb_hover)],
            lightcolor=[('pressed', primary), ('active', thumb_hover)],
            arrowcolor=[('pressed', 'white'), ('active', 'white')],
        )
        # 去掉上下箭头，只保留细滑块
        try:
            style.layout(name, [
                (f'{element}.trough', {
                    'children': [(f'{element}.thumb',
                                  {'expand': '1', 'sticky': 'nswe'})],
                    'sticky': 'ns' if orient == "Vertical" else "ew"
                })
            ])
        except Exception as e:
            logger.debug(f"滚动条布局设置失败: {e}")


def _configure_notebook(style):
    """标签页样式

    - TNotebook      : 主内容区（多数场景已被左侧导航替代）
    - Inner.TNotebook: 二级分段标签（选中项实底主色）
    """
    bg = _color('light', '#f8fafc')
    card = _color('white', '#ffffff')
    primary = _color('primary', '#4f46e5')
    text = _color('dark', '#1e293b')
    text_secondary = _color('text_secondary', '#475569')
    hover = _color('light_hover', '#f1f5f9')

    style.configure("TNotebook",
                    background=bg,
                    borderwidth=0,
                    tabmargins=[0, 6, 0, 0])
    style.configure("TNotebook.Tab",
                    background=bg,
                    foreground=text_secondary,
                    font=(StyleConfig.FONT_FAMILY, 10),
                    padding=[18, 9],
                    borderwidth=0)
    style.map("TNotebook.Tab",
              background=[("selected", card), ("active", hover)],
              foreground=[("selected", primary), ("active", text)],
              font=[("selected", (StyleConfig.FONT_FAMILY, 10, "bold"))])

    # 内层标签页：胶囊式分段控件，选中项主色实底白字
    style.configure("Inner.TNotebook",
                    background=bg,
                    borderwidth=0,
                    tabmargins=[0, 4, 0, 8])
    style.configure("Inner.TNotebook.Tab",
                    background=_color('light_hover', '#eef1f7'),
                    foreground=text_secondary,
                    font=(StyleConfig.FONT_FAMILY, 9),
                    padding=[16, 8],
                    borderwidth=0,
                    lightcolor=_color('light_hover', '#eef1f7'),
                    darkcolor=_color('light_hover', '#eef1f7'),
                    bordercolor=bg)
    style.map("Inner.TNotebook.Tab",
              background=[("selected", primary),
                          ("active", _color('primary_50', '#eef2ff'))],
              foreground=[("selected", "white"), ("active", text)],
              font=[("selected", (StyleConfig.FONT_FAMILY, 9, "bold"))])


def _configure_inputs(style):
    card = _color('white', '#ffffff')
    border = _color('border', '#cbd5e1')
    text = _color('dark', '#1e293b')
    primary = _color('primary', '#4f46e5')
    input_bg = _color('light_hover', '#f1f5f9')
    placeholder = _color('text_tertiary', '#94a3b8')

    try:
        style.configure("TEntry",
                        fieldbackground=card,
                        foreground=text,
                        bordercolor=border,
                        lightcolor=border,
                        darkcolor=border,
                        insertcolor=text,
                        padding=(10, 7),
                        relief='flat')
        style.map("TEntry",
                  bordercolor=[('focus', primary)],
                  lightcolor=[('focus', primary)],
                  darkcolor=[('focus', primary)],
                  fieldbackground=[('disabled', input_bg)])

        # 占位符状态：灰色字，让空表单也能“说话”
        style.configure("Placeholder.TEntry",
                        foreground=placeholder,
                        bordercolor=border)
        style.map("Placeholder.TEntry",
                  bordercolor=[('focus', primary)])
    except Exception as e:
        logger.debug(f"Entry 样式设置失败: {e}")

    for widget in ("TCheckbutton", "TRadiobutton"):
        try:
            style.configure(widget,
                            font=_font('body'),
                            foreground=text,
                            background=card)
            style.map(widget,
                      background=[('active', card)],
                      foreground=[('disabled',
                                   _color('text_tertiary', '#94a3b8'))])
        except Exception as e:
            logger.debug(f"{widget} 样式设置失败: {e}")

    # 普通 TCombobox 兜底（Modern 样式在 widgets 里单独注册）
    try:
        style.configure("TCombobox",
                        fieldbackground=card,
                        background=card,
                        foreground=text,
                        arrowcolor=_color('text_secondary', '#475569'),
                        bordercolor=border,
                        lightcolor=border,
                        darkcolor=border,
                        padding=(10, 6))
        style.map("TCombobox",
                  fieldbackground=[('readonly', card)],
                  selectbackground=[('readonly', card)],
                  selectforeground=[('readonly', text)],
                  bordercolor=[('focus', primary)],
                  lightcolor=[('focus', primary)],
                  darkcolor=[('focus', primary)])
    except Exception as e:
        logger.debug(f"Combobox 样式设置失败: {e}")


def _configure_progressbar(style):
    style.configure("TProgressbar",
                    troughcolor=_color('light_hover', '#f1f5f9'),
                    background=_color('primary', '#4f46e5'),
                    bordercolor=_color('light_hover', '#f1f5f9'),
                    lightcolor=_color('primary', '#4f46e5'),
                    darkcolor=_color('primary', '#4f46e5'),
                    borderwidth=0,
                    thickness=6)


def apply(root=None, force=False):
    """应用全局 ttk 样式（可重复调用，用于主题切换后刷新）"""
    try:
        style = ttk.Style(root)
    except Exception as e:
        logger.debug(f"获取 ttk.Style 失败: {e}")
        return False

    try:
        if "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception as e:
        logger.debug(f"切换 ttk 主题失败: {e}")

    tokens()

    primaries = (
        ("Treeview", 42, None, None),
        ("Custom.Treeview", 44, _color('light', '#f8fafc'),
         _color('text_secondary', '#475569')),
        ("Modern.Treeview", 42, None, None),
    )
    for name, height, hbg, hfg in primaries:
        try:
            configure_treeview(style, name, hbg, hfg, height)
        except Exception as e:
            logger.debug(f"配置 {name} 失败: {e}")

    _configure_scrollbar(style)
    _configure_notebook(style)
    _configure_inputs(style)
    _configure_progressbar(style)
    return True
