# -*- mode: python ; coding: utf-8 -*-
"""
账本管理系统 — PyInstaller spec（体积优化版）

优化策略：
1. 使用 SPECPATH 替代 SPEC
2. 精确 hiddenimports + 严格的 collect_submodules 过滤
3. 大量 excludes 排除不需要的第三方子模块
4. matplotlib 数据文件精筛（去掉 sample_data / images）
5. upx=False 避免 DLL 压缩兼容问题
6. 关闭 sqlite3 之外的 DB 驱动 / 排除 notebook 生态

★ 本次更新：
  - 补充 openpyxl.chart / openpyxl.drawing / openpyxl.utils（智能导出 Excel 需要）
  - 用 collect_submodules('openpyxl') 一次性收集所有子模块
  - 显式加入新增模块 ledger_io_enhanced / ledger_shortcuts
  - 入口文件改为绝对路径，避免在其它目录执行 spec 时找不到

★★ 进一步优化（2024-补丁版）：
  - 【优化1】补充 pandas 用不到的 Excel 引擎 / 加速器 / Arrow 生态 /
              网络存储相关包的 excludes，进一步瘦身 5~15 MB
  - 【优化2】numpy 1.x 与 2.x 双版本兼容 hiddenimports，
              避免不同环境下 ImportError

★★★ 2025 补丁版：
  - 【优化3】追加 HTML/网络依赖 / setuptools 无关子模块的 excludes，
              再省 5~10 MB
  - 【优化4】保留 requests / urllib3 的 excludes（实测无影响），
              如遇回归问题可将这两项注释掉

★★★★ 22.0.0（SQLite 存储版）：
  - 数据存储从 Excel 换成 SQLite（storage.py）。sqlite3 是标准库自带，
    不用额外 hiddenimports；但千万别把 sqlite3 加进 excludes
  - 新增 pypinyin（datas + submodules）：中文用户名转拼音生成英文表名
  - 新增本地模块 ui_theme（登录页 / 主界面共用的 ttk 主题）

★★★★★ 23.0.0（界面重构版）：
  - widgets.py 全量重写（SectionCard / StatCard / Icon / SegmentedTabs /
    NavRail / ScrollFrame / EmptyState / BarList），并保持旧 API 兼容
  - 主壳改为「顶栏 + 左侧导航 + 页头 + PageHost」，替换 ttk.Notebook
  - 登录 / 注册 / 忘记密码改为左右分栏（左品牌 + 右表单）
  - 图标改为 Canvas 手绘线性图标，不再依赖 emoji 字体
  - 未新增第三方依赖，打包依赖清单不变

★★★★★ 24.0.0（视觉现代化版）：
  - 设计令牌集中到 ui_theme（颜色 / 圆角 / 间距 / 字体），config 增补
    RADIUS_* 与 SURFACE_MUTED / BORDER_SOFT / SHADOW_SOFT
  - 新增圆角卡片 RoundedBox、Canvas 圆角按钮 RoundedButton、自绘箭头
    ModernCombobox、CircleAvatar；按钮 / 卡片 / 分段控件统一重绘
  - 顶栏 64px 品牌化重做（logo + 用户名胶囊 + 时钟 + 操作）
  - 登录页左面板改为 Canvas 渐变 + 装饰光晕；输入框聚焦态变主色
  - 账本页底部操作栏改 side='bottom' 占位、导入导出页可滚动，
    修复矮窗口下底部按钮被裁
  - 细节：滚动条自动隐藏、表格行高 / 表头间距统一
  - 仍未新增第三方依赖，打包依赖清单不变

⚠️ 打包后必做回归测试：
  登录 → 记账 → 图表分析 → 智能导出 Excel/Markdown/HTML
  → PDF 导出 → 备份恢复，确认无 ModuleNotFoundError；
  再打开「账本管理系统数据/ledger.db」确认表名是 ds_users / ds_xxx_ledger
  （若变成 ds_dataset_xxxxxx，说明 pypinyin 没打进去）
"""
import os
from PyInstaller.utils.hooks import (collect_data_files, collect_submodules,
                                      collect_dynamic_libs)

project_root = SPECPATH

# ============================================================
# 1. 数据文件收集
# ============================================================
extra_datas = []

# --- numpy：核心数据 ---
extra_datas += collect_data_files('numpy')

# --- pandas：排除 tests 目录下数据 ---
pandas_datas = collect_data_files('pandas')
extra_datas += [(s, d) for s, d in pandas_datas if 'tests' not in d.lower()]

# --- matplotlib：过滤掉 sample_data 与 images（体积最大） ---
mpl_datas_raw = collect_data_files('matplotlib')
extra_datas += [
    (s, d) for s, d in mpl_datas_raw
    if 'sample_data' not in d.lower()
    and 'mpl-data/images' not in d.lower()
]
# 保留 mpl-data/fonts（DejaVu 字体，作为 fallback）+ matplotlibrc

