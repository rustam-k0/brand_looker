"""Whitelist filtering for known legitimate domains and accounts."""

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import yaml

from src.config import settings


@dataclass
class WhitelistConfig:
    """Parsed whitelist configuration."""

    domains: list[str]
    telegram_channels: list[str]
    telegram_usernames: list[str]
    google_play_packages: list[str]
    google_play_developers: list[str]
    apple_bundle_ids: list[str]
    apple_developers: list[str]
    github_repos: list[str]
    github_owners: list[str]
    urls: list[str]
    emails: list[str]


class WhitelistChecker:
    """Check if items are whitelisted (legitimate)."""

    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or settings.whitelist_path
        self._config: WhitelistConfig | None = None

    def _load_config(self) -> WhitelistConfig:
        """Load whitelist configuration from YAML file."""
        if not self.config_path.exists():
            return WhitelistConfig(
                domains=[],
                telegram_channels=[],
                telegram_usernames=[],
                google_play_packages=[],
                google_play_developers=[],
                apple_bundle_ids=[],
                apple_developers=[],
                github_repos=[],
                github_owners=[],
                urls=[],
                emails=[],
            )

        with open(self.config_path) as f:
            data = yaml.safe_load(f) or {}

        telegram = data.get("telegram", {})
        app_stores = data.get("app_stores", {})
        google_play = app_stores.get("google_play", {})
        apple = app_stores.get("apple_app_store", {})
        github = data.get("github", {})

        return WhitelistConfig(
            domains=data.get("domains", []),
            telegram_channels=telegram.get("channels", []),
            telegram_usernames=telegram.get("usernames", []),
            google_play_packages=google_play.get("package_names", []),
            google_play_developers=google_play.get("developer_ids", []),
            apple_bundle_ids=apple.get("bundle_ids", []),
            apple_developers=apple.get("developer_ids", []),
            github_repos=github.get("repositories", []),
            github_owners=github.get("owners", []),
            urls=data.get("urls", []),
            emails=data.get("emails", []),
        )

    @property
    def config(self) -> WhitelistConfig:
        """Get cached whitelist configuration."""
        if self._config is None:
            self._config = self._load_config()
        return self._config

    def reload(self) -> None:
        """Reload configuration from file."""
        self._config = None

    def is_domain_whitelisted(self, domain: str) -> bool:
        """Check if a domain is whitelisted."""
        if not domain:
            return False

        domain = domain.lower().strip()

        for pattern in self.config.domains:
            pattern = pattern.lower()
            if pattern.startswith("*."):
                base_domain = pattern[2:]
                if domain == base_domain or domain.endswith(f".{base_domain}"):
                    return True
            elif domain == pattern:
                return True

        return False

    def is_url_whitelisted(self, url: str) -> bool:
        """Check if a URL is whitelisted (by domain or exact match)."""
        if not url:
            return False

        if url in self.config.urls:
            return True

        for pattern in self.config.urls:
            if fnmatch.fnmatch(url, pattern):
                return True

        try:
            parsed = urlparse(url)
            if parsed.netloc:
                return self.is_domain_whitelisted(parsed.netloc)
        except Exception:
            pass

        return False

    def is_telegram_whitelisted(self, identifier: str) -> bool:
        """Check if a Telegram channel or username is whitelisted."""
        if not identifier:
            return False

        identifier = identifier.lower().strip()
        if not identifier.startswith("@"):
            identifier = f"@{identifier}"

        channels = [c.lower() for c in self.config.telegram_channels]
        usernames = [u.lower() for u in self.config.telegram_usernames]

        return identifier in channels or identifier in usernames

    def is_google_play_whitelisted(
        self, package_name: str | None = None, developer_id: str | None = None
    ) -> bool:
        """Check if a Google Play app or developer is whitelisted."""
        if package_name and package_name in self.config.google_play_packages:
            return True
        if developer_id and developer_id in self.config.google_play_developers:
            return True
        return False

    def is_apple_store_whitelisted(
        self, bundle_id: str | None = None, developer_id: str | None = None
    ) -> bool:
        """Check if an Apple App Store app or developer is whitelisted."""
        if bundle_id and bundle_id in self.config.apple_bundle_ids:
            return True
        if developer_id and developer_id in self.config.apple_developers:
            return True
        return False

    def is_github_whitelisted(
        self, repo_full_name: str | None = None, owner: str | None = None
    ) -> bool:
        """Check if a GitHub repository or owner is whitelisted."""
        if repo_full_name and repo_full_name.lower() in [
            r.lower() for r in self.config.github_repos
        ]:
            return True
        if owner and owner.lower() in [o.lower() for o in self.config.github_owners]:
            return True
        return False

    def is_email_whitelisted(self, email: str) -> bool:
        """Check if an email address is whitelisted."""
        if not email:
            return False
        return email.lower() in [e.lower() for e in self.config.emails]

    def is_certificate_whitelisted(self, domain: str, email: str | None = None) -> bool:
        """Check if a certificate is whitelisted by domain or email."""
        if self.is_domain_whitelisted(domain):
            return True
        if email and self.is_email_whitelisted(email):
            return True
        return False


whitelist_checker = WhitelistChecker()
