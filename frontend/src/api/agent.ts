import { ApiError, api, apiRaw, qs } from './client';
import type { Money, Page } from './types';

// ---- cards (built by the agent harness from tool results; the model never authors these) ------

export interface ProductsCard {
  type: 'products';
  items: {
    code: string;
    name: string;
    line: string;
    description?: string;
    min_sum_insured: Money;
    max_sum_insured: Money;
    term_options_years: number[];
  }[];
}
export interface QuoteCard {
  type: 'quote';
  quote: {
    id: string;
    product_code: string;
    sum_insured: Money;
    term_years: number;
    premium: Money;
    decision: string;
    decision_reasons?: string[];
    breakdown?: { label?: string; value?: string; effect?: string }[];
    valid_until?: string;
  };
}
export interface ComparisonCard {
  type: 'comparison';
  options: { product_code: string; name?: string; premium: Money; decision: string; sum_insured?: Money }[];
}
export interface PoliciesCard {
  type: 'policies';
  items: {
    id: string;
    policy_number: string | null;
    product_code: string;
    status: string;
    premium: Money;
    sum_insured: Money;
    end_date: string | null;
  }[];
}
export interface ClaimCard {
  type: 'claim';
  claim: {
    id: string;
    claim_number: string;
    status: string;
    claimed_amount: Money;
    approved_amount?: Money | null;
    history?: { to_status: string; comment?: string | null; at?: string }[];
  };
}
export interface PaymentsCard {
  type: 'payments';
  items: { id: string; amount: Money; status: string; paid_at: string | null }[];
}
export interface ProfileCard {
  type: 'profile';
  profile: { full_name: string; kyc_status: string; email?: string };
}
export interface ActionResultCard {
  type: 'action_result';
  title: string;
  summary: string;
  link?: { label: string; to: string } | null;
}
export type Card =
  | ProductsCard
  | QuoteCard
  | ComparisonCard
  | PoliciesCard
  | ClaimCard
  | PaymentsCard
  | ProfileCard
  | ActionResultCard;

// ---- REST shapes -----------------------------------------------------------------------------

export interface AgentInfo {
  mode: 'demo' | 'live';
  provider: string;
  model: string | null;
  suggested_prompts: string[];
  tools: { name: string; tier: string }[];
}
export interface ConversationSummary {
  id: string;
  title: string | null;
  updated_at: string;
}
export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  cards?: Card[];
  disclaimer?: string | null;
  created_at?: string;
}
export interface PendingAction {
  action_id: string;
  tool: string;
  summary: string;
  args?: Record<string, unknown>;
  expires_at: string;
}
export interface ConversationDetail {
  id: string;
  title: string | null;
  created_at: string;
  messages: ChatMessage[];
  pending_actions: PendingAction[];
}
export interface ConfirmResult {
  status: 'EXECUTED' | 'FAILED';
  summary: string;
  cards: Card[];
  link: { label: string; to: string } | null;
  message: ChatMessage;
}

export const agentApi = {
  info: () => api<AgentInfo>('/api/agent/info'),
  conversations: (query: { page?: number; per_page?: number } = {}) =>
    api<Page<ConversationSummary>>(`/api/agent/conversations${qs(query)}`),
  createConversation: () => api<{ id: string }>('/api/agent/conversations', { method: 'POST', body: {} }),
  conversation: (id: string) => api<ConversationDetail>(`/api/agent/conversations/${id}`),
  deleteConversation: (id: string) => api<void>(`/api/agent/conversations/${id}`, { method: 'DELETE' }),
  confirm: (actionId: string) => api<ConfirmResult>(`/api/agent/actions/${actionId}/confirm`, { method: 'POST', body: {} }),
  reject: (actionId: string) => api<{ status: string }>(`/api/agent/actions/${actionId}/reject`, { method: 'POST', body: {} }),
};

// ---- AI claim review (ADMIN, advisory only; FR-AI-13) ---------------------------------------

export interface ClaimReview {
  id: string;
  claim_id: string;
  claim_number: string | null;
  status: 'COMPLETED' | 'FAILED';
  recommendation: 'ACCEPT' | 'REJECT' | 'INSUFFICIENT_EVIDENCE' | null;
  confidence: 'LOW' | 'MEDIUM' | 'HIGH' | null;
  summary: string | null;
  suggested_amount: Money | null;
  findings: { type: 'SUPPORTS' | 'CONTRADICTS' | 'MISSING' | 'CONCERN'; text: string; evidence: string[] }[];
  rule_checks: { id: string; label: string; status: 'PASS' | 'FAIL' | 'WARN' | 'INFO'; detail: string; blocking: boolean }[];
  extracted_figures: { document: string; label: string; amount_rupees: number }[];
  missing_documents: string[];
  documents: { ref: string; id: string; document_type: string; mime_type: string; read: boolean; skipped_reason: string | null }[];
  sources: { citation: string; title: string; section: string | null; version: string }[];
  guard_notes: string[];
  mode: 'ai' | 'rules_only' | 'none';
  model: string | null;
  trigger: string;
  error_code: string | null;
  advisory: string;
  created_at: string;
}

