评分插件部署（4 步）

前置：rate/ 评分核心已部署且 python3 rate_core.py <回放号> 冒烟通过

1. scp 本 zip 到服务器，解压进 bot 根目录（rate_glue.py / apply_rate.py 与 qq_bot.py 同级）：
   cd ~/astral-bot-new && python3 -m zipfile -e ~/评分插件.zip .
2. 打补丁（仅两处：插件挂载元组+帮助文本，带唯一性校验可重复安全执行）：
   python3 apply_rate.py
3. 重启 bot：
   sudo systemctl restart astral-bot
4. 群里发：/评分 1794918265256117 验收

运维：
- 日志：journalctl -u astral-bot -f ｜找 [rate] 开头行
- 一键禁用：环境变量 RATE_PLUGIN=0（不用重启即可不再响应 /评分）
- 卸载：apply_rate.py 无回滚，手动把 qq_bot.py 两处改回（git diff 可见）
