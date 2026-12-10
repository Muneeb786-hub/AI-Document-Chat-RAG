import { test, expect } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';
const token = process.env.WORKSPACE_ACCESS_TOKEN;
if (!token) throw new Error('Use a disposable demo workspace and set WORKSPACE_ACCESS_TOKEN');
const api = 'http://localhost:8008/api/v1';

function syntheticPdf(): Buffer {
  const content = 'BT /F1 12 Tf 50 750 Td (Lyra production backups are retained for 30 days.) Tj ET';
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
    if (process.env.PORTFOLIO_SCREENSHOTS === '1' && info.project.name === 'desktop') {
      const folder = resolve('../docs/screenshots'); mkdirSync(folder,{recursive:true});
      await page.screenshot({path:resolve(folder,'workspace-desktop.png'),animations:'disabled'});
    }
    await source.click();
    await expect(page.locator('mark')).toHaveText('Lyra production backups are retained for 30 days.');
    if (process.env.PORTFOLIO_SCREENSHOTS === '1') {
      const folder = resolve('../docs/screenshots'); mkdirSync(folder,{recursive:true});
      await page.screenshot({path:resolve(folder,`citation-${info.project.name}.png`),animations:'disabled'});
    }
    const sourceTab = page.getByRole('tab', {name:'Source text',exact:true});
    await expect(sourceTab).toBeFocused(); await sourceTab.press('End');
    await expect(page.getByRole('tab',{name:'JSON',exact:true})).toBeFocused();
    await page.getByRole('tab',{name:'JSON',exact:true}).press('Home');
    await expect(sourceTab).toBeFocused();
    await expect(sourceTab).toHaveAttribute('aria-selected','true');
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
