"""异变图书馆 v0.3。训练与线上评分共享相同的字段名和归一化方式。"""
from collections import defaultdict

import pandas as pd


HEROES = {
    "101": "帕露南", "102": "芬妮", "103": "阿兰娜", "104": "小町",
    "105": "派德曼", "106": "帕帕拉", "107": "恋", "108": "米米",
    "109": "Z3000", "110": "潘大猛", "111": "墨影", "112": "璐璐",
    "113": "姬梦枫", "114": "蓝海晴", "115": "美咲", "116": "娜蒂斯",
    "117": "茉莉", "118": "阿尔", "119": "星魅琉华", "120": "南希露",
    "121": "凛", "122": "梅加斯", "123": "姬梦朝", "124": "照",
    "125": "摩西", "126": "真梦梓", "127": "邦妮", "128": "玲玲",
    "129": "赛克斯", "130": "苍鲤", "301": "超绝最可爱天使酱", "302": "主播女孩",
    "303": "吉尔·斯汀雷", "304": "多萝西·海兹", "305": "远野汉娜", "306": "橘雪莉",
    "307": "二阶堂希罗", "308": "樱羽艾玛",
}

# 角色主动技能配置
ACTIVE_SKILLS = {
    "107": {"name": "熊孩子特权", "skill_ids": {"10702", "10703"}},
    "119": {"name": "无可阻挡", "skill_ids": {"11902", "11903"}},
    "123": {"name": "白泽赐福", "skill_ids": {"12302"}},
    "130": {"name": "把酒言欢", "skill_ids": {"13002"}},
}


def as_int(value, default=0):
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(str(value).strip()))
    except (TypeError, ValueError, OverflowError):
        return default


def as_float(value, default=0.0):
    try:
        if value is None or str(value).strip() == "":
            return default
        return float(str(value).strip())
    except (TypeError, ValueError, OverflowError):
        return default


def _events_by_player(frame, actor_key):
    groups = defaultdict(list)
    if frame is not None and not frame.empty:
        for event in frame.to_dict("records"):
            groups[str(event["replay_id"]), str(event.get(actor_key))].append(event)
    return groups


def _mechanism(hero, player_id, events, support):
    """只读取当局该玩家发起的事件。"""
    def category(name):
        return (e for e in events if e.get("category") == name)

    def early(event):
        return 1 <= as_int(event.get("round")) <= 7

    def skill_events():
        skill = ACTIVE_SKILLS[hero]
        return (e for e in events if str(e.get("skill_id")) in skill["skill_ids"]
                and skill["name"] in str(e.get("title")))

    if hero in ("107", "130"):
        return {"active_uses": sum(1 for _ in skill_events())}
    if hero == "109":
        return {"kills_1_7": sum(early(e) for e in category("kill"))}
    if hero == "112":
        return {"heal_amount": sum(as_float(e.get("heal_amount")) for e in category("heal"))}
    if hero == "114":
        return {
            "marked_damage_count": sum("虚弱印记" in str(e.get("title")) for e in category("damage")),
            "marked_kill_gold": sum(as_float(e.get("gold_delta")) for e in category("gold")
                                    if "虚弱印记" in str(e.get("title"))),
        }
    if hero in ("117", "305"):
        moves = [as_float(e.get("move_points")) for e in category("move") if early(e)]
        return {"avg_move_1_7": sum(moves) / max(len(moves), 1)}
    if hero in ("118", "126"):
        key = "card_grants" if hero == "118" else "teammate_card_grants_rule_linked"
        return {key: sum(e.get("support_kind") == "card_grant" for e in support)}
    if hero == "119":
        spans = {e["span_id"] for e in skill_events() if e.get("span_id")}
        return {"active_effective_damage": sum(
            as_float(e.get("effective_damage_dealt")) for e in category("damage")
            if e.get("span_id") in spans
        )}
    if hero == "123":
        rounds = {as_int(e.get("round")) for e in skill_events() if early(e)}
        return {"effective_fu_cards_1_7": sum(
            as_int(e.get("round")) in rounds and "符卡" in str(e.get("title"))
            for e in category("card")
        )}
    if hero == "124":
        return {"soul_link_other_grants": sum(
            "降神" in str(e.get("title")) and str(e.get("target_id")) != player_id
            for e in category("buff")
        )}
    return {}


class FeatureCalculator:
    def calculate(self, players_df, timeline_df, support_df=None) -> pd.DataFrame:
        timeline = _events_by_player(timeline_df, "player_id")
        support = _events_by_player(support_df, "actor_id")
        results = []
        for row in players_df.to_dict("records"):
            key = str(row["replay_id"]), str(row["player_id"])
            feature = {
                "replay_id": key[0],
                "player_id": key[1],
                "hero_id": str(as_int(row.get("hero_id"))),
                "hero_name": row.get("hero_name") or "",
                "nickname": row.get("nickname") or "",
                "rounds": as_int(row.get("round_count")),
            }
            for name in ("map_id", "difficulty", "team_win", "deaths", "kills"):
                feature[name] = as_int(row.get(name))
            for name in ("effective_damage", "transfer_gold", "move_points", "healing", "injured"):
                feature[name] = as_float(row.get(name))

            # v0.3 的三个历史字段虽带 1_7 后缀，原代码使用全局总量和实际回合数。
            rounds = max(feature["rounds"], 1)
            feature["avg_damage_1_7"] = feature["effective_damage"] / rounds
            feature["avg_transfer_1_7"] = feature["transfer_gold"] / rounds
            feature["avg_heal_1_7"] = feature["healing"] / rounds
            feature.update(_mechanism(feature["hero_id"], key[1], timeline[key], support[key]))
            results.append(feature)
        return pd.DataFrame(results)


def calculate_features(players_df, timeline_df, support_df=None) -> pd.DataFrame:
    return FeatureCalculator().calculate(players_df, timeline_df, support_df)
