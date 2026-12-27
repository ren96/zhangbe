# -*- coding: utf-8 -*-
"""统计计算服务 - 统一处理所有统计 / 汇总 / 聚合逻辑

设计目标：
1. 消除 ledger_statistics.py 中大量重复的数据加载 / 聚合代码
2. 使用向量化 + 单次遍历，显著减少 pandas 运算次数
3. 纯函数式接口（不修改入参），天然线程安全
4. 提供 period 过滤统一入口

核心 API：
- ensure_clean_df(df)                → 规范化金额 / 日期 / 类型（含 _dt/_year/_month）
- filter_by_period(df, **kw)          → 按年 / 月 / 日 / 日期范围过滤
- summarize(df)                       → 一次性计算所有维度汇总
- monthly_breakdown(df, year)         → 年度按月×类型透视
- monthly_totals(df, year)            → 12 个月完整列表

约定：
- 入参 df 允许为空；所有函数对空数据安全
- 返回的 df 是副本；返回的 Series 已按金额降序
- `_dt` / `_year` / `_month` / `_day` 是内部辅助列，请勿依赖列名稳定

★ 修复20：_extract 单值场景不再丢失统计。
"""

from dataclasses import dataclass, field
from typing import Optional

import pandas as pd
import logging

logger = logging.getLogger(__name__)

RECORD_TYPES = ("收入", "支出", "债务", "还款")

_DEFAULT_COLS = [
    "记录ID", "类型", "金额", "分类", "日期",
    "支付方式", "时间", "创建时间", "用户名",
]


# ============================================================
# 数据容器
# ============================================================

@dataclass
class StatsSummary:
    """单期统计结果（一次遍历算出全部维度）"""

    total_income: float = 0.0
    total_expense: float = 0.0
    total_debt: float = 0.0
    total_repayment: float = 0.0

    income_by_category: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    expense_by_category: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    debt_by_category: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    repayment_by_category: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))

    income_by_payment: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    expense_by_payment: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    debt_by_payment: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    repayment_by_payment: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    payment_frequency: pd.Series = field(default_factory=lambda: pd.Series(dtype=int))

    record_count: int = 0
    is_empty: bool = True

    @property
    def balance(self) -> float:
        return self.total_income - self.total_expense

    def as_dict(self) -> dict:
        """兼容旧调用方（按 dict 访问）"""
        return {
            "total_income": self.total_income,
            "total_expense": self.total_expense,
            "total_debt": self.total_debt,
            "total_repayment": self.total_repayment,
            "balance": self.balance,
            "income_by_category": self.income_by_category,
            "expense_by_category": self.expense_by_category,
            "debt_by_category": self.debt_by_category,
            "repayment_by_category": self.repayment_by_category,
            "income_by_payment": self.income_by_payment,
            "expense_by_payment": self.expense_by_payment,
            "debt_by_payment": self.debt_by_payment,
            "repayment_by_payment": self.repayment_by_payment,
            "payment_frequency": self.payment_frequency,
            "record_count": self.record_count,
            "is_empty": self.is_empty,
        }


# ============================================================
# 清洗 & 过滤
# ============================================================

