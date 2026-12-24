/**
 * API service functions for interacting with Django backend
 */

import { apiClient } from './client';
import type { Family, Child, Session, CheckInRecord, AuditLog, PrintQueueItem, QRInfoResponse, QRRevealSafetyInfoResponse, PrivacyInfoResponse, Printer, PrinterWithToken, PrintJob, Event, EventReportListItem, EventReport } from './types';
import type { FamilyApiResponse } from '$lib/checkin/types';

/**
 * Family API endpoints
 */
export const familyApi = {
  list: () => apiClient.get<Family[]>('/families/'),
  get: (id: string) => apiClient.get<Family>(`/families/${id}/`),
  search: (query: string) => apiClient.get<Family[]>(`/families/?search=${encodeURIComponent(query)}`),
  create: (data: {
    parents: Array<{
      name: string;
      phone?: string;
      email?: string;
      relationship_type: string;
    }>;
    children: Array<{
      first_name: string;
      last_name: string;
      birthdate: string;
      allergies?: string;
      notes?: string;
    }>;
  }) => apiClient.post<Family>('/families/', data),
};

/**
 * Child API endpoints
 */
export const childApi = {
  list: (familyId?: string) => {
    const url = familyId ? `/children/?family=${familyId}` : '/children/';
    return apiClient.get<Child[]>(url);
  },
  get: (id: string) => apiClient.get<Child>(`/children/${id}/`),
};

/**
 * QR code info endpoint (privacy-first - only returns data when checked in)
 */
export const qrApi = {
  /**
   * Get child info by QR code. Returns data only when actively checked in.
   * Returns 404 if code is invalid or child is not currently checked in.
   */
  getInfo: (code: string) => apiClient.get<QRInfoResponse>(`/qr/${code}/`),

  /**
   * Reveal allergy/emergency-medical text for an anonymous QR-page viewer.
   * Writes exactly one audit-log entry (qr_safety_info_revealed) per call.
   */
  revealSafetyInfo: (code: string) =>
    apiClient.post<QRRevealSafetyInfoResponse>(`/qr/${code}/reveal-safety-info/`, {}),
};

/**
 * Privacy / data-controller API endpoints (public)
 */
export const privacyApi = {
  /**
   * Get the operator-configured data-controller details for the privacy page.
   */
  getInfo: () => apiClient.get<PrivacyInfoResponse>('/privacy/'),
};

/**
 * Session API endpoints
 */
export const sessionApi = {
  list: () => apiClient.get<Session[]>('/sessions/'),
  get: (id: string) => apiClient.get<Session>(`/sessions/${id}/`),
  active: () => apiClient.get<Session[]>('/sessions/active/'),
};

/**
 * Check-in API endpoints
 */
export const checkInApi = {
  list: () => apiClient.get<CheckInRecord[]>('/checkins/'),
  get: (id: string) => apiClient.get<CheckInRecord>(`/checkins/${id}/`),
  active: () => apiClient.get<CheckInRecord[]>('/checkins/active/'),

  checkIn: (data: { child: string; session: string; supervised?: boolean }) =>
    apiClient.post<CheckInRecord>('/checkins/check_in/', data),

  checkOut: (recordId: string, pickedUpBy?: string) =>
    apiClient.post<CheckInRecord>(`/checkins/${recordId}/check_out/`, {
      picked_up_by: pickedUpBy || '',
    }),

  undoCheckout: (recordId: string) =>
    apiClient.post<CheckInRecord>(`/checkins/${recordId}/undo_checkout/`, {}),

  undo: (recordId: string) =>
    apiClient.post<void>(`/checkins/${recordId}/undo/`, {}),
};

/**
 * Audit log API endpoints
 */
export const auditLogApi = {
  list: () => apiClient.get<AuditLog[]>('/audit_logs/'),
  get: (id: string) => apiClient.get<AuditLog>(`/audit_logs/${id}/`),
};

/**
 * Print Queue API endpoints
 */
