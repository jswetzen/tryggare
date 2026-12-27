/**
 * TypeScript types for Django API models
 */

export interface User {
  id: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
}

export interface Family {
  id: string;
  last_name: string;
  display_name: string;
  parents: Parent[];
  children: Child[]; // Always populated from API
  last_participation_date?: string;
}

export interface Child {
  id: string;
  family: string;
  first_name: string;
  last_name: string;
  birthdate?: string;
  allergies?: string;
  notes?: string;
  health_consent_status?: 'not_applicable' | 'granted' | 'declined' | 'withdrawn' | 'needs_reconfirmation';
  health_consent_by?: string | null;
  health_consent_at?: string | null;
  health_consent_notice_version?: string | null;
  last_participation_date?: string;
  ticket_type: 'event' | 'session' | 'none';
  ticket_details?: {
    event_tickets: Array<{
      id: string;
      event: string;
      event_name: string;
    }>;
    session_tickets: Array<{
      id: string;
      session: string;
      session_name: string;
    }>;
  };
}

export interface Session {
  id: string;
  event: string;
  event_name: string;
  name: string;
  session_type: 'SERVICE' | 'CHILDCARE' | 'EVENT' | 'OTHER';
  start_time: string;
  end_time?: string;
  location?: string;
  capacity?: number;
  min_age_months?: number;
  max_age_months?: number;
  description?: string;
  is_active: boolean;
  ticket_rule?: 'open' | 'children' | 'all' | '';
  effective_ticket_rule?: 'open' | 'children' | 'all';
  adults_not_checked_in?: boolean;
}

export interface Event {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
}

export interface CheckInRecord {
  id: string;
  child: string;
  child_name: string;
  session: string;
  session_name: string;
  check_in_staff: string;
  check_in_staff_name: string;
  check_out_staff?: string;
  check_out_staff_name?: string;
  check_in_time: string;
  check_out_time?: string;
  notes?: string;
  picked_up_by?: string;
  supervised: boolean;
  /** Short QR code for the active check-in; used to open the child info page. */
  qr_code?: string | null;
}

export interface AuditLog {
  id: string;
  user: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details?: Record<string, unknown>;
  timestamp: string;
}

export interface Parent {
  id: string;
  name: string;
  phone?: string;
  email?: string;
  relationship_type: 'MOM' | 'DAD' | 'OTHER';
}

export interface PrintQueueItem {
  id: string;
  child_name: string;
  child_last_name: string;
  qr_code: string | null;
  session_name: string;
  check_in_time: string;
  parents: Parent[];
  allergies?: string;
  notes?: string;
  label_printed: boolean;
  print_job?: {
    id: string;
    printer: string | null;
    printer_name: string | null;
    status: string;
  } | null;
}

export interface Printer {
  id: string;
  name: string;
  is_online: boolean;
  last_seen_at?: string | null;
  created_at?: string;
  token_active?: boolean;
}

/** Returned only by provision / rotate-token — includes the plaintext token once. */
export interface PrinterWithToken extends Printer {
  token: string;
}

export interface PrintJob {
  id: string;
  checkin: string;
  printer: string | null;
  printer_name: string | null;
  status: 'pending' | 'sent' | 'completed' | 'failed';
  created_at?: string;
  sent_at?: string | null;
  completed_at?: string | null;
}

// WebSocket message types
export interface CheckInMessage {
  type: 'child_checked_in';
  data: {
    record_id: string;
    child_id: string;
    child_name: string;
    child_last_name: string;
    session_id: string;
    session_name: string;
    check_in_time: string;
    qr_code: string;
    supervised: boolean;
    is_parent?: boolean;
    allergies?: string;
    notes?: string;
    parents?: Parent[];
  };
}

// QR page response type (new privacy-first API)
export interface QRInfoResponse {
  qr_code: string;
  checkin_record_id: string;
  child: {
    id: string;
    first_name: string;
    last_name: string;
    birthdate?: string;
    // null for an anonymous caller — gated behind the reveal-safety-info
    // action; only present directly for authenticated (staff) callers.
    allergies?: string | null;
    notes?: string | null;
    // True if there's allergy/notes text to reveal, regardless of auth —
    // lets the frontend decide whether to show the safety card at all
    // without knowing the content.
    has_safety_info: boolean;
    is_parent: boolean;
  };
  current_session: {
    id: string;
    name: string;
    check_in_time: string;
  };
  parents: Array<{
    id: string;
    name: string;
    phone?: string;
    relationship_type: string;
  }>;
  family_id: string;
  supervised: boolean;
}

