import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import RegistrationPanel from './RegistrationPanel.svelte';
import { workspaceApi, type EventOverview } from './workspace';

vi.mock('svelte-i18n', async () => {
  const { readable } = await import('svelte/store');
  return { t: readable((key: string) => key), locale: readable('sv') };
});

const text = (key: string) => `events.registration.${key}`;

function overview(overrides: Partial<EventOverview> = {}): EventOverview {
  return {
    id: 'e1',
    name: 'Camp',
    start_date: '2027-07-01',
    end_date: '2027-07-05',
    registration_window_status: 'not_configured',
    registration_opens_at: null,
    registration_closes_at: null,
    registrations: 0,
    setup: { sessions: [], ticket_types: [], extras: [], promo_codes: [], check: { errors: [], warnings: [] } },
    draft: null,
    assistant: { status: 'ready', blockers: [] },
    ...overrides
  };
}

function show(event: EventOverview, canChange = true) {
  const onchanged = vi.fn(async () => {});
  render(RegistrationPanel, { event, canChange, onchanged });
  return onchanged;
}

describe('RegistrationPanel', () => {
  const saved = {} as never;
  beforeEach(() => {
    vi.spyOn(workspaceApi, 'switchRegistration').mockResolvedValue(saved);
    vi.spyOn(workspaceApi, 'setWindow').mockResolvedValue(saved);
  });
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('asks before opening, and names the errors that remain', async () => {
    const error = { path: 'x', code: 'x', message: 'x' };
    const setup = { ...overview().setup, check: { errors: [error], warnings: [] } };
    const onchanged = show(overview({ setup }));
    await fireEvent.click(screen.getByText(text('openNow')));
    expect(workspaceApi.switchRegistration).not.toHaveBeenCalled();
    expect(screen.getByText(text('confirmProblems'))).toBeTruthy();
    await fireEvent.click(screen.getByText(text('confirmYes')));
    expect(workspaceApi.switchRegistration).toHaveBeenCalledWith('e1', 'open');
    await waitFor(() => expect(onchanged).toHaveBeenCalled());
  });

  it('says that an unsaved draft is left out', async () => {
    show(overview({ draft: { stale: false, usable: true, removed: [] } }));
    await fireEvent.click(screen.getByText(text('openNow')));
    expect(screen.getByText(text('confirmDraft'))).toBeTruthy();
  });

  it('sends the times as the Swedish clock shows them', async () => {
    show(overview({ registration_window_status: 'not_open_yet', registration_opens_at: '2027-01-10T09:00:00+01:00' }));
    await fireEvent.click(screen.getByText(text('times')));
    await fireEvent.click(screen.getByText(text('save')));
    expect(workspaceApi.setWindow).toHaveBeenCalledWith('e1', '2027-01-10T09:00', '');
  });

  it('shows the refusal and keeps the form open', async () => {
    vi.mocked(workspaceApi.setWindow).mockRejectedValue({ message: 'Fel ordning', status: 400 });
    show(overview());
    await fireEvent.click(screen.getByText(text('times')));
    await fireEvent.click(screen.getByText(text('save')));
    expect(await screen.findByText('Fel ordning')).toBeTruthy();
    expect(screen.getByText(text('save'))).toBeTruthy();
  });

  it('offers nothing to press to someone who may not change events', () => {
    show(overview(), false);
    expect(screen.queryByText(text('openNow'))).toBeNull();
    expect(screen.queryByText(text('times'))).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });
});
