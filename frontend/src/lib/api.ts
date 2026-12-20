import type {
  AskResponse,
  EvalsResponse,
  HealthResponse,
  HistoryItem,
  MetricsResponse,
  PdfInfo,
  StreamTraceEvent,
} from "./types";

export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errBody = (await res.json()) as { detail?: string };
      if (errBody?.detail) {
        detail = errBody.detail;
      }
    } catch {
      // Ignore non-JSON error responses
    }
    throw new Error(detail);
  }

  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return fetchJson<HealthResponse>("/api/health");
}

export function askQuestion(question: string): Promise<AskResponse> {
  return fetchJson<AskResponse>("/api/ask", {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export function getHistory(limit = 15): Promise<HistoryItem[]> {
  return fetchJson<HistoryItem[]>(`/api/history?limit=${limit}`);
}

export function getEvals(): Promise<EvalsResponse> {
  return fetchJson<EvalsResponse>("/api/evals");
}

export function getMetrics(): Promise<MetricsResponse> {
  return fetchJson<MetricsResponse>("/api/metrics");
}

export function getPdfs(): Promise<PdfInfo[]> {
  return fetchJson<PdfInfo[]>("/api/pdfs");
}

class StreamQuotaError extends Error {}

async function runFallbackAsk(
  question: string,
  handlers: {
    onTrace: (event: StreamTraceEvent) => void;
    onFinal: (result: AskResponse) => void;
  }
): Promise<void> {
  const data = await askQuestion(question);
  for (const step of data.trace) {
    handlers.onTrace({
      node: step.node,
      step,
      rewritten_query: data.rewritten_query,
      elapsed_ms: data.latency_ms,
    });
  }
  handlers.onFinal(data);
}

export async function askQuestionStream(
  question: string,
  handlers: {
    onTrace: (event: StreamTraceEvent) => void;
    onFinal: (result: AskResponse) => void;
  }
): Promise<void> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/ask/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
      cache: "no-store",
    });

    if (res.status === 429) {
      let detail = "Gemini API rate or daily quota exceeded. Please try again shortly.";
      try {
        const errBody = (await res.json()) as { detail?: string };
        if (errBody?.detail) detail = errBody.detail;
      } catch {
        // Ignore non-JSON error responses
      }
      throw new StreamQuotaError(detail);
    }

    if (!res.ok || !res.body) {
      await runFallbackAsk(question, handlers);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let receivedFinal = false;

    const processFrame = (rawFrame: string) => {
      const lines = rawFrame.split(/\r?\n/);
      let eventName = "message";
      const dataLines: string[] = [];

      for (const line of lines) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (dataLines.length === 0) return;
      const rawData = dataLines.join("\n");

      if (eventName === "trace") {
        handlers.onTrace(JSON.parse(rawData) as StreamTraceEvent);
      } else if (eventName === "final") {
        receivedFinal = true;
        handlers.onFinal(JSON.parse(rawData) as AskResponse);
      } else if (eventName === "error") {
        const errObj = JSON.parse(rawData) as { status?: number; detail?: string };
        if (errObj.status === 429) {
          throw new StreamQuotaError(
            errObj.detail || "Gemini API rate or daily quota exceeded."
          );
        }
        throw new Error(errObj.detail || "Streaming error from backend.");
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        if (frame.trim()) {
          processFrame(frame);
        }
      }
    }

    buffer += decoder.decode();
    if (buffer.trim()) {
      for (const frame of buffer.split(/\r?\n\r?\n/)) {
        if (frame.trim()) {
          processFrame(frame);
        }
      }
    }

    if (!receivedFinal) {
      throw new Error("Stream closed before receiving final verified response.");
    }
  } catch (err) {
    if (err instanceof StreamQuotaError) {
      throw err;
    }
    await runFallbackAsk(question, handlers);
  }
}
