export interface Rider { id: string; name: string; phone: string; vehicle: string; plate: string; notes: string; active: boolean }
export interface DeliveryJob { state: string; reason?: string; due_at?: string; sent_at?: string }
export interface CustomerFeedback { rating: number; comment: string; received_at: string }
export interface FeedbackReport {
  items: Array<{ id: string; order_number: number; customer_name: string; delivered_at: string; rider?: Pick<Rider, "id" | "name" | "phone">; feedback_request: DeliveryJob; feedback?: CustomerFeedback }>;
  total: number; page: number; summary: { responses: number; average: number | null; low_ratings: number };
}
export const jobLabel = (state: string) => ({ scheduled: "Scheduled", pending: "Queued", processing: "Sending…", awaiting_reply: "Awaiting feedback", accepted: "Accepted by WhatsApp", received: "Feedback received", blocked: "Action needed", skipped: "Not sent", expired: "Expired", review_required: "Review required" }[state] || state);
