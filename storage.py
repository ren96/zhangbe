# -*- coding: utf-8 -*-
"""统一数据存储层（SQLite）

设计目标
--------
1. 用户、登录历史、账本、账户等**内部数据**统一写入
   ``账本管理系统数据/ledger.db``，不再使用 Excel 作为存储介质。
2. 对外仍沿用「原来的 Excel 文件路径」作为数据集标识，
   但落库时统一换成**英文数据集名 / 英文表名**::

       D:/xxx/用户数据.xlsx            → 数据集 users            → 表 ds_users
       D:/xxx/登录历史.xlsx            → 数据集 login_history    → 表 ds_login_history
       D:/xxx/任江城_账本数据.xlsx      → 数据集 renjiangcheng_ledger   → 表 ds_renjiangcheng_ledger
       D:/xxx/任江城_账户数据.xlsx      → 数据集 renjiangcheng_accounts → 表 ds_renjiangcheng_accounts

   中文用户名用拼音转写，中文与英文的对照关系记在 ``_aliases`` 表里。
   这样上层几十处读写只需要把 ``read_excel`` / ``to_excel`` 换成
   :func:`read_df` / :func:`write_df`，改动面最小、行为保持一致。
3. 首次启动自动把旧的 xlsx 导入 SQLite，导入成功后把旧文件移动到
   ``账本管理系统数据/旧版Excel数据`` 目录留档（只移动，不删除）。
4. Excel 仍然保留「导入 / 导出」用途（用户自己选择文件路径时）。

对外 API
--------
- :func:`read_df` / :func:`write_df` / :func:`exists` / :func:`delete`
- :func:`list_datasets` / :func:`revision` / :func:`dataset_rows`
- :func:`backup_to` / :func:`restore_from` / :func:`export_excel`
- :func:`get_store` / :func:`close_store`
"""

import atexit
import hashlib
import logging
import os
import re
import shutil
import sqlite3
import threading
from datetime import date, datetime

import pandas as pd

try:  # 中文用户名转拼音，缺失时退化为哈希后缀
    from pypinyin import lazy_pinyin
except Exception:  # pragma: no cover
    lazy_pinyin = None

logger = logging.getLogger(__name__)


def _default_data_dir():
    """延迟导入 config，避免 storage 依赖 GUI / 加密库"""
    from config import get_data_dir
    return get_data_dir()

DB_FILE_NAME = "ledger.db"
ARCHIVE_DIR_NAME = "旧版Excel数据"

_SHEET_SUFFIXES = (".xlsx", ".xlsm", ".xls", ".csv")

# 内部辅助列（缓存 / 统计过程中产生的列），不参与持久化
_INTERNAL_COLUMNS = {"_dt", "_year", "_month", "_day",
                     "_sign", "_delta", "_parsed"}

# 这些列整列为空时不落库（未启用的功能列，避免数据表里多一堆空列）
_EMPTY_DROP_COLUMNS = ("账户ID", "债务ID")

# 旧版 Excel 数据文件命名规则（迁移时识别）
_LEGACY_EXACT = {"用户数据", "登录历史"}
_LEGACY_SUFFIX = ("_账本数据", "_账户数据", "_预算数据",
                  "_财务目标", "_债务档案")


# 旧版 Excel 数据文件命名规则（迁移时识别）
_LEGACY_EXACT = {"用户数据", "登录历史"}
_LEGACY_SUFFIX = ("_账本数据", "_账户数据", "_预算数据",
                  "_财务目标", "_债务档案")

# 中文数据集名 → 英文数据集名
_EXACT_KEYS = {
    "用户数据": "users",
    "登录历史": "login_history",
}

# 中文后缀 → 英文后缀（前缀是用户名，转拼音）
_SUFFIX_KEYS = {
    "_账本数据": "ledger",
    "_账户数据": "accounts",
    "_预算数据": "budgets",
    "_财务目标": "goals",
    "_债务档案": "debts",
}

# 表名前缀：避免和 _datasets / _meta / sqlite_* 撞名
_TABLE_PREFIX = "ds_"


def _base_name(path):
    """取出数据集原始名称（去掉目录和扩展名）"""
    if not path:
        return ""
    name = os.path.basename(str(path).replace("\\", "/"))
    lower = name.lower()
    for suffix in _SHEET_SUFFIXES:
        if lower.endswith(suffix):
            return name[: -len(suffix)]
    return name


