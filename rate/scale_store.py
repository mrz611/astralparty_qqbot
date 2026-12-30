"""发现各地图的最高数字版本，按需加载并校验冻结量表。"""
import json
import re
from pathlib import Path
from zipfile import BadZipFile

import numpy as np


class ScaleError(ValueError):
    """输入数据或量表文件不符合评分要求。"""


# 地图名称映射
MAP_NAMES = {
    82017: "森秋幻境",
    82016: "异变图书馆",
}


def _version_key(version: str):
    return tuple(map(int, version.split(".")))


class ScaleRepository:
    """按 map_id + hero_id 懒加载并缓存角色量表。"""

    def __init__(self, scale_root: str | Path):
        self.scale_root = Path(scale_root).resolve()
        if not self.scale_root.is_dir():
            raise ScaleError(f"量表目录不存在：{self.scale_root}")
        self._cache: dict[tuple[int, int], tuple[dict, dict]] = {}
        self._map_versions: dict[int, str] | None = None

    def _discover_map_versions(self) -> dict[int, str]:
        """扫描 scales/ 下所有 <map_id>_v<version> 文件夹。"""
        if self._map_versions is not None:
            return self._map_versions

        versions = {}
        for d in self.scale_root.iterdir():
            if not d.is_dir():
                continue
            m = re.match(r"^(\d+)_v(\d+(?:\.\d+)*)$", d.name)
            if m:
                map_id = int(m.group(1))
                version = m.group(2)
                # 如果同一地图有多个版本，取最新（按版本号排序）
                if map_id not in versions or _version_key(version) > _version_key(versions[map_id]):
                    versions[map_id] = version

        self._map_versions = versions
        return versions

    def get_scale_name(self, map_id: int) -> str:
        """获取指定地图的量表显示名称。"""
        versions = self._discover_map_versions()
        if map_id not in versions:
            return f"地图{map_id}（未配置量表）"
        version = versions[map_id]
        map_name = MAP_NAMES.get(map_id, f"地图{map_id}")
        return f"{map_name} v{version}"

    def get_supported_maps(self) -> list[int]:
        """返回所有已配置量表的地图ID列表。"""
        return sorted(self._discover_map_versions().keys())

    def _find_hero_dir(self, map_id: int, hero_id: int) -> Path:
        """查找指定地图+角色的量表目录。"""
        versions = self._discover_map_versions()
        if map_id not in versions:
            raise ScaleError(
                f"地图 {map_id} 未配置量表。已配置：{list(versions.keys())}"
            )

        version = versions[map_id]
        map_dir = self.scale_root / f"{map_id}_v{version}"
        hero_dir = map_dir / str(hero_id)

        if not hero_dir.is_dir():
            raise ScaleError(
                f"角色 {hero_id} 在地图 {map_id} v{version} 中无量表"
            )

        return hero_dir

    def _load(self, map_id: int, hero_id: int) -> tuple[dict, dict]:
        """加载指定地图+角色的量表。"""
        key = (map_id, hero_id)
        if key in self._cache:
            return self._cache[key]

        try:
            loaded = self._read(map_id, hero_id)
        except ScaleError:
            raise
        except (OSError, ValueError, TypeError, EOFError, BadZipFile) as exc:
            raise ScaleError(f"地图 {map_id} 角色 {hero_id} 的量表读取失败") from exc
        self._cache[key] = loaded
        return loaded

    def _read(self, map_id, hero_id):
        hero_dir = self._find_hero_dir(map_id, hero_id)

        # 读取 model.json
        model_path = hero_dir / "model.json"
        if not model_path.exists():
            raise ScaleError(f"缺少 model.json：{hero_dir}")

        with model_path.open("r", encoding="utf-8-sig") as f:
            metadata = json.load(f)

        if not isinstance(metadata, dict) or not isinstance(metadata.get("formula"), dict) or not metadata["formula"]:
            raise ScaleError(f"角色 {hero_id} 缺少有效评分公式。")
        if int(metadata.get("map_id", map_id)) != map_id or int(metadata.get("hero_id", hero_id)) != hero_id:
            raise ScaleError(f"量表与目录不匹配：{map_id}/{hero_id}")

        # 读取 reference.npz
        ref_path = hero_dir / "reference.npz"
        if not ref_path.exists():
            raise ScaleError(f"缺少 reference.npz：{hero_dir}")

        with np.load(ref_path, allow_pickle=False) as data:
            references = {k: np.asarray(data[k], dtype=float) for k in data.files}

        # 验证参考分布
        if "raw_score" not in references and "final" not in references:
            # 尝试找主分数键
            main_keys = [k for k in references if k.endswith("_final")]
            if not main_keys:
                raise ScaleError(f"角色 {hero_id} 缺少主分数参考分布。")

        for k, v in references.items():
            if v.ndim != 1 or len(v) == 0:
                raise ScaleError(f"参考数组 {k} 不是非空一维数组。")
            if not np.all(np.isfinite(v)):
                raise ScaleError(f"参考数组 {k} 含非有限值。")
            if np.any(v[1:] < v[:-1]):
                raise ScaleError(f"参考数组 {k} 未按升序排列。")
            v.flags.writeable = False
        return metadata, references
