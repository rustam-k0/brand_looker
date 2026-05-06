"""Metadata enrichment (RDAP + DNS/IP lookups) for target findings."""

from __future__ import annotations

import json
import re
import socket
from dataclasses import dataclass
from typing import Any

import httpx

from src.config import settings
from src.evaluator.utils import stable_json_hash


@dataclass
class ContactInfo:
    """Extracted contact details from RDAP/WHOIS entities."""

    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    url: str | None = None
    address: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {k: v for k, v in {
            "name": self.name, "role": self.role, "email": self.email,
            "phone": self.phone, "url": self.url, "address": self.address,
        }.items() if v}


@dataclass
class MetadataSnapshot:
    """Normalized metadata snapshot for versioned storage."""

    whois_json: dict[str, Any] | None
    domain_registrar: str | None
    hosting_provider: str | None
    resolved_ip: str | None
    asn: str | None
    as_org: str | None
    registrar_contacts: list[ContactInfo] | None = None
    hosting_contacts: list[ContactInfo] | None = None

    def as_version_payload(self) -> dict[str, Any]:
        return {
            "whois_json": self.whois_json,
            "domain_registrar": self.domain_registrar,
            "hosting_provider": self.hosting_provider,
            "resolved_ip": self.resolved_ip,
            "asn": self.asn,
            "as_org": self.as_org,
            "registrar_contacts": [c.as_dict() for c in (self.registrar_contacts or [])],
            "hosting_contacts": [c.as_dict() for c in (self.hosting_contacts or [])],
        }

    def snapshot_hash(self) -> str:
        return stable_json_hash(self.as_version_payload())

    def whois_json_text(self) -> str | None:
        if self.whois_json is None:
            return None
        return json.dumps(self.whois_json, sort_keys=True)


