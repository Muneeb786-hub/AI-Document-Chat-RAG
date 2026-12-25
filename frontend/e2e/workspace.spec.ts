import { test, expect } from '@playwright/test';
import { closeDocuments, documentAction, narrow, openDocuments, openSettings, opener as openerFor } from './helpers';
const token = process.env.WORKSPACE_ACCESS_TOKEN;
if (!token) throw new Error('Use a disposable demo workspace and set WORKSPACE_ACCESS_TOKEN');
const api = 'http://localhost:8008/api/v1';

function syntheticPdf(text = "Lyra production backups are retained for 30 days."): Buffer {
  const content = `BT /F1 12 Tf 50 750 Td (${text}) Tj ET`;
  const objects = ['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',`<< /Length ${content.length} >>\nstream\n${content}\nendstream`];
  let pdf = '%PDF-1.4\n'; const offsets = [0];
  objects.forEach((object,index)=>{offsets.push(pdf.length); pdf += `${index+1} 0 obj\n${object}\nendobj\n`;});
  const xref = pdf.length;
  pdf += `xref\n0 6\n0000000000 65535 f \n` + offsets.slice(1).map(n=>`${String(n).padStart(10,'0')} 00000 n \n`).join('');
  return Buffer.from(pdf + `trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF`);
}

