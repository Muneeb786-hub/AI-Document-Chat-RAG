"""Build disposable PDFs and ingest through the production lifecycle; never seed ready rows."""
from copy import deepcopy
import fitz
from evaluation.scoring import contains_evidence


async def ingest_corpus(service, dataset):
    from app.services.pdf_service import pdf_service
    ids, pages = {}, {}
    for document in dataset['documents']:
        with fitz.open() as pdf:
            for text in document['pages']:
                page = pdf.new_page()
                remaining = page.insert_textbox(fitz.Rect(40, 40, 550, 780), text, fontsize=11)
                if remaining < 0:
                    raise ValueError('Benchmark page exceeds the fixture PDF bounds')
            content = pdf.tobytes()
        item = await service.ingest(content, document['filename'])
        ids[document['id']] = item.id
        extracted, _ = pdf_service.extract_text_from_bytes(content, document['filename'])
        for page in extracted:
            pages[item.id, page.page_number] = page.text
    cases = deepcopy(dataset['cases'])
    for case in cases:
        case['document_ids'] = [ids[value] for value in case['document_ids']]
        for claim in case['claims']:
            for evidence in claim['evidence']:
                evidence['document_id'] = ids[evidence['document_id']]
    return cases, pages


def evidence_recall(case, chunks):
    """Fraction of gold claims with at least one retrieved supporting passage."""
    if not case['claims']:
        return None
    return sum(any(chunk.doc_id == evidence['document_id'] and
                   chunk.page_number == evidence['page'] and contains_evidence(chunk.content, evidence['quote'])
                   for chunk in chunks for evidence in claim['evidence'])
               for claim in case['claims']) / len(case['claims'])
