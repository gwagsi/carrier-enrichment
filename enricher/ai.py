"""
AI interpretation layer using OpenAI GPT-4o-mini.
Generates priority score, reasoning, and personalized outreach line
for each carrier based on all enriched data.
Cost: ~$0.001 per carrier (very cheap).
"""
import os
import json
from openai import OpenAI

client = None


def get_client():
    global client
    if client is None:
        api_key = os.getenv("OPENAI_API_KEY", "")
        if not api_key:
            return None
        client = OpenAI(api_key=api_key)
    return client


SYSTEM_PROMPT = """You are a sales intelligence analyst for Level5Fleet, 
a company that sells Admiral — a cargo theft prevention system for freight carriers.

Admiral:
- Physically immobilizes trailers unless movement is authorized
- Interior cargo lock hidden from outside view  
- Virtual seals unique per load
- GPS tracking + real-time enforcement
- Prevents theft BEFORE it happens (not just detection/alerts)

Ideal buyers: Safety Directors, VP Operations, Fleet Managers, Owners at 
for-hire carriers with 10-500 trailers carrying high-value cargo 
(general freight, refrigerated food, beverages, chemicals, motor vehicles).

Your job: Given carrier data, decide if this is a High/Medium/Low priority prospect
and write a sharp, personalized first line for cold outreach.
"""

USER_PROMPT_TEMPLATE = """
Carrier: {company_name}
Location: {city}, {state}
Power Units: {power_units}
Total Trailers: {trailers}
Cargo Types: {cargo_types}
Annual Mileage: {mileage}
Safety Rating: {safety_rating}
Contact Found: {contact_name} — {contact_title}
Website Emails: {emails}
LinkedIn Profiles: {linkedin}
Priority Score (custom): {priority_score}

Based on this data, respond in JSON only:
{{
  "priority": "High|Medium|Low",
  "reason": "One sentence explaining priority (be specific, mention fleet size, cargo, state)",
  "outreach_line": "One personalized opening sentence for cold email/LinkedIn message. 
                    Reference their specific cargo type, fleet size, or location. 
                    Tie it to cargo theft prevention. Max 30 words.",
  "buyer_title": "Best title to target at this company (e.g. Director of Safety)",
  "confidence": 0-100
}}
"""


def interpret_carrier(carrier_data: dict) -> dict:
    """
    Use GPT-4o-mini to interpret carrier data and generate outreach intelligence.
    Falls back to rule-based scoring if no API key.
    """
    c = get_client()

    if c is None:
        return _rule_based_fallback(carrier_data)

    try:
        # Build cargo types string
        cargo_map = {
            "CRGO_GENFREIGHT": "General Freight",
            "CRGO_HOUSEHOLD":  "Household Goods",
            "CRGO_COLDFOOD":   "Refrigerated/Cold Food",
            "CRGO_CHEM":       "Chemicals",
            "CRGO_BEVERAGES":  "Beverages",
            "CRGO_MOTOVEH":    "Motor Vehicles",
        }
        cargo_types = [v for k, v in cargo_map.items()
                       if str(carrier_data.get(k, "")).strip() == "X"]

        linkedin_summary = "; ".join(
            f"{p.get('name','?')} ({p.get('title','?')})"
            for p in carrier_data.get("linkedin_profiles", [])
        ) or "None found"

        prompt = USER_PROMPT_TEMPLATE.format(
            company_name   = carrier_data.get("LEGAL_NAME", ""),
            city           = carrier_data.get("PHY_CITY", ""),
            state          = carrier_data.get("PHY_STATE", ""),
            power_units    = carrier_data.get("POWER_UNITS", "?"),
            trailers       = carrier_data.get("TOTAL_TRAILERS", "?"),
            cargo_types    = ", ".join(cargo_types) or "Unknown",
            mileage        = carrier_data.get("MCS150_MILEAGE", "?"),
            safety_rating  = carrier_data.get("SAFETY_RATING", "?"),
            contact_name   = carrier_data.get("contact_name", "None"),
            contact_title  = carrier_data.get("contact_title", "None"),
            emails         = ", ".join(carrier_data.get("emails_scraped", [])) or "None",
            linkedin       = linkedin_summary,
            priority_score = carrier_data.get("PRIORITY_SCORE", "?"),
        )

        resp = c.chat.completions.create(
            model    = "gpt-4o-mini",
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": prompt}
            ],
            response_format = {"type": "json_object"},
            temperature     = 0.3,
            max_tokens      = 300,
        )

        result = json.loads(resp.choices[0].message.content)
        return result

    except Exception as e:
        fallback = _rule_based_fallback(carrier_data)
        fallback["error"] = str(e)
        return fallback


def _rule_based_fallback(carrier_data: dict) -> dict:
    """
    Simple rule-based scoring when no OpenAI key available.
    Still produces useful output.
    """
    trailers     = float(carrier_data.get("TOTAL_TRAILERS", 0) or 0)
    state        = carrier_data.get("PHY_STATE", "")
    cold_food    = str(carrier_data.get("CRGO_COLDFOOD", "")).strip() == "X"
    gen_freight  = str(carrier_data.get("CRGO_GENFREIGHT", "")).strip() == "X"
    beverages    = str(carrier_data.get("CRGO_BEVERAGES", "")).strip() == "X"
    chemicals    = str(carrier_data.get("CRGO_CHEM", "")).strip() == "X"
    company      = carrier_data.get("LEGAL_NAME", "this carrier")

    # High theft corridor states
    high_risk_states = {"CA", "TX", "FL", "GA", "IL", "NJ", "NY", "PA", "TN"}

    score = 0
    if trailers >= 100:   score += 3
    elif trailers >= 50:  score += 2
    elif trailers >= 20:  score += 1

    if cold_food:   score += 3
    if beverages:   score += 2
    if chemicals:   score += 2
    if gen_freight: score += 1
    if state in high_risk_states: score += 2

    if score >= 8:
        priority = "High"
    elif score >= 5:
        priority = "Medium"
    else:
        priority = "Low"

    cargo_list = []
    if cold_food:   cargo_list.append("refrigerated food")
    if beverages:   cargo_list.append("beverages")
    if chemicals:   cargo_list.append("chemicals")
    if gen_freight: cargo_list.append("general freight")

    cargo_str = " and ".join(cargo_list[:2]) if cargo_list else "high-value cargo"

    return {
        "priority":    priority,
        "reason":      f"{int(trailers)} trailers, {cargo_str} in {state} — "
                       f"{'high' if state in high_risk_states else 'moderate'} theft corridor",
        "outreach_line": f"With {int(trailers)} trailers hauling {cargo_str}, "
                         f"{company.title()} is exactly the profile Admiral was built for.",
        "buyer_title": "Director of Safety",
        "confidence":  min(40 + int(trailers / 10), 75),
    }