test('keyboard upload, real retrieval, exact citation, and safe stream failure', async ({ page, request }, info) => {
  let docId: string | undefined;
  const headers = { Authorization: `Bearer ${token}` };
  try {
    const session = await request.get(`${api}/session`, { headers });
    expect((await session.json()).mode).toBe('demo');
    await page.goto('/');
    const field = page.getByLabel('Workspace access token', { exact:true });
    await field.fill(token!);
    await field.press('Tab');
    await page.getByRole('button', { name:'Open workspace', exact:true }).press('Enter');
    await openDocuments(page);
    const upload = page.getByRole('button', { name:'Add PDFs', exact:true });
    await upload.focus();
    const chooser = page.waitForEvent('filechooser');
    await upload.press('Enter');
    const result = page.waitForResponse(r=>r.url().endsWith('/documents/upload') && r.request().method()==='POST');
    const name = `browser-${info.project.name}.pdf`;
    await (await chooser).setFiles({name,mimeType:'application/pdf',buffer:syntheticPdf()});
    const uploaded = await result;
    expect(uploaded.status()).toBe(201);
    docId = (await uploaded.json()).document.id;
    await expect(page.getByText(name, {exact:true})).toBeVisible();
    await closeDocuments(page);
    const input = page.getByRole('textbox');
    await input.fill('How many days are Lyra production backups retained?');
    await input.press('Enter');
    const source = page.getByRole('button', {name:`S1 ${name} page 1`,exact:true});
    const helpful = page.getByRole('button',{name:'Mark response helpful',exact:true});
    const saved = page.waitForResponse(response=>response.url().includes('/feedback/') && response.request().method()==='PUT');
    await helpful.click();
    const voteResponse = await saved;
    expect(voteResponse.status()).toBe(200);
    const votePath = new URL(voteResponse.url()).pathname;
    expect((await request.get(`http://localhost:8008${votePath}`,{headers})).status()).toBe(200);
    await expect(helpful).toHaveAttribute('aria-pressed','true');
    await page.route('**/api/v1/feedback/**',route=>route.fulfill({status:503,contentType:'application/json',
      headers:{'Access-Control-Allow-Origin':'http://localhost:3002','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'PUT,DELETE,OPTIONS'},
      body:'{"detail":"Synthetic feedback failure."}'}));
    await page.getByRole('button',{name:'Mark response needs review',exact:true}).click();
    await expect(page.getByRole('alert').filter({hasText:'Synthetic feedback failure.'})).toBeVisible();
    await expect(helpful).toHaveAttribute('aria-pressed','true');
    await page.unroute('**/api/v1/feedback/**');
    await helpful.click();
    await expect(page.getByRole('status').filter({hasText:'Feedback removed.'})).toBeVisible();
    expect((await request.get(`http://localhost:8008${votePath}`,{headers})).status()).toBe(404);
    await expect(page.locator('html')).toHaveJSProperty('scrollWidth',await page.locator('html').evaluate(element=>element.clientWidth));

    await source.click();
    await expect(page.locator('mark')).toHaveText('Lyra production backups are retained for 30 days.');
    await expect(narrow(page) ? page.getByRole('button',{name:'Conversation',exact:true}) : page.getByRole('region',{name:'Source text',exact:true})).toBeFocused();
    await page.getByRole('dialog').or(page.getByRole('complementary',{name:'Source inspector'})).getByText('Advanced',{exact:true}).click();
    const sourceTab = page.getByRole('tab', {name:'All passages',exact:true});
    await sourceTab.press('End');
    await expect(page.getByRole('tab',{name:'JSON',exact:true})).toBeFocused();
    await page.getByRole('tab',{name:'JSON',exact:true}).press('Home');
    await expect(sourceTab).toBeFocused();
    await expect(sourceTab).toHaveAttribute('aria-selected','true');
    if (info.project.name !== 'desktop') {
      const dialog = page.getByRole('dialog',{name:'Source inspector',exact:true});
      await expect(dialog).toBeVisible();
      for (let i=0;i<9;i++) {
        await page.keyboard.press('Tab');
        expect(await dialog.evaluate(element=>element.contains(document.activeElement))).toBe(true);
      }
      await page.keyboard.press('Escape');
      await expect(dialog).toHaveCount(0);
      await expect(source).toBeFocused();
      await source.click();
    }

    await page.getByRole('button',{name:narrow(page)?'Conversation':'Close source',exact:true}).click();
    await expect(source).toBeFocused();
    const reference = 'a'.repeat(32);
    await page.route('**/api/v1/chat/stream', route=>route.fulfill({status:200,contentType:'text/event-stream',
      headers:{'X-Request-ID':reference,'Access-Control-Allow-Origin':'http://localhost:3002','Access-Control-Expose-Headers':'X-Request-ID','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'POST,OPTIONS'},
      body:'data: {"token":"Partial answer"}\n\ndata: {"error":{"message":"Synthetic interruption."}}\n\n'}));
    await input.fill('Trigger the synthetic failure'); await input.press('Enter');
    const alert = page.getByRole('alert').filter({hasText:'Synthetic interruption.'});
    // The request ID stays out of the message until someone asks for it.
    const requestId = alert.getByText(`Reference: ${reference}`);
    await expect(alert).toBeVisible();
    await expect(requestId).toBeHidden();
    await alert.getByText('Technical details').click();
    await expect(requestId).toBeVisible();
    await expect(alert.getByRole('button',{name:/^S\d /})).toHaveCount(0);
    await expect(page.getByRole('status').filter({hasText:'Response failed.'})).toHaveCount(1);
    // Failed stream must permit a subsequent request, not remain stuck in streaming state.
    await page.unroute('**/api/v1/chat/stream');
    await page.route('**/api/v1/chat/stream', route=>route.fulfill({status:200,contentType:'text/event-stream',
      headers:{'Access-Control-Allow-Origin':'http://localhost:3002','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'POST,OPTIONS'},
      body:'data: {"token":"Truncated answer"}\n\n'}));
    await input.fill('Trigger an incomplete stream'); await input.press('Enter');
    const incomplete = page.getByRole('alert').filter({hasText:'The response was interrupted.'});
    await expect(incomplete).toBeVisible();
    await expect(incomplete.getByRole('button',{name:/^S\d /})).toHaveCount(0);
    await page.unroute('**/api/v1/chat/stream');
    await input.fill('Lyra backups retained days'); await input.press('Enter');
    await expect(page.getByRole('button',{name:`S1 ${name} page 1`,exact:true})).toHaveCount(2);
    await page.reload();
    await expect(page.getByLabel('Workspace access token',{exact:true})).toBeVisible();
  } finally {
    if (docId) expect((await request.delete(`${api}/documents/${docId}`,{headers})).ok()).toBeTruthy();
  }
});


test('same-named documents stay separate in the evidence comparison table', async ({page,request})=>{
  const headers={Authorization:`Bearer ${token}`};
  const ids:string[]=[];
  try {
    for (const text of ['Lyra production backups are retained for 30 days.','Orion production backups are retained for 14 days.']) {
      const response=await request.post(`${api}/documents/upload`,{headers,multipart:{file:{name:'operations.pdf',mimeType:'application/pdf',buffer:syntheticPdf(text)}}});
      expect(response.status()).toBe(201); ids.push((await response.json()).document.id);
    }
    await page.goto('/'); await page.getByLabel('Workspace access token',{exact:true}).fill(token!);
    await page.getByRole('button',{name:'Open workspace',exact:true}).click();
    await openDocuments(page);
    await expect(page.getByText('operations.pdf',{exact:true})).toHaveCount(2);
    await page.getByRole('button',{name:'Select all',exact:true}).click();
    await page.getByRole('button',{name:'Compare 2 documents',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Compare documents',exact:true});
    const regions=ids.map(id=>dialog.locator('section').filter({hasText:id}));
    await dialog.getByLabel('Topic').fill('production backups retained days');
    await dialog.getByRole('button',{name:'Compare',exact:true}).click();
    for (const region of regions) await expect(region.getByRole('heading',{name:'operations.pdf',exact:true})).toBeVisible();
    // Each document shows its own passage and never the other one's.
    await expect(regions[0]).toContainText('30 days'); await expect(regions[0]).not.toContainText('14 days');
    await expect(regions[1]).toContainText('14 days'); await expect(regions[1]).not.toContainText('30 days');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Compare 2 documents',exact:true})).toBeFocused();
  } finally { for (const id of ids) expect((await request.delete(`${api}/documents/${id}`,{headers})).ok()).toBeTruthy(); }
});

test('selection limits are explained and never produce an oversized request', async ({page})=>{
  // The library listing is synthetic so this flow does not depend on upload quotas; the session is real.
  const cors={'Access-Control-Allow-Origin':'http://localhost:3002','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'GET,POST,OPTIONS'};
  const documents=Array.from({length:22},(_,i)=>({id:`00000000-0000-4000-8000-${String(i).padStart(12,'0')}`,filename:`limit-${i}.pdf`,original_filename:`limit-${i}.pdf`,
    file_size_bytes:1000,page_count:1,chunk_count:1,created_at:new Date().toISOString(),status:'ready',searchable:true,can_retry:false}));
  await page.route('**/api/v1/documents',route=>route.fulfill({status:200,contentType:'application/json',headers:cors,body:JSON.stringify({total:documents.length,documents})}));
  const sent:string[][]=[];
  await page.route('**/api/v1/chat/stream',route=>{
    if (route.request().method()==='POST') sent.push(route.request().postDataJSON().document_ids);
    return route.fulfill({status:200,contentType:'text/event-stream',headers:cors,body:'data: {"token":"Synthetic answer"}\n\ndata: [DONE]\n\n'});
  });
  await page.goto('/'); await page.getByLabel('Workspace access token',{exact:true}).fill(token!);
  await page.getByRole('button',{name:'Open workspace',exact:true}).click();
  await openDocuments(page);
  await page.getByRole('button',{name:'Select all',exact:true}).click();
  await expect(page.getByText('20 of 22 selected',{exact:true})).toBeVisible();
  await expect(page.getByRole('status').filter({hasText:'Selected 20 of 22 searchable documents.'})).toBeVisible();
  const compare=page.getByRole('button',{name:/^Compare \d+ documents/});
  await expect(compare).toBeDisabled();
  await expect(page.getByText('Compare supports up to 10 documents. Deselect 10 to compare.',{exact:true})).toBeVisible();
  // Playwright waits for aria-disabled controls to be enabled; a person can still choose this one and is told why.
  await page.getByText('limit-21.pdf',{exact:true}).click({force:true});
  await expect(page.getByRole('status').filter({hasText:'You can select up to 20 documents.'})).toBeVisible();
  await expect(page.getByText('20 of 22 selected',{exact:true})).toBeVisible();
  await closeDocuments(page);
  const input=page.getByRole('textbox');
  await input.fill('Synthetic question'); await input.press('Enter');
  await expect(page.getByText('Synthetic answer',{exact:true})).toBeVisible();
  expect(sent).toHaveLength(1); expect(new Set(sent[0]).size).toBe(20);
  await openDocuments(page);
  for (let i=10;i<20;i++) await page.getByText(`limit-${i}.pdf`,{exact:true}).click();
  await expect(page.getByText('10 of 22 selected',{exact:true})).toBeVisible();
  await expect(compare).toBeEnabled();
});

test('several dropped PDFs are all added, compared with an ordinary question, and deleted only after confirming', async ({ page, request }, info) => {
  // Dropping files needs a mouse, and the server allows 15 uploads a minute across the whole suite.
  test.skip(info.project.name !== 'desktop');
  const headers = { Authorization: `Bearer ${token}` };
  const ids: string[] = [];
  page.on('response', async response => {
    if (response.url().endsWith('/documents/upload') && response.status() === 201) ids.push((await response.json()).document.id);
  });
  try {
    await page.goto('/');
    await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
    await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
    await openDocuments(page);
    const files = [
      { name: 'lyra-handbook.pdf', bytes: [...syntheticPdf('Lyra staff may work from home three days a week. Backups are kept for 30 days and tested quarterly. Expenses need approval.')] },
      { name: 'notes.txt', bytes: [65] },
      { name: 'orion-handbook.pdf', bytes: [...syntheticPdf('Orion staff work in the office on Mondays. Backups are kept for 14 days and tested yearly. Travel is booked centrally.')] },
    ];
    const dropped = await page.evaluateHandle(items => {
      const transfer = new DataTransfer();
      for (const item of items) transfer.items.add(new File([new Uint8Array(item.bytes)], item.name));
      return transfer;
    }, files);
    await page.getByRole('button', { name: 'Add PDFs', exact: true }).dispatchEvent('drop', { dataTransfer: dropped });
    await expect(page.getByRole('alert').filter({ hasText: 'notes.txt: Only PDF files can be added.' })).toBeVisible();
    for (const name of ['lyra-handbook.pdf', 'orion-handbook.pdf']) await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
    await expect(page.getByText('Uploading and indexing…')).toHaveCount(0);
    await expect.poll(() => ids.length).toBe(2);

    await page.getByRole('button', { name: 'Compare 2 documents', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Compare documents', exact: true });
    // Nothing is searched before the person says what to compare.
    const topic = dialog.getByLabel('Topic'), start = dialog.getByRole('button', { name: 'Compare', exact: true });
    await expect(topic).toBeFocused();
    await expect(topic).toHaveValue('');
    await topic.fill('  ?! ');
    await expect(start).toBeDisabled();
    await topic.fill('how is the');
    await start.click();
    await expect(dialog.getByRole('alert')).toHaveText('Enter a topic to compare, such as how long backups are kept.');
    await expect(dialog.getByRole('region', { name: 'lyra-handbook.pdf', exact: true })).toHaveCount(0);
    await topic.fill('How long are backups kept?');
    await topic.press('Enter');
    await expect(dialog.getByRole('region', { name: 'lyra-handbook.pdf', exact: true })).toContainText('kept for 30 days');
    await expect(dialog.getByRole('region', { name: 'orion-handbook.pdf', exact: true })).toContainText('kept for 14 days');
    await page.keyboard.press('Escape');

    const rows = page.getByRole('list', { name: 'Documents' }).getByRole('listitem');
    await expect(rows).toHaveCount(2);
    await documentAction(page, 'lyra-handbook.pdf', 'Delete');
    await page.getByRole('button', { name: 'Keep', exact: true }).click();
    await expect(rows).toHaveCount(2);
    expect((await (await request.get(`${api}/documents`, { headers })).json()).total).toBe(2);
    await documentAction(page, 'lyra-handbook.pdf', 'Delete');
    const deleted = page.waitForResponse(response => response.request().method() === 'DELETE');
    await page.getByRole('button', { name: 'Yes, delete', exact: true }).click();
    expect((await deleted).ok()).toBe(true);
    await expect(rows).toHaveCount(1);
  } finally { for (const id of ids) await request.delete(`${api}/documents/${id}`, { headers }); }
});

test('a readable name, a reachable delete question, a printable answer and one threshold for extraction', async ({ page, request }, info) => {
  // One run steps through every screen size, because uploads share a limit across the whole suite.
  test.skip(info.project.name !== 'desktop');
  const headers = { Authorization: `Bearer ${token}` };
  const name = 'QA-日本語.pdf';
  const names = [name, 'second.pdf', 'third.pdf', 'fourth.pdf'];
  const sizes = [[1024, 640], [1024, 420], [640, 360], [390, 640]];
  const upload = await request.post(`${api}/documents/upload`, { headers, multipart: { file: { name, mimeType: 'application/pdf', buffer: syntheticPdf() } } });
  expect(upload.status()).toBe(201);
  const document = (await upload.json()).document;
  try {
    expect(document.original_filename).toBe(name);
    const cors = { 'Access-Control-Allow-Origin': 'http://localhost:3002', 'Access-Control-Allow-Headers': 'authorization,content-type,idempotency-key', 'Access-Control-Allow-Methods': 'GET,POST,DELETE,OPTIONS' };
    let rows = names.map((original_filename, index) => ({ ...document, original_filename, id: index ? `00000000-0000-4000-8000-00000000000${index}` : document.id }));
    await page.route('**/api/v1/documents', route => route.fulfill({ json: { total: rows.length, documents: rows }, headers: cors }));
    await page.route('**/api/v1/session', async route => route.fulfill({ json: { ...(await (await route.fetch()).json()), mode: 'live' }, headers: cors }));
    await page.goto('/');
    await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
    await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
    await openDocuments(page);
    await expect(page.getByText(name, { exact: true })).toBeVisible();

    const last = page.getByRole('button', { name: 'Actions for fourth.pdf', exact: true });
    const question = page.getByRole('dialog', { name: 'Delete fourth.pdf?' });
    const keep = question.getByRole('button', { name: 'Keep' }), remove = question.getByRole('button', { name: 'Yes, delete' });
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height });
      if (width === 640) await openDocuments(page);
      await expect(last).toBeVisible();
      await last.focus();
      await page.keyboard.press('Enter');
      await page.keyboard.press('End');
      await page.keyboard.press('Enter');
      await expect(keep).toBeFocused();
      for (const control of [keep, remove]) {
        await expect(control).toBeInViewport({ ratio: 1 });
        expect(await control.evaluate(element => {
          const box = element.getBoundingClientRect();
          return [box.top + 2, box.bottom - 2].every(y => element.contains(window.document.elementFromPoint(box.x + box.width / 2, y)));
        })).toBe(true);
      }
      await page.keyboard.press('Tab');
      await expect(remove).toBeFocused();
      await page.keyboard.press('Escape');
      await expect(question).toHaveCount(0);
      await expect(last).toBeFocused();
    }
    await page.route('**/api/v1/documents/00000000-0000-4000-8000-000000000003', route => {
      if (route.request().method() === 'DELETE') rows = rows.slice(0, 3);
      return route.fulfill({ json: { message: 'Deleted', doc_id: 'x' }, headers: cors });
    });
    for (const key of ['Enter', 'End', 'Enter', 'Tab', 'Enter']) await page.keyboard.press(key);
    await expect(page.getByText('fourth.pdf', { exact: true })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Documents (3)' })).toBeFocused();
    await page.setViewportSize({ width: 1024, height: 640 });

    // Extraction needs a live provider, so only the request is checked here.
    await openSettings(page, 'Preferences');
    await page.getByRole('slider', { name: 'Minimum match' }).fill('0.35');
    await page.getByRole('button', { name: 'Apply', exact: true }).click();
    let sent: Record<string, unknown> = {};
    await page.route('**/api/v1/chat/extract', route => {
      if (route.request().method() === 'POST') sent = route.request().postDataJSON();
      return route.fulfill({ json: { query: '', schema_type: 'general_metrics', extracted_data: { summary: 'Scripted' }, citations: [] }, headers: cors });
    });
    await openDocuments(page);
    await documentAction(page, name, 'View source text');
    const source = page.getByRole('complementary', { name: 'Source inspector' });
    await source.getByText('Advanced', { exact: true }).click();
    await page.getByRole('tab', { name: 'JSON', exact: true }).click();
    await page.getByRole('button', { name: 'Extract JSON', exact: true }).click();
    await expect(page.getByText('"summary": "Scripted"')).toBeVisible();
    expect(sent).toMatchObject({ document_ids: [document.id], score_threshold: 0.35 });
    await page.getByRole('button', { name: 'Close source', exact: true }).click();

    await page.getByRole('checkbox', { name, exact: true }).check();
    await openSettings(page, 'Preferences');
    await page.getByRole('slider', { name: 'Minimum match' }).fill('0');
    await page.getByRole('button', { name: 'Apply', exact: true }).click();
    await page.getByRole('textbox').fill('How long are Lyra production backups retained?');
    await page.keyboard.press('Enter');
    await expect(page.getByRole('button', { name: `S1 ${name} page 1`, exact: true })).toBeVisible();
    // The same question again, now with a minimum match that nothing can reach.
    await openSettings(page, 'Preferences');
    const pending = page.getByText('Not used yet. Choose Apply to search with these values.');
    await expect(pending).toHaveCount(0);
    await page.getByRole('slider', { name: 'Minimum match' }).fill('0.8');
    await expect(pending).toBeVisible();
    await page.getByRole('button', { name: 'Apply', exact: true }).click();
    await page.getByRole('textbox').fill('How many moons does Mars have?');
    await page.keyboard.press('Enter');
    await expect(page.getByText('No passage in the selected documents reached the minimum match, so nothing is quoted.')).toBeVisible();
    await expect(page.getByText('Offline demo. Quotes only, no AI answer.', { exact: true })).toHaveCount(2);
    await page.getByRole('button', { name: 'Export', exact: true }).click();
    const opened = page.waitForEvent('popup');
    await page.getByRole('menuitem', { name: 'Print or save as PDF', exact: true }).click();
    const report = await opened;
    await expect(report.getByText('Offline demo. Quotes only, no AI answer.', { exact: true })).toHaveCount(2);
    await expect(report.locator('blockquote')).toHaveText('Lyra production backups are retained for 30 days.');
    await expect(report.locator('.source')).toHaveText(`S1 ${name}, page 1`);
    await expect(report.locator('body')).not.toContainText(/\*\*|```/);
    await expect(report.locator('a,img,script')).toHaveCount(0);
  } finally { await request.delete(`${api}/documents/${document.id}`, { headers }); }
});

test('dictation shows each word once and never overwrites typing', async ({ page, request }, info) => {
  test.skip(info.project.name !== 'desktop');
  const headers = { Authorization: `Bearer ${token}` };
  await page.addInitScript(() => {
    class ScriptedRecognition {
      onresult?: (event: { results: { transcript: string }[][] }) => void;
      onend?: () => void;
      constructor() {
        (window as unknown as { hear: (...parts: string[]) => void }).hear =
          (...parts) => this.onresult?.({ results: parts.map(transcript => [{ transcript }]) });
      }
      start() {}
      stop() { this.onend?.(); }
      abort() { this.onend?.(); }
    }
    Object.assign(window, { SpeechRecognition: ScriptedRecognition, webkitSpeechRecognition: ScriptedRecognition });
  });
  const hear = (...parts: string[]) => page.evaluate(words => (window as unknown as { hear: (...parts: string[]) => void }).hear(...words), parts);
  const sample = await request.post(`${api}/documents/sample`, { headers });
  const id = (await sample.json()).document.id;
  try {
    await page.goto('/');
    await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
    await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
    await page.getByRole('button', { name: 'Select all documents', exact: true }).click();
    const input = page.getByRole('textbox', { name: 'Your question' });
    await input.fill('For Lyra:');
    await page.getByRole('button', { name: 'Voice dictation', exact: true }).click();
    for (const words of ['how', 'how long', 'how long are backups kept']) await hear(words);
    await expect(input).toHaveValue('For Lyra: how long are backups kept');
    await input.press('End');
    await input.pressSequentially('?');
    await expect(input).toHaveValue('For Lyra: how long are backups kept?');
    await expect(page.getByRole('button', { name: 'Voice dictation', exact: true })).toBeVisible();
  } finally { await request.delete(`${api}/documents/${id}`, { headers }); }
});

test('Settings and the command palette are named dialogs that keep and return keyboard focus', async ({ page }, info) => {
  await page.goto('/');
  await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
  await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
  const opener = openerFor(page, 'Settings');
  const dialog = page.getByRole('dialog', { name: 'Settings', exact: true });
  const topK = dialog.getByRole('slider', { name: 'Passages per question' });
  const section = dialog.getByRole('button', { name: 'Preferences', exact: true });
  const phone = info.project.name === 'phone';
  // Below 1024px, Settings is an entry of the menu.
  const open = async () => { await page.keyboard.press('Enter'); if (narrow(page)) for (const key of ['End', 'Enter']) await page.keyboard.press(key); };
  const openPreferences = async () => { if (phone) await section.press('Enter'); };
  const close = dialog.getByRole('button', { name: 'Close settings', exact: true });
  const staysInside = async (key: string) => {
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press(key);
      expect(await dialog.evaluate(element => element.contains(document.activeElement))).toBe(true);
    }
  };
  await opener.focus();
  await open();
  await expect(section).toBeFocused();
  await openPreferences();
  if (phone) await expect(dialog.getByRole('button', { name: 'Settings', exact: true })).toBeFocused();
  await staysInside('Tab');
  await staysInside('Shift+Tab');
  await topK.fill('9');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();

  // Closing without applying keeps the previous value.
  await open();
  await openPreferences();
  await expect(topK).toHaveValue('4');
  await close.press('Enter');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();

  // Opened from the command palette, Settings still returns focus to where the person was.
  await page.keyboard.press('ControlOrMeta+k');
  const palette = page.getByRole('dialog', { name: 'Command palette', exact: true });
  await expect(palette.getByRole('combobox')).toBeFocused();
  await palette.getByRole('combobox').fill('settings');
  await page.keyboard.press('Enter');
  await expect(palette).toHaveCount(0);
  await expect(section).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('light is the default, a chosen theme is kept, and the keyboard opens and closes the documents', async ({ page }) => {
  // A dark operating system does not change the default; only the person does.
  await page.emulateMedia({ colorScheme: 'dark' });
  const enter = async () => {
    await page.goto('/');
    await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
    await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
  };
  const root = page.locator('html');
  await enter();
  await expect(root).toHaveAttribute('data-theme', 'light');
  await openSettings(page, 'Preferences');
  await page.getByRole('group', { name: 'Appearance' }).getByRole('radio', { name: 'Dark' }).check();
  await expect(root).toHaveAttribute('data-theme', 'dark');
  await enter();
  await expect(root).toHaveAttribute('data-theme', 'dark');
  // The access token is never stored beside the theme.
  expect(await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }))).toBe('{"document-chat-theme":"dark"}');

  const add = page.getByRole('button', { name: 'Add PDFs', exact: true });
  await expect(page.getByRole('region', { name: 'Conversation' })).toBeVisible();
  const before = await add.isVisible();
  await page.keyboard.press('ControlOrMeta+b');
  await expect(add).toBeVisible({ visible: !before });
  await page.keyboard.press('ControlOrMeta+b');
  await expect(add).toBeVisible({ visible: before });
});

test('uploading, a long name, a long question and a failed answer all stay readable', async ({ page }) => {
  // Every reply is scripted, so this uses none of the suite's shared upload allowance.
  const cors = { 'Access-Control-Allow-Origin': 'http://localhost:3002', 'Access-Control-Allow-Headers': 'authorization,content-type,idempotency-key', 'Access-Control-Allow-Methods': 'GET,POST,OPTIONS' };
  const name = 'Information security and business continuity policy for all European subsidiaries (final) v3.2.pdf';
  const document = { id: '00000000-0000-4000-8000-000000000001', filename: name, original_filename: name, file_size_bytes: 1000, page_count: 2, chunk_count: 2, created_at: new Date().toISOString(), status: 'ready', searchable: true, can_retry: false };
  let finish = () => {};
  const waiting = new Promise<void>(resolve => { finish = resolve; });
  await page.route('**/api/v1/documents', route => route.fulfill({ json: { total: 0, documents: [] }, headers: cors }));
  await page.route('**/api/v1/documents/upload', async route => {
    if (route.request().method() === 'POST') await waiting;
    await route.fulfill({ status: 201, json: { message: 'Added', document }, headers: cors });
  });
  await page.goto('/');
  await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
  await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Getting started' }).getByRole('heading')).toHaveText('Add your first document');
  await openDocuments(page);
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Add PDFs', exact: true }).click();
  await (await chooser).setFiles({ name, mimeType: 'application/pdf', buffer: syntheticPdf() });
  await expect(page.getByRole('list', { name: 'Being added' })).toContainText('Uploading and indexing…');
  finish();

  // The full name is the checkbox's name, and its last words are on screen.
  const box = page.getByRole('checkbox', { name, exact: true });
  await expect(box).toBeChecked();
  const end = page.getByRole('list', { name: 'Documents' }).getByText('v3.2.pdf').last();
  await expect(end).toBeInViewport({ ratio: 1 });
  expect(await end.evaluate(element => element.scrollWidth <= element.parentElement!.clientWidth)).toBe(true);
  // Closing a source that was opened from the document list leaves the keyboard on the page.
  await documentAction(page, name, 'View source text');
  await page.getByRole('button', { name: narrow(page) ? 'Conversation' : 'Close source', exact: true }).click();
  if (narrow(page)) await expect(page.locator('header').getByRole('button', { name: /^Documents/ })).toBeFocused();
  else await expect(page.getByRole('button', { name: `Actions for ${name}`, exact: true })).toBeFocused();

  await page.route('**/api/v1/chat/stream', route => route.fulfill({ status: 503, json: { detail: 'Synthetic outage.' }, headers: cors }));
  const field = page.getByRole('textbox', { name: 'Your question' });
  await field.fill(Array.from({ length: 30 }, (_, line) => `Line ${line} of a long question`).join('\n'));
  const talk = page.getByRole('region', { name: 'Conversation' });
  const heights = await Promise.all([talk, field].map(item => item.evaluate(element => element.getBoundingClientRect().height)));
  expect(heights[1]).toBeLessThan(heights[0]);
  await field.fill('What changed?');
  await field.press('Enter');
  const failure = page.getByRole('alert').filter({ hasText: 'Synthetic outage.' });
  await expect(failure).toBeVisible();
  // The composer sits below the conversation and never on top of it.
  const [bottom, top] = await Promise.all([talk.evaluate(element => element.getBoundingClientRect().bottom), page.locator('.compose').evaluate(element => element.getBoundingClientRect().top)]);
  expect(bottom).toBeLessThanOrEqual(top);
  await page.unroute('**/api/v1/chat/stream');
  await page.route('**/api/v1/chat/stream', route => route.fulfill({ status: 200, contentType: 'text/event-stream', headers: cors, body: 'data: {"token":"Answered this time"}\n\ndata: [DONE]\n\n' }));
  await failure.getByRole('button', { name: 'Ask again' }).click();
  await expect(page.getByText('Answered this time', { exact: true })).toBeVisible();
  await expect(page.locator('html')).toHaveJSProperty('scrollWidth', await page.locator('html').evaluate(element => element.clientWidth));
});

test('closing a source never takes the keyboard back from someone who has already moved on', async ({ page }) => {
  // Every reply is scripted, so this uses none of the suite's shared upload allowance.
  const cors = { 'Access-Control-Allow-Origin': 'http://localhost:3002', 'Access-Control-Allow-Headers': 'authorization,content-type,idempotency-key', 'Access-Control-Allow-Methods': 'GET,POST,OPTIONS' };
  const id = '00000000-0000-4000-8000-000000000001', text = 'Backups are kept for 30 days.';
  const document = { id, filename: 'plan.pdf', original_filename: 'plan.pdf', file_size_bytes: 1000, page_count: 1, chunk_count: 1, created_at: new Date().toISOString(), status: 'ready', searchable: true, can_retry: false };
  const citation = { id: 'c1', doc_id: id, doc_name: 'plan.pdf', page_number: 1, snippet: text, label: 'S1', chunk_id: 'c1', char_start: 0, char_end: text.length };
  await page.route('**/api/v1/documents', route => route.fulfill({ json: { total: 1, documents: [document] }, headers: cors }));
  await page.route('**/api/v1/documents/*/chunks', route => route.fulfill({ json: { total: 1, doc_id: id, chunks: [{ chunk_id: 'c1', doc_id: id, chunk_index: 0, page_number: 1, content: text, char_start: 0, char_end: text.length }] }, headers: cors }));
  await page.route('**/api/v1/chat/stream', route => route.fulfill({ status: 200, contentType: 'text/event-stream', headers: cors, body: `data: ${JSON.stringify({ citations: [citation] })}\n\ndata: {"token":"Thirty days [S1]."}\n\ndata: [DONE]\n\n` }));
  await page.goto('/');
  await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
  await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
  await openDocuments(page);
  await page.getByRole('checkbox', { name: 'plan.pdf', exact: true }).check();
  await closeDocuments(page);
  const input = page.getByRole('textbox', { name: 'Your question' });
  await input.fill('How long are backups kept?');
  await input.press('Enter');
  const source = page.getByRole('button', { name: 'S1 plan.pdf page 1', exact: true });
  await source.click();
  // A busy computer draws the next frame late. Holding it makes that order certain instead of occasional.
  await page.evaluate(() => {
    const held: FrameRequestCallback[] = [];
    const draw = window.requestAnimationFrame;
    window.requestAnimationFrame = callback => held.push(callback);
    Object.assign(window, { drawHeldFrames: () => { window.requestAnimationFrame = draw; held.forEach(callback => callback(performance.now())); return held.length; } });
  });
  await page.getByRole('button', { name: narrow(page) ? 'Conversation' : 'Close source', exact: true }).click();
  await input.fill('And the archives?');
  expect(await page.evaluate(() => (window as unknown as { drawHeldFrames: () => number }).drawHeldFrames())).toBeGreaterThan(0);
  await expect(input).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'And the archives?', exact: true })).toBeVisible();
  await expect(input).toHaveValue('');
});

test('a document that can never be indexed asks for another file instead of a retry', async ({ page }) => {
  const cors = { 'Access-Control-Allow-Origin': 'http://localhost:3002', 'Access-Control-Allow-Headers': 'authorization,content-type', 'Access-Control-Allow-Methods': 'GET,OPTIONS' };
  const failed = (number: number, name: string, error_message: string, can_retry: boolean) => ({ id: `00000000-0000-4000-8000-00000000000${number}`, filename: name, original_filename: name, file_size_bytes: 1000, page_count: 0, chunk_count: 0, created_at: new Date().toISOString(), status: 'error', searchable: false, can_retry, needs_new_file: !can_retry, error_message });
  const documents = [
    failed(1, 'scan.pdf', 'No searchable text was found. Add a copy with text recognition (OCR), or delete this one.', false),
    failed(2, 'interrupted.pdf', 'This document was not added completely. Retry indexing or delete it.', true),
  ];
  await page.route('**/api/v1/documents', route => route.fulfill({ json: { total: 2, documents }, headers: cors }));
  await page.goto('/');
  await page.getByLabel('Workspace access token', { exact: true }).fill(token!);
  await page.getByRole('button', { name: 'Open workspace', exact: true }).click();
  await openDocuments(page);
  const row = (name: string) => page.getByRole('list', { name: 'Documents', exact: true }).getByRole('listitem').filter({ hasText: name });
  await expect(row('scan.pdf')).toContainText('Add a copy with text recognition (OCR), or delete this one.');
  await expect(row('scan.pdf').getByRole('button', { name: 'Retry indexing' })).toHaveCount(0);
  await expect(row('interrupted.pdf').getByRole('button', { name: 'Retry indexing' })).toBeVisible();
  await documentAction(page, 'scan.pdf', 'Delete');
  await expect(page.getByRole('dialog', { name: 'Delete scan.pdf?', exact: true })).toBeVisible();
});
