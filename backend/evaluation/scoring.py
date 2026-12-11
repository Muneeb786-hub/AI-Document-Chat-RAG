"""Conservative gold-alias matching, not general semantic entailment or a model judge."""
import json
import re
from pathlib import Path

DATASET = Path(__file__).with_name('dataset.json')
REFUSAL = 'The provided document(s) do not contain sufficient information to answer this question.'


def normalize(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def contains_evidence(text, quote):
    # PDF line wrapping may differ; exact citation offsets are checked separately.
    return ' '.join(quote.split()) in ' '.join(text.split())


def load_dataset(path=None):
    data = json.loads(Path(path or DATASET).read_text(encoding='utf-8'))
    documents = {doc['id']: doc for doc in data['documents']}
    if len(documents) != len(data['documents']) or len({c['id'] for c in data['cases']}) != len(data['cases']):
        raise ValueError('Duplicate benchmark IDs')
    for case in data['cases']:
        if not set(case['document_ids']) <= documents.keys():
            raise ValueError('Unknown document scope')
        for claim in case['claims']:
            if not claim['answers'] or not claim['evidence']:
                raise ValueError('Claims need answer aliases and evidence')
            for evidence in claim['evidence']:
                doc_id, page = evidence['document_id'], evidence['page']
                if (doc_id not in case['document_ids'] or page < 1 or
                        evidence['quote'] not in documents[doc_id]['pages'][page - 1]):
                    raise ValueError('Invalid gold evidence')
    return data


def score(case, response, pages):
    """Score one answer. pages maps (runtime document ID, page) to extracted text.

    Each line or sentence must be an approved answer alias followed by its source
    markers, e.g. `14 days [S1].`. Unknown paraphrases fail for manual review.
    Citation support requires gold evidence in that same unit's cited exact span.
    """
    answer, citations = response['answer'], response.get('citations', [])
    if not case['claims']:
        refusal = answer.strip() == REFUSAL and not citations
        return dict(answer_accuracy=refusal, citation_support=refusal, refusal_correct=refusal,
                    passed=refusal)

    by_label = {c['label']: c for c in citations}
    provenance = bool(citations) and len(by_label) == len(citations)
    for citation in citations:
        page = pages.get((citation['doc_id'], citation['page_number']), '')
        start, end = citation['char_start'], citation['char_end']
        provenance &= (citation['doc_id'] in case['document_ids'] and
                       citation.get('offset_basis') == 'extracted_page_text' and
                       0 <= start < end <= len(page) and page[start:end] == citation['snippet'])

    units = [unit.strip() for unit in re.split(r'[.!?\n]+', answer) if unit.strip()]
    matched, supported, referenced = set(), set(), set()
    all_units_known = bool(units)
    all_references_supported = True
    for unit in units:
        labels = re.findall(r'\[(S\d+)\]', unit)
        referenced.update(labels)
        all_references_supported &= bool(labels)
        text = normalize(re.sub(r'\[S\d+\]', '', unit))
        matches = [i for i, claim in enumerate(case['claims'])
                   if text in {normalize(alias) for alias in claim['answers']}]
        all_units_known &= bool(matches)
        for label in labels:
            source = by_label.get(label)
            all_references_supported &= bool(source) and any(
                source['doc_id'] == evidence['document_id'] and source['page_number'] == evidence['page']
                and contains_evidence(source['snippet'], evidence['quote'])
                for i in matches for evidence in case['claims'][i]['evidence'])
        for i in matches:
            matched.add(i)
            for label in labels:
                source = by_label.get(label)
                if source and any(source['doc_id'] == e['document_id'] and
                                  source['page_number'] == e['page'] and contains_evidence(source['snippet'], e['quote'])
                                  for e in case['claims'][i]['evidence']):
                    supported.add(i)
    accuracy = all_units_known and len(matched) == len(case['claims'])
    support = (provenance and all_references_supported and all_units_known and len(supported) == len(case['claims'])
               and referenced == set(by_label))
    return dict(answer_accuracy=bool(accuracy), citation_support=bool(support),
                refusal_correct=None, passed=bool(accuracy and support))


def aggregate(results):
    if not results:
        raise ValueError('Cannot score an empty evaluation')
    return {name: sum(r[name] for r in results if r[name] is not None) /
            sum(r[name] is not None for r in results)
            for name in ('answer_accuracy', 'citation_support', 'refusal_correct', 'passed')
            if any(r[name] is not None for r in results)}
