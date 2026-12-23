import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import VerifyPage from './+page.svelte';

vi.mock('svelte-i18n', () => ({
  t: {
    subscribe: (callback: (v: (key: string) => string) => void) => {
      callback((key: string) => key);
      return () => {};
    }
  }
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
});