export const printQueueApi = {
  /**
   * Get all unprintable check-ins (checked in, not printed, not checked out)
   */
  getQueue: () => apiClient.get<PrintQueueItem[]>('/print-queue/'),

  /**
   * Mark one or more check-ins as printed
   */
  markPrinted: (checkinIds: string[]) =>
    apiClient.post<{ message: string; count: number }>('/print-queue/mark_printed/', {
      checkin_ids: checkinIds,
    }),

  /**
   * Mark a single check-in as printed
   */
  markSinglePrinted: (checkinId: string) =>
    apiClient.post<PrintQueueItem>(`/print-queue/${checkinId}/mark_single_printed/`, {}),

  /**
   * Get recently printed check-ins (last 50)
   */
  getRecentlyPrinted: () => apiClient.get<PrintQueueItem[]>('/print-queue/recently_printed/'),

  /**
   * Get the URL for the print page (opens in new window for printing)
   */
  getPrintPageUrl: (checkinId: string) => `/api/print-queue/${checkinId}/print_page/`,
};

/**
 * Authentication endpoints
 * NOTE: Authentication is now handled by the auth store (lib/stores/auth.ts)
 * which uses session-based authentication instead of token-based.
 * This old authApi is kept for backwards compatibility but should not be used.
 */

/**
 * Checkin-specific API endpoints
 */
export const checkinApi = {
  /**
   * Get active sessions
   */
  getActiveSessions: () => apiClient.get<Session[]>('/sessions/active/'),

  /**
   * Check in a child to a session
   */
  checkIn: (data: { child: string; session: string; supervised?: boolean }) =>
    apiClient.post<CheckInRecord>('/checkins/check_in/', data),

  /**
   * Get all families with nested children and parents
   */
  getFamilies: (sessionId?: string) =>
    apiClient.get<FamilyApiResponse[]>(
      sessionId ? `/families/?session=${encodeURIComponent(sessionId)}` : '/families/'
    ),

  /**
   * Look up a family by ticket QR code (external_ticket_code)
   */
  lookupByTicket: (code: string, sessionId?: string) =>
    apiClient.get<FamilyApiResponse>(
      `/families/by-ticket/?code=${encodeURIComponent(code)}${sessionId ? `&session=${encodeURIComponent(sessionId)}` : ''}`
    ),

  /**
   * Create a new family with parents and children
   */
  createFamily: (data: {
    last_name: string;
    parents: Array<{
      first_name: string;
      last_name: string;
      phone?: string;
      email?: string;
      relationship_type: string;
      allergies?: string;
      notes?: string;
      health_consent_status?: 'not_applicable' | 'granted' | 'declined';
    }>;
    children: Array<{
      first_name: string;
      last_name: string;
      birthdate: string;
      allergies?: string;
      notes?: string;
      health_consent_status?: 'not_applicable' | 'granted' | 'declined';
    }>;
  }) => apiClient.post<FamilyApiResponse>('/families/', data),

  /**
   * Edit an existing family: change last_name and/or upsert nested
   * parents/children. An "id" on a parent/child updates that existing row
   * (must already belong to this family); no "id" adds a new one. Members
   * omitted entirely are left untouched — this endpoint never removes a
   * family member.
   */
  updateFamily: (
    familyId: string,
    data: {
      last_name?: string;
      parents?: Array<{
        id?: string;
        first_name: string;
        last_name?: string;
        phone?: string;
        email?: string;
        relationship_type: string;
        allergies?: string;
        notes?: string;
        health_consent_status?: 'not_applicable' | 'granted' | 'declined';
      }>;
      children?: Array<{
        id?: string;
        first_name: string;
        last_name: string;
        birthdate: string;
        allergies?: string;
        notes?: string;
        health_consent_status?: 'not_applicable' | 'granted' | 'declined';
      }>;
    }
  ) => apiClient.patch<FamilyApiResponse>(`/families/${familyId}/`, data),

  /**
   * Reveal one attendee's allergy/emergency-medical text on the check-in path.
   *
   * For a viewer who may not edit the record (a Volontär) the roster carries
   * only `has_safety_info`; the text comes from here. Writes exactly one
   * `safety_info_revealed` audit row per call — the authenticated counterpart
   * to the QR page's `qr_safety_info_revealed`, so a glance at the roster stays
   * distinguishable from an access to a child's allergy.
   *
   * `attendeeId` is a child *or* a parent of this family: adults carry these
   * fields too.
   */
  revealSafetyInfo: (familyId: string, attendeeId: string) =>
    apiClient.post<{ allergies: string; notes: string }>(
      `/families/${familyId}/reveal-safety-info/`,
      { attendee_id: attendeeId }
    ),

  /**
   * Staff check-in-screen action (case catalog §9.3, "ta betalt nu"):
   * record a pending_payment registration's full outstanding balance as
   * received, confirming it so the check-in gate opens.
   */
  markRegistrationPaid: (registrationId: string, method: 'swish' | 'bankgiro' | 'manual_other') =>
    apiClient.post<{ status: string; reference_code: string; email_sent?: boolean | null }>(
      `/registrations/${registrationId}/mark-paid/`,
      { method }
    ),

  /**
   * Staff check-in-screen override (case catalog §9.3, "släpp in, lös
   * betalning senare"): confirm a pending_payment registration despite an
   * outstanding balance — a deliberate, audited judgment call.
   */
  confirmRegistrationDespiteBalance: (registrationId: string) =>
    apiClient.post<{ status: string; reference_code: string; email_sent?: boolean | null }>(
      `/registrations/${registrationId}/confirm-despite-balance/`
    ),
};

