# Five-minute guided demo

Everything runs on your computer with synthetic PDFs. It needs no provider key, makes no paid call and costs nothing.
**Demo answers are passages quoted word for word, not written by a model. Plans and payments are simulated.**

## Set up

You need Docker with Compose, and Python 3.9 or later. The first build downloads the base images and packages and takes several
minutes, so do it before you present.

```sh
python3 scripts/demo.py start
```

Open **http://localhost:3002**. The script creates these accounts and writes their random passwords to `.demo/accounts.json`:

| Account | Role | Workspace | Documents |
| --- | --- | --- | --- |
| `maya@lyra.example.test` | Admin | Lyra Operations | 2 |
| `ravi@lyra.example.test` | Reader | Lyra Operations | The same 2 |
| `omar@orion.example.test` | Admin | Orion Operations | 10, the Free plan's limit |

Two more PDFs wait in `.demo/pdfs/upload-yourself/`. `.demo` is a hidden folder that Git ignores; in a macOS file dialog press
Cmd+Shift+. to show it. Use a second browser profile or private window to stay signed in as two people.

## Walk through

| Time | Do | Say |
| --- | --- | --- |
| 0:00 | Sign in as **Maya**. Point at the offline demo note under the question field. | Sessions are random cookies that page scripts cannot read. The server stores only their hashes. |
| 0:25 | Choose **Add PDFs** and pick `lyra-remote-work.pdf`. Choose **Select all**. | A PDF is parsed in a separate process with time and memory limits. A SQLite journal lets an interrupted upload recover after a restart. |
| 1:00 | Ask: **How many days are Lyra production backups retained?** | Retrieval searches only the selected documents of this workspace. Demo mode ranks by matching words and quotes the passages. |
| 1:25 | Choose **S1**. | The highlight is the exact stored range of characters on page 2, not a text search for something similar. |
| 1:50 | Reload the page. Open **Conversations** and reopen the question. | The answer was saved before it was sent. Deleting a document also erases saved answers that quote it. |
| 2:15 | Sign out in **Settings**, then sign in as **Ravi**. Open **Conversations**. | A reader can ask but has no upload, rebuild or delete. The server refuses those too. Maya's conversation is not listed: conversations are private, even from admins. |
| 2:55 | Sign out, then sign in as **Omar**. Choose **Select all documents** and ask the **same question about Lyra**. | The answer quotes Orion's 14 days. Nothing from Lyra can appear, because the workspace comes from the server's own membership records. |
| 3:30 | Upload `orion-site-checklist-10.pdf`. | The Free plan holds 10 documents, so this one is refused. The check and the insert share one transaction, so simultaneous uploads cannot pass it together. |
| 3:55 | Open **Settings**, then **Usage & Plans**, and choose **Switch to Pro**. Close it and upload again. | Prices and payments are simulated. The limit change is real. A plan can never turn on paid AI calls. |
| 4:25 | In **Usage & Plans**, choose **Cancel plan**, then **End billing period**. | Now 11 of 10 documents: nothing is deleted, and only new uploads are blocked. |
| 4:45 | Close by showing the [case study](case-study.md) and the latest CI run. | Live-model accuracy has not been measured. |

`frontend/e2e/demo.spec.ts` performs these steps in a browser, and CI runs it on every change.

If asked: demo questions do not count toward the monthly question limit, so the demo shows limits with documents. The storage
limit works the same way, but these PDFs are too small to reach it. **Compare** uses the same
minimum match as questions, so raise it in Settings, under Preferences, to leave out weakly related passages.

## Stop, repeat or remove

```sh
python3 scripts/demo.py stop     # keep the data; "start" continues where you left off
python3 scripts/demo.py reset    # delete the demo's data and set it up again; use this before presenting
python3 scripts/demo.py remove   # delete the demo's data
```

- The demo has its own Compose project, `document-chat-demo`, with its own volumes and generated passwords. `reset` and `remove` delete
  only those, and refuse to continue if a volume of that name was not created by the demo.
- A `.env` file or exported variable, such as a real `OPENAI_API_KEY`, does not reach it.
- It uses ports 3002 and 8008 on this computer only, and changes nothing if another program uses them.
- If setup is interrupted, run `reset`.

To check the walkthrough yourself and optionally refresh the [screenshots](screenshots/README.md), from `frontend/` right after a `reset`:

```sh
npm ci
npx playwright install chromium
E2E_DEMO=1 npm run test:e2e
E2E_DEMO=1 PORTFOLIO_SCREENSHOTS=1 npm run test:e2e   # needs another reset first
```
