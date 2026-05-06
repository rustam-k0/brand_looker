"""Domain typosquatting detection using DNSTwist-style techniques."""

import asyncio
import socket

from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class DomainTyposquattingCollector(BaseCollector):
    """Detect typosquatting domains using various fuzzing techniques."""

    source_type = SourceType.DOMAIN_TYPOSQUATTING

    KEYBOARD_NEIGHBORS = {
        "a": "qwsz",
        "b": "vghn",
        "c": "xdfv",
        "d": "erfcxs",
        "e": "rdsw",
        "f": "rtgvcd",
        "g": "tyhbvf",
        "h": "yujnbg",
        "i": "uojk",
        "j": "uikmnh",
        "k": "ioljm",
        "l": "opk",
        "m": "njk",
        "n": "bhjm",
        "o": "iplk",
        "p": "ol",
        "q": "wa",
        "r": "etdf",
        "s": "wedxza",
        "t": "rfyg",
        "u": "yhji",
        "v": "cfgb",
        "w": "qase",
        "x": "zsdc",
        "y": "tghu",
        "z": "asx",
    }

    COMMON_TLDS = [
        # Generic
        ".com", ".net", ".org", ".info", ".biz", ".xyz", ".top", ".site", ".online", ".club",
        # Tech
        ".io", ".app", ".dev", ".tech", ".software", ".download",
        # Country codes (commonly abused)
        ".co", ".me", ".cc", ".ru", ".su", ".cn", ".tk", ".ml", ".ga", ".cf", ".gq",
        # Commonly abused / marketing-heavy zones
        ".network", ".link", ".click", ".pro", ".vip",
    ]

    HOMOGLYPHS = {
        "a": ["4", "à", "á", "â", "ã", "ä", "å", "ɑ", "а"],
        "b": ["d", "lb", "ʙ", "Ь", "ь", "б"],
        "c": ["e", "к", "с"],
        "d": ["b", "cl", "dl", "ԁ"],
        "e": ["3", "é", "ê", "ë", "ε", "е"],
        "g": ["q", "ɢ", "ɡ"],
        "h": ["lh", "ʜ"],
        "i": ["1", "l", "í", "ì", "ï", "і"],
        "j": ["ј"],
        "k": ["lk", "ik", "lc", "κ", "к"],
        "l": ["1", "i", "ʟ"],
        "m": ["n", "nn", "rn", "rr", "ṃ", "м"],
        "n": ["m", "r", "ñ", "п"],
        "o": ["0", "ο", "о", "ö", "ó", "ô"],
        "p": ["ρ", "р"],
        "q": ["g", "ԛ"],
        "r": ["ʀ", "г"],
        "s": ["5", "ś", "ş", "ѕ"],
        "t": ["7", "τ", "т"],
        "u": ["v", "ü", "ú", "ù", "û", "υ", "ц"],
        "v": ["u", "ν", "ѵ"],
        "w": ["vv", "ω", "ш"],
        "x": ["×", "х"],
        "y": ["ý", "ÿ", "γ", "у"],
        "z": ["2", "ᴢ"],
    }

    async def collect(self) -> list[CollectorResult]:
        """Generate and check typosquatting domains."""
        base_domain = self.brand_name.lower()
        candidates = self._generate_candidates(base_domain)

        results: list[CollectorResult] = []
        resolved_domains: list[tuple[str, str]] = []

        batch_size = 50
        candidate_list = list(candidates)

        for i in range(0, len(candidate_list), batch_size):
            batch = candidate_list[i : i + batch_size]
            tasks = [self._check_domain(domain) for domain in batch]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)

            for domain, result in zip(batch, batch_results):
                if isinstance(result, Exception):
                    continue
                if result:
                    resolved_domains.append((domain, result))

        for domain, ip in resolved_domains:
            threat_level = self._assess_threat_level(domain)

            results.append(
                CollectorResult(
                    domain=domain,
                    url=f"http://{domain}",
                    source_id=domain,
                    title=f"Typosquatting domain: {domain}",
                    description=f"Domain resolves to {ip}. Similar to {self.brand_domain}",
                    threat_level=threat_level,
                    matched_keyword=self.brand_name,
                    raw_data={
                        "ip_address": ip,
                        "technique": self._identify_technique(domain, base_domain),
                    },
                )
            )

        return results

    def _generate_candidates(self, domain: str) -> set[str]:
        """Generate typosquatting domain candidates."""
        candidates: set[str] = set()

        candidates.update(self._omission(domain))
        candidates.update(self._repetition(domain))
        candidates.update(self._transposition(domain))
        candidates.update(self._replacement(domain))
        candidates.update(self._insertion(domain))
        candidates.update(self._homoglyph(domain))
        candidates.update(self._addition(domain))
        candidates.update(self._hyphenation(domain))
        candidates.update(self._vowel_swap(domain))
        candidates.update(self._tld_variants(domain))

        # Add configured brand variants with all TLDs
        for variant in settings.brand_variants:
            for tld in self.COMMON_TLDS:
                normalized = variant.lower().replace(" ", "").replace(".", "")
                if normalized:
                    candidates.add(f"{normalized}{tld}")

        candidates.discard(f"{domain}.com")
        candidates.discard(self.brand_domain)

        return candidates

    def _omission(self, domain: str) -> set[str]:
        """Remove one character at a time."""
        results = set()
        for i in range(len(domain)):
            variant = domain[:i] + domain[i + 1 :]
            if variant:
                for tld in [".com"]:
                    results.add(f"{variant}{tld}")
        return results

    def _repetition(self, domain: str) -> set[str]:
        """Double one character at a time."""
        results = set()
        for i in range(len(domain)):
            variant = domain[:i] + domain[i] + domain[i:]
            for tld in [".com"]:
                results.add(f"{variant}{tld}")
        return results

    def _transposition(self, domain: str) -> set[str]:
        """Swap adjacent characters."""
        results = set()
        for i in range(len(domain) - 1):
            variant = domain[:i] + domain[i + 1] + domain[i] + domain[i + 2 :]
            for tld in [".com"]:
                results.add(f"{variant}{tld}")
        return results

    def _replacement(self, domain: str) -> set[str]:
        """Replace with keyboard neighbors."""
        results = set()
        for i, char in enumerate(domain):
            if char.lower() in self.KEYBOARD_NEIGHBORS:
                for neighbor in self.KEYBOARD_NEIGHBORS[char.lower()]:
                    variant = domain[:i] + neighbor + domain[i + 1 :]
                    for tld in [".com"]:
                        results.add(f"{variant}{tld}")
        return results

    def _insertion(self, domain: str) -> set[str]:
        """Insert keyboard neighbors between characters."""
        results = set()
        for i, char in enumerate(domain):
            if char.lower() in self.KEYBOARD_NEIGHBORS:
                for neighbor in self.KEYBOARD_NEIGHBORS[char.lower()][:2]:
                    variant = domain[: i + 1] + neighbor + domain[i + 1 :]
                    for tld in [".com"]:
                        results.add(f"{variant}{tld}")
        return results

    def _homoglyph(self, domain: str) -> set[str]:
        """Replace with visually similar characters (limited)."""
        results = set()
        simple_homoglyphs = {"a": ["4"], "e": ["3"], "i": ["1"], "o": ["0"], "s": ["5"]}

        for i, char in enumerate(domain):
            if char.lower() in simple_homoglyphs:
                for replacement in simple_homoglyphs[char.lower()]:
                    variant = domain[:i] + replacement + domain[i + 1 :]
                    for tld in [".com"]:
                        results.add(f"{variant}{tld}")
        return results

    def _addition(self, domain: str) -> set[str]:
        """Add common prefixes/suffixes."""
        results = set()
        additions = [
            "download",
            "free",
            "get",
            "my",
            "the",
            "app",
            "official",
            "pro",
            "premium",
        ]

        for add in additions:
            results.add(f"{add}{domain}.com")
            results.add(f"{domain}{add}.com")
            results.add(f"{add}-{domain}.com")
            results.add(f"{domain}-{add}.com")

        return results

    def _hyphenation(self, domain: str) -> set[str]:
        """Add/remove hyphens."""
        results = set()

        for i in range(1, len(domain)):
            variant = domain[:i] + "-" + domain[i:]
            results.add(f"{variant}.com")

        return results

    def _vowel_swap(self, domain: str) -> set[str]:
        """Swap vowels."""
        results = set()
        vowels = "aeiou"

        for i, char in enumerate(domain):
            if char.lower() in vowels:
                for vowel in vowels:
                    if vowel != char.lower():
                        variant = domain[:i] + vowel + domain[i + 1 :]
                        results.add(f"{variant}.com")
        return results

    def _tld_variants(self, domain: str) -> set[str]:
        """Try different TLDs."""
        results = set()
        for tld in self.COMMON_TLDS:
            if tld != ".com":
                results.add(f"{domain}{tld}")
        return results

    async def _check_domain(self, domain: str) -> str | None:
        """Check if domain resolves to an IP address."""
        try:
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, socket.gethostbyname, domain)
            return result
        except socket.gaierror:
            return None
        except Exception:
            return None

    def _assess_threat_level(self, domain: str) -> str:
        """Assess threat level based on domain characteristics."""
        domain_lower = domain.lower()

        high_risk_terms = ["download", "free", "crack", "premium", "get", "apk"]
        if any(term in domain_lower for term in high_risk_terms):
            return "high"

        if domain_lower.endswith((".io", ".app", ".co")):
            return "medium"

        return "medium"

    def _identify_technique(self, typo_domain: str, original: str) -> str:
        """Identify which typosquatting technique was used."""
        typo_base = typo_domain.split(".")[0]

        if len(typo_base) < len(original):
            return "omission"
        if len(typo_base) > len(original) + 1:
            return "addition"
        if "-" in typo_base and "-" not in original:
            return "hyphenation"

        return "mutation"
