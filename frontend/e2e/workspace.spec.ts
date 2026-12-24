import { test, expect } from '@playwright/test';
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
    await page.getByRole('button', { name:'Expand Document Sidebar (Cmd+B)', exact:true }).click();
    const upload = page.getByRole('button', { name:'Upload PDF', exact:true });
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
    await page.getByRole('button', {name:'Collapse Sidebar (Cmd+B)',exact:true}).click();
    const input = page.getByRole('textbox');
    await input.fill('How many days are Lyra production backups retained?');
    await input.press('Enter');
    const source = page.getByRole('button', {name:`S1 ${name} p.1`,exact:true});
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
    const sourceTab = page.getByRole('tab', {name:'Source text',exact:true});
    await expect(sourceTab).toBeFocused(); await sourceTab.press('End');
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

    await page.getByRole('button',{name:'Close source inspector',exact:true}).click();
    await expect(source).toBeFocused();
    const reference = 'a'.repeat(32);
    await page.route('**/api/v1/chat/stream', route=>route.fulfill({status:200,contentType:'text/event-stream',
      headers:{'X-Request-ID':reference,'Access-Control-Allow-Origin':'http://localhost:3002','Access-Control-Expose-Headers':'X-Request-ID','Access-Control-Allow-Headers':'authorization,content-type','Access-Control-Allow-Methods':'POST,OPTIONS'},
      body:'data: {"token":"Partial answer"}\n\ndata: {"error":{"message":"Synthetic interruption."}}\n\n'}));
    await input.fill('Trigger the synthetic failure'); await input.press('Enter');
    const alert = page.getByRole('alert').filter({hasText:'Synthetic interruption.'});
    await expect(alert).toContainText(`Reference: ${reference}`);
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
    await expect(page.getByRole('button',{name:`S1 ${name} p.1`,exact:true})).toHaveCount(2);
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
    await page.getByRole('button',{name:'Expand Document Sidebar (Cmd+B)',exact:true}).click();
    await expect(page.getByText('operations.pdf',{exact:true})).toHaveCount(2);
    await page.getByRole('button',{name:'Select All',exact:true}).click();
    await page.getByRole('button',{name:'Compare Selected (2)',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Compare documents',exact:true});
    const regions=ids.map(id=>dialog.locator('section').filter({hasText:id}));
    for (const region of regions) await expect(region.getByRole('heading',{name:'operations.pdf',exact:true})).toBeVisible();
    await dialog.getByLabel('Topic').fill('production backups retained days');
    await dialog.getByRole('button',{name:'Compare',exact:true}).click();
    // Each document shows its own passage and never the other one's.
    await expect(regions[0]).toContainText('30 days'); await expect(regions[0]).not.toContainText('14 days');
    await expect(regions[1]).toContainText('14 days'); await expect(regions[1]).not.toContainText('30 days');
    await page.keyboard.press('Escape');
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole('button',{name:'Compare Selected (2)',exact:true})).toBeFocused();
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
  await page.getByRole('button',{name:'Expand Document Sidebar (Cmd+B)',exact:true}).click();
  await page.getByRole('button',{name:'Select All',exact:true}).click();
  await expect(page.getByText('20 of 20 selected',{exact:true})).toBeVisible();
  await expect(page.getByRole('status').filter({hasText:'Selected 20 of 22 searchable documents.'})).toBeVisible();
  const compare=page.getByRole('button',{name:/^Compare Selected/});
  await expect(compare).toBeDisabled();
  await expect(page.getByText('Compare supports up to 10 documents. Deselect 10 to compare.',{exact:true})).toBeVisible();
  await page.getByText('limit-21.pdf',{exact:true}).click();
  await expect(page.getByRole('status').filter({hasText:'You can select up to 20 documents.'})).toBeVisible();
  await expect(page.getByText('20 of 20 selected',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Collapse Sidebar (Cmd+B)',exact:true}).click();
  const input=page.getByRole('textbox');
  await input.fill('Synthetic question'); await input.press('Enter');
  await expect(page.getByText('Synthetic answer',{exact:true})).toBeVisible();
  expect(sent).toHaveLength(1); expect(new Set(sent[0]).size).toBe(20);
  await page.getByRole('button',{name:'Expand Document Sidebar (Cmd+B)',exact:true}).click();
  for (let i=10;i<20;i++) await page.getByText(`limit-${i}.pdf`,{exact:true}).click();
  await expect(page.getByText('10 of 20 selected',{exact:true})).toBeVisible();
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
    await page.getByRole('button', { name: 'Expand Document Sidebar (Cmd+B)', exact: true }).click();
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
    await page.getByRole('button', { name: 'Upload PDF', exact: true }).dispatchEvent('drop', { dataTransfer: dropped });
    await expect(page.getByRole('alert').filter({ hasText: 'notes.txt: Only PDF documents are supported' })).toBeVisible();
    for (const name of ['lyra-handbook.pdf', 'orion-handbook.pdf']) await expect(page.getByText(name, { exact: true }).first()).toBeVisible();
    await expect(page.getByText('Uploading and indexing…')).toHaveCount(0);
    expect(ids).toHaveLength(2);

    await page.getByRole('button', { name: 'Compare Selected (2)', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Compare documents', exact: true });
    await expect(dialog.getByRole('region', { name: 'lyra-handbook.pdf', exact: true })).toBeVisible();
    await dialog.getByLabel('Topic').fill('How long are backups kept?');
    await dialog.getByRole('button', { name: 'Compare', exact: true }).click();
    await expect(dialog.getByRole('region', { name: 'lyra-handbook.pdf', exact: true })).toContainText('kept for 30 days');
    await expect(dialog.getByRole('region', { name: 'orion-handbook.pdf', exact: true })).toContainText('kept for 14 days');
    await page.keyboard.press('Escape');

    const remove = page.getByRole('button', { name: 'Delete Document', exact: true });
    await expect(remove).toHaveCount(2);
    await remove.first().click();
    await page.getByRole('button', { name: 'Keep', exact: true }).click();
    await expect(remove).toHaveCount(2);
    expect((await (await request.get(`${api}/documents`, { headers })).json()).total).toBe(2);
    await remove.first().click();
    const deleted = page.waitForResponse(response => response.request().method() === 'DELETE');
    await page.getByRole('button', { name: 'Yes, delete', exact: true }).click();
    expect((await deleted).ok()).toBe(true);
    await expect(remove).toHaveCount(1);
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
    await page.getByRole('button', { name: 'Expand Document Sidebar (Cmd+B)', exact: true }).click();
    await expect(page.getByText(name, { exact: true })).toBeVisible();

    const last = page.getByRole('button', { name: 'Delete Document', exact: true }).last();
    const question = page.getByRole('dialog', { name: 'Delete fourth.pdf?' });
    const keep = question.getByRole('button', { name: 'Keep' }), remove = question.getByRole('button', { name: 'Yes, delete' });
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height });
      await last.focus();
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
    await page.keyboard.press('Enter');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    await expect(page.getByText('fourth.pdf', { exact: true })).toHaveCount(0);
    await expect(page.getByRole('heading', { name: 'Document Corpus (3)' })).toBeFocused();
    await page.setViewportSize({ width: 1024, height: 640 });

    // Extraction needs a live provider, so only the request is checked here.
    await page.getByRole('button', { name: 'Collapse Sidebar (Cmd+B)', exact: true }).click();
    await page.getByRole('button', { name: /settings/i }).first().click();
    await page.getByRole('slider', { name: 'Minimum match' }).fill('0.35');
    await page.getByRole('button', { name: 'Apply', exact: true }).click();
    let sent: Record<string, unknown> = {};
    await page.route('**/api/v1/chat/extract', route => {
      if (route.request().method() === 'POST') sent = route.request().postDataJSON();
      return route.fulfill({ json: { query: '', schema_type: 'general_metrics', extracted_data: { summary: 'Scripted' }, citations: [] }, headers: cors });
    });
    await page.getByRole('button', { name: 'Expand Document Sidebar (Cmd+B)', exact: true }).click();
    await page.getByRole('button', { name: 'Inspect Document & Chunks', exact: true }).first().click();
    await page.getByRole('tab', { name: 'JSON', exact: true }).click();
    await page.getByRole('button', { name: 'Extract JSON', exact: true }).click();
    await expect(page.getByText('"summary": "Scripted"')).toBeVisible();
    expect(sent).toMatchObject({ document_ids: [document.id], score_threshold: 0.35 });
    await page.getByRole('button', { name: 'Close source inspector', exact: true }).click();

    await page.getByTitle('Include in RAG query').first().click();
    await page.getByRole('button', { name: 'Collapse Sidebar (Cmd+B)', exact: true }).click();
    const settings = page.getByRole('button', { name: /settings/i }).first();
    await settings.click();
    await page.getByRole('slider', { name: 'Minimum match' }).fill('0');
    await page.getByRole('button', { name: 'Apply', exact: true }).click();
    await page.getByRole('textbox').fill('How long are Lyra production backups retained?');
    await page.keyboard.press('Enter');
    await expect(page.getByText(`${name}, page 1:`)).toBeVisible();
    await page.getByRole('button', { name: 'Export conversation', exact: true }).click();
    const opened = page.waitForEvent('popup');
    await page.getByRole('button', { name: 'Print / Save as PDF', exact: true }).click();
    const report = await opened;
    await expect(report.locator('strong', { hasText: 'Demo mode' })).toBeVisible();
    await expect(report.locator('pre')).toHaveText('Lyra production backups are retained for 30 days.');
    await expect(report.locator('body')).toContainText(name);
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
  const opener = page.getByRole('button', { name: 'Settings', exact: true });
  const dialog = page.getByRole('dialog', { name: 'Settings', exact: true });
  const topK = dialog.getByRole('slider', { name: 'Passages per question' });
  const section = dialog.getByRole('button', { name: 'Preferences', exact: true });
  const phone = info.project.name === 'phone';
  const openPreferences = async () => { if (phone) await section.press('Enter'); };
  const close = dialog.getByRole('button', { name: 'Close settings', exact: true });
  const staysInside = async (key: string) => {
    for (let i = 0; i < 12; i++) {
      await page.keyboard.press(key);
      expect(await dialog.evaluate(element => element.contains(document.activeElement))).toBe(true);
    }
  };
  await opener.focus();
  await page.keyboard.press('Enter');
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
  await page.keyboard.press('Enter');
  await openPreferences();
  await expect(topK).toHaveValue('4');
  await close.press('Enter');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();

  // Opened from the command palette, Settings still returns focus to where the person was.
  await page.keyboard.press('ControlOrMeta+k');
  const palette = page.getByRole('dialog', { name: 'Command palette', exact: true });
  await expect(palette.getByRole('textbox')).toBeFocused();
  await palette.getByRole('textbox').fill('settings');
  await page.keyboard.press('Enter');
  await expect(palette).toHaveCount(0);
  await expect(section).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();
});
