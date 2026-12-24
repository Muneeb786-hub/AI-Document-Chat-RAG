# Dependency advisory review

Reviewed **24 December 2026**, and checked again against PyPI, GitHub and `pip-audit` later that day with the same result. No exception was extended: all of them stop working on **8 January 2027**, and 7 January is
the last day the checks pass with them. Nothing in this project may move that date automatically.

## Result

`pip-audit` 2.10.1 reports 13 findings in the pinned Python dependencies. PyPI and GitHub sources report several advisories
twice, so they are **8 distinct advisories in 2 packages**. Neither package has a fixed release, so there is no update to apply.
No other Python dependency has a known advisory, and `npm audit` reports none for the frontend.

| Package | Advisory | Problem | Severity (GitHub) | Fixed release |
| --- | --- | --- | --- | --- |
| chromadb 1.5.9 | [CVE-2026-45829](https://osv.dev/vulnerability/GHSA-f4j7-r4q5-qw2c) | Code injection in the Chroma server, before sign-in | Critical | None |
| chromadb 1.5.9 | [CVE-2026-45833](https://osv.dev/vulnerability/GHSA-36p7-vc44-83pf) | Code injection in the Chroma server, after sign-in | Critical | None |
| chromadb 1.5.9 | [CVE-2026-45830](https://osv.dev/vulnerability/GHSA-2wm9-hf6c-p5cr) | Chroma server lets any signed-in user reach every tenant | High | None |
| chromadb 1.5.9 | [CVE-2026-45831](https://osv.dev/vulnerability/GHSA-xph7-9rjv-w5fr) | Chroma server role checks ignore the tenant | High | None |
| orjson 3.13.0 | [CVE-2026-120506](https://osv.dev/vulnerability/GHSA-x24x-6cph-g679) | `dumps` writes past its buffer closing nested arrays | Critical | None |
| orjson 3.13.0 | [CVE-2026-111186](https://osv.dev/vulnerability/GHSA-gxwc-9pfr-x84p) | `dumps` overflows its buffer on strings followed by numbers | High | None |
| orjson 3.13.0 | [CVE-2026-111182](https://osv.dev/vulnerability/GHSA-8w9h-qcf8-jg86) | `loads` can return the wrong key after a hash collision | High | None |
| orjson 3.13.0 | [CVE-2026-111189](https://osv.dev/vulnerability/GHSA-xx49-6mph-j9xm) | `loads` reads freed memory from a released `memoryview` | Moderate | None |

## What was checked

- **Releases:** PyPI's newest versions are chromadb 1.5.9 (5 May 2026) and orjson 3.13.0 (7 October 2026), the ones pinned here.
- **Chroma:** its maintainers [merged a fix](https://github.com/chroma-core/chroma/pull/7237) related to the code injection on
  7 July 2026 but have not released it. [The request for a release](https://github.com/chroma-core/chroma/issues/7909) is still open. Its repository
  has a version 1.6.0 since 13 October 2026, but no tag or package, so there is nothing to install.
- **orjson:** its repository has no commit after 3.13.0. The advisories list 3.13.0 as affected.
- **An older orjson:** 3.11.9 is free of one of the four problems and still has the other three. 3.10.5 is free of two but has an
  older recursion flaw. Neither removes the need for an exception, so the version was not changed.

## Can the problems be reached here?

Not through any path that was found. This is evidence about this application, not proof that the packages are safe.

- **Chroma:** all four problems are in its HTTP server. This application runs Chroma as an embedded library, starts no Chroma server,
  exposes no Chroma API, and passes no embedding function. A test starts the application and fails if Chroma's server or
  HTTP client modules, or `sentence_transformers`, are loaded.
- **orjson:** it is installed because Chroma requires it. In the installed Chroma, only the server and the HTTP clients call it.
  A test makes `loads` and `dumps` fail, then uploads, searches and deletes a document successfully.

Both tests are in [`test_medium_controls.py`](../backend/tests/test_medium_controls.py). The
[exceptions](../security/advisory-exceptions.json) name exact versions and advisories, so a new advisory or version still fails
the check. They do not cover running a Chroma server or calling orjson from this application.

## Before 8 January 2027

From that date every CI run fails until someone decides. In order of preference:

1. Update to fixed releases, if they exist by then, and delete the matching exceptions.
2. Otherwise repeat this review, and let the owner choose between a new, short exception and replacing Chroma.

## Container images

The scan of commit [`e5e6ccc`](https://github.com/Muneeb786-hub/AI-Document-Chat-RAG/actions/runs/51514271237) blocked nothing. It listed
high, critical or unrated Debian findings without a Debian fix: 75 in the backend image and 73 in the frontend image. Lower-severity
findings were 139 and 137. The images install available Debian updates when they are built. Passing means that this policy
passed, not that the images have no vulnerabilities.
