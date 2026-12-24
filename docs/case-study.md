# Case study: document answers you can check

## Problem

People who ask questions of policies and contracts need to know where an answer came from. A fluent answer with a wrong or
invented source is worse than none. Once several teams share one system, an answer must also never reveal another team's document.

This project is a self-hosted PDF question service built around those two needs. It is a portfolio project: it has not been deployed,
has no customers, and its billing is simulated.

## Key decisions

| Decision | Reason | Cost |
| --- | --- | --- |
| Answers are validated quotations or a refusal | A program can check a quotation against its source. It cannot reliably check a paraphrase. | Answers read less naturally |
| SQLite, embedded Chroma and one backend process | One transaction can cover membership, limits and document state, and there is little to operate | No horizontal scaling |
| A separate demo mode instead of a fallback | A provider failure is shown as a failure and never turns into a fake answer | Demo search matches words, not meaning |
| Paid calls off by default, behind a switch and a ceiling | A public repository should not be able to surprise anyone with a bill | Live use needs deliberate setup |

## Citation provenance

1. Text is extracted page by page and cut into chunks that keep their original character positions.
2. Each retrieved chunk becomes a labelled source (`S1`, `S2`) with its document ID, page and character range.
3. A live answer must consist of complete quotations from the sources it names. The server checks it before sending anything;
   otherwise the request fails visibly.
4. The inspector highlights the stored range. If the index has changed since, it says so instead of guessing.

This proves that the words are in the document. It does not prove that they answer the question or are true.
[Validation code](../backend/app/services/answer_support.py) · [Retrieval](retrieval.md)

## Ownership enforcement

- The browser names a workspace, but the server decides from its own membership records. Unknown and forbidden workspaces give the same 404.
- Each API route has a permission in [one table](../backend/app/core/permissions.py). A route missing from it is refused.
- Vector search runs only over document IDs that SQLite says are ready and belong to the workspace, and results are checked again afterwards.
- Access is checked again when a reply is sent, so someone removed in the middle of an answer does not receive it.
- Conversations are private to one person. Deleting a document erases every saved answer that quotes it.

[Access model](access-model.md)

## Failure handling

| Failure | Behavior |
| --- | --- |
| Crash during upload or deletion | A journal entry written first lets the next start finish or undo the work |
| Malformed or hostile PDF | Parsed in a child process with time and memory limits, and system-call filtering on Linux |
| Two uploads reach the last free place together | The count and the insert share one transaction, so only one succeeds |
| Repeated or late billing event | Events are numbered. Only one newer than the last applied has an effect. |
| Provider timeout or cut-off stream | Shown as an error with a request ID, without sources |
| Failed account migration | One transaction, compared record by record with a required snapshot, then kept or rolled back |

## Evaluation

- **Measured offline:** 16 synthetic questions with annotated evidence, five of which must be refused, and 9 in Spanish, French and
  German. On 24 December 2026 all required evidence was found within the first two results.
- **Tested with scripted responses:** wrong numbers, wrong documents, shifted positions, invented quotations and missing labels must all be rejected.
- **Not measured:** the accuracy of a live model. That needs paid calls and an independently reviewed set of questions.

A small synthetic set detects regressions. It does not predict quality on real documents. [Evaluation method](evaluation.md)

## What I would do next

Measure live answers within an approved budget, replace or update Chroma [before its advisory exceptions expire](advisory-review.md),
and move storage and background work to services that allow more than one backend, once real usage justifies it.
