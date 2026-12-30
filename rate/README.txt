星趴机器人评分模块 · 结构优化版
=================================

部署与自检
----------
压缩包顶层是 rate/，包含原版 Linux x64 解析器和两套 v0.3 冻结量表。
先备份原目录，在机器人项目副本解压验证，切换后重启机器人。不要复制旧缓存。
在 rate/ 上一级使用机器人自己的 Python 3.10 或更高版本环境运行

    python3 -m pip install -r rate/requirements.txt
    python3 -m unittest discover -s rate/tests -v
    python3 -m rate 1796710743266507
    python3 -m rate 1796710743266507 --file /path/to/1796710743266507.bin

最后两行分别演示在线和离线评分。示例回放不随包分发。
原命令 python3 rate/rate_core.py <回放号> 也可用。
保留 rate/parser/linux-x64/AstralParty.Replay.Cli 的执行权限。

机器人宿主依赖
--------------
森秋幻境使用 review_build.build_review(data, replay_id)，图片使用 bot_viz.F 和
bot_viz._fit。两个模块由原机器人提供，原包和工作区均没有其源码。请保留原机器人
的这两个模块和字体，并让 Python 能导入它们。缺少 review_build 时图书馆仍可评分。
C# 识别到森秋时会明确提示需要 Dex，避免给其他地图套用图书馆量表。

接口
----
    from rate.rate_core import score_replay, rate_replay, score_bytes, ReplayRating

    result = score_replay(replay_id)
    text = result.as_text() if isinstance(result, ReplayRating) else result

rate_replay(replay_id, scales_path=None) 直接返回文字。
score_replay(replay_id, scales_path=None) 返回 ReplayRating 或整局错误文字。
score_bytes(data, replay_id, scales_path=None) 使用现有二进制数据，不发起下载。
回放号应为 16 位数字，格式错误抛出 RuntimeError。单人错误见 player.error。
同时发图和文字时调用一次 score_replay，再把同一个结果交给 result.as_text()
和 rate.score_viz.render_score_png(result)。

维护位置
--------
rate_core.py            调用入口、地图分流、按玩家处理错误
replay_io.py            回放号校验与下载，每次评分只下载一次
dex.py                  森秋报表与前十回合累计
parse_replay_82016.py   图书馆 C# 解析和字段映射
feature_calculator.py   图书馆角色机制，按回放和玩家归集事件
scale_store.py          按数字选择最高版本、加载并校验参考分布
metrics.py              评分指标、窗口换算和中点秩百分位
scales_core.py          ScaleBank 接口和两张地图各自的合分规则
models.py / score_viz.py 文字、PNG 共用的结果和渲染
tests/test_rate.py      无需网络和机器人宿主的回归测试

更新量表时将完整版本放到 scales/<地图号>_v<版本>/<角色号>/，每个角色包含
model.json 和 reference.npz。版本按数字分段比较，例如 0.10 高于 0.9。
新版本需放齐再重启，角色缺表不会自动回退。新地图还需要实现解析和特征转换。

评分变化与验证边界
------------------
1. 异变图书馆 82016，31 个角色。原包漏读 Players.Healing，导致平均治疗量一直为零。
   已接回治疗量，并将降神事件按发起者归属。保持原 v0.3 三个基础均值的历史口径，
   即全局总量除以实际回合数。字段名虽含 1_7，本次仍沿用全局平均。
   31 个角色在相同特征输入下新旧评分一致。Linux 实测示例回放 1796710743266507，
   计入治疗量后樱羽艾玛由 49.22 变为 57.24，其余三人分数不变。
   原包没有 105、106、110、111、116、303、304 的图书馆量表，仍会提示缺表。

2. 森秋幻境 82017，36 个角色。原包缺少 survival_cap 的计算逻辑。以下规则由
   v0.3 冻结分布反推，经确认启用，在文字和图片上均有标注。倒地 0、1、2、至少 3 次
   分别取 1、2/3、1/3、0，按角色 formula 内权重直接计入总分，避免重复计算生存分。
   Dex 使用 totals.died，兼容 totals.deaths。都省略时沿用旧解析约定计零。
   阿尔的 5355 个冻结参考分均能用转账分项和四档生存分重建，误差低于 1e-12。
   另用工作区 8 个历史数据包的 873 条疯狂难度、至少 7 回合的阿尔记录核对，
   新旧窗口累计一致。871 个计算结果出现在冻结分布中，另两条的转账和倒地组合
   未在参考分中出现。冻结数组没有逐局倒地标签，无法证明旧公式完全相同。

3. 量表与解析器文件未改动。用模拟 Dex 报表覆盖森秋 36 份量表，使用替代字体函数
   检查图片布局。未连接线上机器人、真实 Dex 或真实 bot_viz 联调。
