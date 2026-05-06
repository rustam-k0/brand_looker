"""GitHub code search collector for detecting phishing kits and brand abuse."""

import asyncio

from github import Auth, Github
from github.GithubException import GithubException, RateLimitExceededException

from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class GitHubCollector(BaseCollector):
    """Collect code search results from GitHub."""

    source_type = SourceType.GITHUB

    HIGH_RISK_PATTERNS = [
        "phishing",
        "fake",
        "scam",
        "clone",
        "credential",
        "password",
        "login",
        "hack",
        "crack",
        "keygen",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        auth = Auth.Token(settings.github_token) if settings.github_token else None
        self.github = Github(auth=auth)

    async def collect(self) -> list[CollectorResult]:
        """Search GitHub for brand-related code."""
        results: list[CollectorResult] = []

        brand_lower = self.brand_name.lower()
        domain_lower = self.brand_domain.lower()
        
        search_queries = [
            f'"{brand_lower}"',
            f'"{domain_lower}"',
            f'"{brand_lower}" login',
            f'"{brand_lower}" phishing',
            f'"{brand_lower}" clone',
        ]
        search_queries.extend(
            f'"{indicator.lower()}"' for indicator in settings.key_leak_indicators
        )

        for query in search_queries:
            try:
                # Keep PyGithub's blocking call off the event loop.
                search_results = await asyncio.to_thread(self._search_code, query)
                results.extend(search_results)
            except RateLimitExceededException:
                print("GitHub rate limit exceeded")
                break
            except Exception as e:
                print(f"Error searching GitHub for '{query}': {e}")

        return results

    def _search_code(self, query: str) -> list[CollectorResult]:
        """Execute a GitHub code search query."""
        results: list[CollectorResult] = []

        try:
            code_results = self.github.search_code(query)

            for i, code in enumerate(code_results):
                if i >= 30:
                    break

                repo = code.repository
                repo_full_name = repo.full_name

                if self.whitelist.is_github_whitelisted(
                    repo_full_name=repo_full_name, owner=repo.owner.login
                ):
                    continue

                file_url = code.html_url
                file_path = code.path
                repo_url = repo.html_url
                repo_description = repo.description or ""
                description = repo_description[:200] if repo_description else "No description"

                threat_level = self._assess_threat_level(
                    file_path, repo.name, repo_description
                )

                results.append(
                    CollectorResult(
                        domain=None,
                        url=file_url,
                        source_id=f"{repo_full_name}:{file_path}",
                        title=f"Code match in {repo_full_name}",
                        description=f"File: {file_path}\nRepo: {description}",
                        threat_level=threat_level,
                        matched_keyword=query,
                        raw_data={
                            "repository": repo_full_name,
                            "file_path": file_path,
                            "repo_url": repo_url,
                            "repo_stars": repo.stargazers_count,
                            "repo_forks": repo.forks_count,
                            "owner": repo.owner.login,
                        },
                    )
                )

        except GithubException as e:
            if e.status == 403:
                print("GitHub API rate limit or access denied")
            raise

        return results

    def _assess_threat_level(
        self, file_path: str, repo_name: str, description: str
    ) -> str:
        """Assess threat level based on repository content."""
        text = f"{file_path} {repo_name} {description}".lower()

        if any(pattern in text for pattern in self.HIGH_RISK_PATTERNS):
            return "high"

        phishing_indicators = ["html", "login", "form", "template", "page"]
        if sum(1 for ind in phishing_indicators if ind in text) >= 2:
            return "high"

        if self.brand_name.lower() in text:
            return "medium"

        return "low"

    def search_repositories(self, query: str) -> list[CollectorResult]:
        """Search for repositories (not code) matching the brand."""
        results: list[CollectorResult] = []

        try:
            repos = self.github.search_repositories(query)

            for i, repo in enumerate(repos):
                if i >= 20:
                    break

                if self.whitelist.is_github_whitelisted(
                    repo_full_name=repo.full_name, owner=repo.owner.login
                ):
                    continue

                threat_level = self._assess_threat_level(
                    "", repo.name, repo.description or ""
                )

                results.append(
                    CollectorResult(
                        domain=None,
                        url=repo.html_url,
                        source_id=repo.full_name,
                        title=f"Repository: {repo.full_name}",
                        description=repo.description or "No description",
                        threat_level=threat_level,
                        matched_keyword=query,
                        raw_data={
                            "repository": repo.full_name,
                            "stars": repo.stargazers_count,
                            "forks": repo.forks_count,
                            "owner": repo.owner.login,
                            "language": repo.language,
                            "created_at": repo.created_at.isoformat()
                            if repo.created_at
                            else None,
                        },
                    )
                )

        except GithubException as e:
            print(f"GitHub repository search error: {e}")

        return results
