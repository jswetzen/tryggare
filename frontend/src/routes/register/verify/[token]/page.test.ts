import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import VerifyPage from './+page.svelte';

vi.mock('svelte-i18n', () => ({
  t: readable((key: string, options?: { values?: Record<string, string> }) =>
    [key, ...Object.values(options?.values ?? {})].join(' ')
  ),
  locale: readable('sv')
}));

vi.mock('$app/stores', () => ({
  page: readable({ params: { token: 'TOKEN' } })
}));

const verify = vi.fn();
vi.mock('$lib/api/registrationService', () => ({
  registrationApi: { verify: (...args: unknown[]) => verify(...args) }
}));

const confirmed = { status: 'confirmed', reference_code: 'REF1', event_name: 'Camp' };

describe('verify page', () => {
  beforeEach(() => verify.mockReset());

  it('says so when the follow-up email could not be sent', async () => {
    verify.mockResolvedValue({ ...confirmed, email_sent: false });
    render(VerifyPage);
    expect(await screen.findByTestId('verify-email-not-sent')).toBeInTheDocument();
    expect(screen.getByText('register.verifyConfirmedTitle')).toBeInTheDocument();
  });

  it('shows no notice when the email was sent', async () => {
    verify.mockResolvedValue({ ...confirmed, email_sent: true });
    render(VerifyPage);
    await screen.findByText('register.verifyConfirmedTitle');
    expect(screen.queryByTestId('verify-email-not-sent')).toBeNull();
  });

  it('shows the payment deadline in Swedish time', async () => {
    verify.mockResolvedValue({
      ...confirmed,
      status: 'pending_payment',
      amount: '200.00',
      currency: 'SEK',
      payment_deadline: '2027-07-09T22:30:00Z'
    });
    render(VerifyPage);
    expect(await screen.findByTestId('payment-deadline')).toHaveTextContent('10 juli 2027');
    expect(screen.getByTestId('payment-deadline')).toHaveTextContent('00:30');
  });
});