class MetadataCollector:
    """Collect domain metadata using RDAP and DNS lookups."""

    def __init__(self, timeout_seconds: int | None = None) -> None:
        self.timeout_seconds = timeout_seconds or settings.target_eval_timeout_seconds

    async def collect(self, domain: str | None) -> MetadataSnapshot | None:
        """Collect metadata for the finding domain."""
        if not domain:
            return None

        normalized_domain = domain.strip().lower()
        if not normalized_domain:
            return None

        resolved_ip = await self._resolve_ip(normalized_domain)

        async with httpx.AsyncClient(timeout=self.timeout_seconds, follow_redirects=True) as client:
            domain_rdap = await self._safe_get_json(client, f"https://rdap.org/domain/{normalized_domain}")
            ip_rdap = (
                await self._safe_get_json(client, f"https://rdap.org/ip/{resolved_ip}")
                if resolved_ip
                else None
            )

        # Fallback to raw WHOIS for TLDs without RDAP support (.ru, .cn, etc.)
        whois_text: str | None = None
        if domain_rdap is None:
            whois_text = await self._raw_whois(normalized_domain)
            if whois_text:
                domain_rdap = {"_raw_whois": whois_text}

        registrar = self._extract_registrar(domain_rdap) or self._extract_whois_field(whois_text, "registrar")
        asn = self._extract_asn(ip_rdap)
        as_org = self._extract_as_org(ip_rdap)
        hosting_provider = as_org or self._extract_ip_name(ip_rdap)

        registrar_contacts = self._extract_contacts(domain_rdap, whois_text)
        hosting_contacts = self._extract_contacts(ip_rdap, None)

        return MetadataSnapshot(
            whois_json=domain_rdap,
            domain_registrar=registrar,
            hosting_provider=hosting_provider,
            resolved_ip=resolved_ip,
            asn=asn,
            as_org=as_org,
            registrar_contacts=registrar_contacts,
            hosting_contacts=hosting_contacts,
        )

    def _extract_contacts(self, rdap: dict[str, Any] | None, whois_text: str | None) -> list[ContactInfo]:
        """Extract contact info from RDAP entities and/or raw WHOIS text."""
        contacts: list[ContactInfo] = []
        seen_emails: set[str] = set()

        if rdap and not rdap.get("_raw_whois"):
            self._collect_entity_contacts(rdap.get("entities") or [], contacts, seen_emails)

        # Contacts from raw WHOIS
        if whois_text:
            for field, role in [
                ("admin-contact", "admin"),
                ("tech-contact", "tech"),
                ("registrant-email", "registrant"),
                ("abuse-mailbox", "abuse"),
                ("e-mail", "contact"),
            ]:
                val = self._extract_whois_field(whois_text, field)
                if val and val.lower() not in seen_emails:
                    seen_emails.add(val.lower())
                    if "@" in val:
                        contacts.append(ContactInfo(role=role, email=val))
                    else:
                        contacts.append(ContactInfo(role=role, url=val))

        return contacts if contacts else []

    def _collect_entity_contacts(
        self,
        entities: list[dict[str, Any]],
        out: list[ContactInfo],
        seen_emails: set[str],
    ) -> None:
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            roles = entity.get("roles") or []
            role_str = ", ".join(roles) if roles else None
            vcard = entity.get("vcardArray")
            contact = self._contact_from_vcard(vcard, role_str)
            if contact and (contact.email or contact.phone or contact.url):
                key = (contact.email or "").lower()
                if key and key in seen_emails:
                    continue
                if key:
                    seen_emails.add(key)
                out.append(contact)
            # Recurse into nested entities
            nested = entity.get("entities")
            if nested:
                self._collect_entity_contacts(nested, out, seen_emails)

    def _contact_from_vcard(self, vcard_array: Any, role: str | None) -> ContactInfo | None:
        if not isinstance(vcard_array, list) or len(vcard_array) < 2:
            return None
        entries = vcard_array[1]
        if not isinstance(entries, list):
            return None

        name = email = phone = url = address = None
        for entry in entries:
            if not isinstance(entry, list) or len(entry) < 4:
                continue
            key, value = entry[0], entry[3]
            if key == "fn" and value:
                name = str(value)
            elif key == "email" and value:
                email = str(value)
            elif key == "tel" and value:
                phone = str(value).replace("tel:", "")
            elif key == "url" and value:
                url = str(value)
            elif key == "adr" and isinstance(value, list):
                parts = [str(v).strip() for v in value if v and str(v).strip()]
                if parts:
                    address = ", ".join(parts)

        if not any([email, phone, url]):
            return None
        return ContactInfo(name=name, role=role, email=email, phone=phone, url=url, address=address)

    async def _raw_whois(self, domain: str) -> str | None:
        """Query WHOIS over TCP (port 43) as a fallback for domains without RDAP."""
        import asyncio

        tld = domain.rsplit(".", 1)[-1] if "." in domain else ""
        whois_servers = {
            "ru": "whois.tcinet.ru",
            "su": "whois.tcinet.ru",
            "cn": "whois.cnnic.cn",
            "jp": "whois.jprs.jp",
            "kr": "whois.kr",
            "br": "whois.registro.br",
            "ir": "whois.nic.ir",
        }
        server = whois_servers.get(tld, f"whois.nic.{tld}")

        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(server, 43),
                timeout=self.timeout_seconds,
            )
            writer.write(f"{domain}\r\n".encode())
            await writer.drain()
            data = await asyncio.wait_for(reader.read(8192), timeout=self.timeout_seconds)
            writer.close()
            return data.decode("utf-8", errors="replace")
        except Exception:
            return None

    def _extract_whois_field(self, whois_text: str | None, field: str) -> str | None:
        """Extract a field value from raw WHOIS text (e.g., 'registrar: FooBar Inc')."""
        if not whois_text:
            return None
        for line in whois_text.splitlines():
            line_lower = line.lower().strip()
            if line_lower.startswith(f"{field.lower()}:"):
                value = line.split(":", 1)[1].strip()
                if value:
                    return value
        return None

    async def _resolve_ip(self, domain: str) -> str | None:
        try:
            return socket.gethostbyname(domain)
        except Exception:
            return None

    async def _safe_get_json(self, client: httpx.AsyncClient, url: str) -> dict[str, Any] | None:
        try:
            response = await client.get(url)
            if response.status_code != 200:
                return None
            data = response.json()
            if isinstance(data, dict):
                return data
            return None
        except Exception:
            return None

    def _extract_registrar(self, rdap: dict[str, Any] | None) -> str | None:
        if not rdap:
            return None

        entities = rdap.get("entities") or []
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            roles = set(entity.get("roles") or [])
            if "registrar" not in roles:
                continue
            name = entity.get("vcardArray")
            extracted = self._extract_name_from_vcard(name)
            if extracted:
                return extracted
            handle = entity.get("handle")
            if handle:
                return str(handle)

        events = rdap.get("events") or []
        for event in events:
            if not isinstance(event, dict):
                continue
            if event.get("eventAction") == "registration":
                actor = event.get("eventActor")
                if actor:
                    return str(actor)
        return None

    def _extract_asn(self, rdap: dict[str, Any] | None) -> str | None:
        if not rdap:
            return None

        # Common keys seen in IP RDAP variations.
        direct_keys = [
            "asn",
            "autnum",
            "originAutnum",
            "arin_originas0_originautnums",
            "apnic_originautnum",
        ]
        for key in direct_keys:
            value = rdap.get(key)
            parsed = self._normalize_asn(value)
            if parsed:
                return parsed

        remarks = rdap.get("remarks") or []
        for remark in remarks:
            if not isinstance(remark, dict):
                continue
            desc = remark.get("description") or []
            if isinstance(desc, list):
                text = " ".join(str(item) for item in desc)
            else:
                text = str(desc)
            parsed = self._normalize_asn(text)
            if parsed:
                return parsed

        return None

    def _extract_as_org(self, rdap: dict[str, Any] | None) -> str | None:
        if not rdap:
            return None

        entities = rdap.get("entities") or []
        for entity in entities:
            if not isinstance(entity, dict):
                continue
            roles = set(entity.get("roles") or [])
            if "registrant" in roles or "abuse" in roles or "administrative" in roles:
                extracted = self._extract_name_from_vcard(entity.get("vcardArray"))
                if extracted:
                    return extracted

        return self._extract_ip_name(rdap)

    def _extract_ip_name(self, rdap: dict[str, Any] | None) -> str | None:
        if not rdap:
            return None
        name = rdap.get("name")
        if name:
            return str(name)
        return None

    def _extract_name_from_vcard(self, vcard_array: Any) -> str | None:
        if not isinstance(vcard_array, list) or len(vcard_array) < 2:
            return None

        entries = vcard_array[1]
        if not isinstance(entries, list):
            return None

        for entry in entries:
            if not isinstance(entry, list) or len(entry) < 4:
                continue
            key = entry[0]
            value = entry[3]
            if key == "fn" and value:
                return str(value)
            if key == "org" and value:
                if isinstance(value, list):
                    return str(value[0]) if value else None
                return str(value)
        return None

    def _normalize_asn(self, value: Any) -> str | None:
        if value is None:
            return None

        if isinstance(value, list):
            for item in value:
                parsed = self._normalize_asn(item)
                if parsed:
                    return parsed
            return None

        text = str(value).strip()
        if not text:
            return None

        match = re.search(r"(AS)?\s*(\d{1,10})", text, flags=re.IGNORECASE)
        if not match:
            return None
        return f"AS{match.group(2)}"