export interface QRRevealSafetyInfoResponse {
  allergies: string;
  notes: string;
}

export interface PrivacyInfoResponse {
  controller_name: string;
  contact_email: string;
  controller_url: string;
  privacy_policy_url: string;
  retention_days: number;
}

export interface RegistrationTicketType {
  id: string;
  name: string;
  price: string;
  applies_to: 'parent' | 'child' | 'either';
  min_birthdate: string | null;
  max_birthdate: string | null;
  kind: 'event' | 'session_bundle';
  requires_ticket_type_id: string | null;
  max_per_required: number | null;
  // Capacity enforcement, 2026-09-24 (registration dev-cycle round 4,
  // increment 2): false once TicketType.capacity is reached. Only a bool
  // — the backend deliberately never exposes the sold count or remaining
  // seats on this public endpoint (see _ticket_type_payload's docstring).
  available: boolean;
  // Only on session-bundle types: the sessions the ticket covers (see RegistrationFormSpec.sessions).
  session_ids?: string[];
}

export interface RegistrationExtraChoice {
  id: string;
  label: string;
  price_delta: string;
}

export interface RegistrationExtraInfo {
  id: string;
  name: string;
  price: string;
  session_id: string | null;
  per_attendee: boolean;
  applies_to: 'parent' | 'child' | 'either';
  requires_choice: boolean;
  required: boolean;
  default_selected: boolean;
  // Empty = offered to all; else only to holders of one of these ticket types.
  ticket_type_ids: string[];
  // Names of the public (non-hidden) ones, for the reason shown when disabled.
  ticket_type_names: string[];
  choices: RegistrationExtraChoice[];
}

export type RegistrationWindowStatus = 'not_configured' | 'not_open_yet' | 'open' | 'closed';

export interface RegistrationEventInfo {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  is_paid: boolean;
  price: string | null;
  currency: string;
  header_image_url: string | null;
  accent_color: string | null;
  ticket_types: RegistrationTicketType[];
  has_hidden_ticket_types: boolean;
  extras: RegistrationExtraInfo[];
  registration_window_status: RegistrationWindowStatus;
  registration_opens_at: string | null;
  registration_closes_at: string | null;
}

export interface RegistrationSpecSession {
  id: string;
  name: string;
  start_time: string;
  end_time: string;
}

export interface RegistrationFormField {
  key: string;
  visible: boolean;
  // What the form requires (backend/registrations/form_spec.py), which is
  // not always what the server requires.
  required: boolean;
}

// GET /registrations/events/<id>/. Checked against the backend-generated
// fixture in lib/registration/__fixtures__/form-spec.v1.json.
export interface RegistrationFormSpec extends RegistrationEventInfo {
  /** Worded by the backend, which keeps it as proof of what was agreed to.
      null or missing: this deployment sends no invitations, so don't ask. */
  invitation_question?: Record<'sv' | 'en', { label: string; help: string }> | null;
  spec_version: 1;
  sessions: RegistrationSpecSession[];
  fields: { parent: RegistrationFormField[]; child: RegistrationFormField[] };
}

export interface RegistrationExtraSelectionPayload {
  extra: string;
  choice?: string | null;
  quantity?: number;
}

export interface RegistrationParentPayload {
  first_name: string;
  last_name?: string;
  phone?: string;
  email?: string;
  relationship_type: string;
  allergies?: string;
  notes?: string;
  health_consent_status?: 'not_applicable' | 'granted' | 'declined';
  ticket_type?: string | null;
  // A responsible adult who is NOT attending (owner decision d9245e21):
  // no ticket, no seat, no charge, no health data, no extras. Sent as true
  // (alongside ticket_type null) for every such row on every event shape;
  // omitted for an attending adult.
  guardian_only?: boolean;
  extras?: RegistrationExtraSelectionPayload[];
}

export interface RegistrationChildPayload {
  first_name: string;
  last_name?: string;
  // null (never "") when not entered: the server rejects an empty date string.
  birthdate?: string | null;
  allergies?: string;
  notes?: string;
  health_consent_status?: 'not_applicable' | 'granted' | 'declined';
  ticket_type?: string | null;
  extras?: RegistrationExtraSelectionPayload[];
}

