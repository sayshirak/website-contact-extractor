"""Main entry point for Website Contact, Email, Phone & Social Extractor Actor."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from apify import Actor

from .parser import normalize_domain, parse_page_contacts, pick_primary_email

USER_AGENT = (
    "Mozilla/5.0 (compatible; WebsiteContactExtractor/1.0; +https://apify.com/sayshirak/website-contact-extractor)"
)


def _extract_start_urls(raw_items: Any) -> list[str]:
    urls: list[str] = []
    if not isinstance(raw_items, list):
        return urls
    for item in raw_items:
        raw = ""
        if isinstance(item, str):
            raw = item.strip()
        elif isinstance(item, dict) and isinstance(item.get("url"), str):
            raw = item["url"].strip()
        if not raw:
            continue
        if not raw.startswith(("http://", "https://")):
            raw = "https://" + raw
        parsed = urlparse(raw)
        if parsed.hostname:
            urls.append(raw)
    return urls


async def _fetch_page(
    client: httpx.AsyncClient,
    url: str,
    max_retries: int = 2,
) -> httpx.Response | None:
    for attempt in range(max_retries):
        try:
            resp = await client.get(url)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                await asyncio.sleep(0.5 * (2**attempt))
                continue
            return resp
        except httpx.HTTPError:
            if attempt < max_retries - 1:
                await asyncio.sleep(0.5 * (2**attempt))
                continue
            return None
    return None


async def _process_site(
    client: httpx.AsyncClient,
    start_url: str,
    *,
    max_pages: int,
    include_obfuscated_emails: bool,
    exclude_noise_emails: bool,
) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    home_resp = await _fetch_page(client, start_url)

    if home_resp is None:
        return {
            "domain": normalize_domain(start_url),
            "startUrl": start_url,
            "finalUrl": start_url,
            "httpStatus": None,
            "siteTitle": None,
            "metaDescription": None,
            "organizationName": None,
            "primaryEmail": None,
            "emails": [],
            "emailCount": 0,
            "phones": [],
            "phoneCount": 0,
            "socialLinks": {},
            "socialCount": 0,
            "contactPoints": [],
            "pagesCrawled": [],
            "pagesCrawledCount": 0,
            "fetchedAt": fetched_at,
            "error": "Failed to fetch homepage (network or timeout error)",
        }

    final_url = str(home_resp.url)
    site_domain = normalize_domain(final_url)
    all_emails: set[str] = set()
    all_phones: set[str] = set()
    all_socials: dict[str, set[str]] = {}
    all_contact_points: list[dict[str, Any]] = []
    pages_crawled: list[str] = [final_url]

    site_title: str | None = None
    meta_desc: str | None = None
    org_name: str | None = None
    candidate_links: list[tuple[int, str]] = []

    content_type = home_resp.headers.get("content-type", "").lower()
    if home_resp.status_code < 400 and ("html" in content_type or not content_type):
        parsed = parse_page_contacts(
            home_resp.text,
            final_url,
            site_domain,
            include_obfuscated_emails=include_obfuscated_emails,
            exclude_noise_emails=exclude_noise_emails,
        )
        site_title = parsed["title"]
        meta_desc = parsed["metaDescription"]
        org_name = parsed["organizationName"]
        all_emails.update(parsed["emails"])
        all_phones.update(parsed["phones"])
        all_contact_points.extend(parsed["contactPoints"])
        for plat, links in parsed["socials"].items():
            if links:
                all_socials.setdefault(plat, set()).update(links)
        candidate_links = parsed["candidateLinks"]

    # Crawl top discovered contact/about/team pages up to max_pages
    if max_pages > 1 and candidate_links:
        seen_urls = {final_url.rstrip("/"), start_url.rstrip("/")}
        ordered_candidates: list[str] = []
        for _, cand in sorted(candidate_links, key=lambda x: -x[0]):
            norm = cand.rstrip("/")
            if norm not in seen_urls:
                seen_urls.add(norm)
                ordered_candidates.append(cand)
            if len(ordered_candidates) >= max_pages - 1:
                break

        if ordered_candidates:
            sub_responses = await asyncio.gather(
                *(_fetch_page(client, u) for u in ordered_candidates),
                return_exceptions=True,
            )
            for cand_url, sub_resp in zip(ordered_candidates, sub_responses):
                if isinstance(sub_resp, Exception) or sub_resp is None or sub_resp.status_code >= 400:
                    continue
                ct = sub_resp.headers.get("content-type", "").lower()
                if "html" not in ct and ct:
                    continue
                sub_final = str(sub_resp.url)
                if sub_final.rstrip("/") not in {p.rstrip("/") for p in pages_crawled}:
                    pages_crawled.append(sub_final)
                sub_parsed = parse_page_contacts(
                    sub_resp.text,
                    sub_final,
                    site_domain,
                    include_obfuscated_emails=include_obfuscated_emails,
                    exclude_noise_emails=exclude_noise_emails,
                )
                if not org_name and sub_parsed["organizationName"]:
                    org_name = sub_parsed["organizationName"]
                all_emails.update(sub_parsed["emails"])
                all_phones.update(sub_parsed["phones"])
                all_contact_points.extend(sub_parsed["contactPoints"])
                for plat, links in sub_parsed["socials"].items():
                    if links:
                        all_socials.setdefault(plat, set()).update(links)

    sorted_emails = sorted(all_emails)
    sorted_phones = sorted(all_phones)
    social_links_clean = {k: sorted(v) for k, v in sorted(all_socials.items()) if v}
    social_count = sum(len(v) for v in social_links_clean.values())

    # Deduplicate contactPoints
    seen_cp: set[str] = set()
    unique_cp: list[dict[str, Any]] = []
    for cp in all_contact_points:
        key = repr(sorted(cp.items()))
        if key not in seen_cp:
            seen_cp.add(key)
            unique_cp.append(cp)

    return {
        "domain": site_domain,
        "startUrl": start_url,
        "finalUrl": final_url,
        "httpStatus": home_resp.status_code,
        "siteTitle": site_title,
        "metaDescription": meta_desc,
        "organizationName": org_name,
        "primaryEmail": pick_primary_email(sorted_emails, site_domain),
        "emails": sorted_emails,
        "emailCount": len(sorted_emails),
        "phones": sorted_phones,
        "phoneCount": len(sorted_phones),
        "socialLinks": social_links_clean,
        "socialCount": social_count,
        "contactPoints": unique_cp,
        "pagesCrawled": pages_crawled,
        "pagesCrawledCount": len(pages_crawled),
        "fetchedAt": fetched_at,
        "error": None if home_resp.status_code < 400 else f"HTTP {home_resp.status_code}",
    }


async def main() -> None:
    async with Actor:
        actor_input = await Actor.get_input() or {}

        start_urls = _extract_start_urls(actor_input.get("startUrls"))
        if not start_urls:
            await Actor.fail(status_message="Input 'startUrls' is required and must contain at least one valid URL.")
            return

        max_pages = max(1, min(20, int(actor_input.get("maxPagesPerSite", 4))))
        include_obfuscated = bool(actor_input.get("includeObfuscatedEmails", True))
        exclude_noise = bool(actor_input.get("excludeNoiseEmails", True))
        max_concurrency = max(1, min(25, int(actor_input.get("maxConcurrency", 8))))
        timeout_secs = max(5, min(60, int(actor_input.get("requestTimeoutSecs", 15))))

        Actor.log.info(
            f"Starting Website Contact Extractor: sites={len(start_urls)}, "
            f"maxPagesPerSite={max_pages}, maxConcurrency={max_concurrency}"
        )

        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
        timeout = httpx.Timeout(timeout_secs, connect=10.0)
        limits = httpx.Limits(max_connections=max_concurrency * 4, max_keepalive_connections=max_concurrency * 2)

        sem = asyncio.Semaphore(max_concurrency)

        async with httpx.AsyncClient(
            headers=headers,
            timeout=timeout,
            limits=limits,
            follow_redirects=True,
        ) as client:

            async def worker(url: str) -> None:
                async with sem:
                    result = await _process_site(
                        client,
                        url,
                        max_pages=max_pages,
                        include_obfuscated_emails=include_obfuscated,
                        exclude_noise_emails=exclude_noise,
                    )
                    await Actor.push_data(result)
                    Actor.log.info(
                        f"Done {result['domain']}: status={result['httpStatus']}, "
                        f"emails={result['emailCount']}, phones={result['phoneCount']}, "
                        f"socials={result['socialCount']}, pages={result['pagesCrawledCount']}"
                    )

            await asyncio.gather(*(worker(u) for u in start_urls))

        Actor.log.info(f"Finished extracting contacts from {len(start_urls)} websites.")
