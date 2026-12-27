# 个人账本管理系统

一款基于 **Python + Tkinter** 的本地桌面记账软件。多用户登录、SQLite 统一存储、AES 加密账本数据，支持统计看板、11 种图表分析、日历热力图、Excel / CSV / JSON / PDF 报表导入导出与一键备份恢复，并可用 PyInstaller + Inno Setup 打包成 Windows 安装包。

当前版本：**24.0.0**（界面现代化重构版，设计规范见 [界面重构说明_v24.md](界面重构说明_v24.md)）

---

## 功能特性

| 模块 | 说明 |
| --- | --- |
| 登录 / 注册 | 多用户体系，注册、登录、忘记密码、修改密码；密码哈希存储 |
| 账本管理 | 记录每一笔收支，支持分类、支付方式、日期筛选、排序、批量操作、复制与编辑、删除二次确认 |
| 统计信息 | 顶部 KPI 卡片 + 分类 / 支付方式 / 月·年·日维度统计明细 |
| 图表分析 | 11 种可视化视图（趋势、分类占比、支付方式等），后台线程算数据、主线程绘图 |
| 日历 | 按月热力图查看支出分布，双击日期查看当日明细 |
| 导入导出 | Excel / CSV / JSON 双向转换，PDF 报表导出，智能 Excel 报表（含图表与样式） |
| 备份恢复 | 一键备份、备份列表浏览、按时间点恢复 |
| 主题设置 | 配色自定义、数据、通知与安全选项，主题可保存复用 |
| 管理员工具 | 用户管理、登录历史、系统统计 |
| 快捷键 | Ctrl+1~9 切换页面、Ctrl+N 新增、Ctrl+S 保存、Ctrl+F 搜索等（见下） |

---

## 界面结构（v24）

- 顶部 64px 顶栏：品牌 logo、`角色 · 用户名`、用户胶囊、时钟，以及修改密码 / 用户管理 / 登录历史 / 退出入口
- 左侧 206px 导航栏：圆角药丸条目，选中态为主色浅底
- 右侧页面承载区：页面按需分批创建，切换时同步页头标题与导航选中态
- 页面顺序：账本管理 → 统计信息 → 图表分析 → 导入导出 → 日历 →（分隔）→ 主题设置 → 关于 → 管理员工具

---

## 环境要求

- **操作系统**：Windows（使用 `ctypes` + Win32 API 处理窗口与图标，未做跨平台适配）
- **Python**：3.10 及以上（开发环境为 3.13）
- **依赖**：见 [requirements.txt](requirements.txt)

---

## 快速开始

```powershell
# 1. 创建虚拟环境（推荐）
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动程序
python 帐本.py
```

首次启动会自动创建数据目录 `账本管理系统数据/`（内含 `ledger.db` 等），并在程序同目录生成日志 `账本管理系统.log`。

> 默认管理员账号：`admin` / `admin123`。**首次登录后请立即通过顶栏「修改密码」入口更改，或在「主题设置 → 安全」中开启自动锁屏。**

---

## 目录结构

```
帐本管理系统/
├── 帐本.py                  # 程序入口
├── config.py                # 路径 / 日志 / 样式 / 版本号等公共配置
├── storage.py               # 统一数据存储层（SQLite：read_df / write_df）
├── database.py              # 用户数据、登录历史、主题管理
├── login.py                 # 登录 / 注册 / 忘记密码界面
├── ledger_ui.py             # 主界面骨架（组合各功能 Mixin）
├── ledger_base.py           # Mixin 公共基类（目标用户解析等）
├── ledger_records.py        # 账本记录增删改查
├── ledger_accounts.py       # 多账户余额、转账、总资产
├── ledger_statistics.py     # 统计卡片与分类统计
├── ledger_stats_service.py  # 统计 / 汇总计算服务（纯计算，无 UI）
├── ledger_charts.py         # 11 种图表
├── ledger_calendar.py       # 日历与热力图
├── ledger_io.py             # 导入导出、PDF 报表、备份恢复
├── ledger_io_enhanced.py    # 智能 Excel / Markdown / HTML 报表
├── ledger_settings.py       # 主题设置与「关于」
├── ledger_admin.py          # 管理员工具
├── ledger_shortcuts.py      # 全局快捷键
├── widgets.py               # 现代化控件库（圆角卡片、Canvas 按钮等）
├── ui_theme.py              # 设计令牌与 ttk 主题
├── utils.py                 # 通用工具（错误处理、图标、异步任务、缓存等）
├── tb/                      # 应用图标资源（npg.ico / npg.png）
├── 账本管理系统.spec         # PyInstaller 打包配置
├── installer.iss            # Inno Setup 安装脚本
├── version_info.txt         # Windows 文件版本信息
└── 界面重构说明_v24.md       # v24 设计规范与改造记录
```

