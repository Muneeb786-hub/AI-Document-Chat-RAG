# Dependency advisory review

Reviewed **25 December 2026** against PyPI, OSV, GitHub, the CVE records and `pip-audit` 2.10.1.

- **13 findings, 8 distinct problems, 2 packages.** The databases list some problems two or three times.
- **No fixed release** of either package exists, so there is no update to apply.
- **The exceptions were not extended.** 7 January 2027 is the last day the checks pass with them. An extension needs the owner's approval.
- No other pinned Python dependency has a known advisory, and `npm audit` reports none for the frontend.

## Each finding

"Reached here" means that code of this application, or a request to it, can get to the flawed code.

| # | Advisory | `pip-audit` entries | Affected versions | What an attacker needs | Reached here? |
| --- | --- | --- | --- | --- | --- |
| 1 | [CVE-2026-45829](https://osv.dev/vulnerability/GHSA-f4j7-r4q5-qw2c), critical | 2 | chromadb 1.0.0 to 1.5.9 | HTTP access to a Chroma server; no sign-in | No. No Chroma server is started or loaded |
| 2 | [CVE-2026-45833](https://osv.dev/vulnerability/GHSA-36p7-vc44-83pf), critical | 1 | chromadb 0.4.17 to 1.5.9 | A Chroma server account that may update collections | No. Same reason; collections have no embedding function |
| 3 | [CVE-2026-45830](https://osv.dev/vulnerability/GHSA-2wm9-hf6c-p5cr), high | 1 | chromadb 0.4.17 to 1.5.9 | Any Chroma server account | No. Chroma accounts and tenants are not used; this application checks ownership itself |
| 4 | [CVE-2026-45831](https://osv.dev/vulnerability/GHSA-xph7-9rjv-w5fr), high | 1 | chromadb 0.5.0 to 1.5.9 | A Chroma server that uses its role provider | No. That provider is not configured |
| 5 | [CVE-2026-120506](https://osv.dev/vulnerability/GHSA-x24x-6cph-g679), critical | 2 | orjson 3.10.6 to 3.13.0, some 3.8 wheels | Nested lists passed to `orjson.dumps` | No. `dumps` is never called |
| 6 | [CVE-2026-111186](https://osv.dev/vulnerability/GHSA-gxwc-9pfr-x84p), high | 2 | orjson 3.12.0 and 3.13.0 | Strings followed by numbers passed to `orjson.dumps` | No. `dumps` is never called |
| 7 | [CVE-2026-111182](https://osv.dev/vulnerability/GHSA-8w9h-qcf8-jg86), high | 2 | orjson 2.0.10 to 3.13.0 | JSON with chosen key names passed to `orjson.loads` | No. `loads` is never called |
| 8 | [CVE-2026-111189](https://osv.dev/vulnerability/GHSA-xx49-6mph-j9xm), moderate | 2 | orjson 3.5.0 to 3.13.0 | A released `memoryview` passed to `orjson.loads` | No. `loads` is never called |

## Evidence, and what it does not show

- **Chroma** runs inside the backend process as an embedded library. A test starts the application and fails if Chroma's server, its
  FastAPI clients or `sentence_transformers` are loaded.
- **orjson** is installed because Chroma requires it, and it is loaded: importing Chroma imports its HTTP client module, which imports
  orjson. It is not called. A test makes `loads` and `dumps` fail, then uploads, searches and deletes a document successfully.
- Both tests are in [`test_medium_controls.py`](../backend/tests/test_medium_controls.py). They cover the paths that this application
  uses. They are not proof that the packages are safe.

## Fixes and mitigations looked at

| Option | Finding |
| --- | --- |
| Newer chromadb | 1.5.9 (5 May 2026) is the newest. A [partial fix](https://github.com/chroma-core/chroma/pull/7237) was merged on 7 July and version 1.6.0 was prepared on 13 October, but [neither was released](https://github.com/chroma-core/chroma/issues/7909) |
| Older chromadb | Versions before 0.4.17 avoid all four but use another storage format and API. Not a compatible change |
| Newer orjson | 3.13.0 (7 October 2026) is the newest and has no later commit |
| Older orjson | 3.11.9 avoids only number 6. 3.10.5 avoids 5 and 6 but has an older recursion flaw |
| Removing orjson | Chroma cannot be imported without it |
| [meteorjson](https://pypi.org/project/meteorjson/), a fork by Trail of Bits, who [published the orjson problems](https://blog.trailofbits.com/2026/12/10/unpatched-critical-vulnerabilities-in-orjson/) | Free, and maintained only until 31 May 2027. It can redirect `import orjson`, but `pip` still installs orjson because Chroma requires it, so the findings would remain. It adds two packages and a start-up hook to protect calls that never happen. Not adopted |
| Replacing Chroma | Removes all 13 findings. It is a larger change to storage, migration, backup and retrieval, and needs its own plan |

The mitigations in place are the embedded configuration, the two tests, and exceptions that name exact versions and advisories, so
that a new version or advisory fails the checks. This review removed `CVE-2026-120505` from the exceptions: it has no public
record, so nobody could have reviewed it.

## Before 8 January 2027

From that date every CI run fails until someone decides. In order of preference:

1. Update to fixed releases, if they exist by then, and delete the matching exceptions.
2. Otherwise the owner chooses between a short, dated extension and replacing Chroma.

**Proposed, not approved:** one extension to 5 February 2027, four weeks, for the same 8 problems and the same exact versions. It would
end early if a fixed release appears, or if this application starts to use a Chroma server or to call orjson.

**Risk that remains with an extension:**

- The vulnerable code stays installed. A later code change, or another flaw that already lets an attacker run code in the backend, could reach it.
- Chroma has released nothing for over seven months, and the orjson maintainer has not published a fix. Four weeks may not be enough, and then replacing Chroma is the lasting answer.
- Running a Chroma server, or calling orjson from this application, is not covered.

## Container images

A scan of locally built images on 25 December 2026 blocked nothing. It listed high, critical or unrated Debian findings that Debian has
not fixed: 91 in the backend image and 90 in the frontend image, up from 75 and 73 a day earlier. 34 of them in each image are in SQLite.
This application stores its data in SQLite, but it runs only its own statements with bound values, and it never opens a database file
that somebody uploads. Chroma also carries a SQLite of its own inside its package, which this scan does not see; the application sends
it no full-text queries. Lower-severity findings were 142 and 138. The images install available Debian updates when they are built, so
rebuild them before a release. Passing means that this policy passed, not that the images have no vulnerabilities.
