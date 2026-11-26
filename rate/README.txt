热修2：非校准地图/难度闸门。rate_core.py 顶部 CALIB_MAP=82017 / CALIB_DIFF=3，
其他地图/难度一律回"该地图暂无数据"。仅覆盖 rate/rate_core.py。
服务器：cd ~/astral-bot-new/rate && python3 -m zipfile -e ~/评分热修.zip . && sudo systemctl restart astral-bot
