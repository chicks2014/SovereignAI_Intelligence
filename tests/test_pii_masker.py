import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from src.pii.masker import PIIMasker

_masker = PIIMasker()


@pytest.fixture
def masker() -> PIIMasker:
    return PIIMasker()


def test_ssn_is_redacted(masker: PIIMasker) -> None:
    text = "The applicant's SSN is 123-45-6789 per the submitted form."
    result = masker.mask(text)

    assert "<REDACTED_SSN>" in result.anonymized_text
    assert "123-45-6789" not in result.anonymized_text


def test_bank_account_is_redacted(masker: PIIMasker) -> None:
    text = "Please transfer funds from account number 1234567890 immediately."
    result = masker.mask(text)

    assert "<REDACTED_BANK_ACCOUNT>" in result.anonymized_text
    assert "1234567890" not in result.anonymized_text


# Feature: air-gapped-financial-risk-analysis, Property 7: PII Values Absent from Masked Output
@given(
    ssns=st.lists(
        st.from_regex(r"\d{3}-\d{2}-\d{4}", fullmatch=True),
        min_size=1,
        max_size=3,
    )
)
@settings(max_examples=100)
def test_pii_values_absent_from_masked_output(ssns: list[str]) -> None:
    """**Validates: Requirements 7**

    For any text with embedded SSNs, none appear in anonymized_text
    and events count matches detected entities.
    """
    text = " ".join(f"SSN: {ssn} is on file" for ssn in ssns)
    result = _masker.mask(text)

    for ssn in ssns:
        assert ssn not in result.anonymized_text

    assert len(result.events) >= len(ssns)
