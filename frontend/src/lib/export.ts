import { DEMO_NOTICE, demoText, quotedPassages, turns } from '@/lib/answers';
import { ChatMessage, Citation } from '@/types/chat';
import { DocumentItem } from '@/types/document';

/** File names and quotations can hold any character, so they are escaped to read as plain text in the Markdown report. */
function markdownText(value: string): string {
  return value.replace(/[\\`*[\]<>&~]|(?<![\p{L}\p{N}])_|_(?![\p{L}\p{N}])/gu, '\\$&');
}

const quotedNames = (messages: ChatMessage[]) => [...new Set(messages.flatMap(message => message.citations ?? []).map(citation => citation.doc_name))];

/**
 * The conversation with its source references as Markdown.
 */
export function generateMarkdownReport(messages: ChatMessage[]): string {
  const dateStr = new Date().toLocaleString();
  const docNames = quotedNames(messages).map(markdownText).join(', ') || 'None';

  let md = `# Document conversation\n\n`;
  md += `**Exported:** ${dateStr}\n\n`;
  md += `**Documents quoted:** ${docNames}\n\n`;
  md += `---\n\n`;

  messages.forEach((msg, idx) => {
    const isAssistant = msg.role === 'assistant';
    const author = isAssistant ? 'Answer' : 'Question';
    const timestamp = new Date(msg.timestamp).toLocaleTimeString();

    md += `### ${idx + 1}. ${author}, ${timestamp}\n\n`;
    if (msg.searchedFor) md += `**Searched for:** ${msg.searchedFor}\n\n`;
    md += `${msg.content}\n\n`;

    if (msg.citations && msg.citations.length > 0) {
      md += `#### Sources\n\n`;
      msg.citations.forEach((c: Citation, cIdx: number) => {
        md += `- **[${c.label || cIdx + 1}] ${markdownText(c.doc_name)} (Page ${c.page_number})**\n`;
        // Every line is marked, so a quotation of several lines stays one quotation.
        md += `${markdownText(`"${c.snippet}"`).split('\n').map(line => `  > ${line}`).join('\n')}\n\n`;
        if (c.char_start !== undefined && c.char_end !== undefined) {
          md += `  Extracted-page characters: ${c.char_start}:${c.char_end}; chunk: ${c.chunk_id}; reference type: ${c.kind}\n`;
        }
        if (c.score !== undefined) {
          md += `  *Cosine similarity: ${c.score.toFixed(3)}*\n`;
        }
      });
      md += `\n`;
    }

    md += `---\n\n`;
  });

  return md;
}

/**
 * Trigger browser file download for text data.
 */
export function downloadFile(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

/**
 * Export conversation as a Markdown file (.md).
 */
export function exportChatAsMarkdown(messages: ChatMessage[]): void {
  if (messages.length === 0) return;
  const mdContent = generateMarkdownReport(messages);
  const filename = `document-conversation-${new Date().toISOString().slice(0, 10)}.md`;
  downloadFile(mdContent, filename, 'text/markdown;charset=utf-8');
}

/**
 * Export conversation as structured JSON (.json).
 */
export function exportChatAsJSON(messages: ChatMessage[], documents: DocumentItem[]): void {
  if (messages.length === 0) return;
  const exportData = {
    metadata: {
      exported_at: new Date().toISOString(),
      active_documents: documents.map((d) => ({
        id: d.id,
        filename: d.original_filename || d.filename,
        pages: d.page_count,
        chunks: d.chunk_count,
      })),
      total_messages: messages.length,
    },
    conversation: messages.map((m) => ({
      id: m.id,
      role: m.role,
      content: m.content,
      ...(m.searchedFor && { searched_for: m.searchedFor }),
      timestamp: m.timestamp,
      citations: m.citations || [],
    })),
  };

  const jsonString = JSON.stringify(exportData, null, 2);
  const filename = `document-conversation-${new Date().toISOString().slice(0, 10)}.json`;
  downloadFile(jsonString, filename, 'application/json;charset=utf-8');
}

export function escapeHtml(value: string): string {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// The light theme of globals.css, for paper: one accent color, and space instead of boxes.
const PRINT_STYLE = `
  @page{margin:18mm 16mm}
  :root{color-scheme:light}
  body{max-width:640px;margin:32px auto;padding:0 16px;background:#fff;color:#1c1c1a;overflow-wrap:anywhere;
    font:400 11pt/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Hiragino Sans","Yu Gothic UI","Noto Sans",sans-serif}
  @media print{body{max-width:none;margin:0;padding:0}}
  h1{margin:0;font-size:18pt;line-height:1.3;font-weight:600}
  h2{margin:0;font-size:13pt;line-height:1.4;font-weight:600;white-space:pre-wrap;break-after:avoid}
  p{margin:8pt 0}
  .muted{margin:4pt 0 0;color:#62625e;font-size:9.5pt;line-height:1.45}
  .turn{margin-top:20pt;padding-top:16pt;border-top:1px solid #e4e4e1}
  .passage{margin-top:14pt;break-inside:avoid}
  blockquote{margin:0;white-space:pre-wrap}
  .source{margin:4pt 0 0;color:#0c6069;font-size:9.5pt}
  .source b{font-weight:600}
  .content p{white-space:pre-wrap}
  .content pre{margin:8pt 0;font:inherit;white-space:pre-wrap}
`;

function printedSource(citation: Citation, position: number): string {
  return `<div class="passage"><blockquote dir="auto">${citation.truncated_before ? '…' : ''}${escapeHtml(citation.snippet)}${citation.truncated_after ? '…' : ''}</blockquote>`
    + `<p class="source"><b>${escapeHtml(citation.label || `S${position + 1}`)}</b> <bdi>${escapeHtml(citation.doc_name)}</bdi>, page ${escapeHtml(String(citation.page_number))}</p></div>`;
}

function printedAnswer(answer: ChatMessage, markdownToHtml: (text: string) => string): string {
  const passages = quotedPassages(answer);
  const demo = demoText(answer);
  return [
    answer.searchedFor && `<p class="muted">Searched for: ${escapeHtml(answer.searchedFor)}</p>`,
    answer.error && '<p class="muted">This question was not fully answered.</p>',
    demo !== null && `<p class="muted">${DEMO_NOTICE}</p>`,
    // An answer made only of passages prints each one once, above its source.
    !passages && `<div class="content" dir="auto">${markdownToHtml(demo ?? answer.content)}</div>`,
    ...(answer.citations ?? []).map(printedSource),
  ].filter(Boolean).join('');
}

/** Opens the conversation in a window of its own and prints it. False if the browser blocked that window. */
export async function exportChatAsPDF(messages: ChatMessage[]): Promise<boolean> {
  const printWindow = window.open('', '_blank');
  if (!printWindow) return false;
  printWindow.opener = null;
  // Loaded after the window opens, because browsers block a window that does not open directly on the click.
  const { markdownToHtml } = await import('./printMarkdown');
  const names = quotedNames(messages);
  const body = turns(messages).map(({ question, answer }) => `<section class="turn">${question ? `<h2 dir="auto">${escapeHtml(question.content)}</h2>` : ''}${answer ? printedAnswer(answer, markdownToHtml) : ''}</section>`).join('');

  printWindow.document.open();
  printWindow.document.write(`<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Document conversation</title>
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><style>${PRINT_STYLE}</style></head>
    <body><h1>Document conversation</h1><p class="muted">Printed ${escapeHtml(new Date().toLocaleString())}.${names.length ? ` Documents quoted: ${escapeHtml(names.join(', '))}.` : ''}</p>${body}</body></html>`);
  printWindow.document.close();
  printWindow.focus();
  setTimeout(() => {
    printWindow.print();
  }, 300);
  return true;
}
