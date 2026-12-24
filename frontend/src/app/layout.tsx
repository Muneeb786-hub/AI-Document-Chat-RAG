import type { Metadata, Viewport } from 'next';
import { THEME_SCRIPT } from '@/lib/themeScript';
import './globals.css';

export const metadata: Metadata = {
  title: 'AI Document Chat (RAG) | Grounded PDF Assistant',
  description:
    'Document retrieval workspace with PDF ingestion, search, streaming AI answers, and source references.',
  keywords: ['RAG', 'AI', 'FastAPI', 'Next.js', 'ChromaDB', 'OpenAI', 'PDF Chat'],
};

// On Android the page shrinks above the keyboard, so the question field never covers the conversation.
export const viewport: Viewport = { width: 'device-width', initialScale: 1, interactiveWidget: 'resizes-content' };

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body>{children}</body>
    </html>
  );
}
