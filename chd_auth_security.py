"""Security helpers for CHD authentication (standard library only)."""
import getpass
import json
import os
import warnings
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

SERVICE_NAME = "zako_CHD"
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


def safe_page_url(url):
    """Keep only the known origin, never log query strings or paths."""
    for host in (CAS_HOST, COURSE_HOST):
        try:
            require_origin(url, host)
            return "https://" + host
        except ValueError:
            pass
    return "[非预期页面]"


def secure_keyring():
    """Reject unavailable or unrecognized credential-storage backends."""
    import keyring
    backend = keyring.get_keyring()
    if type(backend).__module__ not in {
        "keyring.backends.Windows", "keyring.backends.macOS",
        "keyring.backends.SecretService", "keyring.backends.kwallet",
        "keyring.backends.libsecret",
    }:
        raise RuntimeError("No supported system keyring")
    return backend


def save_credentials(config_path, username, password):
    """Keep the password in the OS keyring; atomically save only the account."""
    path = Path(config_path)
    cfg = {}
    if path.exists():
        with path.open(encoding="utf-8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            raise ValueError("Invalid config")
    backend = secure_keyring()
    backend.set_password(SERVICE_NAME, username, password)
    cfg["USERNAME"] = username
    cfg.pop("PASSWORD", None)
    cfg.pop("CHAOXING_PASSWORD", None)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as f:
            temp_path = Path(f.name)
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(temp_path, path)
    finally:
        if temp_path is not None and temp_path.exists():
            temp_path.unlink()


def read_credentials(config_path, log=print, environ=None):
    """Prefer complete environment credentials; legacy JSON is read-only."""
    env = os.environ if environ is None else environ
    username = env.get("CHAOXING_USERNAME", "").strip()
    password = env.get("CHAOXING_PASSWORD", "")
    if username or password:
        if not (username and password):
            log("⚠️ 主人要同时设置 CHAOXING_USERNAME 和 CHAOXING_PASSWORD 哦~")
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
            log("⚠️ 主人的旧 config.json 里还有明文密码呢...请主人迁移到环境变量，再移除旧密码喵！")
            return username.strip(), password
        if username.strip():
            try:
                stored = secure_keyring().get_password(SERVICE_NAME, username.strip())
                if stored:
                    return username.strip(), stored
            except Exception:
                log("系统凭据管理器不可用，请使用环境变量或重新输入密码。")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        log(f"⚠️ 读取 config.json 失败: {type(e).__name__}")
    return "", ""


def prompt_credentials():
    """Never fall back to echoing a password on an unsupported terminal."""
    username = input("学号: ").strip()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("密码: ")
    return username, password
