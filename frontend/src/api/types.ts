// Shapes from skill.md §5 and docs/CONTRACTS.md §2–3. Fields not guaranteed by the contracts are optional.

export interface Money {
  amount: number; // integer paise
  currency: string; // "INR"
}

export interface Page<T> {
  items: T[];
  page: number;
  per_page: number;
  total: number;
  pages: number;
}

export type Role = 'CLIENT' | 'AGENT' | 'ADMIN';

export interface User {
  id: string;
  email: string;
  full_name: string;
  phone?: string | null;
  role: Role;
  is_active: boolean;
  created_at?: string;
  last_login_at?: string | null;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export type KycStatus = 'NOT_STARTED' | 'PENDING' | 'VERIFIED' | 'REJECTED';
export type Gender = 'MALE' | 'FEMALE' | 'OTHER';
export type IncomeBand = 'BELOW_5L' | '5L_10L' | '10L_25L' | 'ABOVE_25L';
export type DocType = 'AADHAAR' | 'PAN' | 'PASSPORT' | 'DRIVING_LICENCE';

export interface Address {
  id?: string;
  line1: string;
  line2?: string | null;
  city: string;
  state: string;
  pincode: string;
  type?: string;
  is_primary?: boolean;
}

export interface CustomerDocument {
  id: string;
  doc_type: string;
  status?: string;
  id_number_masked?: string | null;
  original_filename?: string | null;
  content_type?: string;
  size_bytes?: number;
  created_at?: string;
  uploaded_at?: string;
}

export interface Customer {
  id: string;
  full_name: string;
  email: string;
  phone?: string | null;
  date_of_birth: string;
  gender: Gender;
  smoker: boolean;
  annual_income_band: IncomeBand;
  occupation?: string | null;
  kyc_status: KycStatus;
  kyc_reason?: string | null;
  address?: Address | null;
  addresses?: Address[];
  documents?: CustomerDocument[];
  assigned_agent_id?: string | null;
  created_at?: string;
}

export interface CustomerCreate {
  full_name: string;
  email: string;
  phone: string;
  date_of_birth: string;
  gender: Gender;
  smoker: boolean;
  annual_income_band: IncomeBand;
  occupation: string;
  address: { line1: string; line2?: string; city: string; state: string; pincode: string };
}

export type ProductLine = 'LIFE' | 'HEALTH' | 'MOTOR' | 'TRAVEL';

export interface Product {
  id: string;
  code: string;
  name: string;
  line: ProductLine;
  description: string;
  min_sum_insured: Money;
  max_sum_insured: Money;
  term_options_years: number[];
  min_entry_age: number;
  max_entry_age: number;
  features: string[];
  exclusions: string[];
  is_active: boolean;
}

export type Decision = 'ELIGIBLE' | 'REFER' | 'DECLINE';
export type QuoteStatus = 'OPEN' | 'ACCEPTED' | 'CONVERTED' | 'EXPIRED' | 'WITHDRAWN';

export interface BreakdownRow {
  factor: string;
  label: string;
  value: string;
  effect: string;
}

export interface Quote {
  id: string;
  customer_id: string;
  product_code: string;
  product_line: ProductLine;
  sum_insured: Money;
  term_years: number;
  premium: Money;
  breakdown: BreakdownRow[];
  decision: Decision;
  decision_reasons: string[];
  status: QuoteStatus;
  valid_until: string;
  risk_inputs: Record<string, unknown>;
  rule_version?: number;
  disclaimer?: string;
  created_at?: string;
}

export interface QuoteCreate {
  product_code: string;
  sum_insured: Money;
  term_years: number;
  risk_inputs: Record<string, unknown>;
}

export type PolicyStatus =
  | 'PENDING_REVIEW'
  | 'PENDING_PAYMENT'
  | 'ACTIVE'
  | 'EXPIRED'
  | 'CANCELLED'
  | 'REJECTED';

export interface Policy {
  id: string;
  policy_number: string | null;
  customer_id: string;
  product_code: string;
  product_line: ProductLine;
  status: PolicyStatus;
  sum_insured: Money;
  premium: Money;
  term_years: number;
  start_date: string | null;
  end_date: string | null;
  quote_id: string;
  created_at?: string;
}

export type ClaimStatus = 'SUBMITTED' | 'UNDER_REVIEW' | 'APPROVED' | 'REJECTED' | 'SETTLED';

export interface ClaimHistoryEntry {
  id?: string;
  from_status: ClaimStatus | null;
  to_status: ClaimStatus;
  actor_id?: string | null;
  actor_role?: string | null;
  comment?: string | null;
  created_at?: string;
  changed_at?: string;
}

export interface ClaimDocument {
  id: string;
  document_type?: string;
  original_filename?: string | null;
  mime_type?: string;
  size_bytes?: number;
  created_at?: string;
}

export interface Claim {
  id: string;
  claim_number: string;
  policy_id: string;
  customer_id: string;
  claim_type: string;
  incident_date: string;
  description: string;
  claimed_amount: Money;
  approved_amount?: Money | null;
  status: ClaimStatus;
  history?: ClaimHistoryEntry[];
  documents?: ClaimDocument[];
  created_at?: string;
}

export interface ClaimCreate {
  policy_id: string;
  claim_type: string;
  incident_date: string;
  description: string;
  claimed_amount: Money;
}

export type PaymentStatus = 'PENDING' | 'SUCCEEDED' | 'FAILED' | 'REFUNDED' | 'PARTIALLY_REFUNDED';

export interface Payment {
  id: string;
  policy_id?: string | null;
  customer_id?: string;
  amount: Money;
  status: PaymentStatus;
  type?: string;
  brand?: string | null;
  last4?: string | null;
  invoice_id?: string | null;
  failure_reason?: string | null;
  created_at?: string;
  paid_at?: string | null;
}

/** POST /api/payments may return the payment flat or wrapped as {payment, invoice_id}. */
export interface PaymentResponse extends Partial<Payment> {
  payment?: Payment;
}

export interface InvoiceLine {
  description: string;
  amount: Money;
  quantity?: number;
}

export interface Invoice {
  id: string;
  invoice_number: string;
  payment_id?: string;
  policy_id?: string;
  issued_at?: string;
  created_at?: string;
  line_items?: InvoiceLine[];
  subtotal?: Money;
  tax?: Money;
  tax_rate_bps?: number;
  total?: Money;
}

export type Stats = Record<string, unknown>;