# --- Crypto：保留 ---
extra_datas += collect_data_files('Crypto')

# --- openpyxl：模板与 schema 文件（部分版本需要） ---
try:
    extra_datas += collect_data_files('openpyxl')
except Exception:
    pass

# --- reportlab：装了就收集（可选） ---
_HAS_REPORTLAB = False
try:
    import reportlab  # noqa: F401
    extra_datas += collect_data_files('reportlab')
    _HAS_REPORTLAB = True
except ImportError:
    pass

# --- pypinyin：中文用户名转拼音（storage.py 用它生成英文表名） ---
# 缺了程序仍能跑，但表名会退化成 dataset_xxxxxx 这种哈希，务必一起打包
_HAS_PYPINYIN = False
try:
    import pypinyin  # noqa: F401
    # 只要词典 json，.pyi 类型存根不用带进安装包
    extra_datas += [(s, d) for s, d in
                    collect_data_files('pypinyin', excludes=['__pyinstaller'])
                    if not s.endswith('.pyi')]
    _HAS_PYPINYIN = True
except ImportError:
    pass

# --- 自定义资源 ---
custom_datas = []
icon_path = os.path.join(project_root, 'tb', 'npg.ico')
png_path = os.path.join(project_root, 'tb', 'npg.png')
if os.path.exists(icon_path):
    custom_datas.append((icon_path, 'tb'))
if os.path.exists(png_path):
    custom_datas.append((png_path, 'tb'))

# ============================================================
# 2. 隐藏导入 — 精确列表
# ============================================================
hiddenimports = [
    # 本地模块（storage 为运行期动态导入，必须显式声明）
    'storage',
    # 统一 ttk 主题（登录页 / 主界面共用）
    'ui_theme',
    # tkinter
    'tkinter',
    'tkinter.filedialog',
    'tkinter.messagebox',
    'tkinter.ttk',
    'tkinter.colorchooser',
    # 标准库（matplotlib 运行时依赖）
    'unittest',
    'unittest.mock',
    'doctest',
    # matplotlib 后端
    'matplotlib.backends.backend_tkagg',
    'matplotlib.backends.backend_agg',
    'matplotlib.backends._backend_tk',
    'matplotlib.pyplot',
    # pandas 核心与必要 IO
    'pandas',
    'pandas._libs',
    'pandas._libs.interval',
    'pandas._libs.lib',
    'pandas._libs.properties',
    'pandas._libs.tslibs',
    'pandas.io.excel._openpyxl',
    'pandas.io.formats',
    'pandas.core',
    'pandas.core.frame',
    'pandas.core.series',
    'pandas.core.groupby',
    'pandas.core.reshape',
    'pandas.util',
    # Excel —— 含智能导出所需的 chart / drawing / utils
    'openpyxl',
    'openpyxl.cell._writer',
    'openpyxl.styles',
    'openpyxl.utils',
    'openpyxl.utils.cell',
    'openpyxl.chart',
    'openpyxl.chart.bar_chart',
    'openpyxl.chart.line_chart',
    'openpyxl.chart.pie_chart',
    'openpyxl.chart.reference',
    'openpyxl.chart.axis',
    'openpyxl.chart.data_source',
    'openpyxl.chart.marker',
    'openpyxl.chart.series',
    'openpyxl.chart.label',
    'openpyxl.chart.shapes',
    'openpyxl.chart.text',
    'openpyxl.chart.title',
    'openpyxl.chart.legend',
    'openpyxl.drawing',
    'openpyxl.drawing.spreadsheet_drawing',
    # 日期
    'dateutil',
    'dateutil.relativedelta',
    'dateutil.parser',
    # 图像
    'PIL',
    'PIL.Image',
    'PIL.ImageTk',
    'PIL._tkinter_finder',
    # 加密
    'Crypto.Cipher.AES',
    'Crypto.Util.Padding',
    # 杂项
    'pkg_resources',
    # ============================================================
    # ★ 优化2：numpy 1.x / 2.x 双版本兼容
    #    两套路径都列出，PyInstaller 会自动忽略不存在的
    # ============================================================
    'numpy',
    # --- numpy 1.x 内部路径 ---
    'numpy.core',
    'numpy.core._multiarray_umath',
    'numpy.core.multiarray',
    'numpy.core.umath',
    # --- numpy 2.x 内部路径 ---
    'numpy._core',
    'numpy._core._multiarray_umath',
    'numpy._core.multiarray',
    'numpy._core.umath',
    # ★ 新增模块（保险起见显式列出）
    'ledger_io_enhanced',
    'ledger_shortcuts',
    'ledger_stats_service',
]

