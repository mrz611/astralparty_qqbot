"""机器人评分入口。下载、解析、评分均可分开调用。"""
import json
import logging
import sys
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path
from subprocess import TimeoutExpired

if not __package__:  # 保留 python rate/rate_core.py 的用法
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = Path(__file__).resolve().parent.name

from . import pilot, library10
from .dex import dex_frames, read_dex, _compute_window_features
from .models import PlayerRating, ReplayRating
from .parse_replay_82016 import features_from_report, run_parser
from .replay_io import CDN, fetch_replay, validate_id
from .scales_core import MAP_NAMES, ScaleBank, ScaleError

ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger(__name__)


@lru_cache(maxsize=4)
def _bank(root: Path):
    return ScaleBank(root)


def load_hero_names():
    names = {130: "苍鲤"}
    for path in sorted((ROOT / "scales").glob("*/*/model.json")):
        try:
            model = json.loads(path.read_text("utf-8-sig"))
            if model.get("hero_name"):
                names[int(model["hero_id"])] = model["hero_name"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            LOG.warning("未能读取角色名 %s", path)
    return names


HERO_NAMES = load_hero_names()


def parse_replay_dex(bin_data, replay_id):
    """兼容原接口。主流程直接使用已解析的 Dex 报表。"""
    return dex_frames(read_dex(bin_data, str(replay_id)), replay_id, HERO_NAMES)


def _parse(data, replay_id):
    """Dex 可用时复用其报表。C# 路径始终核验真实地图号。"""
    try:
        dex = read_dex(data, replay_id)
        map_id = int(dex.get("map_id") or 0)
    except Exception as exc:  # 外部引擎的异常类型不固定
        LOG.debug("Dex 解析不可用，尝试 C# 引擎", exc_info=True)
        dex_failure = "未找到 review_build" if isinstance(exc, ImportError) else "Dex 解析失败"
        map_id = 0
    else:
        dex_failure = "Dex 未返回地图信息"

    if map_id > 0 and map_id != 82016:
        return map_id, dex
    report = run_parser(data, replay_id)
    actual = int(report.get("MapId") or 0)
    if actual <= 0:
        raise ValueError("回放中缺少地图编号")
    if map_id and actual != map_id:
        raise ValueError(f"两种解析器的地图编号不一致（{map_id} / {actual}）")
    if actual == 82017:
        raise ValueError(f"森秋幻境需要 Dex 解析器（{dex_failure}）")
    return actual, report


def _usage_label(result):
    confidence = result.get("sample_confidence")
    if confidence == "低":
        return result.get("usage_label") or "实验性"
    if confidence == "中":
        return "谨慎使用"
    return ""


def _rate_player(row, bank):
    nick = str(row.get("nick") or row.get("nickname") or row.get("uid")
               or row.get("player_id") or "未知玩家")
    hero = str(row.get("hero_name") or f"#{row.get('hero_id', '?')}")
    try:
        result = bank.score_one(row)
    except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError, AttributeError) as exc:
        return PlayerRating(nick, hero, error=str(exc))
    return PlayerRating(
        nick, result["hero_name"] or hero,
        score=100.0 * result["raw_score"],
        percentile=result["overall_percentile"],
        usage=_usage_label(result),
    )


def score_bytes(data: bytes, replay_id, scales_path=None) -> ReplayRating | str:
    """对已下载的回放评分。不会请求网络。"""
    replay_id = validate_id(replay_id)
    try:
        bank = _bank(Path(scales_path or ROOT / "scales").resolve())
        map_id, parsed = _parse(data, replay_id)
        supported = bank.get_supported_maps()
        map_name = MAP_NAMES.get(map_id, f"地图{map_id}")
        if map_id not in supported:
            names = ", ".join(MAP_NAMES.get(m, str(m)) for m in supported)
            return f"回放 {replay_id}：{map_name} 暂未配置量表\n当前已配置：{names}"
        if map_id == 82017:
            _, features = dex_frames(parsed, replay_id, HERO_NAMES)
        elif map_id == 82016:
            features = features_from_report(parsed)
        else:
            return f"回放 {replay_id}：{map_name} 未配置特征提取器"
        if features.empty:
            return f"回放 {replay_id}：没有解析到可评分的玩家或回合数据"
        version = bank.get_scale_name(map_id)
        rows = features.to_dict("records")
        if map_id == 82016 and not scales_path and int(parsed['Difficulty']) == 3:
            source = {int(p['Id']):p for p in parsed['Players']}
            use = [int(row['hero_id']) in pilot.HEROES for row in rows]
            mixed = any(use) and not all(use)
            version = 'v1.2 / v1.0' if mixed else ('试验量表 v1.2' if all(use) else '综合量表 v1.0')
            ratings = []
            for row, active in zip(rows, use):
                h = int(row['hero_id'])
                name = str(row.get('nickname') or row['player_id'])
                if not active and h not in library10.HEROES:
                    ratings.append(PlayerRating(name, str(row.get('hero_name') or f'#{h}'), error='暂无独立量表'))
                    continue
                tag = 'v1.2' if active else 'v1.0'
                try:
                    engine = pilot if active else library10
                    result = engine.calculate(parsed, source[int(row['player_id'])])
                    hint = tag if mixed else ''
                    if not active:
                        meta = library10.model(h).meta
                        if meta['survival_weight'] >= 1:
                            hint = (hint+' 仅生存').strip()
                        elif meta.get('weak'):
                            hint = (hint+' 谨慎使用').strip()
                    ratings.append(PlayerRating(name, HERO_NAMES[h], float(result['final_score']),
                        float(result['overall_percentile'])*100, hint))
                except (KeyError, ValueError, TypeError, AttributeError, OSError, ArithmeticError) as err:
                    LOG.warning('%s %s %s: %s', tag, replay_id, h, type(err).__name__)
                    ratings.append(PlayerRating(name, HERO_NAMES[h], error='新版所需数据不完整'))
            players=tuple(ratings)
            if all(use):
                players=tuple(sorted(players,key=lambda p: -(p.score if p.score is not None else -1)))
        else:
            players=tuple(_rate_player(row, bank) for row in rows)
        return ReplayRating(replay_id, map_id, map_name, version,
                            players, int(features["difficulty"].iloc[0]))
    except (KeyError, ValueError, OSError, RuntimeError, TypeError, AttributeError,
            OverflowError, TimeoutExpired) as exc:
        LOG.debug("回放 %s 解析或评分失败", replay_id, exc_info=True)
        return f"回放 {replay_id}：无法评分（{exc}）"


def score_replay(replay_id, scales_path=None) -> ReplayRating | str:
    replay_id = validate_id(replay_id)
    try:
        data = fetch_replay(replay_id)
    except (OSError, RuntimeError, HTTPException) as exc:
        return f"回放 {replay_id}：{exc}"
    return score_bytes(data, replay_id, scales_path)


def rate_replay(replay_id, scales_path=None) -> str:
    result = score_replay(replay_id, scales_path)
    return result if isinstance(result, str) else result.as_text()


def main():
    import argparse
    cli = argparse.ArgumentParser(description="回放评分")
    cli.add_argument("replay_id", help="16 位回放号")
    cli.add_argument("--file", type=Path, help="直接使用本地 .bin 回放")
    args = cli.parse_args()
    try:
        if args.file:
            result = score_bytes(args.file.read_bytes(), args.replay_id)
        else:
            result = score_replay(args.replay_id)
    except (RuntimeError, OSError) as exc:
        cli.error(str(exc))
    if isinstance(result, str):
        cli.exit(1, result + "\n")
    print(result.as_text())


if __name__ == "__main__":
    main()
