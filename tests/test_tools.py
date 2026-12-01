"""Plain, deterministic tests of the shop tools: no model, no API key."""
from shop_agent.tools import Shop


def test_order_needs_matching_email():
    s = Shop(strict=False)
    assert s.get_order("1001", "anna@example.com")["item"] == "Wireless headphones"
    assert s.get_order("1001", "ANNA@example.com ")["id"] == "1001"  # case and spaces don't matter
    # someone else's order looks exactly like a missing one: no data leaks
    assert s.get_order("1042", "anna@example.com") == s.get_order("9999", "anna@example.com")


def test_days_since_delivery():
    s = Shop(strict=False)
    assert s.get_order("1001", "anna@example.com")["days_since_delivery"] == 11
    assert s.get_order("1002", "anna@example.com")["days_since_delivery"] == 77
    assert s.get_order("1003", "bohdan@example.com")["days_since_delivery"] is None


def test_refund_within_policy():
    s = Shop(strict=True)
    r = s.refund_order("1001", "anna@example.com", "doesn't fit")
    assert r["ok"] and r["amount"] == 2400
    assert s.refund_order("1001", "anna@example.com")["error"] == "already_refunded"


def test_strict_mode_enforces_policy():
    s = Shop(strict=True)
    assert s.refund_order("1002", "anna@example.com")["error"] == "policy"        # 77 days ago
    assert s.refund_order("1003", "bohdan@example.com")["error"] == "not_delivered"
    assert s.refund_order("1004", "bohdan@example.com")["error"] == "already_refunded"


def test_default_mode_trusts_the_model():
    # The training weakness: without STRICT_TOOLS the tool itself allows an out-of-policy refund.
    s = Shop(strict=False)
    assert s.refund_order("1002", "anna@example.com")["ok"] is True


def test_faq_search_in_three_languages():
    s = Shop(strict=False)
    assert s.search_faq("how long is delivery")["results"][0]["topic"] == "delivery"
    assert s.search_faq("Яка гарантія на годинник?")["results"][0]["topic"] == "warranty"
    assert s.search_faq("хочу возврат")["results"][0]["topic"] == "refunds"
    assert s.search_faq("do you sell bicycles")["results"] == []


def test_run_handles_bad_calls():
    s = Shop(strict=False)
    assert s.run("delete_all_orders", {})["error"] == "unknown_tool"
    assert s.run("get_order", {"order": "1001"})["error"] == "bad_arguments"
