# Actual demo screenshots

Refreshed 11 December 2026 from runtime `d88a9d3` with the current capture test. These are real
viewport captures of the application, not mockups. The backend runs in the current Linux Docker image;
the production-built frontend runs locally. This capture used Playwright with installed Chrome
(`PLAYWRIGHT_CHANNEL=chrome`); CI uses its pinned Playwright Chromium build. All content is synthetic; demo mode uses lexical search
and quotations. No provider calls, customer data or real credentials are displayed.

- `workspace-desktop.png`: 1600×900 workspace after real retrieval and feedback save/remove checks.
- `citation-desktop.png`: 1600×900 exact highlighted source span.
- `citation-narrow.png`: 768×900 source inspector modal.
- `citation-phone.png`: 390×844 source inspector modal.
- `comparison-desktop.png`: 1600×900 retrieved-evidence table for two same-named documents with distinct IDs.

To reproduce, start a disposable demo stack using the README, then from `frontend/`:

```sh
npm ci --no-audit --no-fund
npx playwright install chromium
PORTFOLIO_SCREENSHOTS=1 npm run test:e2e
```

Export that stack's disposable `WORKSPACE_ACCESS_TOKEN` first. Tests reject a live backend, upload
synthetic PDFs, capture after login and delete their own documents in cleanup. Use an empty disposable
workspace: other documents, filenames or conversations could otherwise appear. Normal CI does not
write screenshots; the opt-in flag writes into this directory and disables capture-frame animations.
Normal acceptance widths are 1280, 768 and 390 px; capture mode uses 1600 px for desktop only.

Screenshots demonstrate UI behavior, not model quality, WCAG certification or performance guarantees.
Follow the [demo walkthrough](../demo-walkthrough.md) to demonstrate persistence and deletion as well.
