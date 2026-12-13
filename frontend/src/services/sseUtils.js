/**
 * Helpers for authenticated Server-Sent Events (SSE) over fetch/ReadableStream.
 * Pure JS with no Axios dependency so Jest unit tests can import it directly.
 */

export function buildSseHeaders(token) {
  const headers = { Accept: "text/event-stream" };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

/**
 * Splits an accumulated SSE text buffer into parsed events + remaining trailing buffer.
 * Handles CRLF/LF normalization, comment heartbeats (`: ping`), and multi-line data blocks.
 */
export function parseSseChunks(buffer) {
  const normalized = buffer.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const rawBlocks = normalized.split("\n\n");
  const remainder = rawBlocks.pop() || "";
  const events = [];

  for (const block of rawBlocks) {
    if (!block.trim()) continue;
    let eventName = "message";
    const dataLines = [];

    for (const line of block.split("\n")) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice("event:".length).trim() || "message";
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice("data:".length).replace(/^ /, ""));
      }
    }

    if (dataLines.length > 0) {
      events.push({
        event: eventName,
        data: dataLines.join("\n"),
      });
    }
  }

  return { events, remainder };
}
