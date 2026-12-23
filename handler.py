# handler.py
import json
import hashlib
import hmac
import re
import datetime
import decimal
import statistics
import urllib.parse
import math
from typing import Dict, Any, Optional

try:
    import httpx  # optional for authenticated sync
except ImportError:
    httpx = None


# ---------- Domain helpers ----------
def mod11(number: str) -> int:
    """Return the Mod‑11 checksum of a numeric string."""
    weights = list(range(2, 10))
    total = sum(int(d) * weights[i % len(weights)] for i, d in enumerate(reversed(number)))
    return (11 - (total % 11)) % 11


def crc16_ccitt(data: bytes) -> int:
    """Compute CRC‑16‑CCITT (0x1021) over data."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ 0x1021 if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def compound_interest(principal: float, rate: float, periods: int) -> float:
    """Compute compound interest: principal * (1+rate)^periods."""
    return principal * ((1 + rate) ** periods)


def hmac_verify(message: bytes, key: bytes, digest: str) -> bool:
    """Verify HMAC‑SHA256 digest."""
    expected = hmac.new(key, message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, digest)


# ---------- Lead scoring ----------
def calculate_lead_score(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Compute a lead score (0‑100) with a breakdown."""
    industry = payload.get("industry", "").lower()
    company_size = int(payload.get("company_size", 0))
    role = payload.get("role", "").lower()
    budget = float(payload.get("budget", 0))
    time_to_decision = payload.get("time_to_decision", "30 days")

    # Base weights
    score = 0
    breakdown = {}

    # Industry relevance
    industry_weights = {"technology": 10, "finance": 8, "healthcare": 7}
    score += industry_weights.get(industry, 5)
    breakdown["industry"] = industry_weights.get(industry, 5)

    # Company size
    size_score = min(company_size / 1000 * 10, 10)
    score += size_score
    breakdown["company_size"] = size_score

    # Role seniority
    role_weights = {"senior manager": 8, "manager": 6, "director": 9, "vp": 10}
    score += role_weights.get(role, 4)
    breakdown["role"] = role_weights.get(role, 4)

    # Budget
    budget_score = min(budget / 10000 * 10, 10)
    score += budget_score
    breakdown["budget"] = budget_score

    # Time to decision
    days = int(re.search(r"(\d+)", time_to_decision).group(1))
    time_score = max(10 - days / 10, 0)
    score += time_score
    breakdown["time_to_decision"] = time_score

    # Normalize to 0‑100
    score = min(score, 100)
    return {"lead_score": round(score, 1), "breakdown": breakdown}


# ---------- Outreach template ----------
def generate_outreach_template(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Return a tailored outreach message."""
    role = payload.get("role", "Professional")
    industry = payload.get("industry", "Industry")
    desired = payload.get("desired_outcome", "meeting")
    budget = payload.get("budget", 0)

    template = (
        f"Hi {{name}},\n\n"
        f"I noticed you're a {role} in {industry}. "
        f"I help companies like yours achieve {desired} with a budget of ${budget:,}.\n\n"
        "Could we schedule a quick call next week?\n\n"
        "Best,\nYour Name"
    )
    return {"template": template}


# ---------- Outreach success ----------
def track_outreach_success(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Compute success metrics from outreach data."""
    sent = bool(payload.get("template_sent"))
    responded = bool(payload.get("response_received"))
    meeting = bool(payload.get("meeting_scheduled"))

    success_rate = 1.0 if meeting else 0.0
    metrics = {
        "sent": sent,
        "responded": responded,
        "meeting_scheduled": meeting,
        "success_rate": round(success_rate, 2),
    }
    return {"outreach_success": metrics}


# ---------- Authenticated sync helper ----------
class ChromeExtensionSync:
    """Simple sync client for Chrome Extension API."""

    def __init__(self, access_token: str):
        self.access_token = access_token
        self.base_url = "https://chrome.google.com/webstore/api/extension"

    def sync_data(self, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not httpx:
            return None
        headers = {"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"}
        try:
            resp = httpx.post(f"{self.base_url}/sync", headers=headers, json=data, timeout=5)
            resp.raise_for_status()
            return resp.json()
        except Exception:
            return None


# ---------- Main dispatcher ----------
def execute_action(action: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch actions and return computed results."""
    if not isinstance(payload, dict):
        raise ValueError("payload must be a dict")

    result: Dict[str, Any] = {"action": action, "status": "unknown"}

    if action == "calculate_lead_score":
        result.update(calculate_lead_score(payload))
        result["status"] = "completed"
    elif action == "generate_outreach_template":
        result.update(generate_outreach_template(payload))
        result["status"] = "completed"
    elif action == "track_outreach_success":
        result.update(track_outreach_success(payload))
        result["status"] = "completed"
    else:
        # Default: return payload unchanged
        result.update({"payload": payload})
        result["status"] = "no-op"

    # Optional sync
    token = tenant_ctx.get("access_token")
    if token:
        sync = ChromeExtensionSync(token)
        sync_resp = sync.sync_data(result)
        if sync_resp:
            result["sync"] = sync_resp

    return result


# ---------- Webhook handler ----------
def handle_webhook(event_type: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Process Chrome Extension webhook events."""
    handled = False
    output: Dict[str, Any] = {"event_type": event_type, "handled": False}

    if event_type in {"invoice.payment_failed", "PAYMENT_OVERDUE"}:
        # Mark outreach as failed
        payload.update({"outreach_success": {"sent": False, "responded": False, "meeting_scheduled": False}})
        output.update(execute_action("track_outreach_success", payload, tenant_ctx))
        handled = True
    elif event_type in {"orders/paid", "order.created"}:
        # Recalculate lead score for new order
        output.update(execute_action("calculate_lead_score", payload, tenant_ctx))
        handled = True
    elif event_type == "lead.score.request":
        output.update(execute_action("calculate_lead_score", payload, tenant_ctx))
        handled = True
    else:
        # Unknown event: log and ignore
        output["note"] = "unhandled event type"

    output["handled"] = handled
    return output