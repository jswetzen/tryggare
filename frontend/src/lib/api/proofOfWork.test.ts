import { createHash } from 'node:crypto';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiClient } from './client';
import { registrationApi } from './registrationService';
import type { RegistrationSubmitPayload } from './types';

const challenge = (number: number) => ({
  prefix: 'abc',
  digest: createHash('sha256').update(`abc${number}`).digest('hex'),
  max: 5000,
  token: 'a:signed:token'
});

describe('submitting a registration', () => {
  beforeEach(() => vi.restoreAllMocks());

  it.each([0, 4321, 5000])('sends the number the server hid (%i)', async (number) => {
    vi.spyOn(apiClient, 'get').mockResolvedValue(challenge(number));
    const post = vi.spyOn(apiClient, 'post').mockResolvedValue({});
    const payload = { contact_email: 'a@example.com' } as RegistrationSubmitPayload;
    await registrationApi.submit(payload);
    expect(post).toHaveBeenCalledWith('/registrations/', payload, {
      'X-Proof-Of-Work': `a:signed:token:${number}`
    });
  });

  it('sends nothing when the challenge cannot be fetched', async () => {
    vi.spyOn(apiClient, 'get').mockRejectedValue({ message: 'Network error', status: 0 });
    const post = vi.spyOn(apiClient, 'post');
    await expect(registrationApi.submit({} as RegistrationSubmitPayload)).rejects.toMatchObject({ status: 0 });
    expect(post).not.toHaveBeenCalled();
  });
});
