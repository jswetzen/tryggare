import { describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import { createRawSnippet } from 'svelte';
import RegisterLayout from './+layout.svelte';

vi.mock('svelte-i18n', async () => {
  const { readable, writable } = await import('svelte/store');
  return { t: readable((key: string) => key), locale: writable('sv') };
});

const children = createRawSnippet(() => ({ render: () => '<p>form</p>' }));

describe('Register layout', () => {
  it('offers a language switch to visitors', () => {
    render(RegisterLayout, { data: { user: null }, children });
    expect(screen.getByTestId('language-toggle')).toBeInTheDocument();
  });

  it('leaves it to the top navigation for signed-in staff', () => {
    render(RegisterLayout, { data: { user: { username: 'maria' } }, children });
    expect(screen.queryByTestId('language-toggle')).not.toBeInTheDocument();
    expect(screen.getByText('form')).toBeInTheDocument();
  });
});
