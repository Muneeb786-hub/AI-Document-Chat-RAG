# Actual demo screenshots

These are viewport captures of the real Docker application, not design mockups. The only document is
a synthetic one-page policy created by the browser test. The visible demo banner explicitly identifies
lexical search and quotations. No provider call, customer data or real credential is used or displayed.

- `workspace-desktop.png`: 1600×900 workspace after a successful demo query.
- `citation-desktop.png`: 1600×900 exact source highlighting and extracted-page range.
- `citation-narrow.png`: 768×900 source inspector at the narrower tested viewport. This is not a claim
  that every phone layout or assistive technology has been verified.

To reproduce, start an isolated demo stack as described in the README, then from `frontend/`:

```sh
npx playwright install chromium
PORTFOLIO_SCREENSHOTS=1 npm run test:e2e
```

Export the running stack's disposable `WORKSPACE_ACCESS_TOKEN` first. The test refuses a live backend,
uploads its own synthetic PDF, captures only after login, and deletes its own document in cleanup.
Normal CI runs do not capture screenshots; the opt-in variable writes these files into the repository.
Do not run this capture against a workspace containing private documents, filenames or conversations.
Screenshots are illustrative UI evidence, not measurements of model quality or performance guarantees.

Capture mode uses a 1600px desktop viewport and disables in-flight CSS animations for a settled
frame. Normal CI retains the original 1280px desktop and 768px narrow acceptance viewports.
