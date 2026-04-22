# Carrier Enrichment Pipeline

Automated lead enrichment tool for freight carrier prospect lists.

Built for **Level5Fleet** — enriches FMCSA carrier data with:
- Website scraping (emails, contact names)
- LinkedIn profile discovery via Google dorking (zero cost)
- FMCSA live status verification
- AI-powered priority scoring + personalized outreach lines
- Email pattern generation + SMTP verification

## Zero Cost Stack
- FMCSA public API (free)
- Google search via SerpAPI free tier OR direct scraping
- BeautifulSoup website scraping (free)
- OpenAI GPT-4o-mini for AI interpretation (~$0.001/carrier)

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Fill in your API keys in .env
```

## Usage

### Test on 10 carriers
```bash
python enrich.py --input prospects.xlsx --limit 10 --output test_output.csv
```

### Full run (all carriers)
```bash
python enrich.py --input prospects.xlsx --output enriched_prospects.csv
```

### Resume interrupted run
```bash
python enrich.py --input prospects.xlsx --output enriched_prospects.csv --resume
```

## Output Columns

| Column | Description |
|---|---|
| DOT_NUMBER | Original DOT number |
| LEGAL_NAME | Carrier name |
| FMCSA_ACTIVE | Still active per FMCSA API |
| WEBSITE | Discovered website URL |
| CONTACT_NAME | Decision maker name |
| CONTACT_TITLE | Their title |
| LINKEDIN_URL | LinkedIn profile URL |
| EMAIL_SCRAPED | Email found on website |
| EMAIL_GUESSED | Email pattern guess |
| EMAIL_VERIFIED | SMTP verification result |
| PHONE | Original phone |
| AI_PRIORITY | High / Medium / Low |
| AI_REASON | Why this priority |
| OUTREACH_LINE | Personalized first line for cold outreach |
| CONFIDENCE_SCORE | 0-100 data confidence |
| NOTES | Any flags or issues |

## Pipeline Architecture

```
Input CSV/XLSX
    │
    ▼
FMCSA API check ──── Still active? ──── No → Skip
    │
    ▼
Website discovery (Google search + direct)
    │
    ▼
Contact page scraper (emails, names, titles)
    │
    ▼
LinkedIn Google dork (site:linkedin.com "Company" "title")
    │
    ▼
Email pattern generator + SMTP verifier
    │
    ▼
AI interpretation (priority + outreach line)
    │
    ▼
Enriched CSV output
```

## Rate Limiting
The pipeline respects rate limits automatically:
- 1–2s delay between website requests
- 3–5s delay between Google searches
- Saves progress after every 10 carriers (resume-safe)

## License
MIT
