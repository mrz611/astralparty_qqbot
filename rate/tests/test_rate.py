"""在 rate 的上一级运行 python -m unittest discover -s rate/tests。"""
import itertools
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from rate import rate_core as core
from rate.dex import dex_frames
from rate.parse_replay_82016 import features_from_report
from rate.scales_core import ScaleBank, ScaleError, empirical_percentile

RID = "1234567890123456"
SCALES = core.ROOT / "scales"


def library(heroes=(308, 307, 306, 128)):
    return dict(ReplayId=RID, MapId=82016, Difficulty=3, RoundCount=9, Players=[
        dict(Id=i, HeroId=h, Nickname=f"玩家{i}", EffectiveDamage=50, TransferGold=30,
             Healing=18, Deaths=1, Injured=13) for i, h in enumerate(heroes, 1)
    ])


def forest(heroes=(101, 103, 118, 303)):
    return dict(map_id=82017, difficulty=3, rounds=10, players=[
        dict(uid=i, hero_id=h, nick=f"玩家{i}",
             totals=dict(dmg=55, move=60, transfer=20, tret=10, inj=10, died=i-1),
             rounds=[dict(round=w, dmg=w, transfer=2, move=6, tret=1, gold=5)
                     for w in range(1, 11)]) for i, h in enumerate(heroes, 1)
    ])


class PipelineTest(unittest.TestCase):
    def test_invalid_id_never_downloads(self):
        with patch.object(core, "fetch_replay") as fetch:
            for invalid in ("../123", "0" * 15, "１" * 16):
                with self.assertRaises(RuntimeError):
                    core.score_replay(invalid)
            fetch.assert_not_called()

    def test_download_failure_does_not_retry(self):
        with patch.object(core, "fetch_replay", side_effect=RuntimeError("下载失败")) as fetch:
            self.assertIn("下载失败", core.rate_replay(RID))
            fetch.assert_called_once_with(RID)

    def test_dex_reused(self):
        with patch.object(core, "fetch_replay", return_value=b"data") as fetch, \
                patch.object(core, "read_dex", return_value=forest()) as dex, \
                patch.object(core, "run_parser") as cli:
            report = core.score_replay(RID)
            self.assertIsInstance(report, core.ReplayRating)
            self.assertTrue(all(p.score is not None for p in report.players))
            self.assertIn("反推", report.as_text())
            fetch.assert_called_once_with(RID)
            dex.assert_called_once_with(b"data", RID)
            cli.assert_not_called()

    def test_library_reuses_data_with_or_without_dex(self):
        for info in ({"map_id": 82016}, ImportError("review_build")):
            with patch.object(core, "fetch_replay", return_value=b"data") as fetch, \
                    patch.object(core, "read_dex", side_effect=[info]) as dex, \
                    patch.object(core, "run_parser", return_value=library()) as cli:
                report = core.score_replay(RID)
                self.assertEqual(report.map_id, 82016)
                self.assertEqual(len(report.players), 4)
                self.assertNotIn("反推", report.as_text())
                fetch.assert_called_once()
                cli.assert_called_once_with(b"data", RID)
                dex.assert_called_once()

    def test_map_detection(self):
        for actual, message in ((82014, "暂未配置"), (82017, "review_build"), (0, "缺少地图")):
            with patch.object(core, "read_dex", side_effect=ImportError), \
                    patch.object(core, "run_parser", return_value={"MapId": actual}):
                self.assertIn(message, core.score_bytes(b"data", RID))
        with patch.object(core, "read_dex", return_value={"map_id": 82016}), \
                patch.object(core, "run_parser", return_value={"MapId": 82017}):
            self.assertIn("不一致", core.score_bytes(b"data", RID))

    def test_independent_failures(self):
        with patch.object(core, "read_dex", return_value=forest((101, 999, 118, 107))):
            report = core.score_bytes(b"data", RID)
            self.assertEqual([p.error is not None for p in report.players], [False, True, False, False])
        with patch.object(core, "read_dex", return_value=forest(())):
            self.assertIn("没有解析到", core.score_bytes(b"data", RID))

    def test_healing_and_actor_isolation(self):
        r = library((308, 124))
        r["Timeline"] = {"Events": [
            dict(Category="buff", PlayerId=i, TargetId=1, Title="降神") for i in (1, 2)
        ]}
        df = features_from_report(r)
        self.assertEqual(df.iloc[0]["avg_heal_1_7"], 2)
        self.assertEqual(df.iloc[1]["soul_link_other_grants"], 1)

    def test_windows(self):
        info = forest((101,))
        info["players"][0]["rounds"] = [dict(round=r, dmg=r) for r in (1, 3, 3, 12)]
        row = dex_frames(info, RID, {})[1].iloc[0]
        self.assertEqual([row[f"dmg_1_{w}"] for w in (1, 2, 3, 10)], [1, 1, 7, 7])


class ScaleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = ScaleBank(SCALES)

    def test_all_scales(self):
        for map_id in (82016, 82017):
            folder = SCALES / f"{map_id}_v0.3"
            heroes = sorted(int(p.name) for p in folder.iterdir() if p.is_dir())
            if map_id == 82016:
                frame = features_from_report(library(heroes))
            else:
                frame = dex_frames(forest(heroes), RID, {})[1]
            self.assertEqual(len(frame), len(heroes))
            for row in frame.to_dict("records"):
                with self.subTest(map=map_id, hero=row["hero_id"]):
                    result = self.bank.score_one(row)
                    self.assertTrue(0 <= result["raw_score"] <= 1)
                    self.assertTrue(0 <= result["overall_percentile"] <= 100)

    def test_survival_tiers_and_weight(self):
        row = dex_frames(forest((118,)), RID, {})[1].iloc[0].to_dict()
        model, _ = self.bank._load(82017, 118)
        base = self.bank.score_one(dict(row, died=3))["raw_score"]
        for deaths, tier in enumerate((1, 2/3, 1/3, 0, 0)):
            result = self.bank.score_one(dict(row, died=deaths))
            self.assertEqual(result["components"]["survival_cap"], tier)
            self.assertAlmostEqual(result["raw_score"], base + model["formula"]["survival_cap"] * tier)
        for bad in ({"difficulty": 1}, {"rounds": 0}, {"died": -1}, {"died": 0.5}):
            with self.assertRaises(ScaleError):
                self.bank.score_one({**row, **bad})

    def test_frozen_118_scores_fit_four_tiers(self):
        # 只验证冻结总分可由这四档重建。参考数组没有保留每局的原始倒地次数。
        model, ref = self.bank._load(82017, 118)
        terms = []
        for metric, weight in model["formula"].items():
            if metric == "survival_cap":
                terms.append([weight * n / 3 for n in range(4)])
            else:
                values = ref[metric.replace("p_transfer_", "transfer_rate_")]
                terms.append([weight * empirical_percentile(values, v) for v in np.unique(values)])
        candidates = np.array([sum(t) for t in itertools.product(*terms)])
        for score in np.unique(ref["raw_score"]):
            self.assertLess(np.min(np.abs(candidates - score)), 1e-12)

    def test_version_selection_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "82016_v0.9").mkdir()
            hero = root / "82016_v0.10" / "101"
            hero.mkdir(parents=True)
            bank = ScaleBank(root)
            self.assertTrue(bank.get_scale_name(82016).endswith("v0.10"))
            (hero / "model.json").write_text(json.dumps({"formula": {"a": 1}}))
            np.savez(hero / "reference.npz", final=[2, 1])
            with self.assertRaisesRegex(ScaleError, "升序"):
                bank._load(82016, 101)

    def test_ties(self):
        self.assertEqual(empirical_percentile(np.array([0, 1, 1, 2]), 1), 0.5)