/**
 * Printing API endpoints
 */
export const printingApi = {
  /**
   * List all printers
   */
  getPrinters: () => apiClient.get<Printer[]>('/printing/printers/'),

  /**
   * Create a print job for a check-in record
   */
  createJob: (data: { checkin_id: string; printer_id?: string }) =>
    apiClient.post<PrintJob>('/printing/jobs/', data),

  /**
   * Assign or reassign a printer to an existing job
   */
  assignJob: (jobId: string, printerId: string) =>
    apiClient.post<PrintJob>(`/printing/jobs/${jobId}/assign/`, { printer_id: printerId }),

  /**
   * Provision a new printer. The response includes the plaintext token ONCE —
   * copy it into the printer-client config; it is not retrievable later.
   */
  provisionPrinter: (name: string) =>
    apiClient.post<PrinterWithToken>('/printing/printers/provision/', { name }),

  /**
   * Issue a fresh token for a printer (invalidates the old one). Returns it once.
   */
  rotatePrinterToken: (printerId: string) =>
    apiClient.post<PrinterWithToken>(`/printing/printers/${printerId}/rotate-token/`, {}),

  /**
   * Revoke a printer's token without issuing a new one (disables the printer).
   */
  revokePrinterToken: (printerId: string) =>
    apiClient.post<Printer>(`/printing/printers/${printerId}/revoke-token/`, {}),
};

/**
 * Event API endpoints
 */
export const eventApi = {
  list: (): Promise<Event[]> => apiClient.get('/events/'),
};

/**
 * Report API endpoints.
 *
 * Snapshots are still built server-side by one shared function; `generate`
 * only asks for a new one. Each call appends a snapshot rather than replacing
 * the last, because a report is a historical record of the numbers at a moment
 * in time — see the backend's `EventReport` docstring.
 */
export const reportApi = {
  list: (): Promise<EventReportListItem[]> => apiClient.get('/event-reports/'),
  get: (id: string): Promise<EventReport> => apiClient.get(`/event-reports/${id}/`),
  /** Build a fresh snapshot for `eventId`. Requires `reports.add_eventreport`. */
  generate: (eventId: string): Promise<EventReport> =>
    apiClient.post('/event-reports/generate/', { event: eventId }),
  /** Direct backend download URL (session cookie sent on navigation). */
  exportUrl: (id: string, format: 'csv' | 'json'): string =>
    `${apiClient.getBaseUrl()}/event-reports/${id}/export/?fmt=${format}`,
};

/**
 * Ticket API endpoints
 */
export const ticketApi = {
  /**
   * Assign an event ticket to a child. Goes through the door-only ``grant/``
   * action (``events.grant_eventticket_at_door``); names the session being checked into, the server derives the event, not the general create, so a
   * Volontär can do it without holding ``add_eventticket``.
   */
  assignEventTicket: (data: { child: string; session: string }) =>
    apiClient.post('/event-tickets/grant/', data),

  /**
   * Assign a session ticket to a child; door-only ``grant/`` action, as above.
   */
  assignSessionTicket: (data: { child: string; session: string }) =>
    apiClient.post('/session-tickets/grant/', data),
};
