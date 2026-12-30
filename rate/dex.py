"""森秋幻境的 Dex 报表与累计窗口。"""
import pandas as pd

KEY = ["replay_id", "uid"]
COLUMNS = ["kill", "dmg", "inj", "gold", "transfer", "tret", "move"]
MAX_WINDOW = 10


def read_dex(data: bytes, replay_id: str) -> dict:
    import review_build
    return review_build.build_review(data, replay_id)


def dex_frames(parsed, replay_id, hero_names):
    player_rows, round_rows = [], []
    for player in parsed.get("players") or []:
        totals = player.get("totals") or {}
        player_rows.append({
            "replay_id": replay_id,
            "uid": player.get("uid"),
            "nick": player.get("nick"),
            "hero_id": player.get("hero_id"),
            "hero_name": hero_names.get(player.get("hero_id"), "")
                or f'#{player.get("hero_id")}',
            "map_id": int(parsed["map_id"]),
            "difficulty": parsed.get("difficulty"),
            "rounds": parsed.get("rounds"),
            "died": totals.get("died", totals.get("deaths", 0)),
            "boss": totals.get("boss", 0),
            "dmg": totals.get("dmg"),
            "transfer": totals.get("transfer"),
            "move": totals.get("move"),
            "tret": totals.get("tret"),
            "inj": totals.get("inj"),
        })
        for round_row in player.get("rounds") or []:
            round_rows.append({
                "replay_id": replay_id,
                "uid": player.get("uid"),
                "round": round_row.get("round"),
                "kill": round_row.get("kill"),
                "dmg": round_row.get("dmg"),
                "inj": round_row.get("inj"),
                "gold": round_row.get("gold"),
                "transfer": round_row.get("transfer"),
                "tret": round_row.get("tret"),
                "move": round_row.get("move"),
                "deaths": round_row.get("deaths", 0),
                "boss": int(bool(round_row.get("boss"))),
            })

    players_df = pd.DataFrame(player_rows)
    rounds_df = pd.DataFrame(round_rows)

    # 计算窗口特征
    features_df = _compute_window_features(players_df, rounds_df)
    return players_df, features_df


def _compute_window_features(players_df, rounds_df):
    """按玩家和回合先汇总一次，再按回合做前缀和。短局沿用最后一轮累计。"""
    if rounds_df.empty or players_df.empty:
        return players_df

    rounds = rounds_df.copy()
    rounds["round"] = pd.to_numeric(rounds["round"], errors="raise").clip(lower=1)
    rounds = rounds[rounds["round"] <= MAX_WINDOW]
    if rounds.empty or rounds["uid"].isna().all():
        return players_df
    rounds[COLUMNS] = rounds[COLUMNS].apply(pd.to_numeric, errors="raise")
    totals = rounds.groupby(KEY + ["round"])[COLUMNS].sum().unstack("round")
    windows = range(1, MAX_WINDOW + 1)
    columns = {}
    for name in COLUMNS:
        prefix = totals[name].reindex(columns=windows).fillna(0).cumsum(axis=1)
        for w in windows:
            columns[f"{name}_1_{w}"] = prefix[w]
    for w in windows:
        columns[f"conv_1_{w}"] = columns[f"dmg_1_{w}"] / (columns[f"gold_1_{w}"] + 1)
    return players_df.join(pd.DataFrame(columns), on=KEY)
