import ReactMarkdown from 'react-markdown';
import { renderToStaticMarkup } from 'react-dom/server';

/**
 * Message text as HTML for the print window. Raw HTML in the text stays visible as text, and nothing in the
 * result can be clicked or loaded: links and images print their address instead.
 */
export function markdownToHtml(text: string): string {
  return renderToStaticMarkup(
    <ReactMarkdown components={{
      a: ({ href, children }) => <>{children}{href && ` (${href})`}</>,
      img: ({ alt, src }) => <>{`${alt || 'Image'} (${src})`}</>,
    }}>{text}</ReactMarkdown>,
  );
}
