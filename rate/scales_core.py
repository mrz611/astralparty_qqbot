"""量表评分入口。按地图分别合成机制分和生存分。"""
import math
from typing import Any, Mapping

if __package__:
    from .metrics import MetricReader, empirical_percentile, round10
    from .scale_store import MAP_NAMES, ScaleError, ScaleRepository
else:
    from metrics import MetricReader, empirical_percentile, round10
    from scale_store import MAP_NAMES, ScaleError, ScaleRepository


class ScaleBank(ScaleRepository):
    _reader = MetricReader()
    _number = staticmethod(MetricReader.number)

    def score_one(self, row: Mapping[str, Any]) -> dict[str, Any]:
        """评分单局单玩家。"""
        hero_id = int(self._number(row, "hero_id"))
        map_id = int(self._number(row, "map_id"))

        metadata, references = self._load(map_id, hero_id)

        difficulty = int(self._number(row, "difficulty"))
        expected = int(metadata.get("difficulty", 3))
        if difficulty != expected:
            raise ScaleError(
                f"量表仅支持难度 {expected}，本局为 {difficulty}。"
            )

        rounds = self._number(row, "rounds")
        if rounds <= 0:
            raise ScaleError("rounds 必须大于 0。")
        minimum_rounds = int(metadata.get("minimum_rounds", 1))
        if rounds < minimum_rounds:
            raise ScaleError(
                f"角色 {hero_id} 的量表要求至少 {minimum_rounds} 回合，"
                f"本局为 {rounds:g} 回合。"
            )

        components: dict[str, float] = {}
        metrics: dict[str, float] = {}
        formula = metadata.get("formula", {})

        weighted = 0.0
        for metric, weight_value in formula.items():
            weight = float(weight_value)
            if not math.isfinite(weight):
                raise ScaleError(f"角色 {hero_id} 的 {metric} 权重不是有限数值。")
            if metric in ("survival_cap", "death_component"):
                value = component = self._survival_component(row, metric)
            else:
                value = self._reader.metric_value(metric, row, rounds, metadata)
                keys = self._reader.reference_keys(metric, metadata)
                ref = next((references[k] for k in keys if k in references), None)
                if ref is None:
                    raise ScaleError(f"角色 {hero_id} 缺少 {metric} 对应的参考分布：{keys}。")
                component = empirical_percentile(ref, value)
            metrics[metric] = value
            components[metric] = component
            weighted += weight * component

        if map_id == 82016:
            survival = self._library_survival(row, references, rounds)
            components["survival"] = survival
            sw = float(metadata.get("survival_weight", 0.2))
            mw = float(metadata.get("mechanism_weight", 1.0 - sw))
            raw_score = mw * weighted + sw * survival
        else:
            # 森秋的公式已包含生存权重，不能再做一次图书馆的生存合成。
            raw_score = weighted
        if not math.isfinite(raw_score):
            raise ScaleError("评分结果不是有限数值。")

        # 主分数参考键（支持多种格式）
        hero_id_str = str(hero_id)
        final_keys = [k for k in references if k.endswith("_final")]
        if f"{hero_id_str}__final" in references:
            main_ref = references[f"{hero_id_str}__final"]
        elif "raw_score" in references:
            main_ref = references["raw_score"]
        elif "final" in references:
            main_ref = references["final"]
        elif final_keys:
            main_ref = references[final_keys[0]]
        else:
            raise ScaleError(f"角色 {hero_id} 缺少主分数参考分布。")

        overall_percentile = 100.0 * empirical_percentile(main_ref, raw_score)

        # 获取地图和量表名称
        scale_name = metadata.get("scale_name", self.get_scale_name(map_id))
        map_name = metadata.get("map_name", MAP_NAMES.get(map_id, f"地图{map_id}"))

        return {
            "scale_id": metadata.get("scale_id", ""),
            "version": metadata.get("version", ""),
            "hero_id": hero_id,
            "hero_name": metadata.get("hero_name", ""),
            "role_type": metadata.get("role_type", ""),
            "map_id": map_id,
            "map_name": map_name,
            "difficulty": difficulty,
            "raw_score": float(raw_score),
            "overall_percentile": float(overall_percentile),
            "components": components,
            "metrics": metrics,
            "reference_rows": metadata.get("reference_rows", 0),
            "reference_unique_uids": metadata.get("reference_unique_uids", 0),
            "sample_confidence": metadata.get("sample_confidence", "未标注"),
            "status": metadata.get("status", ""),
            "usage_label": metadata.get("usage_label", ""),
            "usage_warning": metadata.get("usage_warning", ""),
            "scale_name": scale_name,
        }

    @staticmethod
    def _survival_component(row, metric):
        if metric in row:
            value = MetricReader.number(row, metric)
            if not 0 <= value <= 1:
                raise ScaleError(f"{metric} 必须介于 0 和 1 之间。")
            return value
        if metric == "survival_cap":
            # 从森秋 v0.3 冻结分布反推的四档规则，见 README 中的验证范围。
            deaths = MetricReader.number(row, "died" if "died" in row else "deaths")
            if deaths < 0 or not deaths.is_integer():
                raise ScaleError("倒地次数必须是非负整数。")
            return max(0, 3 - int(deaths)) / 3
        raise ScaleError(f"缺少已计算的生存分项 {metric}")

    def _library_survival(self, row, references, rounds):
        if "injured" not in references or "deaths" not in references:
            raise ScaleError("缺少受伤或倒地参考分布。")
        injury = self._number(row, "injured") / rounds
        death = self._number(row, "deaths") / rounds
        injury_part = 1 - empirical_percentile(references["injured"], injury)
        death_part = 1 - empirical_percentile(references["deaths"], death)
        return (injury_part + death_part) / 2

    def score_many(self, rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        """逐行评分；一局四行即返回四个独立结果。"""
        return [self.score_one(row) for row in rows]
