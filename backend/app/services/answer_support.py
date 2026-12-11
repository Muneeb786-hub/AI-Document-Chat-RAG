"""Conservative quotation support, not a semantic-entailment classifier."""
import re
from app.core.exceptions import LLMServiceException
from app.services.security_service import security_service


def validate_quotations(answer, sources):
    by_label = {source.label:source for source in sources}
    lines = [line.strip() for line in answer.splitlines() if line.strip()]
    if not lines:
        raise LLMServiceException('No supported source quotation was returned. Please retry.')
    for line in lines:
        match = re.fullmatch(r'(.+?)\s+((?:\[S[1-9][0-9]*\]\s*)+)[.!?]?',line)
        if not match:
            raise LLMServiceException('Answers must contain only verified source quotations with references. Please retry.')
        quote = ' '.join(match[1].strip().strip('"').split()).rstrip('.!?')
        if security_service.inspect_prompt_injection(quote)[0]:
            raise LLMServiceException('The proposed quotation contains adversarial instructions. Please retry with a trusted source.')
        labels = re.findall(r'\[(S[1-9][0-9]*)\]',match[2])
        for label in labels:
            source = by_label.get(label)
            if not source or not quote:
                raise LLMServiceException('The answer referenced unavailable evidence. Please retry.')
            text = ' '.join(source.snippet.split())
            ending = r'[.!?](?:\s|$)'  # Never treat an unpunctuated chunk edge as a complete sentence.
            # A chunk/snippet edge is not proof of a sentence boundary.
            beginning = r'(?:^|(?<=[.!?])\s+)' if source.char_start == 0 else r'(?<=[.!?])\s+'
            if not re.search(beginning + re.escape(quote) + ending,text):
                raise LLMServiceException('The answer contains text not supported by its cited quotation. Please retry.')