def ensure_clean_df(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    """规范化 df：金额转数值、日期解析、类型归一化

    关键优化：
    - 只在 `_dt` 不存在时执行 `pd.to_datetime`
    - 解析结果写入 `_dt` / `_year` / `_month` / `_day`，后续复用
    - 所有列操作向量化，无 Python 循环
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame(columns=_DEFAULT_COLS)

    df = df.copy()

    if "金额" in df.columns:
        df["金额"] = pd.to_numeric(df["金额"], errors="coerce").fillna(0.0)

    if "类型" in df.columns:
        df["类型"] = df["类型"].astype(str).str.strip()

    if "日期" in df.columns and "_dt" not in df.columns:
        df["日期"] = df["日期"].astype(str).str.strip()
        dt_series = pd.to_datetime(df["日期"], errors="coerce")
        df["_dt"] = dt_series
        df["_year"] = dt_series.dt.year
        df["_month"] = dt_series.dt.month
        df["_day"] = dt_series.dt.day

    return df


def filter_by_period(df: pd.DataFrame,
                     year: Optional[int] = None,
                     month: Optional[int] = None,
                     day: Optional[int] = None,
                     start_date: Optional[str] = None,
                     end_date: Optional[str] = None) -> pd.DataFrame:
    """按时间周期过滤（自动补做 clean）

    - year / month / day 可任意组合
    - start_date / end_date 为字符串（YYYY-MM-DD），走字符串比较，避免二次解析
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return df if isinstance(df, pd.DataFrame) else pd.DataFrame(columns=_DEFAULT_COLS)

    if "_dt" not in df.columns:
        df = ensure_clean_df(df)

    mask = df["_dt"].notna()
    if year is not None:
        mask &= (df["_year"] == year)
    if month is not None:
        mask &= (df["_month"] == month)
    if day is not None:
        mask &= (df["_day"] == day)
    if start_date:
        mask &= (df["日期"] >= start_date)
    if end_date:
        mask &= (df["日期"] <= end_date)

    return df[mask].copy()


# ============================================================
# 汇总
# ============================================================

def summarize(df: pd.DataFrame,
              by_category: bool = True,
              by_payment: bool = True) -> StatsSummary:
    """一次性计算所有维度汇总

    性能要点：
    - 使用 groupby(["类型", "分类"]) 单次遍历取代 N 次过滤 + sum
    - 空表直接返回空 Summary（不抛异常）
    """
    result = StatsSummary()

    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return result
    if "金额" not in df.columns or "类型" not in df.columns:
        return result

    result.is_empty = False
    result.record_count = len(df)

    # ---------- 按类型汇总（一次 groupby） ----------
    amount_by_type = df.groupby("类型", sort=False)["金额"].sum()
    result.total_income = float(amount_by_type.get("收入", 0.0))
    result.total_expense = float(amount_by_type.get("支出", 0.0))
    result.total_debt = float(amount_by_type.get("债务", 0.0))
    result.total_repayment = float(amount_by_type.get("还款", 0.0))

    # ---------- 分类透视 ----------
    if by_category and "分类" in df.columns:
        g_cat = df.groupby(["类型", "分类"], sort=False)["金额"].sum()
        result.income_by_category = _extract(g_cat, "收入")
        result.expense_by_category = _extract(g_cat, "支出")
        result.debt_by_category = _extract(g_cat, "债务")
        result.repayment_by_category = _extract(g_cat, "还款")

    # ---------- 支付方式透视 ----------
    if by_payment and "支付方式" in df.columns:
        g_pay = df.groupby(["类型", "支付方式"], sort=False)["金额"].sum()
        result.income_by_payment = _extract(g_pay, "收入")
        result.expense_by_payment = _extract(g_pay, "支出")
        result.debt_by_payment = _extract(g_pay, "债务")
        result.repayment_by_payment = _extract(g_pay, "还款")
        result.payment_frequency = df["支付方式"].value_counts()

    return result


def _extract(grouped: pd.Series, t: str) -> pd.Series:
    """从两级 groupby 结果中抽取指定类型，按金额降序

    ★ 修复20：类型只有一项分类时，pandas 可能返回标量而非 Series，
      原实现直接返回空 Series 导致该分类金额丢失。
      现改为将标量包装成单元素 Series，保证统计完整。
    """
    try:
        sub = grouped.loc[t]
    except KeyError:
        return pd.Series(dtype=float)

    if isinstance(sub, pd.Series):
        return sub.sort_values(ascending=False)

    # 单值情况：pandas 返回了标量（numpy.float64 / int / float）
    # 需要从 grouped.index 中反查分类名，构造单元素 Series
    cat_name = "未分类"
    try:
        for idx in grouped.index:
            if isinstance(idx, tuple) and len(idx) >= 2 and idx[0] == t:
                cat_name = idx[1]
                break
    except Exception:
        pass

    try:
        return pd.Series([float(sub)], index=[cat_name], dtype=float)
    except (TypeError, ValueError):
        return pd.Series(dtype=float)


# ============================================================
# 时间维度透视
# ============================================================

def monthly_breakdown(df: pd.DataFrame, year: int) -> pd.DataFrame:
    """返回该年的月度收支表

    index = 1..12 月份，columns = 类型（收入 / 支出 / 债务 / 还款）
    """
    sub = filter_by_period(df, year=year)
    if sub.empty:
        return pd.DataFrame()

    monthly = (
        sub.groupby(["_month", "类型"], sort=False)["金额"]
        .sum()
        .unstack(fill_value=0)
    )
    return monthly.reindex(range(1, 13), fill_value=0)


def monthly_totals(df: pd.DataFrame, year: int) -> list:
    """返回 12 个月完整统计列表：

    [{'month': 1, 'income': ..., 'expense': ..., 'debt': ...,
      'repayment': ..., 'balance': ...}, ...]
    """
    monthly = monthly_breakdown(df, year)
    if monthly.empty:
        return [
            {"month": m, "income": 0.0, "expense": 0.0,
             "debt": 0.0, "repayment": 0.0, "balance": 0.0}
            for m in range(1, 13)
        ]

    def _col(name: str) -> list:
        if name in monthly.columns:
            return monthly[name].tolist()
        return [0.0] * 12

    inc = _col("收入")
    exp = _col("支出")
    deb = _col("债务")
    rep = _col("还款")

    return [
        {
            "month": m,
            "income": float(inc[m - 1]),
            "expense": float(exp[m - 1]),
            "debt": float(deb[m - 1]),
            "repayment": float(rep[m - 1]),
            "balance": float(inc[m - 1] - exp[m - 1]),
        }
        for m in range(1, 13)
    ]


# ============================================================
# 便捷：一步得到「过滤 + 汇总」
# ============================================================

def summarize_period(df: pd.DataFrame,
                     year: Optional[int] = None,
                     month: Optional[int] = None,
                     day: Optional[int] = None,
                     start_date: Optional[str] = None,
                     end_date: Optional[str] = None,
                     by_category: bool = True,
                     by_payment: bool = True) -> StatsSummary:
    """先过滤再汇总，一站式调用"""
    period_df = filter_by_period(df, year=year, month=month, day=day,
                                 start_date=start_date, end_date=end_date)
    return summarize(period_df, by_category=by_category,
                     by_payment=by_payment)