数据目录（首次运行时生成，默认不进 Git）：

```
账本管理系统数据/
├── ledger.db                # 账本、账户、用户等全部业务数据
├── encryption_key.json      # AES 密钥文件（请勿外传或提交）
├── user_settings.json       # 用户设置
├── config.json              # 应用配置
├── themes/                  # 自定义主题
├── photos/                  # 用户头像
└── 旧版Excel数据/            # 首次迁移时归档的旧 xlsx 文件
```

---

## 数据与安全说明

- 所有业务数据统一存放在本地 SQLite（`账本管理系统数据/ledger.db`），不依赖云服务，**完全离线**。
- 账本数据经 **AES（pycryptodome）** 加密，密钥保存在同目录 `encryption_key.json`；**转换电脑或重装前请连同数据目录一起备份**，密钥丢失将无法解密历史数据。
- `.gitignore` 已排除数据目录、`backup/`、日志与构建产物，避免个人账本、密钥、安装包被误提交。
- 若需分享项目或截图，请勿包含 `账本管理系统数据/` 目录内容。

---

## 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+1` ~ `Ctrl+9` | 切换到第 1~9 个页面 |
| `Ctrl+N` | 新增一笔记录 |
| `Ctrl+S` | 保存当前表单 |
| `Ctrl+F` | 跳转到账本管理并聚焦搜索框 |
| `Ctrl+D` | 复制 / 重复当前选中记录 |
| `Ctrl+E` | 编辑当前选中记录 |
| `Delete` | 删除当前选中记录（含确认） |
| `Ctrl+Home` / `Ctrl+End` | 跳到第一页 / 最后一页 |
| `Ctrl+Left` / `Ctrl+Right` | 上一页 / 下一页 |
| `Esc` | 关闭当前弹窗 / 取消操作 |
| `F1` | 快捷键帮助 |

---

## 打包发布

```powershell
# 1. 安装打包工具
pip install pyinstaller

# 2. 按 spec 打包（onedir 模式，产物在 dist\账本管理系统\）
pyinstaller --noconfirm --clean 账本管理系统.spec

# 3. 用 Inno Setup Compiler 打开 installer.iss 并 Compile
#    安装包输出到 Output\ 目录
```

打包说明与体积优化细节见 `账本管理系统.spec` 头部注释；安装包版本号需与 `config.py` 中的 `APP_VERSION`、`installer.iss` 中的 `MyAppVersion` 保持一致。

---

## 开发约定

- 界面层与计算层分离：统计逻辑集中在 `ledger_stats_service.py`，UI Mixin 只负责取值与渲染。
- 新增页面 / 控件请复用 `widgets.py` 与 `ui_theme.py` 中的设计令牌，避免硬编码颜色与字号。
- 数据库读写统一走 `storage.read_df` / `storage.write_df`，不要在各模块直接读写 Excel。
- 提交前确认 `账本管理系统数据/`、`backup/`、`Output/` 未被加入暂存区。

---

## 许可证

暂未指定开源许可证。如需公开发布，建议补充 `LICENSE` 文件（如 MIT / Apache-2.0）后再上传仓库。
