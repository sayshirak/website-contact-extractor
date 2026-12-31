"""HTML contact, email, phone, social link, and Schema.org extraction utilities."""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup

EMAIL_RE = re.compile(
    r"(?<![a-zA-Z0-9._%+-])([a-zA-Z0-9._%+-]{1,64}@[a-zA-Z0-9.-]{1,253}\.[a-zA-Z]{2,24})(?![a-zA-Z0-9._%+-])"
)

OBFUSCATED_EMAIL_RE = re.compile(
    r"\b([a-zA-Z0-9._%+-]{1,64})\s*(?:\[at\]|\(at\)|\{at\}|\sat\s)\s*"
    r"([a-zA-Z0-9.-]{1,253})\s*(?:\[dot\]|\(dot\)|\{dot\}|\sdot\s)\s*([a-zA-Z]{2,12})\b",
    re.IGNORECASE,
)

PHONE_RE = re.compile(
    r"(?:(?<=^)|(?<=[\s:(|;,>]))"
    r"((?:\+\d{1,3}[\s.-]?|\(\d{2,4}\)[\s.-]?|\d{3}-)(?:\(\d{2,4}\)[\s.-]?|\d{2,4}[\s.-]?)\d{3,4}[\s.-]?\d{3,5})"
    r"(?=$|[\s),.;|<])"
)

NOISE_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "domain.com",
    "yourdomain.com",
    "email.com",
    "sentry.io",
    "sentry-next.wixpress.com",
    "wixpress.com",
    "w3.org",
    "schema.org",
    "googleapis.com",
    "googleusercontent.com",
    "cloudflare.com",
    "gravatar.com",
    "localhost",
}

ASSET_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".ttf",
    ".mp4",
    ".pdf",
)

CONTACT_PATH_KEYWORDS = (
    "contact",
    "about",
    "team",
    "company",
    "support",
    "help",
    "impressum",
    "legal",
    "privacy",
    "press",
    "media",
    "careers",
    "connect",
)

SOCIAL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("linkedin", re.compile(r"https?://(?:www\.)?linkedin\.com/(?:company|in|school)/[^/?#\s<>]+", re.I)),
    ("twitter", re.compile(r"https?://(?:www\.)?(?:twitter\.com|x\.com)/(?!intent/|share|home|search|hashtag/)([a-zA-Z0-9_]{1,30})(?:/|$|\?)", re.I)),
    ("github", re.compile(r"https?://(?:www\.)?github\.com/(?!features|pricing|enterprise|login|signup|topics|trending|explore|about)([a-zA-Z0-9-]+)(?:/|$|\?)", re.I)),
    ("youtube", re.compile(r"https?://(?:www\.)?youtube\.com/(?:@|channel/|c/|user/)[^/?#\s<>]+", re.I)),
    ("instagram", re.compile(r"https?://(?:www\.)?instagram\.com/(?!p/|reel/|explore/|accounts/)([a-zA-Z0-9_.]{1,30})(?:/|$|\?)", re.I)),
    ("facebook", re.compile(r"https?://(?:www\.)?facebook\.com/(?!sharer|share|dialog|tr\b)([a-zA-Z0-9.]{2,60})(?:/|$|\?)", re.I)),
    ("tiktok", re.compile(r"https?://(?:www\.)?tiktok\.com/@[a-zA-Z0-9_.]{1,30}", re.I)),
    ("discord", re.compile(r"https?://(?:www\.)?(?:discord\.gg|discord\.com/invite)/[a-zA-Z0-9-]+", re.I)),
    ("bluesky", re.compile(r"https?://bsky\.app/profile/[a-zA-Z0-9.-]+", re.I)),
]

PREFERRED_EMAIL_PREFIXES = (
    "contact@",
    "hello@",
    "hi@",
    "info@",
    "sales@",
    "support@",
    "team@",
    "press@",
    "media@",
    "help@",
    "business@",
    "partnerships@",
)


