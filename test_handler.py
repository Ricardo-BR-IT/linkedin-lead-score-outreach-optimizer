# test_handler.py
import pytest
from handler import execute_action, handle_webhook


def test_calculate_lead_score_default_payload():
    payload = {
        "profile_url": "https://www.linkedin.com/in/john-doe",
        "industry": "Technology",
        "company_size": 200,
        "role": "Senior Manager",
        "desired_outcome": "meeting",
        "budget": 5000,
        "time_to_decision": "30 days",
    }
    tenant_ctx = {}
    result = execute_action("calculate_lead_score", payload, tenant_ctx)

    assert result["action"] == "calculate_lead_score"
    assert result["status"] == "completed"
    assert "lead_score" in result
    assert "breakdown" in result

    # Verify exact numeric invariants
    # industry: Technology -> 10
    # company_size: 200/1000*10 = 2.0
    # role: Senior Manager -> 8
    # budget: 5000/10000*10 = 5.0
    # time_to_decision: 30 days -> max(10 - 30/10, 0) = 7.0
    expected_breakdown = {
        "industry": 10,
        "company_size": 2.0,
        "role": 8,
        "budget": 5.0,
        "time_to_decision": 7.0,
    }
    assert result["breakdown"] == expected_breakdown
    expected_score = round(10 + 2.0 + 8 + 5.0 + 7.0, 1)
    assert result["lead_score"] == expected_score


def test_generate_outreach_template_and_track_success_edge_cases():
    # Test generate_outreach_template with edge case values
    payload_template = {
        "role": "VP",
        "industry": "Finance",
        "desired_outcome": "demo",
        "budget": 100000,
    }
    tenant_ctx = {}
    result_template = execute_action("generate_outreach_template", payload_template, tenant_ctx)
    assert result_template["action"] == "generate_outreach_template"
    assert result_template["status"] == "completed"
    assert "template" in result_template
    assert "VP" in result_template["template"]
    assert "Finance" in result_template["template"]
    assert "demo" in result_template["template"]
    assert "$100,000" in result_template["template"]

    # Test track_outreach_success with all True
    payload_success = {
        "template_sent": True,
        "response_received": True,
        "meeting_scheduled": True,
    }
    result_success = execute_action("track_outreach_success", payload_success, tenant_ctx)
    assert result_success["action"] == "track_outreach_success"
    assert result_success["status"] == "completed"
    assert result_success["outreach_success"]["sent"] is True
    assert result_success["outreach_success"]["responded"] is True
    assert result_success["outreach_success"]["meeting_scheduled"] is True
    assert result_success["outreach_success"]["success_rate"] == 1.0

    # Test track_outreach_success with all False
    payload_fail = {
        "template_sent": False,
        "response_received": False,
        "meeting_scheduled": False,
    }
    result_fail = execute_action("track_outreach_success", payload_fail, tenant_ctx)
    assert result_fail["outreach_success"]["sent"] is False
    assert result_fail["outreach_success"]["responded"] is False
    assert result_fail["outreach_success"]["meeting_scheduled"] is False
    assert result_fail["outreach_success"]["success_rate"] == 0.0


def test_handle_webhook_payment_failed_event():
    payload = {
        "profile_url": "https://www.linkedin.com/in/jane-smith",
        "industry": "Healthcare",
        "company_size": 500,
        "role": "Director",
        "budget": 20000,
        "time_to_decision": "14 days",
    }
    tenant_ctx = {}
    result = handle_webhook("invoice.payment_failed", payload, tenant_ctx)

    assert result["event_type"] == "invoice.payment_failed"
    assert result["handled"] is True
    assert "outreach_success" in result
    assert result["outreach_success"]["sent"] is False
    assert result["outreach_success"]["responded"] is False
    assert result["outreach_success"]["meeting_scheduled"] is False
    assert result["outreach_success"]["success_rate"] == 0.0


def test_boundary_and_invalid_values():
    # Test with zero values
    payload_zero = {
        "industry": "",
        "company_size": 0,
        "role": "",
        "budget": 0,
        "time_to_decision": "0 days",
    }
    tenant_ctx = {}
    result_zero = execute_action("calculate_lead_score", payload_zero, tenant_ctx)
    assert result_zero["status"] == "completed"
    assert result_zero["lead_score"] >= 0
    assert result_zero["breakdown"]["company_size"] == 0.0
    assert result_zero["breakdown"]["budget"] == 0.0

    # Test with very large values
    payload_large = {
        "industry": "Technology",
        "company_size": 1000000,
        "role": "VP",
        "budget": 10000000,
        "time_to_decision": "1 day",
    }
    result_large = execute_action("calculate_lead_score", payload_large, tenant_ctx)
    assert result_large["status"] == "completed"
    assert result_large["lead_score"] <= 100
    assert result_large["breakdown"]["company_size"] == 10.0
    assert result_large["breakdown"]["budget"] == 10.0

    # Test with invalid payload type
    with pytest.raises(ValueError):
        execute_action("calculate_lead_score", "not a dict", tenant_ctx)

    # Test unknown action
    result_unknown = execute_action("unknown_action", {"key": "value"}, tenant_ctx)
    assert result_unknown["status"] == "no-op"
    assert result_unknown["payload"] == {"key": "value"}

    # Test webhook with unknown event type
    result_webhook_unknown = handle_webhook("unknown.event", {}, tenant_ctx)
    assert result_webhook_unknown["handled"] is False
    assert result_webhook_unknown["note"] == "unhandled event type"