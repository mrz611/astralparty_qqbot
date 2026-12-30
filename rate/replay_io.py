"""回放号校验与下载。解析器共用同一份二进制数据。"""
import re
import urllib.error
import urllib.request

CDN = "https://sereplaycn.feimogames.com/prod/"


def validate_id(replay_id) -> str:
    value = str(replay_id)
    if not re.fullmatch(r"[0-9]{16}", value):
        raise RuntimeError("回放号应为 16 位数字")
    return value


def fetch_replay(replay_id):
    request = urllib.request.Request(
        CDN + validate_id(replay_id), headers={"User-Agent": "Mozilla/5.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"回放下载失败（HTTP {exc.code}）：服务器可能没有 {replay_id}"
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(f"回放下载失败：{exc}") from exc
