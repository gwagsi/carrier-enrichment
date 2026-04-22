#!/usr/bin/env python3
"""
Carrier Enrichment Pipeline — Main Entry Point
Usage:
    python enrich.py --input prospects.xlsx --limit 10 --output test_output.csv
    python enrich.py --input prospects.xlsx --output enriched_prospects.csv
    python enrich.py --input prospects.xlsx --output enriched_prospects.csv --resume
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

from enricher.fmcsa    import check_carrier_active
from enricher.website  import google_find_website, scrape_website
from enricher.linkedin import find_linkedin_contacts, guess_email_patterns
from enricher.ai       import interpret_carrier

PROGRESS_FILE = "enrich_progress.json"

OUTPUT_COLS = [
    "DOT_NUMBER", "LEGAL_NAME", "DBA_NAME",
    "PHY_CITY", "PHY_STATE", "PHONE", "EMAIL_ADDRESS",
    "POWER_UNITS", "TOTAL_TRAILERS", "PRIORITY_SCORE",
    # Enriched
    "FMCSA_ACTIVE", "FMCSA_SAFETY_RATING",
    "WEBSITE",
    "CONTACT_NAME", "CONTACT_TITLE",
    "LINKEDIN_URL", "LINKEDIN_NAME", "LINKEDIN_TITLE",
    "EMAIL_SCRAPED", "EMAIL_GUESSED",
    "AI_PRIORITY", "AI_REASON", "AI_OUTREACH_LINE",
    "AI_BUYER_TITLE", "CONFIDENCE_SCORE",
    "NOTES",
]


def load_progress() -> dict:
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE) as f:
            return json.load(f)
    return {"completed_dots": []}


def save_progress(completed_dots: list):
    with open(PROGRESS_FILE, "w") as f:
        json.dump({"completed_dots": completed_dots}, f)


def enrich_carrier(row: dict) -> dict:
    """Full enrichment pipeline for a single carrier."""
    result = {col: "" for col in OUTPUT_COLS}
    notes  = []

    # Copy original fields
    for col in ["DOT_NUMBER", "LEGAL_NAME", "DBA_NAME", "PHY_CITY", "PHY_STATE",
                "PHONE", "EMAIL_ADDRESS", "POWER_UNITS", "TOTAL_TRAILERS",
                "PRIORITY_SCORE", "CRGO_GENFREIGHT", "CRGO_HOUSEHOLD",
                "CRGO_COLDFOOD", "CRGO_CHEM", "CRGO_BEVERAGES", "CRGO_MOTOVEH",
                "SAFETY_RATING", "MCS150_MILEAGE"]:
        result[col] = row.get(col, "")

    dot    = str(row.get("DOT_NUMBER", "")).split(".")[0]
    name   = str(row.get("LEGAL_NAME", ""))
    state  = str(row.get("PHY_STATE", ""))

    # ── 1. FMCSA ACTIVE CHECK ────────────────────────────────────────────────
    fmcsa = check_carrier_active(dot)
    result["FMCSA_ACTIVE"]        = "Yes" if fmcsa["active"] else "No"
    result["FMCSA_SAFETY_RATING"] = fmcsa.get("safety_rating", "")
    if not fmcsa["active"]:
        notes.append("FMCSA: inactive")

    # ── 2. WEBSITE DISCOVERY ─────────────────────────────────────────────────
    # First check if we already have a website from the email domain
    existing_email = str(row.get("EMAIL_ADDRESS", ""))
    website = ""
    if "@" in existing_email:
        domain  = existing_email.split("@")[1].lower().strip()
        website = f"https://www.{domain}"
    else:
        website = google_find_website(name, state) or ""

    result["WEBSITE"] = website

    # ── 3. WEBSITE SCRAPE ────────────────────────────────────────────────────
    scraped_emails   = []
    scraped_contacts = []

    if website:
        scrape = scrape_website(website)
        scraped_emails   = scrape.get("emails", [])
        scraped_contacts = scrape.get("contacts", [])

        # Add original email if not already present
        if existing_email and existing_email not in scraped_emails:
            scraped_emails.insert(0, existing_email)

        if scrape.get("error"):
            notes.append(f"Scrape: {scrape['error'][:50]}")

    result["EMAIL_SCRAPED"] = "; ".join(scraped_emails[:3])

    # Extract best contact from scraped data
    if scraped_contacts:
        best = scraped_contacts[0]
        result["CONTACT_NAME"]  = best.get("name", "")
        result["CONTACT_TITLE"] = best.get("title", "")

    # ── 4. LINKEDIN DISCOVERY ────────────────────────────────────────────────
    linkedin_profiles = find_linkedin_contacts(name, state)

    if linkedin_profiles:
        best_li = linkedin_profiles[0]
        result["LINKEDIN_URL"]   = best_li.get("linkedin_url", "")
        result["LINKEDIN_NAME"]  = best_li.get("name", "")
        result["LINKEDIN_TITLE"] = best_li.get("title", "")

        # Use LinkedIn contact if no website contact found
        if not result["CONTACT_NAME"]:
            result["CONTACT_NAME"]  = best_li.get("name", "")
            result["CONTACT_TITLE"] = best_li.get("title", "")
    else:
        notes.append("LinkedIn: no profiles found")

    # ── 5. EMAIL PATTERN GUESSING ────────────────────────────────────────────
    guessed = []
    contact_name = result["CONTACT_NAME"] or result["LINKEDIN_NAME"]
    if contact_name and website:
        domain = urlparse_domain(website)
        if domain:
            guessed = guess_email_patterns(contact_name, domain)

    result["EMAIL_GUESSED"] = "; ".join(guessed[:3])

    # ── 6. AI INTERPRETATION ─────────────────────────────────────────────────
    ai_input = {**row,
                "emails_scraped":    scraped_emails,
                "linkedin_profiles": linkedin_profiles,
                "contact_name":      result["CONTACT_NAME"],
                "contact_title":     result["CONTACT_TITLE"]}

    ai = interpret_carrier(ai_input)
    result["AI_PRIORITY"]      = ai.get("priority", "")
    result["AI_REASON"]        = ai.get("reason", "")
    result["AI_OUTREACH_LINE"] = ai.get("outreach_line", "")
    result["AI_BUYER_TITLE"]   = ai.get("buyer_title", "")
    result["CONFIDENCE_SCORE"] = ai.get("confidence", "")

    result["NOTES"] = " | ".join(notes)
    return result


def urlparse_domain(url: str) -> str:
    """Extract just the domain from a URL."""
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        return parsed.netloc.replace("www.", "")
    except Exception:
        return ""


def main():
    parser = argparse.ArgumentParser(description="Carrier Enrichment Pipeline")
    parser.add_argument("--input",  required=True, help="Input CSV or XLSX file")
    parser.add_argument("--output", required=True, help="Output CSV file")
    parser.add_argument("--limit",  type=int, default=None,
                        help="Limit to N carriers (for testing)")
    parser.add_argument("--resume", action="store_true",
                        help="Resume from last saved progress")
    parser.add_argument("--high-only", action="store_true",
                        help="Only process carriers with PRIORITY_SCORE >= 10")
    args = parser.parse_args()

    # Load input
    print(f"[LOAD] Reading {args.input} …")
    if args.input.endswith(".xlsx"):
        df = pd.read_excel(args.input)
    else:
        df = pd.read_csv(args.input)

    print(f"[LOAD] {len(df):,} carriers loaded.")

    # Optional filter
    if args.high_only:
        df = df[df["PRIORITY_SCORE"] >= 10].reset_index(drop=True)
        print(f"[FILTER] {len(df):,} carriers after high-priority filter.")

    # Apply limit
    if args.limit:
        df = df.head(args.limit)
        print(f"[LIMIT] Processing first {len(df)} carriers.")

    # Resume logic
    progress      = load_progress() if args.resume else {"completed_dots": []}
    completed_set = set(str(d) for d in progress["completed_dots"])

    # Load existing output if resuming
    existing_rows = []
    if args.resume and os.path.exists(args.output):
        existing_df   = pd.read_csv(args.output)
        existing_rows = existing_df.to_dict("records")
        print(f"[RESUME] {len(existing_rows)} carriers already processed.")

    results = list(existing_rows)

    # Filter already-done
    pending = df[~df["DOT_NUMBER"].astype(str).str.split(".").str[0].isin(completed_set)]
    print(f"[RUN] Processing {len(pending)} carriers …\n")

    try:
        for i, (_, row) in enumerate(tqdm(pending.iterrows(), total=len(pending),
                                           desc="Enriching")):
            row_dict = row.to_dict()
            try:
                enriched = enrich_carrier(row_dict)
                results.append(enriched)
                completed_set.add(str(row_dict.get("DOT_NUMBER", "")).split(".")[0])

                # Save progress every 10 carriers
                if (i + 1) % 10 == 0:
                    _save_output(results, args.output)
                    save_progress(list(completed_set))
                    tqdm.write(f"[SAVE] {len(results)} carriers saved.")

            except Exception as e:
                tqdm.write(f"[ERROR] DOT {row_dict.get('DOT_NUMBER')}: {e}")
                continue

    except KeyboardInterrupt:
        print("\n[INTERRUPTED] Saving progress …")

    # Final save
    _save_output(results, args.output)
    save_progress(list(completed_set))

    # Summary
    out_df = pd.DataFrame(results)
    if "AI_PRIORITY" in out_df.columns:
        priority_counts = out_df["AI_PRIORITY"].value_counts()
        print(f"\n{'='*50}")
        print(f"ENRICHMENT COMPLETE")
        print(f"{'='*50}")
        print(f"Total processed:  {len(out_df):,}")
        print(f"Output file:      {args.output}")
        print(f"\nPriority breakdown:")
        for priority, count in priority_counts.items():
            print(f"  {priority:8s}: {count:,}")

        li_found = (out_df["LINKEDIN_URL"] != "").sum()
        em_found = (out_df["EMAIL_SCRAPED"] != "").sum()
        print(f"\nLinkedIn found:   {li_found:,} / {len(out_df):,}")
        print(f"Emails found:     {em_found:,} / {len(out_df):,}")


def _save_output(results: list, output_path: str):
    if not results:
        return
    out_df = pd.DataFrame(results)
    # Ensure all expected columns exist
    for col in OUTPUT_COLS:
        if col not in out_df.columns:
            out_df[col] = ""
    out_df[OUTPUT_COLS].to_csv(output_path, index=False)


if __name__ == "__main__":
    main()