export interface RegistrationSubmitPayload {
  event: string;
  last_name?: string;
  contact_email: string;
  parents: RegistrationParentPayload[];
  children: RegistrationChildPayload[];
  // Per-registration extras (a shared cabin) — distinct from
  // parents[*]/children[*].extras, which are per-attendee.
  extras?: RegistrationExtraSelectionPayload[];
  // Resolved/locked/validated server-side — see validate_promo_code for
  // the pre-submit preview of the same code.
  promo_code?: string;
  /** Agrees to invitations to future events. See invitation_question. */
  wants_invitations?: boolean;
  // Honeypot: must stay empty. Hidden from real users via CSS.
  website?: string;
  // Client-generated (crypto.randomUUID(), once per form "attempt" — see
  // register/[eventId]/+page.svelte) so a retried POST (network failure, a
  // double submit that slips past the frontend's own in-flight guard, a
  // stale tab resubmitting) replays the backend's original response
  // instead of creating a second registration or re-sending the
  // verification email. Added 2026-09-24 after an audit found no
  // protection against a retried submit anywhere in the stack — see
  // backend registrations/models.py::RegistrationIdempotencyKey. Optional:
  // omitting it (as handleResend deliberately does) falls back to the
  // pre-existing (event, contact_email) dedup behavior, unchanged.
  idempotency_key?: string;
}

export interface RegistrationSubmitResponse {
  reference_code: string | null;
  message: string;
  // False when the registration was stored but the confirmation email did
  // not leave the server. Absent on the "already sent recently" cooldown
  // response, where nothing was attempted — treat only an explicit false as
  // a failure.
  email_sent?: boolean;
  // Present and equal to "registration_already_pending" when this submit
  // hit the backend's (event, contact_email) dedup for a still-pending
  // registration — see registrations/views.py::_execute_submit_registration.
  // The request still comes back 2xx (the explicit "resend" action on the
  // confirmation screen relies on that — see handleResend in
  // +page.svelte), so this is the only way to tell a genuine new
  // registration apart from a resubmit whose form data was silently
  // discarded in favor of the still-pending one.
  code?: 'registration_already_pending';
}

export interface PromoCodeValidation {
  valid: boolean;
  /** Set with valid:false when the code exists but discounts nothing here. */
  reason?: 'not_applicable';
  discount_type?: 'percent' | 'fixed';
  discount_value?: string;
  applies_to_ticket_type_ids?: string[];
  unlocks_ticket_types?: RegistrationTicketType[];
}

export type RegistrationStatus =
  | 'pending_verification'
  | 'confirmed'
  | 'pending_payment'
  | 'pending_review'
  | 'cancelled';

export interface PaymentInstructionsPayload {
  amount: string;
  currency: string;
  reference_code: string;
  swish_url: string | null;
  swish_qr_data_url: string | null;
  bankgiro_number: string | null;
  /** When an unpaid registration is cancelled (ISO); null once it isn't waiting for payment. */
  payment_deadline?: string | null;
}

export interface RegistrationVerifyResponse extends Partial<PaymentInstructionsPayload> {
  status: RegistrationStatus;
  reference_code: string;
  event_name: string;
  // False when the follow-up mail (confirmation or payment instructions)
  // could not be sent. The verification itself still counts.
  email_sent?: boolean;
}

export interface RegistrationPaymentStatusResponse extends PaymentInstructionsPayload {
  status: RegistrationStatus;
  event_name: string;
}

export interface CheckOutMessage {
  type: 'child_checked_out';
  data: {
    record_id: string;
    child_id: string;
    child_name: string;
    session_id: string;
    session_name: string;
    check_out_time: string;
    picked_up_by: string;
  };
}

export interface CheckInUndoneMessage {
  type: 'checkin_undone';
  data: {
    record_id: string;
    child_id: string;
    child_name: string;
    session_id: string;
    session_name: string;
  };
}

export interface CheckOutUndoneMessage {
  type: 'checkout_undone';
  data: {
    record_id: string;
    child_id: string;
    child_name: string;
    session_id: string;
    session_name: string;
  };
}

export interface SessionStartedMessage {
  type: 'session_started';
  data: {
    session_id: string;
    session_name: string;
  };
}