def normalize_domain(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_valid_email(email: str, exclude_noise: bool, site_domain: str) -> bool:
    email = email.strip().lower().rstrip(".")
    if len(email) > 120 or "@" not in email:
        return False
    local, _, domain = email.partition("@")
    if not local or not domain or "." not in domain:
        return False
    if any(email.endswith(ext) for ext in ASSET_EXTENSIONS):
        return False
    if local.startswith(".") or local.endswith(".") or ".." in email:
        return False
    if exclude_noise and domain in NOISE_EMAIL_DOMAINS and domain != site_domain:
        return False
    if exclude_noise and any(domain.endswith("." + noise) for noise in ("sentry.io", "wixpress.com")):
        return False
    return True


def _clean_phone(raw: str) -> str | None:
    cleaned = re.sub(r"[^\d+]", "", raw)
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 7 or len(digits) > 15:
        return None
    # Filter obvious year ranges or repeated single digits
    if re.fullmatch(r"(19|20)\d{2}(19|20)\d{2}", digits):
        return None
    if len(set(digits)) <= 2:
        return None
    return raw.strip()


def _extract_json_ld(soup: BeautifulSoup) -> tuple[str | None, list[dict[str, Any]], list[str], list[str]]:
    org_name: str | None = None
    contact_points: list[dict[str, Any]] = []
    emails: list[str] = []
    phones: list[str] = []

    def walk(node: Any) -> None:
        nonlocal org_name
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return

        node_type = node.get("@type", "")
        types = node_type if isinstance(node_type, list) else [node_type]
        types_lower = {str(t).lower() for t in types}

        if types_lower & {"organization", "corporation", "localbusiness", "ngo", "educationalorganization"}:
            if not org_name and isinstance(node.get("name"), str) and node["name"].strip():
                org_name = node["name"].strip()

        if isinstance(node.get("email"), str):
            emails.append(node["email"].replace("mailto:", "").strip())
        if isinstance(node.get("telephone"), str):
            phones.append(node["telephone"].strip())

        if "contactpoint" in types_lower:
            cp: dict[str, Any] = {}
            for key in ("contactType", "email", "telephone", "areaServed", "availableLanguage", "url"):
                if node.get(key):
                    cp[key] = node[key]
            if cp:
                contact_points.append(cp)

        for val in node.values():
            if isinstance(val, (dict, list)):
                walk(val)

    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            data = json.loads(raw)
            walk(data)
        except Exception:
            continue

    return org_name, contact_points, emails, phones


def parse_page_contacts(
    html: str,
    page_url: str,
    site_domain: str,
    *,
    include_obfuscated_emails: bool = True,
    exclude_noise_emails: bool = True,
) -> dict[str, Any]:
    soup = BeautifulSoup(html, "lxml")

    title = soup.title.get_text(" ", strip=True) if soup.title else None
    meta_desc = None
    desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    if desc_tag and desc_tag.get("content"):
        meta_desc = str(desc_tag["content"]).strip()

    org_name, contact_points, ld_emails, ld_phones = _extract_json_ld(soup)

    emails: set[str] = set()
    phones: set[str] = set()
    socials: dict[str, set[str]] = {name: set() for name, _ in SOCIAL_PATTERNS}
    candidate_links: list[tuple[int, str]] = []

    for e in ld_emails:
        if _is_valid_email(e, exclude_noise_emails, site_domain):
            emails.add(e.lower())
    for p in ld_phones:
        cp = _clean_phone(p)
        if cp:
            phones.add(cp)

    for a in soup.find_all("a", href=True):
        href = str(a.get("href", "")).strip()
        if not href or href.startswith("#") or href.lower().startswith("javascript:"):
            continue

        if href.lower().startswith("mailto:"):
            raw_addr = unquote(href[7:].split("?")[0]).strip()
            for part in re.split(r"[,;\s]+", raw_addr):
                if _is_valid_email(part, exclude_noise_emails, site_domain):
                    emails.add(part.lower())
            continue

        if href.lower().startswith("tel:"):
            raw_phone = unquote(href[4:].split("?")[0]).strip()
            cp = _clean_phone(raw_phone)
            if cp:
                phones.add(cp)
            continue

        abs_url = urljoin(page_url, href)
        parsed = urlparse(abs_url)
        if parsed.scheme not in ("http", "https"):
            continue

        # Check social patterns
        matched_social = False
        for platform, pattern in SOCIAL_PATTERNS:
            m = pattern.match(abs_url)
            if m:
                clean_social = re.sub(r"^http://", "https://", abs_url.split("?")[0].split("#")[0].rstrip("/"), flags=re.I)
                clean_social = re.sub(r"^https://www\.", "https://", clean_social, flags=re.I)
                socials[platform].add(clean_social)
                matched_social = True
                break

        if matched_social:
            continue

        # Check candidate contact/about pages on same domain
        link_domain = normalize_domain(abs_url)
        if link_domain == site_domain:
            path_lower = (parsed.path or "").lower()
            text_lower = a.get_text(" ", strip=True).lower()
            if any(path_lower.endswith(ext) for ext in ASSET_EXTENSIONS):
                continue
            score = 0
            for idx, kw in enumerate(CONTACT_PATH_KEYWORDS):
                if kw in path_lower:
                    score = max(score, 100 - idx * 5)
                elif kw in text_lower:
                    score = max(score, 60 - idx * 3)
            if score > 0:
                clean_candidate = abs_url.split("#")[0].rstrip("/") or abs_url
                candidate_links.append((score, clean_candidate))

    # Strip script/style before text regex scanning
    for tag in soup(["script", "style", "noscript", "svg", "code", "pre"]):
        tag.decompose()
    visible_text = soup.get_text(" ", strip=True)

    for match in EMAIL_RE.findall(visible_text):
        if _is_valid_email(match, exclude_noise_emails, site_domain):
            emails.add(match.lower())

    if include_obfuscated_emails:
        for local, dom, tld in OBFUSCATED_EMAIL_RE.findall(visible_text):
            candidate = f"{local}@{dom}.{tld}".lower()
            if _is_valid_email(candidate, exclude_noise_emails, site_domain):
                emails.add(candidate)

    for match in PHONE_RE.findall(visible_text):
        cp = _clean_phone(match)
        if cp:
            phones.add(cp)

    return {
        "title": title,
        "metaDescription": meta_desc,
        "organizationName": org_name,
        "contactPoints": contact_points,
        "emails": emails,
        "phones": phones,
        "socials": socials,
        "candidateLinks": candidate_links,
    }


def pick_primary_email(emails: list[str], site_domain: str) -> str | None:
    if not emails:
        return None

    def score(email: str) -> tuple[int, int, str]:
        _, _, dom = email.partition("@")
        same_dom = 1 if (dom == site_domain or dom.endswith("." + site_domain)) else 0
        pref_idx = 99
        for i, prefix in enumerate(PREFERRED_EMAIL_PREFIXES):
            if email.startswith(prefix):
                pref_idx = i
                break
        return (-same_dom, pref_idx, email)

    return sorted(emails, key=score)[0]
