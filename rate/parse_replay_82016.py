"""异变图书馆的 C# 解析器及报表转换。"""
import json
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

if __package__:
    from .feature_calculator import calculate_features
    from .replay_io import fetch_replay, validate_id
else:
    from feature_calculator import calculate_features
    from replay_io import fetch_replay, validate_id

ROOT = Path(__file__).resolve().parent
PARSER_PATH = ROOT / "parser" / "linux-x64" / "AstralParty.Replay.Cli"


def run_parser(bin_data: bytes, replay_id: str) -> dict:
    """运行 C# 解析器，返回 JSON 报告。"""
    replay_id = validate_id(replay_id)
    if not PARSER_PATH.exists():
        raise RuntimeError(f"解析器不存在：{PARSER_PATH}")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir = Path(tmpdir)
        bin_path = tmpdir / f"{replay_id}.bin"
        json_path = tmpdir / f"{replay_id}.json"

        # 写入回放文件
        bin_path.write_bytes(bin_data)

        # 运行解析器
        result = subprocess.run(
            [str(PARSER_PATH), str(bin_path), str(json_path)],
            capture_output=True,
            timeout=60,
            cwd=PARSER_PATH.parent,
        )

        if result.returncode != 0:
            stderr = result.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"解析器运行失败：{stderr[-500:]}")

        if not json_path.exists():
            stdout = result.stdout.decode("utf-8", errors="replace")
            raise RuntimeError(f"解析器未生成输出：{stdout[:500]}")

        # 读取 JSON
        with open(json_path, "r", encoding="utf-8") as f:
            return json.load(f)


def json_to_dataframes(report: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """把解析器 JSON 输出转成 DataFrame。"""
    replay_id = str(report.get("ReplayId", ""))

    players = []
    for p in report.get("Players") or []:
        players.append({
            "replay_id": replay_id,
            "player_id": p.get("Id"),
            "nickname": p.get("Nickname"),
            "hero_id": p.get("HeroId"),
            "hero_name": p.get("HeroName"),
            "map_id": report.get("MapId"),
            "difficulty": report.get("Difficulty"),
            "round_count": report.get("RoundCount"),
            "team_win": int(report.get("ResultText", "") == "胜利"),
            "effective_damage": p.get("EffectiveDamage", 0),
            "transfer_gold": p.get("TransferGold", 0),
            "healing": p.get("Healing", 0),
            "kills": p.get("Kills", 0),
            "move_points": p.get("MovePoints", 0),
            "injured": p.get("Injured", 0),
            "deaths": p.get("Deaths", 0),
        })
    players_df = pd.DataFrame(players)

    events = (report.get("Timeline") or {}).get("Events") or []
    timeline = []
    for e in events:
        timeline.append({
            "replay_id": replay_id,
            "event_id": e.get("Id"),
            "frame_index": e.get("FrameIndex"),
            "round": e.get("Round"),
            "player_id": e.get("PlayerId"),
            "player_name": e.get("PlayerName"),
            "target_id": e.get("TargetId"),
            "target_name": e.get("TargetName"),
            "category": e.get("Category"),
            "title": e.get("Title"),
            "detail": e.get("Detail"),
            "span_id": e.get("SpanId"),
            "move_points": e.get("MovePoints", 0),
            "damage_dealt": e.get("DamageDealt", 0),
            "effective_damage_dealt": e.get("EffectiveDamageDealt", 0),
            "heal_amount": e.get("HealAmount", 0),
            "gold_delta": e.get("GoldDelta", 0),
            "transfer_amount": e.get("TransferAmount", 0),
            "skill_id": e.get("SkillId", 0),
            "buff_id": e.get("BuffId", 0),
            "card_id": e.get("CardId", 0),
        })
    timeline_df = pd.DataFrame(timeline)

    support = []
    player_ids = {p["player_id"] for p in players}
    actions = report.get("ActionLedger") or []

    # SelectCardC2S (5403) 供牌
    for a in actions:
        if a.get("ActionId") != 5403 or a.get("DecodeStatus") != "decoded":
            continue
        try:
            data = json.loads(a.get("DecodedJson") or "{}")
        except (ValueError, TypeError):
            continue
        if not isinstance(data, dict):
            continue
        actor = a.get("PlayerId")
        target = data.get("targetPlayerId")
        if actor and target and actor != target and target in player_ids:
            support.append({
                "replay_id": replay_id,
                "actor_id": actor,
                "target_id": target,
                "support_kind": "card_grant",
                "skill_id": data.get("skillId", 0),
            })

    # 转账和治疗（从 timeline 事件）
    for e in events:
        actor = e.get("PlayerId")
        target = e.get("TargetId")
        category = e.get("Category", "")
        if category not in ("transfer", "heal"):
            continue
        if actor and target and actor != target and target in player_ids:
            support.append({
                "replay_id": replay_id,
                "actor_id": actor,
                "target_id": target,
                "support_kind": category,
                "value": e.get("TransferAmount" if category == "transfer" else "HealAmount", 0),
            })

    support_df = pd.DataFrame(support)

    return players_df, timeline_df, support_df


def features_from_report(report: dict) -> pd.DataFrame:
    if int(report["MapId"]) != 82016:
        raise ValueError("异变图书馆解析器收到了其他地图的回放")
    return calculate_features(*json_to_dataframes(report))


def parse_replay_82016(replay_id: str) -> pd.DataFrame:
    """兼容原来直接传回放号的用法。"""
    return features_from_report(run_parser(fetch_replay(replay_id), replay_id))


if __name__ == "__main__":
    import sys
    print(parse_replay_82016(sys.argv[1]))