export interface SessionEndedMessage {
  type: 'session_ended';
  data: {
    session_id: string;
    session_name: string;
  };
}

export interface ConnectionEstablishedMessage {
  type: 'connection_established';
  message: string;
}

export interface PrinterStatusChangedMessage {
  type: 'printer_status_changed';
  data: {
    uuid: string;
    name: string;
    is_online: boolean;
  };
}

export interface PrinterRegisteredMessage {
  type: 'printer_registered';
  data: {
    uuid: string;
    name: string;
    is_online: boolean;
  };
}

export interface PrintJobMessage {
  type: 'print_job';
  data: {
    job_id: string;
    printer_id: string;
    label_url: string;
  };
}

export interface PrintJobCompletedMessage {
  type: 'print_job_completed';
  data: {
    job_id: string;
    record_id: string;
  };
}

export type WebSocketMessage =
  | CheckInMessage
  | CheckOutMessage
  | CheckInUndoneMessage
  | CheckOutUndoneMessage
  | SessionStartedMessage
  | SessionEndedMessage
  | ConnectionEstablishedMessage
  | PrinterStatusChangedMessage
  | PrinterRegisteredMessage
  | PrintJobMessage
  | PrintJobCompletedMessage;

export interface DiscoveredPrefix {
  prefix: string;
  sample_children: string[];
  booking_count: number;
}

export interface DiscoverPrefixesResponse {
  prefixes: DiscoveredPrefix[];
  total_bookings: number;
}

export interface FestivalProConfig {
  login_url: string;
  export_url: string;
  export_body: string;
  field_mappings: Record<string, string>;
}

export interface ImportSource {
  id: string;
  name: string;
  provider_type: 'festivalpro' | 'planningcenter';
  event: string | null;
  has_credentials: boolean;
  festivalpro_config?: FestivalProConfig;
  created_at: string;
  updated_at: string;
}

export interface ImportSourceWrite {
  name: string;
  provider_type: 'festivalpro' | 'planningcenter';
  event?: string | null;
  username?: string;
  password?: string;
  festivalpro_config?: Partial<FestivalProConfig>;
}

export interface ImportRunSummary {
  total_bookings?: number;
  total_households?: number;
  families_created?: number;
  families_skipped?: number;
  parents_created?: number;
  children_created?: number;
  children_skipped?: number;
  tickets_created?: number;
  errors?: string[];
  warnings?: string[];
}

export interface ImportRunLog {
  booking_key: string;
  action: string;
  details: string;
}

export interface ImportRun {
  id: string;
  source: string;
  triggered_by: string | null;
  triggered_by_name: string | null;
  status: 'pending' | 'running' | 'completed' | 'failed';
  started_at: string | null;
  finished_at: string | null;
  source_file_name: string;
  summary: ImportRunSummary;
  log?: ImportRunLog[];
  raw_data?: Record<string, unknown> | null;
}

// --- Reporting ---

/** Summary row returned by the report list endpoint (no snapshot payload). */
export interface EventReportListItem {
  id: string;
  event: string | null;
  event_name: string;
  event_start_date: string;
  event_end_date: string;
  generated_at: string;
  generated_by_name: string | null;
  unique_children: number;
  total_checkins: number;
}

export interface EventReportSessionStats {
  name: string;
  start_time: string;
  end_time: string;
  unique_children: number;
  total_checkins: number;
  peak_concurrent: number;
  supervised: number;
  staffed_checkouts: number;
  session_tickets_issued: number;
  session_ticket_no_shows: number;
  labels_printed: number;
  avg_stay_minutes: number | null;
}

/** Full aggregate snapshot stored on EventReport.data. */
export interface EventReportData {
  schema_version: number;
  event: {
    name: string;
    start_date: string;
    end_date: string;
    session_count: number;
    unique_children: number;
    total_checkins: number;
    tickets: {
      event_passes_issued: number;
      session_tickets_issued: number;
      event_pass_no_shows: number;
    };
    demographics: {
      age_buckets: Record<string, number>;
      with_allergies: number;
      returning_families: number;
      new_families: number;
    };
    operations: {
      labels_printed: number;
      checkins_per_staff: Array<{ staff: string; count: number }>;
      avg_stay_minutes: number | null;
    };
  };
  sessions: EventReportSessionStats[];
}

export interface EventReport extends EventReportListItem {
  data: EventReportData;
}
