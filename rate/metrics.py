"""评分指标、回合窗口与参考分布键。"""
import math
import re
from typing import Any, Mapping

import numpy as np

if __package__:
    from .scale_store import ScaleError
else:
    from scale_store import ScaleError


def round10(value: float) -> float:
    return float(np.round(float(value), 10))


def empirical_percentile(reference: np.ndarray, value: float) -> float:
    """冻结参考分布上的中点秩百分位，返回 0～1。"""
    ref = np.asarray(reference, dtype=float)
    if ref.ndim != 1 or len(ref) == 0:
        raise ScaleError("参考分布必须是非空一维数组。")
    left = np.searchsorted(ref, value, side="left")
    right = np.searchsorted(ref, value, side="right")
    return float((left + right) / (2 * len(ref)))


# 森秋幻境旧版参数映射
_OLD_RATE_METRICS = {
    "p_global": ("dmg", None, "dmg_rate", ("dmg_rate",)),
    "p_early": ("dmg_1_3", 3, "dmg_rate_3", ("dmg_rate_3",)),
    "p_mid": ("dmg_1_8", 8, "dmg_rate_8", ("dmg_rate_8",)),
    "p_transfer": ("transfer", None, "transfer_rate", ("transfer_rate",)),
    "p_transfer7": ("transfer_1_7", 7, "transfer_rate_7", ("transfer_rate_7",)),
    "p_move": ("move", None, "move_rate", ("move_rate",)),
    "p_healing": ("tret", None, "tret_rate", ("tret_rate",)),
}

_FULL_RATE_METRICS = {
    "p_dmg": ("dmg", "dmg_rate"),
    "p_transfer": ("transfer", "transfer_rate"),
    "p_move": ("move", "move_rate"),
    "p_tret": ("tret", "tret_rate"),
}

_TOTAL_FAMILIES = {"dmg", "transfer", "move", "tret"}
_WINDOW_RE = re.compile(
    r"^(?P<rate>p_)?(?P<family>dmg|transfer|move|tret)_"
    r"(?P<a>[1-9][0-9]*)_(?P<b>[1-9][0-9]*)$"
)


def _window_parts(metric: str):
    match = _WINDOW_RE.fullmatch(metric)
    if match is None:
        return None
    a = int(match.group("a"))
    b = int(match.group("b"))
    if a > b:
        raise ScaleError(f"区间参数 {metric} 的起始回合大于结束回合。")
    return bool(match.group("rate")), match.group("family"), a, b


class MetricReader:
    @staticmethod
    def number(row: Mapping[str, Any], key: str) -> float:
        if key not in row or row[key] is None or row[key] == "":
            raise ScaleError(f"缺少评分字段：{key}")
        try:
            value = float(row[key])
        except (TypeError, ValueError) as exc:
            raise ScaleError(f"评分字段 {key} 不是数值：{row[key]!r}") from exc
        if not math.isfinite(value):
            raise ScaleError(f"评分字段 {key} 不是有限数值。")
        return value

    def metric_value(
        self, metric: str, row: Mapping[str, Any], rounds: float,
        metadata: Mapping[str, Any]
    ) -> float:
        """计算单个指标的值。"""
        # 检查是否是机制特征（异变图书馆格式）
        features = metadata.get("features", [])
        feature_keys = {f["key"] for f in features} if features else set()

        if metric in feature_keys:
            # 机制特征：直接从 row 读取
            return self.number(row, metric)

        # 森秋幻境旧版特征
        custom = metadata.get("metric_specs", {}).get(metric)
        if custom is not None:
            return self._custom_metric(metric, row, rounds, custom)

        if metric == "p_injury" or metric == "negative_inj_rate_percentile":
            if "inj" in row:
                return -round10(self.number(row, "inj") / rounds)
            for key in ("neg_inj_rate", "negative_inj_rate"):
                if key in row:
                    return round10(self.number(row, key))
            return -round10(self.number(row, "inj_rate"))

        if metric in _OLD_RATE_METRICS:
            source, window, rate_field, _ = _OLD_RATE_METRICS[metric]
            if source in row:
                denominator = rounds if window is None else min(window, rounds)
                return round10(self.number(row, source) / denominator)
            return round10(self.number(row, rate_field))

        if metric in _FULL_RATE_METRICS:
            source, rate_field = _FULL_RATE_METRICS[metric]
            if source in row:
                return round10(self.number(row, source) / rounds)
            return round10(self.number(row, rate_field))

        if metric in _TOTAL_FAMILIES:
            return self.number(row, metric)

        parts = _window_parts(metric)
        if parts is not None:
            is_rate, family, a, b = parts
            if rounds < a:
                raise ScaleError(
                    f"本局 {rounds:g} 回合，无法计算从第 {a} 回合开始的 {metric}。"
                )
            value = self._interval_total(family, a, b, row)
            if not is_rate:
                return float(value)
            actual_window_length = min(b, rounds) - a + 1
            return round10(value / actual_window_length)

        raise ScaleError(f"未知评分指标：{metric}")

    def _custom_metric(
        self, metric: str, row: Mapping[str, Any], rounds: float,
        spec: Mapping[str, Any]
    ) -> float:
        value = self.number(row, spec["source"])
        transform = spec["transform"]
        if transform == "per_round":
            value = round10(value / rounds)
        elif transform == "first_n_rounds":
            value = round10(value / min(int(spec["window"]), rounds))
        elif transform == "raw":
            value = float(value)
        else:
            raise ScaleError(f"分项 {metric} 使用未知变换：{transform}")
        if spec.get("direction") == "lower":
            value = -value
        return float(value)

    def _interval_total(
        self, family: str, a: int, b: int, row: Mapping[str, Any]
    ) -> float:
        direct = f"{family}_{a}_{b}"
        if direct in row:
            return self.number(row, direct)
        if a > 1:
            later = f"{family}_1_{b}"
            earlier = f"{family}_1_{a - 1}"
            if later in row and earlier in row:
                return self.number(row, later) - self.number(row, earlier)
        raise ScaleError(
            f"缺少评分字段：{direct}；也无法由两个前缀累计字段相减得到。"
        )

    @staticmethod
    def reference_keys(
        metric: str, metadata: Mapping[str, Any]
    ) -> tuple[str, ...]:
        """获取指标的参考分布键。"""
        # 机制特征（异变图书馆）：支持两种键格式
        features = metadata.get("features", [])
        for f in features:
            if f["key"] == metric:
                hero_id = metadata.get("hero_id", "")
                # 格式1：{hero_id}__feature__{metric}（旧）
                # 格式2：feature__{metric}（新，train_scale.py 生成）
                return (f"{hero_id}__feature__{metric}", f"feature__{metric}")

        # 森秋幻境旧版
        custom = metadata.get("metric_specs", {}).get(metric)
        if custom is not None:
            return (custom["reference"],)
        if metric in _OLD_RATE_METRICS:
            return _OLD_RATE_METRICS[metric][3]
        if metric in _FULL_RATE_METRICS:
            return (_FULL_RATE_METRICS[metric][1],)
        if metric == "p_injury" or metric == "negative_inj_rate_percentile":
            return ("neg_inj_rate", "negative_inj_rate")
        if metric in _TOTAL_FAMILIES:
            return (f"{metric}_total",)
        parts = _window_parts(metric)
        if parts is not None:
            is_rate, family, a, b = parts
            kind = "rate" if is_rate else "total"
            return (f"{family}_{kind}_{a}_{b}",)
        return ()
