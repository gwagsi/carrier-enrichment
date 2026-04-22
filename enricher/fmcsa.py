"""
FMCSA API client — verify carrier is still active.
Free API: https://mobile.fmcsa.dot.gov/QCDevsite/docs/qcApi
"""
import os
import requests
import time

FMCSA_BASE = "https://mobile.fmcsa.dot.gov/qc/services"
FMCSA_KEY  = os.getenv("FMCSA_API_KEY", "")


def check_carrier_active(dot_number: str, retries: int = 2) -> dict:
    """
    Check if a carrier is still active via FMCSA API.
    Returns dict with keys: active (bool), safety_rating, entity_type, error
    """
    if not FMCSA_KEY:
        # No API key — skip FMCSA check, assume active
        return {"active": True, "safety_rating": "UNKNOWN", "error": "No API key"}

    url = f"{FMCSA_BASE}/carriers/{dot_number}?webKey={FMCSA_KEY}"
    for attempt in range(retries):
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 404:
                return {"active": False, "safety_rating": None, "error": "Not found"}
            if resp.status_code != 200:
                time.sleep(2)
                continue
            data = resp.json().get("content", {})
            if not data:
                return {"active": False, "safety_rating": None, "error": "Empty response"}

            carrier = data.get("carrier", {})
            status  = carrier.get("allowedToOperate", "N")
            rating  = carrier.get("safetyRating", "Unrated")
            return {
                "active":        status == "Y",
                "safety_rating": rating,
                "error":         None
            }
        except Exception as e:
            if attempt == retries - 1:
                return {"active": True, "safety_rating": "UNKNOWN", "error": str(e)}
            time.sleep(2)

    return {"active": True, "safety_rating": "UNKNOWN", "error": "Max retries"}
