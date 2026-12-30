"""文字和图片共用的评分结果。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class PlayerRating:
    nick: str
    hero: str
    score: float | None = None
    percentile: float | None = None
    usage: str = ""
    error: str | None = None


@dataclass(frozen=True)
class ReplayRating:
    replay_id: str
    map_id: int
    map_name: str
    scale_name: str
    players: tuple[PlayerRating, ...]
    difficulty: int = 3

    @property
    def note(self):
        return "生存分采用反推的四档规则" if self.map_id == 82017 else ""

    def as_text(self):
        lines = [f"回放 {self.replay_id}｜{self.map_name}｜{self.scale_name}"]
        for player in self.players:
            name = f"{player.nick}（{player.hero}）"
            if player.error is not None:
                lines.append(f"{name}：无法评分（{player.error}）")
                continue
            suffix = f"［{player.usage}］" if player.usage else ""
            lines.append(
                f"{name}：本局评分 {player.score:.2f}｜"
                f"同条件百分位 {player.percentile:.2f}%{suffix}"
            )
        if self.note:
            lines.append(self.note + "。")
        lines.append("百分位按同角色、同地图、同难度冻结样本计算，不代表长期实力或胜率。")
        return "\n".join(lines)
