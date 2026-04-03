from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig

from ..models import MaskingResult, PIIEvent, PIIMaskingError

_SUPPORTED_ENTITIES = ["US_SSN", "US_BANK_NUMBER"]

_REPLACEMENTS = {
    "US_SSN": "<REDACTED_SSN>",
    "US_BANK_NUMBER": "<REDACTED_BANK_ACCOUNT>",
}


class PIIMasker:
    def __init__(self) -> None:
        self._analyzer = AnalyzerEngine()
        self._anonymizer = AnonymizerEngine()

    def mask(self, text: str) -> MaskingResult:
        try:
            results = self._analyzer.analyze(
                text=text,
                entities=_SUPPORTED_ENTITIES,
                language="en",
            )

            operators = {
                entity: OperatorConfig("replace", {"new_value": replacement})
                for entity, replacement in _REPLACEMENTS.items()
            }

            anonymized = self._anonymizer.anonymize(
                text=text,
                analyzer_results=results,
                operators=operators,
            )

            events = [
                PIIEvent(
                    entity_type=item.entity_type,
                    start=item.start,
                    end=item.end,
                    replacement=_REPLACEMENTS.get(item.entity_type, "<REDACTED>"),
                )
                for item in anonymized.items
            ]

            return MaskingResult(anonymized_text=anonymized.text, events=events)

        except Exception as exc:
            raise PIIMaskingError(f"PII masking failed: {exc}") from exc
