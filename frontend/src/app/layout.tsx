import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'AI Document Chat (RAG) | Grounded PDF Assistant',
  description:
    'Document retrieval workspace with PDF ingestion, search, streaming AI answers, and source references.',
  keywords: ['RAG', 'AI', 'FastAPI', 'Next.js', 'ChromaDB', 'OpenAI', 'PDF Chat'],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" data-theme="dark">
      <body>{children}</body>
    </html>
  );
}
