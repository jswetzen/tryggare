/**
 * Keeps bots off the public forms: see backend/accounts/proof_of_work.py.
 */
import { sha256 } from '@noble/hashes/sha2.js';
import { bytesToHex, utf8ToBytes } from '@noble/hashes/utils.js';
import { apiClient } from './client';

export interface Challenge {
  prefix: string;
  digest: string;
  max: number;
  token: string;
}

const TRIES_PER_TURN = 2000;

// Not crypto.subtle: it is missing when the site is served over plain http, as
// on a local network.
export async function solve({ prefix, digest, max }: Challenge): Promise<number> {
  for (let number = 0; number <= max; number++) {
    if (bytesToHex(sha256(utf8ToBytes(`${prefix}${number}`))) === digest) return number;
    // Lets the page draw its spinner and stay responsive.
    if (number % TRIES_PER_TURN === 0) await new Promise((resolve) => setTimeout(resolve));
  }
  throw new Error('Proof of work has no solution');
}

export async function postWithProofOfWork<T>(endpoint: string, data: unknown): Promise<T> {
  const challenge = await apiClient.get<Challenge>('/proof-of-work/');
  const number = await solve(challenge);
  return apiClient.post<T>(endpoint, data, { 'X-Proof-Of-Work': `${challenge.token}:${number}` });
}