def _slugify(text):
    """中文转拼音 + 只保留 [a-z0-9_]；转不出来时用短哈希兜底"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    if lazy_pinyin is not None and any("\u4e00" <= ch <= "\u9fff"
                                      for ch in raw):
        try:
            raw = "".join(lazy_pinyin(raw))
        except Exception as e:
            logger.debug(f"拼音转换失败 {text}: {e}")
    slug = re.sub(r"[^0-9a-zA-Z]+", "_", raw).strip("_").lower()
    if not slug:
        slug = "dataset_" + hashlib.md5(
            str(text).encode("utf-8")).hexdigest()[:6]
    return slug


def dataset_key(path):
    """把路径 / 文件名规范化为**英文**数据集名称

    ``用户数据.xlsx`` → ``users``；``任江城_账本数据.xlsx`` →
    ``renjiangcheng_ledger``。已经英文的名称原样（小写）返回。
    """
    base = _base_name(path)
    if not base:
        return ""
    if base in _EXACT_KEYS:
        return _EXACT_KEYS[base]
    for suffix, english in _SUFFIX_KEYS.items():
        if base.endswith(suffix):
            prefix = base[: -len(suffix)]
            return f"{_slugify(prefix)}_{english}"
    return _slugify(base)


def dataset_display(path):
    """数据集的中文/原始显示名（`任江城_账本数据.xlsx` → `任江城`）"""
    base = _base_name(path)
    if not base:
        return ""
    if base in _EXACT_KEYS:
        return base
    for suffix in _SUFFIX_KEYS:
        if base.endswith(suffix):
            return base[: -len(suffix)]
    return base


def _table_name(key):
    """数据集 → 物理表名，如 ``users`` → ``ds_users``"""
    return f"{_TABLE_PREFIX}{key}"


def _is_blank_series(series):
    """整列都是空值 / 空字符串？（用于判断能不能不落库）"""
    try:
        text = series.astype("string").fillna("").str.strip()
        return bool((text == "").all())
    except Exception:
        return False


def _strip_empty_columns(df):
    """把「整列为空的功能列」从待落库数据里去掉"""
    drop = []
    for name in _EMPTY_DROP_COLUMNS:
        if name in df.columns and _is_blank_series(df[name]):
            drop.append(name)
    if drop:
        logger.debug(f"整列为空，跳过落库: {drop}")
        return df.drop(columns=drop), drop
    return df, []


def _column_names(columns, max_length=24):
    """中文列名 → 拼音列名（合法标识符、互不重复）

    ``['记录ID', '类型', '金额']`` → ``['jiluid', 'leixing', 'jine']``。
    拼音转不出来时用 ``col_<序号>`` 兜底，重名自动加 ``_2`` 后缀。
    """
    used = set()
    result = []
    for index, name in enumerate(columns):
        base = _slugify(name)[:max_length].strip("_") or f"col_{index}"
        candidate = base
        suffix = 2
        while candidate.lower() in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used.add(candidate.lower())
        result.append(candidate)
    return result


def _sql_value(value):
    """把 DataFrame 单元格转换成 sqlite 能直接写入的 Python 值"""
    if value is None:
        return None
    # numpy 标量 / pandas 标量统一转成 Python 原生类型
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        # NaN / inf 统一存 NULL
        if isinstance(value, float) and (value != value or value in (
                float("inf"), float("-inf"))):
            return None
        return value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


class SqliteStore:
    """单文件 SQLite 数据集仓库

    每个数据集对应一张物理表，列名也转成拼音（``记录ID`` → ``jiluid``），