if _HAS_REPORTLAB:
    hiddenimports += [
        'reportlab.pdfbase',
        'reportlab.pdfbase._fontdata',
        'reportlab.pdfbase.ttfonts',
        'reportlab.pdfbase.pdfmetrics',
        'reportlab.pdfgen.canvas',
        'reportlab.platypus',
        'reportlab.lib.pagesizes',
        'reportlab.lib.styles',
        'reportlab.lib.colors',
        'reportlab.rl_config',
    ]

# ============================================================
# 3. 过滤函数
# ============================================================
def _is_not_test_module(name: str) -> bool:
    lowered = name.lower()
    segments = lowered.split('.')
    for seg in segments:
        if seg in ('tests', 'test', 'selftest', 'testing'):
            return False
    if segments[-1].startswith('test_'):
        return False
    return True


# ---- numpy 白名单过滤 ----
_NUMPY_EXCLUDED_PREFIXES = (
    'numpy.f2py',            # Fortran 包装，不需要
    'numpy.distutils',       # 构建工具，不需要
    'numpy.testing',         # 测试工具
    'numpy.array_api',       # 实验性 API
)


def _is_useful_numpy(name: str) -> bool:
    if not _is_not_test_module(name):
        return False
    return not any(name.startswith(p) for p in _NUMPY_EXCLUDED_PREFIXES)


# ---- pandas 白名单过滤：排除大量 IO ----
_PANDAS_EXCLUDED_PREFIXES = (
    'pandas.tests',
    'pandas.io.sql',
    'pandas.io.parquet',
    'pandas.io.hdf',
    'pandas.io.feather',
    'pandas.io.pytables',
    'pandas.io.stata',
    'pandas.io.sas',
    'pandas.io.spss',
    'pandas.io.clipboard',
    'pandas.io.html',
    'pandas.io.xml',
    'pandas.io.gbq',
    'pandas.io.oracle',
    'pandas.plotting',       # 我们不用 pandas 内置绘图
)


def _is_useful_pandas(name: str) -> bool:
    if not _is_not_test_module(name):
        return False
    return not any(name.startswith(p) for p in _PANDAS_EXCLUDED_PREFIXES)


# ---- matplotlib 白名单过滤 ----
_EXCLUDED_MPL_PREFIXES = (
    'matplotlib.backends.backend_qt',
    'matplotlib.backends.qt_',
    'matplotlib.backends.qt_compat',
    'matplotlib.backends.backend_gtk',
    'matplotlib.backends._backend_gtk',
    'matplotlib.backends.backend_wx',
    'matplotlib.backends.backend_macosx',
    'matplotlib.backends.backend_nbagg',
    'matplotlib.backends.backend_webagg',
    'matplotlib.backends.backend_pdf',
    'matplotlib.backends.backend_ps',
    'matplotlib.backends.backend_svg',
    'matplotlib.backends.backend_cairo',
    'matplotlib.backends.backend_pgf',
    'matplotlib.backends.backend_template',
    'matplotlib.backends.backend_tkcairo',
    'matplotlib.backends.backend_mixed',
    'matplotlib.backends.qt_editor',
    'matplotlib.testing',
    'matplotlib.tests',
    'matplotlib.sphinxext',
)


def _is_useful_mpl(name: str) -> bool:
    if not _is_not_test_module(name):
        return False
    return not any(name.startswith(p) for p in _EXCLUDED_MPL_PREFIXES)


# ---- openpyxl 过滤（保留所有非测试模块） ----
_OPENPYXL_EXCLUDED_PREFIXES = (
    'openpyxl.tests',
)


def _is_useful_openpyxl(name: str) -> bool:
    if not _is_not_test_module(name):
        return False
    return not any(name.startswith(p) for p in _OPENPYXL_EXCLUDED_PREFIXES)


# ---- 收集带过滤的子模块 ----
hiddenimports += collect_submodules('numpy',     filter=_is_useful_numpy)
hiddenimports += collect_submodules('pandas',    filter=_is_useful_pandas)
hiddenimports += collect_submodules('Crypto',    filter=_is_not_test_module)
hiddenimports += collect_submodules('matplotlib', filter=_is_useful_mpl)
hiddenimports += collect_submodules('openpyxl',  filter=_is_useful_openpyxl)

if _HAS_REPORTLAB:
    hiddenimports += collect_submodules('reportlab',
                                        filter=_is_not_test_module)

if _HAS_PYPINYIN:
    hiddenimports += collect_submodules('pypinyin',
                                        filter=_is_not_test_module)

# ============================================================
# 4. 动态库
# ============================================================
extra_binaries = []
extra_binaries += collect_dynamic_libs('numpy')
extra_binaries += collect_dynamic_libs('pandas')

