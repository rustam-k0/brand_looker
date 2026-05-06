"""Certificate Transparency collector using crt.sh API."""

import asyncio

import httpx

from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class CertificateTransparencyCollector(BaseCollector):
    """Collect certificates from crt.sh Certificate Transparency logs."""

    source_type = SourceType.CERTIFICATE_TRANSPARENCY
    CRT_SH_URL = "https://crt.sh/"

    async def collect(self) -> list[CollectorResult]:
        """Search crt.sh for certificates matching the brand name."""
        results: list[CollectorResult] = []

        search_terms = settings.effective_brand_terms

        async with httpx.AsyncClient(timeout=60.0) as client:
            # Run all searches in parallel
            tasks = [self._search_crtsh(client, keyword) for keyword in search_terms]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for i, certs in enumerate(batch_results):
                if isinstance(certs, Exception):
                    print(f"Error searching crt.sh for '{search_terms[i]}': {certs}")
                    continue
                results.extend(certs)

        return results

    async def _search_crtsh(
        self, client: httpx.AsyncClient, query: str
    ) -> list[CollectorResult]:
        """Search crt.sh for a specific query."""
        results: list[CollectorResult] = []

        params = {
            "q": f"%{query}%",
            "output": "json",
        }

        response = await client.get(self.CRT_SH_URL, params=params)

        if response.status_code != 200:
            return results

        try:
            data = response.json()
        except Exception:
            return results

        if not data:
            return results

        seen_domains: set[str] = set()

        for cert in data:
            common_name = cert.get("common_name", "")
            name_value = cert.get("name_value", "")

            domains = set()
            if common_name:
                domains.add(common_name.lower())
            if name_value:
                for name in name_value.split("\n"):
                    name = name.strip().lower()
                    if name:
                        domains.add(name)

            for domain in domains:
                if domain in seen_domains:
                    continue
                seen_domains.add(domain)

                if not self._is_relevant(domain):
                    continue

                issuer = cert.get("issuer_name", "Unknown issuer")
                cert_id = str(cert.get("id", ""))
                not_before = cert.get("not_before", "")
                not_after = cert.get("not_after", "")

                threat_level = self.determine_threat_level(domain=domain)

                results.append(
                    CollectorResult(
                        domain=domain,
                        url=f"{self.CRT_SH_URL}?id={cert_id}" if cert_id else None,
                        source_id=cert_id,
                        title=f"Certificate for {domain}",
                        description=(
                            f"SSL certificate issued by {issuer}. "
                            f"Valid: {not_before} to {not_after}"
                        ),
                        threat_level=threat_level,
                        matched_keyword=query,
                        raw_data={
                            "cert_id": cert_id,
                            "common_name": common_name,
                            "name_value": name_value,
                            "issuer": issuer,
                            "not_before": not_before,
                            "not_after": not_after,
                        },
                    )
                )

        return results

    def _is_relevant(self, domain: str) -> bool:
        """Check if domain is relevant to the brand search."""
        domain_lower = domain.lower()
        brand_lower = self.brand_name.lower()

        if brand_lower in domain_lower:
            return True

        for keyword in self.keywords:
            if keyword.lower().replace(" ", "") in domain_lower.replace("-", ""):
                return True

        return False
