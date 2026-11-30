"""Security helpers for CHD authentication (standard library only)."""
import getpass
import json
import os
import warnings
from pathlib import Path
from urllib.parse import urlsplit

CAS_HOST = "ids.chd.edu.cn"
COURSE_HOST = "course-online.chd.edu.cn"


def require_origin(url, host):
    """Reject anything except the exact trusted HTTPS origin."""
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme == "https"
            and parsed.hostname == host
            and parsed.username is None
            and parsed.password is None
            and parsed.port in (None, 443)
            and parsed.netloc.lower() in (host, host + ":443")
        )
    except (ValueError, TypeError, AttributeError):
        valid = False
    if not valid:
        raise ValueError("Unexpected authentication origin")


def read_credentials(config_path, log=print, environ=None):
    """Prefer complete environment credentials; legacy JSON is read-only."""
    env = os.environ if environ is None else environ
    username = env.get("CHAOXING_USERNAME", "").strip()
    password = env.get("CHAOXING_PASSWORD", "")
    if username or password:
        if not (username and password):
            log("请同时设置 CHAOXING_USERNAME 和 CHAOXING_PASSWORD。")
            return "", ""
        return username, password

    try:
        with Path(config_path).open(encoding="utf-8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            raise ValueError("Invalid config")
        username = cfg.get("USERNAME", "")
        password = cfg.get("PASSWORD", "")
        if not isinstance(username, str) or not isinstance(password, str):
            raise ValueError("Invalid credential types")
        if username.strip() and password:
            log("警告：旧 config.json 含明文密码；请迁移到环境变量并移除旧密码。")
            return username.strip(), password
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log("无法读取旧账号配置，请检查文件格式或权限。")
    return "", ""


def prompt_credentials():
    """Never fall back to echoing a password on an unsupported terminal."""
    username = input("学号: ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("密码: ")
    return username, password
