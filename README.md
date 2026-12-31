# Website Contact, Email, Phone & Social Extractor

Extract business **emails, phone numbers, social media profiles, and Schema.org contact details** from any list of websites — using pure async HTTP with zero headless browser overhead.

## Why use this Actor?

- **Automatic Contact Page Discovery**: Starts at each homepage and automatically finds and crawls high-signal pages (`/contact`, `/about`, `/team`, `/support`, `/legal`, `/impressum`).
- **Smart Email Extraction & Noise Filtering**: Captures `mailto:` links, visible text emails, Schema.org `ContactPoint` emails, and obfuscated emails (`hello [at] company [dot] com`) while filtering out tracking/asset false positives (`sentry.io`, `wixpress.com`, `@2x.png`).
- **Primary Email Ranking**: Automatically picks the best `primaryEmail` per domain (preferring same-domain and `contact@`, `hello@`, `info@`, `sales@`, `support@`).
- **Structured Social Links**: Cleanly groups LinkedIn, X/Twitter, GitHub, YouTube, Instagram, Facebook, TikTok, Discord, and Bluesky URLs.
- **512 MB RAM & Fast**: Pure HTTP (`httpx` + `lxml`) — runs in seconds at a fraction of the cost of browser-based contact scrapers.

## Use Cases

- B2B lead enrichment from domain lists or CRM exports
- Sales prospecting and outreach preparation
- Agency & directory data verification
- Press, partnership, and vendor contact discovery

## Input Parameters

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `startUrls` | Array | Required | List of website URLs or domains to scan |
| `maxPagesPerSite` | Integer | `4` | Max pages to fetch per website (homepage + discovered contact/about pages) |
| `includeObfuscatedEmails` | Boolean | `true` | Decode obfuscated emails like `name [at] domain [dot] com` |
| `excludeNoiseEmails` | Boolean | `true` | Filter out tracking/placeholder domains and asset filenames |
| `maxConcurrency` | Integer | `8` | Number of websites to process concurrently |
| `requestTimeoutSecs` | Integer | `15` | HTTP timeout per page in seconds |

## Example Input

```json
{
  "startUrls": [
    { "url": "https://apify.com" },
    { "url": "https://www.python.org" },
    { "url": "https://fastapi.tiangolo.com" }
  ],
  "maxPagesPerSite": 4,
  "includeObfuscatedEmails": true,
  "excludeNoiseEmails": true
}
```

## Example Output

```json
{
  "domain": "apify.com",
  "startUrl": "https://apify.com",
  "finalUrl": "https://apify.com/",
  "httpStatus": 200,
  "siteTitle": "Apify: Full-stack web scraping and data extraction platform",
  "organizationName": "Apify",
  "primaryEmail": "hello@apify.com",
  "emails": ["hello@apify.com", "support@apify.com"],
  "emailCount": 2,
  "phones": [],
  "phoneCount": 0,
  "socialLinks": {
    "github": ["https://github.com/apify"],
    "linkedin": ["https://www.linkedin.com/company/apifytech"],
    "twitter": ["https://x.com/apify"]
  },
  "socialCount": 3,
  "pagesCrawledCount": 4,
  "fetchedAt": "2026-12-31T10:30:00+00:00",
  "error": null
}
```

## Pricing

Pay-per-result (**$2.00 per 1,000 websites extracted**, with automatic Apify Store tier discounts). Compute is included — no extra proxy or browser fees required.
