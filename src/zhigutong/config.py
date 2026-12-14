"""Application configuration and lightweight .env loader."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def load_dotenv_file(env_path: Path | None = None, override: bool = False) -> Dict[str, str]:
    """Load key=value pairs from a .env file without requiring third-party packages."""
    target = env_path or (PROJECT_ROOT / ".env")
    loaded: Dict[str, str] = {}
    if not target.exists() or not target.is_file():
        return loaded

    try:
        from dotenv import dotenv_values  # type: ignore

        raw_values = dotenv_values(target)
        for key, value in raw_values.items():
            if not key or value is None:
                continue
            loaded[key] = value
            if override or key not in os.environ:
                os.environ[key] = value
        return loaded
    except Exception:
        pass

    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        loaded[key] = value
        if override or key not in os.environ:
            os.environ[key] = value
    return loaded


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = int(raw.strip())
        return max(minimum, val)
    except ValueError:
        return default


@dataclass
class AppConfig:
    """Centralized runtime settings loaded from environment / .env."""

    app_mode: str = "mock"
    zhipu_api_key: str = ""
    zhipu_model: str = "glm-4-flash"
    zhipu_base_url: str = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    db_path: Path = PROJECT_ROOT / "data" / "zhigutong.db"
    screener_target_count: int = 50
    ai_top_n: int = 8
    alert_confidence_threshold: int = 78
    auto_scan_interval_sec: int = 300
    mock_universe_size: int = 5260
    llm_timeout_sec: int = 30
    llm_max_retries: int = 2

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "AppConfig":
        load_dotenv_file(env_path=env_path, override=False)

        mode = os.getenv("APP_MODE", "mock").strip().lower()
        if mode not in ("mock", "live"):
            mode = "mock"

        raw_db = os.getenv("ZHIGUTONG_DB_PATH", "data/zhigutong.db").strip() or "data/zhigutong.db"
        db_path = Path(raw_db)
        if not db_path.is_absolute():
            db_path = PROJECT_ROOT / db_path

        return cls(
            app_mode=mode,
            zhipu_api_key=os.getenv("ZHIPU_API_KEY", "").strip(),
            zhipu_model=os.getenv("ZHIPU_MODEL", "glm-4-flash").strip() or "glm-4-flash",
            zhipu_base_url=(
                os.getenv("ZHIPU_BASE_URL", "https://open.bigmodel.cn/api/paas/v4/chat/completions").strip()
                or "https://open.bigmodel.cn/api/paas/v4/chat/completions"
            ),
            db_path=db_path,
            screener_target_count=_env_int("SCREENER_TARGET_COUNT", 50, minimum=5),
            ai_top_n=_env_int("AI_TOP_N", 8, minimum=1),
            alert_confidence_threshold=_env_int("ALERT_CONFIDENCE_THRESHOLD", 78, minimum=1),
            auto_scan_interval_sec=_env_int("AUTO_SCAN_INTERVAL_SEC", 300, minimum=15),
            mock_universe_size=_env_int("MOCK_UNIVERSE_SIZE", 5260, minimum=100),
            llm_timeout_sec=_env_int("LLM_TIMEOUT_SEC", 30, minimum=5),
            llm_max_retries=_env_int("LLM_MAX_RETRIES", 2, minimum=0),
        )
