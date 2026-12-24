"""Conservative quotation support, not a semantic-entailment classifier."""
import re
from app.core.exceptions import LLMServiceException
from app.core.security import INVISIBLE, normalize_outbound, outbound_spans, redact_sensitive_pii
from app.services.security_service import security_service


def _starts_sentence(text, position, at_page_start):
    before = INVISIBLE.sub('', text[:position])
    if not before.strip():
        return at_page_start  # A chunk/snippet edge is not proof of a sentence boundary.
    return before[-1].isspace() and before.rstrip()[-1] in '.!?'


def _ends_sentence(text, position):
    # Never treat an unpunctuated chunk edge as a complete sentence.
    after = INVISIBLE.sub('', text[position + 1:])
    return text[position] in '.!?' and (not after or after[0].isspace())


def source_quotation(quote, source):
    """
    The source's own wording of a complete sentence that was quoted, or None if the source has no such sentence.

    The provider receives normalized and masked text, so the quotation is looked up in exactly that text. Where
    sentences begin and end is read from the original. Masked values stay masked in the result.
    """
    original = source.snippet
    outbound, spans = outbound_spans(original)
    words = normalize_outbound(quote).split()
    if not words or outbound != redact_sensitive_pii(original):
        return None
    for match in re.finditer('(?=(' + r'\s+'.join(map(re.escape, words)) + '))', outbound):
        first, end = match.span(1)
        if end == len(outbound) or outbound[end] not in '.!?':
            continue
        # Part of a joined letter or of a placeholder is not a quotation.
        if (first and spans[first - 1] == spans[first]) or spans[end] == spans[end - 1] or spans[end].masked:
            continue
        if not (_starts_sentence(original, spans[first].start, source.char_start == 0) and _ends_sentence(original, spans[end].start)):
            continue
        wording, position = '', spans[first].start
        for index in range(first, end):
            if spans[index].masked:
                wording += original[position:spans[index].start] + outbound[index]
                position = spans[index].end
        return ' '.join((wording + original[position:spans[end - 1].end]).split())
    return None


def validate_quotations(answer, sources):
    """Refuse anything but complete quotations. Returns the answer in the wording of its sources."""
    by_label = {source.label:source for source in sources}
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    if not lines:
        raise LLMServiceException('No supported source quotation was returned. Please retry.')
    restored = []
    for line in lines:
        match = re.fullmatch(r'(.+?)\s+((?:\[S[1-9][0-9]*\]\s*)+)[.!?]?',line)
        if not match:
            raise LLMServiceException('Answers must contain only verified source quotations with references. Please retry.')
        quote = match[1].strip().strip('"').strip().rstrip('.!?')
        if security_service.inspect_prompt_injection(' '.join(quote.split()))[0]:
            raise LLMServiceException('The proposed quotation contains adversarial instructions. Please retry with a trusted source.')
        wordings = []
        for label in re.findall(r'\[(S[1-9][0-9]*)\]',match[2]):
            source = by_label.get(label)
            if not source or not quote:
                raise LLMServiceException('The answer referenced unavailable evidence. Please retry.')
            wording = source_quotation(quote, source)
            if wording is None:
                raise LLMServiceException('The answer contains text not supported by its cited quotation. Please retry.')
            wordings.append(wording)
        restored.append(line.replace(quote, wordings[0], 1))
    return '\n'.join(restored)
