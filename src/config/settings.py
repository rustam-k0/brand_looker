"""Application settings using Pydantic."""

import json
import logging
import re
import shutil
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Paths and Storage
    data_dir: Path = Field(default=Path.home() / ".brand_looker")
    
    database_url: str | None = Field(default=None, env="DATABASE_URL")
    database_filename: str = "brand_looker.db"

    @property
    def get_database_url(self) -> str:
        """Construct the database URL using the provided URL or default to SQLite."""
        if self.database_url:
            return self.database_url
        db_path = self.data_dir / self.database_filename
        return f"sqlite+aiosqlite:///{db_path}"
    google_api_key: str | None = None
    google_cse_id: str | None = None

    # Brave Search API
    brave_api_key: str | None = None

    # GitHub API
    github_token: str | None = None

    # URLScan.io API (optional, increases rate limits)
    urlscan_api_key: str | None = None
    
    # Telegram API
    telegram_api_id: str | None = None
    telegram_api_hash: str | None = None
    telegram_session_name: str = "brand_looker"

    # Email settings
    resend_api_key: str | None = None

    # Minimal API auth (optional)
    api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("API_KEY", "VITE_API_KEY"),
    )

    # Brand settings
    brand_name: str = Field(default="ExampleBrand", validation_alias="BRAND_NAME")
    brand_domain: str = Field(default="example.com", validation_alias="BRAND_DOMAIN")
    brand_variants: list[str] = Field(default_factory=list, validation_alias="BRAND_VARIANTS")

    # Search keywords
    search_keywords: list[str] = Field(
        default_factory=list,
        validation_alias="SEARCH_KEYWORDS",
    )
    abuse_terms: list[str] = Field(
        default=[
            "download free",
            "crack",
            "premium",
            "apk",
            "mod apk",
            "login",
            "support",
            "bot telegram",
            "site:t.me",
        ],
        validation_alias="ABUSE_TERMS",
    )
    key_leak_indicators: list[str] = Field(
        default_factory=list,
        validation_alias="KEY_LEAK_INDICATORS",
    )

    # Scheduler settings
    scan_interval_hours: int = 6

    # Target evaluation settings
    target_chrome_user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    target_eval_timeout_seconds: int = 30
    target_screenshot_dir_name: str = "screenshots"

    # OpenAI-compatible endpoint for meaningfulness checks
    openai_compat_base_url: str | None = None
    openai_compat_api_key: str | None = None
    openai_compat_model: str = "sonnet-4.6"

    # Claude headless integration
    claude_headless_cmd: str = "claude"
    claude_crawl_max_pages: int = 200
    claude_crawl_max_seconds: int = 600

    # Paths
    whitelist_path: Path = Path("src/config/whitelist.yaml")

    @field_validator(
        "search_keywords",
        "brand_variants",
        "abuse_terms",
        "key_leak_indicators",
        mode="before",
    )
    @classmethod
    def _parse_env_list(cls, value: object) -> object:
        """Allow JSON, comma-separated, or newline-separated env lists."""
        if value is None or isinstance(value, list):
            return value
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                return json.loads(raw)
            return [part.strip() for part in re.split(r"[,\n]+", raw) if part.strip()]
        return value

    @property
    def target_screenshot_dir(self) -> Path:
        """Construct the screenshot directory path."""
        return self.data_dir / self.target_screenshot_dir_name

    @property
    def old_database_path(self) -> Path:
        """Path to the old database in the project root (for migration)."""
        return Path("./brand_looker.db")

    @property
    def old_screenshot_dir(self) -> Path:
        """Path to the old screenshot directory (for migration)."""
        return Path("data/target_screenshots")

    @property
    def primary_keywords(self) -> list[str]:
        """Primary brand keywords for searching."""
        return self.effective_brand_terms[:3]

    @property
    def effective_brand_terms(self) -> list[str]:
        """Normalized brand terms used by collectors for matching and query generation."""
        terms = [self.brand_name, self.brand_domain, *self.brand_variants]
        brand_slug = re.sub(r"[^a-z0-9]+", "", self.brand_name.lower())
        if brand_slug:
            terms.extend([brand_slug, brand_slug.replace("-", "")])
        domain_stem = self.brand_domain.lower().removeprefix("www.").split(".")[0]
        if domain_stem:
            terms.append(domain_stem)
        return self._unique_lower_terms(terms)

    @property
    def effective_search_keywords(self) -> list[str]:
        """Search queries; explicit SEARCH_KEYWORDS wins, otherwise generated from brand profile."""
        if self.search_keywords:
            return self._unique_lower_terms(self.search_keywords)

        queries: list[str] = []
        for term in self.effective_brand_terms:
            queries.append(term)
            for abuse_term in self.abuse_terms:
                queries.append(f"{term} {abuse_term}")
        return self._unique_lower_terms(queries)

    @staticmethod
    def _unique_lower_terms(terms: list[str]) -> list[str]:
        seen: set[str] = set()
        normalized: list[str] = []
        for term in terms:
            value = str(term).strip().lower()
            if value and value not in seen:
                seen.add(value)
                normalized.append(value)
        return normalized


    def migrate_data_if_needed(self) -> None:
        """
        Checks if data exists in the old project-relative paths and moves it 
        to the new persistent directory (~/.brand_looker/).
        """
        new_data_dir = self.data_dir
        
        # Ensure the new data directory exists
        if not new_data_dir.exists():
            try:
                new_data_dir.mkdir(parents=True, exist_ok=True)
                logger.info(f"Created persistent data directory at {new_data_dir}")
            except Exception as e:
                logger.error(f"Failed to create data directory {new_data_dir}: {e}")
                return

        # 1. Migrate Database
        old_db = self.old_database_path
        new_db = new_data_dir / self.database_filename
        
        # We also need to check for WAL and SHM files
        old_wal = old_db.with_name(f"{old_db.name}-wal")
        old_shm = old_db.with_name(f"{old_db.name}-shm")
        
        if old_db.exists() and not new_db.exists():
            logger.warning(f"Found database in old location ({old_db}). Migrating to {new_db}...")
            try:
                shutil.move(str(old_db), str(new_db))
                
                # Move helper files if they exist
                if old_wal.exists():
                    shutil.move(str(old_wal), str(new_db.with_name(f"{new_db.name}-wal")))
                if old_shm.exists():
                    shutil.move(str(old_shm), str(new_db.with_name(f"{new_db.name}-shm")))
                    
                logger.info("Database migration complete.")
            except Exception as e:
                logger.error(f"Failed to migrate database: {e}")
        elif old_db.exists() and new_db.exists():
            logger.info(
                "Database already exists in persistent location. "
                "Old database at %s will be kept as backup but not used.",
                old_db,
            )

        # 2. Migrate Screenshots
        old_screenshots = self.old_screenshot_dir
        new_screenshots = self.target_screenshot_dir
        
        if old_screenshots.exists() and old_screenshots.is_dir():
            if not new_screenshots.exists():
                logger.info(f"Migrating screenshots from {old_screenshots} to {new_screenshots}...")
                try:
                    # Ensure parent exists
                    new_screenshots.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(old_screenshots), str(new_screenshots))
                    logger.info("Screenshot migration complete.")
                except Exception as e:
                    logger.error(f"Failed to migrate screenshots: {e}")
            else:
                logger.warning(
                    "Both old and new screenshot directories exist. "
                    "Not merging automatically."
                )

        # Ensure the screenshot dir exists regardless of migration
        new_screenshots.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    s = Settings()
    s.migrate_data_if_needed()
    return s


settings = get_settings()
