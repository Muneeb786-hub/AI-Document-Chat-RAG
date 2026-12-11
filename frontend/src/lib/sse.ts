/** Parse complete SSE frames across arbitrary byte boundaries. */
export async function* readSSE(body: ReadableStream<Uint8Array>): AsyncGenerator<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      // Normalize only complete line endings (a trailing CR may arrive before its LF).
      buffer = buffer.replace(/\r\n/g, '\n');
      let end: number;
      while ((end = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, end);
        buffer = buffer.slice(end + 2);
        const lines = frame.split('\n').filter(line => line.startsWith('data:'));
        if (lines.length) yield lines.map(line => line.slice(5).replace(/^ /, '')).join('\n');
      }
      if (done) {
        if (buffer.trim()) throw new Error('The response ended with an incomplete stream event.');
        break;
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