真实中文列名保存在 ``_datasets`` 元数据表里，因此业务表可以自由增删列。
    """

    def __init__(self, db_path=None, data_dir=None, auto_migrate=True):
        self.data_dir = data_dir or _default_data_dir()
        self.db_path = db_path or os.path.join(self.data_dir, DB_FILE_NAME)
        self._lock = threading.RLock()
        self._revisions = {}
        self._key_cache = {}
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)

        self._conn = sqlite3.connect(
            self.db_path, timeout=15.0, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA temp_store=MEMORY")
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS _datasets (
                   name        TEXT PRIMARY KEY,
                   table_name  TEXT NOT NULL,
                   columns     TEXT NOT NULL,
                   sql_columns TEXT,
                   row_count   INTEGER DEFAULT 0,
                   revision    INTEGER DEFAULT 0,
                   updated_at  TEXT
               )""")
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS _meta (
                   k TEXT PRIMARY KEY,
                   v TEXT
               )""")
        # 原始名称（中文）→ 英文数据集名 的对照表
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS _aliases (
                   alias TEXT PRIMARY KEY,
                   name  TEXT NOT NULL
               )""")
        self._conn.commit()
        self._ensure_meta_schema()

        try:
            self._upgrade_dataset_names()
            self._load_aliases()
            self._upgrade_column_names()
            self._purge_empty_columns()
            self._purge_empty_datasets()
        except Exception as e:
            logger.error(f"数据集结构英文化失败: {e}")

        logger.info(f"SQLite 存储已就绪: {self.db_path}")

        if auto_migrate:
            try:
                self.migrate_legacy_excel()
            except Exception as e:
                logger.error(f"旧版 Excel 数据迁移失败: {e}")

    # ==================== 名称映射 / 英文化 ====================

    def _load_aliases(self):
        """把 ``_aliases`` 表读进内存，作为「原始名 → 英文 key」的查找表"""
        cache = {}
        for alias, name in self._conn.execute(
                "SELECT alias, name FROM _aliases"):
            cache[alias] = name
            cache.setdefault(name, name)
        self._key_cache = cache

    def _key(self, path_or_key):
        """解析数据集 key（优先用对照表，避免同音用户名撞名）"""
        base = _base_name(path_or_key)
        if not base:
            return ""
        cached = self._key_cache.get(base)
        if cached:
            return cached
        key = dataset_key(base)
        # 同一个 key 已经被别的原始名占用 → 同音撞名，另起序号，
        # 否则两个不同的用户会读写到同一张表。
        try:
            with self._lock:
                holders = {r[0] for r in self._conn.execute(
                    "SELECT alias FROM _aliases WHERE name = ?", (key,))}
            if holders and base not in holders:
                index = 2
                while (f"{key}_{index}" in holders
                       or f"{key}_{index}" in self._key_cache.values()):
                    index += 1
                key = f"{key}_{index}"
        except Exception as e:
            logger.debug(f"解析数据集名称失败 {base}: {e}")
        return key

    def _remember_alias(self, cursor, path_or_key, key):
        base = _base_name(path_or_key)
        if not base or not key:
            return
        try:
            cursor.execute(
                "INSERT INTO _aliases (alias, name) VALUES (?, ?) "
                "ON CONFLICT(alias) DO UPDATE SET name = excluded.name",
                (base, key))
            self._key_cache[base] = key
        except Exception as e:
            logger.debug(f"记录名称对照失败 {base} -> {key}: {e}")

    def _unique_key(self, cursor, base, key):
        """同音用户名（如 张三 / 章三）都转成 zhangsan 时，自动追加序号"""
        try:
            holders = [r[0] for r in cursor.execute(
                "SELECT alias FROM _aliases WHERE name = ?", (key,))]
        except Exception:
            return key
        if not holders or base in holders:
            return key
        index = 2
        while True:
            candidate = f"{key}_{index}"
            exists = cursor.execute(
                "SELECT 1 FROM _datasets WHERE name = ?",
                (candidate,)).fetchone()
            if not exists and candidate not in self._key_cache.values():
                logger.info(f"数据集重名，{base} 使用 {candidate}")
                return candidate
            index += 1

    def _upgrade_dataset_names(self):
        """把旧库里 hash 命名的表原地改名成英文表名

        旧版本表名是 ``ds_<md5前16位>``，这里按新规则算出英文 key，
        直接 ``ALTER TABLE ... RENAME TO``，数据不动、只改名字。
        """
        rows = self._conn.execute(
            "SELECT name, table_name FROM _datasets").fetchall()
        if not rows:
            return []
        existing_tables = {r[0] for r in self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        existing_keys = {r[0] for r in self._conn.execute(
            "SELECT name FROM _datasets")}
        renamed = []
        for name, table in rows:
            key = dataset_key(name)
            if not key:
                continue
            new_table = _table_name(key)
            if key == name and table == new_table:
                continue
            if key in existing_keys and key != name:
                logger.warning(f"数据集 {name} 与已存在的 {key} 同名，跳过改名")
                continue
            try:
                if table in existing_tables and new_table != table:
                    self._conn.execute(
                        f'ALTER TABLE "{table}" RENAME TO "{new_table}"')
                self._conn.execute(
                    "UPDATE _datasets SET name = ?, table_name = ? "
                    "WHERE name = ?", (key, new_table, name))
                self._conn.execute(
                    "INSERT INTO _aliases (alias, name) VALUES (?, ?) "
                    "ON CONFLICT(alias) DO UPDATE SET name = excluded.name",
                    (name, key))
                existing_keys.discard(name)
                existing_keys.add(key)
                renamed.append((name, key))
            except Exception as e:
                logger.error(f"数据集改名失败 {name} -> {key}: {e}")
        if renamed:
            self._conn.commit()
            for old, new in renamed:
                logger.info(f"数据集已英文化: {old} → {new}")
        return renamed

    def _purge_empty_columns(self):
        """物理删除整列为空的 账户ID / 债务ID（老库里留下的空列）

        同时清理「元数据里已经没有、但物理表还留着」的孤儿空列
        （写入时自动丢列会留下这种尾巴）。
        """
        rows = self._conn.execute(
            "SELECT name, table_name, columns, sql_columns "
            "FROM _datasets").fetchall()
        removed = 0
        for name, table, columns_text, sql_text in rows:
            columns = str(columns_text).split("\x1f") if columns_text else []
            sql_columns = str(sql_text).split("\x1f") if sql_text else []
            if not columns:
                continue
            if len(sql_columns) != len(columns):
                sql_columns = _column_names(columns)
            try:
                physical = [r[1] for r in self._conn.execute(
                    f'PRAGMA table_info("{table}")') if r[1] != "_rid"]
            except Exception as e:
                logger.error(f"读取表结构失败 {table}: {e}")
                continue
            existing = set(physical)
            keep_columns, keep_sql = [], []
            for col, sql_col in zip(columns, sql_columns):
                if col not in _EMPTY_DROP_COLUMNS:
                    keep_columns.append(col)
                    keep_sql.append(sql_col)
                    continue
                if sql_col not in existing:
                    continue
                if self._column_is_blank(table, sql_col):
                    self._conn.execute(
                        f'ALTER TABLE "{table}" DROP COLUMN "{sql_col}"')
                    removed += 1
                else:
                    keep_columns.append(col)
                    keep_sql.append(sql_col)

            # 孤儿列：物理表里有、元数据里没有，且整列为空 → 一并删掉
            known = set(keep_sql)
            for col in physical:
                if col in known:
                    continue
                try:
                    if self._column_is_blank(table, col):
                        self._conn.execute(
                            f'ALTER TABLE "{table}" DROP COLUMN "{col}"')
                        removed += 1
                        logger.info(f"清理孤儿空列: {table}.{col}")
                except Exception as e:
                    logger.debug(f"清理孤儿列失败 {table}.{col}: {e}")

            self._conn.execute(
                "UPDATE _datasets SET columns = ?, sql_columns = ? "
                "WHERE name = ?",
                ("\x1f".join(keep_columns), "\x1f".join(keep_sql), name))
        if removed:
            self._conn.commit()
            logger.info(f"已清理 {removed} 个整列为空的功能列")

    def _column_is_blank(self, table, column):
        """某一列是否整列都为空"""
        try:
            count = self._conn.execute(
                f'SELECT COUNT(*) FROM "{table}" '
                f'WHERE "{column}" IS NOT NULL '
                f'AND TRIM(CAST("{column}" AS TEXT)) <> \'\''
            ).fetchone()[0]
            return count == 0
        except Exception as e:
            logger.warning(f"检查空列失败 {table}.{column}: {e}")
            return False

    # 必须保留的数据集（其余空数据集按需清理）
    _KEEP_KEYS = ("users", "login_history")

    def _purge_empty_datasets(self):
        """删掉没有任何数据、也没在用的数据集表（如账户数据）

        只删「0 行 + 非核心」的数据集；账本数据表（``*_ledger``）无论
        有没有记录都保留，避免把空账本删成"用户不存在"。
        """
        rows = self._conn.execute(
            "SELECT name, table_name FROM _datasets").fetchall()
        dropped = []
        for name, table in rows:
            key = str(name)
            if key in self._KEEP_KEYS or key.endswith("_ledger"):
                continue
            try:
                count = self._conn.execute(
                    f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            except Exception:
                continue
            if count:
                continue
            try:
                self._conn.execute(f'DROP TABLE IF EXISTS "{table}"')
                self._conn.execute(
                    "DELETE FROM _datasets WHERE name = ?", (key,))
                self._conn.execute(
                    "DELETE FROM _aliases WHERE name = ?", (key,))
                self._cache_drop(key)
                dropped.append(f"{key}({table})")
            except Exception as e:
                logger.warning(f"删除空数据集失败 {key}: {e}")
        if dropped:
            self._conn.commit()
            logger.info(f"已清理空数据集: {', '.join(dropped)}")

    def _cache_drop(self, key):
        """清掉内存里的 key 缓存"""
        try:
            for alias in [k for k, v in self._key_cache.items()
                          if v == key]:
                self._key_cache.pop(alias, None)
        except Exception:
            pass

    # ==================== 元数据 ====================

    def _ensure_meta_schema(self):
        """老库的 _datasets 没有 sql_columns 列，这里补上"""
        try:
            cols = {r[1] for r in self._conn.execute(
                "PRAGMA table_info(_datasets)")}
            if "sql_columns" not in cols:
                self._conn.execute(
                    "ALTER TABLE _datasets ADD COLUMN sql_columns TEXT")
                self._conn.commit()
                logger.info("元数据表升级：新增 sql_columns 列")
        except Exception as e:
            logger.error(f"元数据表升级失败: {e}")

    def _upgrade_column_names(self):
        """把物理列名从 ``c0..cN`` 改成拼音列名

        用 ``ALTER TABLE ... RENAME COLUMN`` 就地改名，行数据一行不动。
        """
        rows = self._conn.execute(
            "SELECT name, table_name, columns FROM _datasets").fetchall()
        changed = 0
        for name, table, columns_text in rows:
            columns = str(columns_text).split("\x1f") if columns_text else []
            if not columns:
                continue
            targets = _column_names(columns)
            try:
                infos = self._conn.execute(
                    f'PRAGMA table_info("{table}")').fetchall()
            except Exception as e:
                logger.error(f"读取表结构失败 {table}: {e}")
                continue
            current = [r[1] for r in infos if r[1] != "_rid"]
            for index, target in enumerate(targets):
                if index >= len(current):
                    break
                old = current[index]
                if old == target:
                    continue
                # 只有确认是旧的 cN 占位名才改名，避免误改用户的表
                if old != f"c{index}":
                    continue
                try:
                    self._conn.execute(
                        f'ALTER TABLE "{table}" '
                        f'RENAME COLUMN "{old}" TO "{target}"')
                    changed += 1
                except Exception as e:
                    logger.error(
                        f"列改名失败 {table}.{old} → {target}: {e}")
            self._conn.execute(
                "UPDATE _datasets SET sql_columns = ? WHERE name = ?",
                ("\x1f".join(targets), name))
        if changed:
            self._conn.commit()
            logger.info(f"已完成 {changed} 个物理列名拼音化")

    def _meta_get(self, cursor, key):
        row = cursor.execute(
            "SELECT table_name, columns, sql_columns FROM _datasets "
            "WHERE name = ?", (key,)).fetchone()
        if not row:
            return None
        columns = str(row[1]).split("\x1f") if row[1] else []
        sql_columns = str(row[2]).split("\x1f") if row[2] else []
        if len(sql_columns) != len(columns):
            sql_columns = _column_names(columns)
        return row[0], columns, sql_columns

    def _meta_put(self, cursor, key, table, columns, sql_columns, row_count,
                  revision):
        cursor.execute(
            """INSERT INTO _datasets
                   (name, table_name, columns, sql_columns, row_count,
                    revision, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(name) DO UPDATE SET
                   table_name  = excluded.table_name,
                   columns     = excluded.columns,
                   sql_columns = excluded.sql_columns,
                   row_count   = excluded.row_count,
                   revision    = excluded.revision,
                   updated_at  = excluded.updated_at""",
            (key, table, "\x1f".join(columns), "\x1f".join(sql_columns),
             row_count, revision,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    # ==================== 读写 ====================

    def read_df(self, path_or_key):
        """读取数据集为 DataFrame；不存在时返回空 DataFrame"""
        key = self._key(path_or_key)
        if not key:
            return pd.DataFrame()
        with self._lock:
            cursor = self._conn.cursor()
            meta = self._meta_get(cursor, key)
            if meta is None:
                return pd.DataFrame()
            table, columns, sql_columns = meta
            if not columns:
                return pd.DataFrame(columns=[])
            col_sql = ", ".join(f'"{c}"' for c in sql_columns)
            try:
                df = pd.read_sql_query(
                    f'SELECT {col_sql} FROM "{table}" ORDER BY _rid',
                    self._conn)
            except Exception as e:
                logger.error(f"读取数据集 {key} 失败: {e}")
                return pd.DataFrame()
        df.columns = columns
        return self._normalize(df)

    @staticmethod
    def _normalize(df):
        """让空值表现与旧版 ``keep_default_na=False`` 一致（空单元格 → ''）"""
        for col in df.columns:
            series = df[col]
            try:
                if series.dtype == object or pd.api.types.is_string_dtype(
                        series):
                    if series.isna().any():
                        df[col] = series.fillna("")
            except Exception:
                continue
        return df

    def write_df(self, path_or_key, df):
        """整表覆盖写入数据集，返回是否成功"""
        key = self._key(path_or_key)
        if not key:
            logger.error("写入数据集失败：数据集名称为空")
            return False
        if df is None:
            df = pd.DataFrame()
        if not isinstance(df, pd.DataFrame):
            df = pd.DataFrame(df)

        # 丢掉缓存 / 统计过程中产生的内部辅助列，避免写回脏列
        internal = [c for c in df.columns
                    if str(c) in _INTERNAL_COLUMNS]
        if internal:
            df = df.drop(columns=internal)

        # 账户ID / 债务ID 这类功能列，整列为空就不写进库
        df, _dropped = _strip_empty_columns(df)

        columns = [str(c) for c in df.columns]
        sql_columns = _column_names(columns)
        rows = list(df.itertuples(index=False, name=None))

        with self._lock:
            cursor = self._conn.cursor()
            try:
                base = _base_name(path_or_key)
                if base and base not in self._key_cache:
                    key = self._unique_key(cursor, base, key)
                meta = self._meta_get(cursor, key)
                if meta is None:
                    table = _table_name(key)
                    col_defs = ", ".join(f'"{c}"' for c in sql_columns)
                    cursor.execute(
                        f'CREATE TABLE IF NOT EXISTS "{table}" '
                        f'(_rid INTEGER PRIMARY KEY AUTOINCREMENT'
                        f'{", " + col_defs if col_defs else ""})')
                else:
                    table, old_columns, old_sql = meta
                    # 列可能增删改名，逐列对齐物理表结构
                    for index, target in enumerate(sql_columns):
                        if index < len(old_sql):
                            old = old_sql[index]
                            if old != target:
                                try:
                                    cursor.execute(
                                        f'ALTER TABLE "{table}" '
                                        f'RENAME COLUMN "{old}" TO "{target}"')
                                except Exception as e:
                                    logger.warning(
                                        f"列改名失败 {table}.{old}: {e}")
                        else:
                            cursor.execute(
                                f'ALTER TABLE "{table}" ADD COLUMN "{target}"')
                    # 本次不再落库的列（如整列为空的 账户ID）从物理表删掉
                    for extra in old_sql[len(sql_columns):]:
                        if self._column_is_blank(table, extra):
                            try:
                                cursor.execute(
                                    f'ALTER TABLE "{table}" '
                                    f'DROP COLUMN "{extra}"')
                                logger.info(f"清理空列: {table}.{extra}")
                            except Exception as e:
                                logger.debug(
                                    f"删除空列失败 {table}.{extra}: {e}")

                cursor.execute(f'DELETE FROM "{table}"')
                if rows and columns:
                    col_sql = ", ".join(f'"{c}"' for c in sql_columns)
                    placeholders = ", ".join("?" * len(columns))
                    cursor.executemany(
                        f'INSERT INTO "{table}" ({col_sql}) '
                        f'VALUES ({placeholders})',
                        ([_sql_value(v) for v in row] for row in rows))

                old_revision = self._revisions.get(key, 0)
                revision = old_revision + 1
                self._meta_put(cursor, key, table, columns, sql_columns,
                               len(rows), revision)
                self._remember_alias(cursor, path_or_key, key)
                self._conn.commit()
                self._revisions[key] = revision
                return True
            except Exception as e:
                self._conn.rollback()
                logger.error(f"写入数据集 {key} 失败: {e}")
                return False

    def exists(self, path_or_key):
        key = self._key(path_or_key)
        if not key:
            return False
        with self._lock:
            try:
                row = self._conn.execute(
                    "SELECT 1 FROM _datasets WHERE name = ?",
                    (key,)).fetchone()
                return row is not None
            except Exception as e:
                logger.error(f"判断数据集是否存在失败: {e}")
                return False

    def delete(self, path_or_key):
        key = self._key(path_or_key)
        if not key:
            return False
        with self._lock:
            try:
                cursor = self._conn.cursor()
                meta = self._meta_get(cursor, key)
                if meta is None:
                    return False
                cursor.execute(f'DROP TABLE IF EXISTS "{meta[0]}"')
                cursor.execute(
                    "DELETE FROM _datasets WHERE name = ?", (key,))
                self._conn.commit()
                self._revisions.pop(key, None)
                logger.info(f"已删除数据集: {key}")
                return True
            except Exception as e:
                self._conn.rollback()
                logger.error(f"删除数据集 {key} 失败: {e}")
                return False

    def list_datasets(self, suffix=None):
        """列出数据集名称（英文 key），可按后缀过滤（如 '_ledger'）"""
        with self._lock:
            try:
                names = [r[0] for r in self._conn.execute(
                    "SELECT name FROM _datasets ORDER BY name")]
            except Exception as e:
                logger.error(f"列出数据集失败: {e}")
                return []
        if suffix:
            names = [n for n in names if n.endswith(suffix)]
        return names

    def list_user_ledgers(self):
        """列出用户账本数据集，返回 ``[(显示名, 数据集key), ...]``

        显示名是对照表里的原始用户名（如 ``任江城``），key 是英文表名。
        """
        with self._lock:
            names = [r[0] for r in self._conn.execute(
                "SELECT name FROM _datasets ORDER BY name")]
        result = []
        for name in names:
            if not name.endswith("_ledger"):
                continue
            display = None
            with self._lock:
                row = self._conn.execute(
                    "SELECT alias FROM _aliases WHERE name = ? "
                    "ORDER BY length(alias) DESC LIMIT 1", (name,)).fetchone()
            if row and row[0]:
                display = row[0]
                for suffix in _SUFFIX_KEYS:
                    if display.endswith(suffix):
                        display = display[: -len(suffix)]
                        break
            result.append((display or name, name))
        return result

    def display_name(self, path_or_key):
        """数据集对应的原始中文名（查不到时返回英文 key）"""
        key = self._key(path_or_key)
        if not key:
            return ""
        base = _base_name(path_or_key)
        if base and base != key and not base.isascii():
            return dataset_display(base)
        with self._lock:
            row = self._conn.execute(
                "SELECT alias FROM _aliases WHERE name = ? "
                "ORDER BY length(alias) DESC LIMIT 1", (key,)).fetchone()
        if row and row[0]:
            return dataset_display(row[0])
        return key

    def dataset_rows(self, path_or_key):
        key = self._key(path_or_key)
        with self._lock:
            row = self._conn.execute(
                "SELECT row_count FROM _datasets WHERE name = ?",
                (key,)).fetchone()
        return int(row[0]) if row else 0

    def revision(self, path_or_key):
        """数据版本号：每次写入 +1，供上层缓存判断是否需要刷新"""
        key = self._key(path_or_key)
        if not key:
            return -1
        with self._lock:
            if key in self._revisions:
                return self._revisions[key]
            try:
                row = self._conn.execute(
                    "SELECT revision FROM _datasets WHERE name = ?",
                    (key,)).fetchone()
            except Exception:
                return -1
            value = int(row[0]) if row else 0
            self._revisions[key] = value
            return value

    def ensure_dataset(self, path_or_key, columns, overwrite=False):
        """确保数据集存在（不存在或 overwrite 时用空表初始化）"""
        if self.exists(path_or_key) and not overwrite:
            return True
        return self.write_df(path_or_key, pd.DataFrame(columns=list(columns)))

    # ==================== 备份 / 恢复 / 导出 ====================

    def backup_to(self, target_path):
        """用 sqlite 官方 backup 接口生成一致性快照"""
        os.makedirs(os.path.dirname(target_path) or ".", exist_ok=True)
        with self._lock:
            try:
                if os.path.exists(target_path):
                    os.remove(target_path)
                target = sqlite3.connect(target_path)
                try:
                    self._conn.backup(target)
                finally:
                    target.close()
                return True
            except Exception as e:
                logger.error(f"数据库备份失败: {e}")
                return False

    def restore_from(self, source_path, keys=None,
                     exclude_keys=("users", "login_history")):
        """从备份的 db 文件恢复数据集

        :param keys: 只恢复指定数据集（英文 key）；None 表示全部
        :param exclude_keys: 永不覆盖的数据集（保护账号安全）
        """
        if not os.path.exists(source_path):
            return []
        # 新旧备份里的数据集名都要能识别（中文名 → 英文 key）
        exclude = {self._key(k) for k in (exclude_keys or ())}
        restored = []
        try:
            source = sqlite3.connect(source_path)
        except Exception as e:
            logger.error(f"打开备份数据库失败: {e}")
            return []
        try:
            rows = source.execute(
                "SELECT name FROM _datasets ORDER BY name").fetchall()
            for (name,) in rows:
                key = self._key(name)
                if not key:
                    continue
                if keys is not None and key not in keys and name not in keys:
                    continue
                if key in exclude:
                    logger.info(f"恢复时跳过受保护数据集: {name}")
                    continue
                df = _read_df_from_conn(source, name)
                if df is None:
                    continue
                if self.write_df(key, df):
                    restored.append(key)
        except Exception as e:
            logger.error(f"恢复数据失败: {e}")
        finally:
            source.close()
        return restored

    def export_excel(self, path_or_key, target_path):
        """把数据集导出成 Excel（给用户看的文件）"""
        df = self.read_df(path_or_key)
        try:
            os.makedirs(os.path.dirname(target_path) or ".", exist_ok=True)
            df.to_excel(target_path, index=False)
            return True
        except Exception as e:
            logger.error(f"导出 Excel 失败 {target_path}: {e}")
            return False

    def snapshot_excel(self, target_dir, suffix_filter=None):
        """把所有数据集导出为 Excel 快照（用于备份目录可读化）"""
        os.makedirs(target_dir, exist_ok=True)
        saved = []
        for name in self.list_datasets(suffix_filter):
            target = os.path.join(target_dir, f"{name}.xlsx")
            if self.export_excel(name, target):
                saved.append(f"{name}.xlsx")
        return saved

    def vacuum(self):
        with self._lock:
            try:
                self._conn.execute("VACUUM")
                return True
            except Exception as e:
                logger.warning(f"VACUUM 失败: {e}")
                return False

    def close(self):
        with self._lock:
            try:
                # 退出前把 WAL 合并回主库，避免残留 -wal / -shm 文件
                try:
                    self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                except Exception as e:
                    logger.debug(f"WAL 合并失败: {e}")
                self._conn.commit()
                self._conn.close()
                logger.info("SQLite 连接已关闭")
            except Exception as e:
                logger.debug(f"关闭 SQLite 连接失败: {e}")

    # ==================== 旧版 Excel 迁移 ====================

    def migrate_legacy_excel(self, data_dir=None):
        """把旧版 xlsx 数据导入 SQLite，并归档旧文件"""
        data_dir = data_dir or self.data_dir
        if not os.path.isdir(data_dir):
            return []
        archive_dir = os.path.join(data_dir, ARCHIVE_DIR_NAME)
        migrated = []
        for filename in sorted(os.listdir(data_dir)):
            lower = filename.lower()
            if not lower.endswith((".xlsx", ".xls")):
                continue
            base = os.path.splitext(filename)[0]
            if base not in _LEGACY_EXACT and not base.endswith(
                    _LEGACY_SUFFIX):
                continue
            if self.exists(base):
                # 已经迁移过：直接归档旧文件，避免残留造成混淆
                self._archive_file(os.path.join(data_dir, filename),
                                   archive_dir)
                continue
            source = os.path.join(data_dir, filename)
            try:
                df = pd.read_excel(source, engine="openpyxl",
                                   keep_default_na=False)
            except Exception as e:
                logger.error(f"读取旧数据 {filename} 失败，保留原文件: {e}")
                continue
            if not isinstance(df, pd.DataFrame):
                continue
            df.columns = [str(c) for c in df.columns]
            if self.write_df(base, df):
                migrated.append(filename)
                logger.info(
                    f"旧版 Excel 已迁移到 SQLite: {filename} "
                    f"({len(df)} 行)")
                self._archive_file(source, archive_dir)
        if migrated:
            logger.info(f"共迁移 {len(migrated)} 个旧数据文件到 SQLite")
        return migrated

    @staticmethod
    def _archive_file(source, archive_dir):
        try:
            os.makedirs(archive_dir, exist_ok=True)
            target = os.path.join(archive_dir, os.path.basename(source))
            if os.path.exists(target):
                stamp = datetime.now().strftime("%Y%m%d%H%M%S")
                root, ext = os.path.splitext(target)
                target = f"{root}_{stamp}{ext}"
            shutil.move(source, target)
            logger.info(f"旧数据文件已归档: {target}")
        except Exception as e:
            logger.warning(f"归档旧数据文件失败 {source}: {e}")


def _read_df_from_conn(conn, name):
    """从一个裸连接里读出某数据集的 DataFrame（兼容旧备份的 c0..cN 列名）"""
    try:
        meta_columns = {r[1] for r in conn.execute(
            "PRAGMA table_info(_datasets)")}
        sql_expr = ("sql_columns" if "sql_columns" in meta_columns
                    else "NULL AS sql_columns")
        row = conn.execute(
            f"SELECT table_name, columns, {sql_expr} FROM _datasets "
            "WHERE name = ?", (name,)).fetchone()
        if not row:
            return None
        table = row[0]
        columns = str(row[1]).split("\x1f") if row[1] else []
        sql_columns = str(row[2]).split("\x1f") if row[2] else []
        if not columns:
            return pd.DataFrame()
        # 旧备份里没有 sql_columns，物理列还是 c0..cN
        physical = {r[1] for r in conn.execute(
            f'PRAGMA table_info("{table}")')}
        if len(sql_columns) != len(columns) or any(
                c not in physical for c in sql_columns):
            if all(f"c{i}" in physical for i in range(len(columns))):
                sql_columns = [f"c{i}" for i in range(len(columns))]
            else:
                sql_columns = _column_names(columns)
        col_sql = ", ".join(f'"{c}"' for c in sql_columns)
        df = pd.read_sql_query(
            f'SELECT {col_sql} FROM "{table}" ORDER BY _rid', conn)
        df.columns = columns
        return SqliteStore._normalize(df)
    except Exception as e:
        logger.error(f"从备份读取数据集 {name} 失败: {e}")
        return None


# ==================== 单例 ====================

_store = None
_store_lock = threading.Lock()


def get_store():
    global _store
    if _store is None:
        with _store_lock:
            if _store is None:
                _store = SqliteStore()
                atexit.register(close_store)
    return _store


def close_store():
    global _store
    if _store is not None:
        try:
            _store.close()
        finally:
            _store = None


# ==================== 便捷函数 ====================

def read_df(path_or_key):
    return get_store().read_df(path_or_key)


def write_df(path_or_key, df):
    return get_store().write_df(path_or_key, df)


def exists(path_or_key):
    return get_store().exists(path_or_key)


def delete(path_or_key):
    return get_store().delete(path_or_key)


def list_datasets(suffix=None):
    return get_store().list_datasets(suffix)


def list_user_ledgers():
    """所有用户账本数据集：``[(用户名, 数据集key), ...]``"""
    return get_store().list_user_ledgers()


def dataset_rows(path_or_key):
    return get_store().dataset_rows(path_or_key)


def display_name(path_or_key):
    """数据集的原始中文名（用于界面 / 提示文案）"""
    return get_store().display_name(path_or_key)


def revision(path_or_key):
    return get_store().revision(path_or_key)


def ensure_dataset(path_or_key, columns, overwrite=False):
    return get_store().ensure_dataset(path_or_key, columns, overwrite)


def backup_to(target_path):
    return get_store().backup_to(target_path)


def restore_from(source_path, keys=None, exclude_keys=("users", "login_history")):
    return get_store().restore_from(source_path, keys, exclude_keys)


def export_excel(path_or_key, target_path):
    return get_store().export_excel(path_or_key, target_path)


def snapshot_excel(target_dir, suffix_filter=None):
    return get_store().snapshot_excel(target_dir, suffix_filter)


def db_path():
    return get_store().db_path


def reload_legacy_excel():
    """手动触发旧数据迁移（供设置页调用）"""
    return get_store().migrate_legacy_excel()