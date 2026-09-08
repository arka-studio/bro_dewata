# Traffic crawler audit

The traffic classifier is observability-only. It does not block requests.

Known categories:

- GOOGLEBOT — Google crawler user agents.
- BINGBOT — Bing crawler user agents.
- APPLEBOT — Applebot user agents.
- AI_CRAWLER — selected AI/search crawler user agents, including Applebot-Extended.
- SEO_BOT — SEO crawlers such as SemrushBot and AhrefsBot.
- OTHER_BOT — generic automated clients such as curl, wget, or unknown bot/crawler signatures.
- HUMAN — user agents that do not match the crawler signatures.
- UNKNOWN — missing user agent.

User-Agent classification is heuristic and does not verify crawler identity by IP or DNS.
