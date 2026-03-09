"""Unit tests for legacy mock placeholder filtering in contract responses."""

from app.api.v1.endpoints.contracts import (
    _first_non_placeholder,
    _infer_contract_type_from_text,
    _is_invalid_contract_name,
    _is_invalid_customer_vendor,
    _is_legacy_mock_customer,
)


def test_legacy_mock_customer_detection():
    assert _is_legacy_mock_customer("Beta LLC") is True
    assert _is_legacy_mock_customer("Acme Corp") is True
    assert _is_legacy_mock_customer("Contoso Ltd") is False


def test_invalid_contract_name_detection():
    assert _is_invalid_contract_name("Master Services Agreement") is True
    assert _is_invalid_contract_name("Page 1 of 7") is True
    assert _is_invalid_contract_name("in such connection one party may need to disclose") is True
    assert _is_invalid_contract_name("Mutual Confidentiality and Nondisclosure Agreement") is False


def test_first_non_placeholder_prefers_real_value():
    value = _first_non_placeholder(
        ["Beta LLC", "Acme Corp", "Contoso Ltd"],
        _is_legacy_mock_customer,
    )
    assert value == "Contoso Ltd"


def test_first_non_placeholder_contract_name_skips_generic_and_fragment_values():
    value = _first_non_placeholder(
        ["NDA", "Page 1 of 7", "Master Services Agreement", "Mutual Confidentiality and Nondisclosure Agreement"],
        _is_invalid_contract_name,
    )
    assert value == "Mutual Confidentiality and Nondisclosure Agreement"


def test_invalid_customer_vendor_detection_filters_sentence_fragments():
    assert _is_invalid_customer_vendor("in such connection one party may need to disclose") is True
    assert _is_invalid_customer_vendor("Data Recipient with") is True
    assert _is_invalid_customer_vendor("CSE Mutual Co") is True
    assert _is_invalid_customer_vendor("Vendor") is True
    assert _is_invalid_customer_vendor("parties Purpose") is True
    assert _is_invalid_customer_vendor("Oregon Energy Trust") is False


def test_infer_contract_type_from_title_or_filename():
    assert _infer_contract_type_from_text("Mutual Confidentiality and Nondisclosure Agreement") == "NDA"
    assert _infer_contract_type_from_text("Customer MSA 2026") == "MSA"
    assert _infer_contract_type_from_text("Statement of Work - Phase 1") == "SOW"
    assert _infer_contract_type_from_text("Commercial Amendment No. 2") == "amendment"
    assert _infer_contract_type_from_text("Subscription Order Form") == "order_form"