export interface ClaimReviewState {
  claim_id: string;
  latest: ClaimReview | null;
  history: { id: string; status: string; recommendation: string | null; mode: string; trigger: string; created_at: string }[];
  pending: { trigger: string; due_at: string; attempts: number; last_error: string | null } | null;
}

export const claimReviewsApi = {
  get: (claimId: string) => api<ClaimReviewState>(`/api/agent/claim-reviews/${claimId}`),
  rerun: (claimId: string) =>
    api<ClaimReviewState>(`/api/agent/claim-reviews/${claimId}/rerun`, { method: 'POST', body: {} }),
};

// ---- AI KYC review (ADMIN, advisory only; FR-AI-16, ADR-23) ----------------------------------

export interface KycDocumentSeen {
  type_seen: string;
  name_match: 'YES' | 'NO' | 'UNCLEAR';
  dob_match: 'YES' | 'NO' | 'UNCLEAR' | 'NOT_SHOWN';
  address_match: 'YES' | 'NO' | 'UNCLEAR' | 'NOT_SHOWN';
  number_last4: string | null;
  expiry_date: string | null;
  edit_signs: string[];
  legible: boolean;
}

export interface KycReview {
  id: string;
  customer_id: string;
  status: 'COMPLETED' | 'FAILED';
  recommendation: 'VERIFY' | 'REJECT' | 'INSUFFICIENT_EVIDENCE' | null;
  confidence: 'LOW' | 'MEDIUM' | 'HIGH' | null;
  summary: string | null;
  findings: ClaimReview['findings'];
  rule_checks: ClaimReview['rule_checks'];
  documents: (ClaimReview['documents'][number] & { seen?: KycDocumentSeen | null })[];
  sources: ClaimReview['sources'];
  guard_notes: string[];
  mode: 'ai' | 'rules_only' | 'none';
  model: string | null;
  trigger: string;
  error_code: string | null;
  advisory: string;
  created_at: string;
}

export interface KycReviewState {
  customer_id: string;
  latest: KycReview | null;
  history: ClaimReviewState['history'];
  pending: ClaimReviewState['pending'];
}

export const kycReviewsApi = {
  get: (customerId: string) => api<KycReviewState>(`/api/agent/kyc-reviews/${customerId}`),
  rerun: (customerId: string) =>
    api<KycReviewState>(`/api/agent/kyc-reviews/${customerId}/rerun`, { method: 'POST', body: {} }),
};

// ---- claim timing from the policy wording (FR-AI-15) ----------------------------------------

export interface ClaimTiming {
  product_code: string;
  policy_start: string;
  initial_waiting_days: number;
  accident_claims_from: string;
  illness_claims_from: string;
  source: string;
  note: string;
}

export const policyTermsApi = {
  /** null when the product's wording states no waiting period (404 TERMS_NOT_FOUND). */
  claimTiming: async (productCode: string, startDate: string): Promise<ClaimTiming | null> => {
    try {
      return await api<ClaimTiming>(`/api/agent/policy-terms${qs({ product_code: productCode, start_date: startDate })}`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
};

// ---- streaming -------------------------------------------------------------------------------

export interface ToolStatusEvent {
  id: string;
  tool: string;
  label: string;
  state: 'running' | 'done' | 'error';
  summary?: string | null;
}
export type StreamEvent =
  | { event: 'tool_status'; data: ToolStatusEvent }
  | { event: 'confirmation_required'; data: PendingAction }
  | { event: 'message'; data: ChatMessage }
  | { event: 'error'; data: { code: string; message: string } }
  | { event: 'done'; data: Record<string, never> };

/**
 * Splits a buffer of server-sent-event text into complete events plus the unfinished remainder.
 * Chunks can end anywhere, so the remainder is carried into the next call.
 */
export function parseSseChunk(buffer: string): { events: StreamEvent[]; rest: string } {
  const events: StreamEvent[] = [];
  const blocks = buffer.split(/\r?\n\r?\n/);
  const rest = blocks.pop() ?? '';
  for (const block of blocks) {
    let name = 'message';
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith(':')) continue; // comment / keep-alive
      if (line.startsWith('event:')) name = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''));
    }
    if (data.length === 0) continue;
    try {
      events.push({ event: name, data: JSON.parse(data.join('\n')) } as StreamEvent);
    } catch {
      // Ignore a malformed event rather than breaking the whole stream.
    }
  }
  return { events, rest };
}

/** Sends a message and yields the agent's events as they arrive. Throws ApiError for pre-stream failures. */
export async function* streamMessage(
  conversationId: string,
  content: string,
  signal?: AbortSignal,
): AsyncGenerator<StreamEvent> {
  const res = await apiRaw(`/api/agent/conversations/${conversationId}/messages`, {
    method: 'POST',
    body: { content },
    headers: { Accept: 'text/event-stream' },
    signal,
  });
  if (!res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parsed = parseSseChunk(buffer);
      buffer = parsed.rest;
      for (const ev of parsed.events) yield ev;
    }
    buffer += decoder.decode();
    // A final event without a trailing blank line.
    for (const ev of parseSseChunk(`${buffer}\n\n`).events) yield ev;
  } finally {
    reader.releaseLock();
  }
}
