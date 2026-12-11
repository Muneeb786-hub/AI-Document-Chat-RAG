import pytest
from app.core.exceptions import LLMServiceException
from app.services.answer_support import validate_quotations
from tests.test_retrieval_accuracy import chunks
from app.services.citation_service import citation_service


@pytest.mark.parametrize('answer', [
    'Backups are retained for 30 days [S1].',
    'Backups are retained for 14 days [S1].\nThe system is certified secure.',
    'The system is certified secure [S1].',
    'valid [S1].',
])
def test_wrong_numbers_uncited_claims_and_negation_fragments_fail(answer):
    sources = citation_service.generate_grounded_citations(chunks('Backups are retained for 14 days. This is not valid.'))
    with pytest.raises(LLMServiceException):
        validate_quotations(answer,sources)


def test_complete_verbatim_quotations_pass_but_wrong_source_does_not():
    sources = citation_service.generate_grounded_citations(chunks('Backups are retained for 14 days.') + chunks('Backups are retained for 30 days.',doc_id='other'))
    validate_quotations('Backups are retained for 14 days [S1].\nBackups are retained for 30 days [S2].',sources)
    with pytest.raises(LLMServiceException):
        validate_quotations('Backups are retained for 30 days [S1].',sources)
