/**
 * Dual-mode MCP transport adapter for Data Explorer.
 *
 * - Embedded mode (default inside Antigravity iframe): uses @modelcontextprotocol/ext-apps
 *   postMessage bridge via useApp().
 * - Standalone mode (opened directly in a browser tab): sends Streamable HTTP JSON-RPC
 *   POST requests to /mcp/ with a user-supplied Bearer JWT.
 */

export interface ToolCallRequest {
  name: string;
  arguments: Record<string, unknown>;
}

export interface ToolCallResult {
  isError?: boolean;
  content?: Array<{ type?: string; text?: string }>;
  structuredContent?: unknown;
  structured_content?: unknown;
}

export interface McpClientAdapter {
  mode: 'embedded' | 'standalone';
  callServerTool: (req: ToolCallRequest) => Promise<ToolCallResult>;
}

const SESSION_TOKEN_KEY = 'governed_mcp_bearer_token';
let nextRpcId = 1;

/** Returns true when opened directly in a browser (not inside an MCP App host iframe). */
export function isStandaloneMode(): boolean {
  if (typeof window === 'undefined') return false;
  const params = new URLSearchParams(window.location.search);
  const forced = params.get('mode');
  if (forced === 'standalone') return true;
  if (forced === 'embedded') return false;
  try {
    return window.self === window.top;
  } catch {
    // Accessing window.top throws cross-origin inside a sandboxed iframe -> embedded mode.
    return false;
  }
}

export function loadStoredToken(): string {
  try {
    return window.sessionStorage.getItem(SESSION_TOKEN_KEY) ?? '';
  } catch {
    return '';
  }
}

export function saveStoredToken(token: string): void {
  try {
    const trimmed = token.trim();
    if (trimmed) {
      window.sessionStorage.setItem(SESSION_TOKEN_KEY, trimmed);
    } else {
      window.sessionStorage.removeItem(SESSION_TOKEN_KEY);
    }
  } catch {
    // Ignore storage errors in restricted contexts.
  }
}

interface JsonRpcResponse {
  jsonrpc?: string;
  id?: number | string | null;
  result?: ToolCallResult;
  error?: { code?: number; message?: string; data?: unknown };
}

function parseJsonOrSse(rawText: string, contentType: string): JsonRpcResponse {
  if (contentType.includes('text/event-stream')) {
    const lines = rawText.split(/\r?\n/);
    for (let i = lines.length - 1; i >= 0; i -= 1) {
      const line = lines[i].trim();
      if (line.startsWith('data:')) {
        const data = line.slice(5).trim();
        if (data && data !== '[DONE]') {
          return JSON.parse(data) as JsonRpcResponse;
        }
      }
    }
    throw new Error('Empty SSE response from MCP server.');
  }
  return JSON.parse(rawText) as JsonRpcResponse;
}

export function createHttpAdapter(token: string, endpoint = '/mcp/'): McpClientAdapter {
  const bearer = token.trim();
  return {
    mode: 'standalone',
    async callServerTool(req: ToolCallRequest): Promise<ToolCallResult> {
      const resp = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json, text/event-stream',
          Authorization: `Bearer ${bearer}`,
        },
        body: JSON.stringify({
          jsonrpc: '2.0',
          id: nextRpcId++,
          method: 'tools/call',
          params: {
            name: req.name,
            arguments: req.arguments,
          },
        }),
      });

      const contentType = resp.headers.get('content-type') ?? '';
      const rawText = await resp.text();

      if (!resp.ok) {
        let detail = rawText;
        try {
          const parsed = JSON.parse(rawText) as { detail?: string; error?: string };
          detail = parsed.detail || parsed.error || rawText;
        } catch {
          // Keep raw text.
        }
        throw new Error(`HTTP ${resp.status}: ${detail || resp.statusText}`);
      }

      const rpc = parseJsonOrSse(rawText, contentType);
      if (rpc.error) {
        return {
          isError: true,
          content: [{ type: 'text', text: rpc.error.message || 'MCP JSON-RPC error' }],
        };
      }
      return rpc.result ?? {};
    },
  };
}
