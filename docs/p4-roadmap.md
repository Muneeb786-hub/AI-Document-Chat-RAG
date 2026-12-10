# P4 priorities and first increment

P4 focuses on user-facing acceptance while preserving the single shared-workspace model and the
verified P0–P3 baseline. No paid provider, monitoring account or hosting resource is required.

1. Accessible source inspection and keyboard workflows: implement tab keyboard behavior and explicit
   relationships, then test focus restoration, upload/selection and chat announcements in a real browser.
2. Actionable failures: display safe request references next to API errors, then cover SSE failures
   and operator troubleshooting end to end without leaking tokens or document content.
3. Automated browser acceptance: repeat the synthetic upload/query/source/restart/delete flow across
   viewport sizes and keyboard-only input; retain provenance and refusal assertions.
4. Portfolio review: demonstrate measured behavior and limitations, independently review evaluation
   questions and document accessible workflows. This is separate from implementing tenant isolation.

## Implemented in this increment

Source-inspector tabs implement ArrowLeft/ArrowRight wrapping, Home/End, roving tab focus and automatic
activation. Each tab identifies its panel, the active panel identifies its tab, and loading is exposed
through aria-busy. Tab and unrelated keys retain their native behavior. No source content or citation
coordinates are changed. These changes do not constitute a full accessibility audit.

API errors retain the existing server message/fallback, with a reference appended only when the
response X-Request-ID matches the server's 32-character lowercase hexadecimal format. Invalid header
values are ignored. Malformed JSON/message objects produce a safe status fallback. The existing
memory-only workspace token is unchanged; references are diagnostic IDs, not credentials.

Regression tests exercise wrapping, Home/End, unrelated keys, component tab/panel relationships,
keyboard activation/focus, loading semantics and safe error-reference handling. Backend, retrieval
and Docker regressions remain CI gates. Full browser/screen-reader review and the later priorities
above remain outstanding; this first increment does not mark all P4 work complete.