# ============================================================
# 5. Analysis
# ============================================================
a = Analysis(
    [os.path.join(project_root, '帐本.py')],
    pathex=[project_root],
    binaries=extra_binaries,
    datas=extra_datas + custom_datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # ---- 测试框架 ----
        'pytest',
        'nose',
        'hypothesis',

        # ---- 科学计算无关包 ----
        'scipy',
        'sklearn',
        'skimage',
        'sympy',
        'statsmodels',
        'torch',
        'tensorflow',
        'keras',
        'theano',
        'cupy',
        'numba',

        # ---- GUI 后端（TkAgg 独占） ----
        'PyQt5',
        'PyQt6',
        'PySide2',
        'PySide6',
        'shiboken2',
        'shiboken6',
        'wx',
        'kivy',
        'pygame',

        # ---- matplotlib 其它后端（双保险） ----
        'matplotlib.backends.backend_qt5',
        'matplotlib.backends.backend_qt5agg',
        'matplotlib.backends.backend_qtagg',
        'matplotlib.backends.backend_qt6',
        'matplotlib.backends.backend_gtk3',
        'matplotlib.backends.backend_gtk3agg',
        'matplotlib.backends.backend_gtk4',
        'matplotlib.backends.backend_wx',
        'matplotlib.backends.backend_wxagg',
        'matplotlib.backends.backend_webagg',
        'matplotlib.backends.backend_nbagg',
        'matplotlib.backends.qt_compat',
        'matplotlib.backends.qt_editor',
        'matplotlib.backends._backend_gtk',
        'cairocffi',
        'cairo',

        # ---- Notebook / Web 生态 ----
        'IPython',
        'jupyter',
        'notebook',
        'nbformat',
        'nbconvert',
        'jupyter_core',
        'jupyter_client',
        'ipykernel',
        'ipywidgets',
        'widgetsnbextension',
        'zmq',
        'tornado',

        # ---- 数据库驱动（项目用标准库 sqlite3，其它驱动都不需要） ----
        'pysqlite2',
        'MySQLdb',
        'pymysql',
        'psycopg2',
        'sqlalchemy',

        # ---- 大体积无关包 ----
        'sphinx',
        'docutils',
        'yaml',
        'lxml',
        'html5lib',
        'beautifulsoup4',
        'bs4',

        # ---- 本项目测试残留 ----
        'setup',
        'test_all_features',

        # ---- 其他 ----
        'pycparser',
        'curses',
        'readline',
        'pandas.tests',
        'Crypto.SelfTest',
        'matplotlib.tests',
        'matplotlib.testing',
        'matplotlib.sphinxext',
        'openpyxl.tests',

        # ============================================================
        # ★ 优化1：pandas 用不到的 Excel 引擎 / 加速器 / Arrow / 网络存储
        # ============================================================

        # ---- pandas 用不到的 Excel 引擎 ----
        # 我们只用 openpyxl 读写 .xlsx，以下引擎均可排除
        'xlrd',            # 只读老格式 .xls
        'xlwt',            # 只写老格式 .xls
        'xlutils',
        'odf',             # openpyxl 的 ODF 支持（.ods）
        'pyxlsb',          # .xlsb 二进制格式
        'xlsxwriter',      # 我们不用它写 Excel

        # ---- pandas 可选加速器（不用也正常） ----
        'numexpr',
        'bottleneck',

        # ---- Arrow / Parquet 生态（pandas 依赖但用不到） ----
        'pyarrow',
        'fastparquet',

        # ---- 网络 / 云存储（pandas.io 里可能带） ----
        'requests',
        'urllib3',
        'boto3',
        'botocore',
        's3fs',
        'gcsfs',
        'fsspec',

        # ============================================================
        # ★ 优化3：HTML / 网络依赖 / setuptools 无关子模块
        # ============================================================
        # ---- 字符编码探测（只有读非 UTF-8 外部数据才用，本项目不涉及） ----
        'chardet',
        'charset_normalizer',
        'idna',
        'certifi',

        # ---- SQLAlchemy 生态残留（sqlalchemy 本身已排除） ----
        'alembic',

        # ---- setuptools 无关子模块（pkg_resources 本体保留，
        #      因为 openpyxl 用 pkg_resources 探测版本） ----
        'pip',
        'wheel',
        'setuptools.command',
        'setuptools._distutils',
    ],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

# ============================================================
# 6. EXE / COLLECT
# ============================================================
exe_kwargs = dict(
    exclude_binaries=True,
    name='账本管理系统',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # 关闭 UPX，避免 DLL 压缩兼容问题
    upx_exclude=[],
    console=False,
    disable_windowed_traceback=False,   # 保持 False：崩溃弹窗便于用户反馈
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=os.path.join(SPECPATH, 'version_info.txt')
)

if os.path.exists(icon_path):
    exe_kwargs['icon'] = [icon_path]

exe = EXE(pyz, a.scripts, [], **exe_kwargs)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='账本管理系统',
)