/**
 * Admin & Coastal Officer portal API client.
 * Isolated from the public entry bundle and loaded only with the lazy OperationsPage chunk.
 */
import { apiFetch } from './api';

function extractErrorMessage(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (
    detail &&
    typeof detail === 'object' &&
    'message' in detail &&
    typeof (detail as { message?: unknown }).message === 'string'
  ) {
    const msg = (detail as { message: string }).message.trim();
    if (msg) return msg;
  }
  return fallback;
}

export async function fetchAdminOverview() {
  const response = await apiFetch(`/api/admin/overview`);
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(extractErrorMessage(err.detail, 'Failed to verify admin access')),
      { status: response.status },
    );
  }
  return await response.json();
}

export async function fetchOfficerOverview() {
  const response = await apiFetch(`/api/officer/overview`);
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(extractErrorMessage(err.detail, 'Failed to verify officer access')),
      { status: response.status },
    );
  }
  return await response.json();
}

export async function fetchSystemHealth() {
  const response = await apiFetch(`/api/admin/system-health`);
  if (!response.ok) {
    throw Object.assign(new Error('Failed to fetch system health'), { status: response.status });
  }
  return await response.json();
}

export async function fetchAdminUsers() {
  const response = await apiFetch(`/api/admin/users`);
  if (!response.ok) {
    throw Object.assign(new Error('Failed to fetch user list'), { status: response.status });
  }
  return await response.json();
}

export async function updateUserRole(userId: string, role: string) {
  const response = await apiFetch(`/api/admin/users/${userId}/role`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role }),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw Object.assign(
      new Error(extractErrorMessage(err.detail, 'Failed to update user role')),
      { status: response.status },
    );
  }
  return await response.json();
}
