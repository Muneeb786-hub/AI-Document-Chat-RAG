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

## Browser acceptance completion

Chromium acceptance tests now exercise the production Docker frontend/backend at 1280px and 768px:
keyboard login, keyboard-triggered upload with a synthetic PDF, real demo retrieval, exact highlighted
source text, tab Home/End behavior, focus restoration after inspector close, a deliberately failed
SSE response, recovery on the next query and memory-only token clearing on reload. Test-created
documents are deleted in cleanup; tests refuse a non-demo backend. The separate API smoke test
continues to verify restart persistence, hashes and deletion with the same production containers.

The upload zone is a named keyboard control, validation errors are alerts, and chat exposes a concise
polite progress/completion status instead of announcing every streamed token. Stream failures append
only validated server correlation IDs and continue to clear citations and success metrics.

Tests run automatically in the existing container CI job with locally installed open-source Chromium.
No third-party browser-testing account is used. Traces, video and screenshots are disabled; test
fixtures are synthetic. Run against a disposable demo stack only:

```sh
cd frontend
npm ci
npx playwright install chromium
WORKSPACE_ACCESS_TOKEN=your_disposable_demo_token npm run test:e2e
```

The security audit found existing dependency advisories during setup. Next.js and matching lint
configuration were updated to 16.5.1 and compatible dependency fixes were applied without a forced
major upgrade. The resulting npm audit had zero reported advisories at implementation time; this is
a point-in-time dependency check, not a guarantee against future vulnerabilities.

This completes the repository-level P4 baseline and its browser regressions. It does not certify
WCAG compliance, mobile-phone layouts below the tested width, screen-reader compatibility across
products or independently reviewed model accuracy. Those remain explicit review limits rather than
claims inferred from automated tests. Use `portfolio-acceptance.md` when presenting the demo.
