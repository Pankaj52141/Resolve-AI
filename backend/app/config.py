"""Central configuration. Every tunable is an environment variable so the same
build runs locally (SQLite, no key) and on Render (Postgres, Gemini key)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    app_name: str = "ResolveAI"
    environment: str = "development"

    # --- persistence ---
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'resolveai.db').as_posix()}"

    # --- auth ---
    jwt_secret: str = "change-me-in-production"
    jwt_expiry_hours: int = 24
    demo_password: str = "demo123"
    seed_demo_data: bool = True

    # --- LLM ---
    llm_provider: str = "gemini"  # gemini | scripted (tests only)
    gemini_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"          # reasoning / agent loop
    llm_fast_model: str = "gemini-2.5-flash-lite"  # cheap tasks: summaries, judge, user-sim
    llm_fallback_model: str = "gemini-2.5-flash-lite"
    llm_timeout_seconds: float = 60.0
    llm_max_retries: int = 3
    llm_temperature: float = 0.2

    # --- agent limits (latency / cost guards) ---
    agent_max_steps_per_turn: int = 18
    agent_max_case_cost_usd: float = 0.75
    agent_history_messages: int = 16
    agent_tool_output_chars: int = 3500
    agent_max_fix_attempts: int = 3

    # --- sandbox (the demo "production" system the agent investigates) ---
    sandbox_dir: str = str(BACKEND_DIR / "sandbox")
    workspaces_dir: str = str(BACKEND_DIR / "data" / "workspaces")
    test_timeout_seconds: int = 90

    # --- optional GitHub PR integration ---
    github_token: str = ""
    github_repo: str = ""            # e.g. "you/collectpro-sandbox"
    github_base_branch: str = "main"
    github_sandbox_prefix: str = ""  # path prefix of sandbox inside that repo

    # --- follow-up engine ---
    followup_interval_seconds: int = 300
    followup_stale_hours: float = 24.0
    enable_scheduler: bool = True

    # --- web ---
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_origin_regex: str = r"https://.*\.vercel\.app"

    @property
    def origins(self) -> list[str]:
        return [
            o.strip().strip('"').strip("'").rstrip("/")
            for o in self.allowed_origins.split(",")
            if o.strip()
        ]

    @property
    def llm_configured(self) -> bool:
        return self.llm_provider != "gemini" or bool(self.gemini_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
