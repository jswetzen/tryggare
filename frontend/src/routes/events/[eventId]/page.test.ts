/** The event page and the assistant's chat as one: drafts, fixes, and when the chat must go. */
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { readable } from 'svelte/store';
import type { EventOverview } from '$lib/events/workspace';

vi.mock('$app/stores', () => ({ page: readable({ params: { eventId: 'e1' }, url: new URL('http://x/events/e1') }) }));
vi.mock('$app/navigation', () => ({ goto: vi.fn() }));
vi.mock('svelte-i18n', async () => {
  const { readable } = await import('svelte/store');
  return { t: readable((key: string) => key), locale: readable('sv') };
});
const chat = vi.hoisted(() => ({ mount: vi.fn(), stop: vi.fn(), ondraft: () => {} }));
vi.mock('$lib/assistant/mountChat', () => ({ mountChat: chat.mount }));

import EventPage from './+page.svelte';
import FakeHost from './FakeHost.test.svelte';
import { workspaceApi } from '$lib/events/workspace';

const overview = (over: Partial<EventOverview> = {}): EventOverview => ({
  id: 'e1',
  name: 'Camp',
  start_date: '2027-07-01',
  end_date: '2027-07-05',
  registration_window_status: 'not_configured',
  registration_opens_at: null,
  registration_closes_at: null,
  registrations: 0,
  setup: {
    sessions: [],
    ticket_types: [{ id: 't1', name: 'Barn', price: '450.00', capacity: null, is_active: true, is_hidden: false }],
    extras: [],
    promo_codes: [],
    check: { errors: [], warnings: [] }
  },
  draft: null,
  assistant: { status: 'ready', blockers: [] },
  ...over
});

const coordinator = { is_staff: false, permissions: ['events.change_event', 'events.add_event'] };

function show(...answers: EventOverview[]) {
  const load = vi.spyOn(workspaceApi, 'overview');
  answers.forEach((answer) => load.mockResolvedValueOnce(answer));
  render(EventPage, { data: { user: coordinator } } as never);
  return load;
}

beforeEach(() => {
  vi.restoreAllMocks();
  chat.stop.mockClear();
  chat.mount.mockImplementation((_id: string, on: { onready: (c: unknown) => void; ondraft: () => void }) => {
    chat.ondraft = on.ondraft;
    on.onready({ Host: FakeHost, store: {} });
    return () => {
      chat.stop();
      on.onready(null);
    };
  });
});

describe('event page', () => {
  it('shows a new draft where it lands, as soon as the assistant has one', async () => {
    const drafted = overview({ draft: { stale: false, usable: true, removed: [{ kind: 'extras', name: 'Lunch' }] } });
    drafted.setup.ticket_types[0].change = 'changed';
    show(overview(), drafted);
    await screen.findByText('events.assistant.changeButton');
    chat.ondraft();
    expect(await screen.findByText('events.draft.title')).toBeTruthy();
    expect(screen.getByText('events.setup.change.changed')).toBeTruthy();
    expect(screen.getByText('Lunch')).toBeTruthy();
  });

  it('hands the setup errors to the chat as a message to send', async () => {
    const broken = overview();
    broken.setup.check.errors = [{ path: 'x', code: 'x', message: 'Pris saknas', row: 'Barn' }];
    show(broken);
    await fireEvent.click(await screen.findByText('events.assistant.fix'));
    expect(screen.getByTestId('asked').textContent).toBe('events.assistant.fixPrompt\n- Barn: Pris saknas');
  });

  it('takes the chat away when registration opens, and says how to get it back', async () => {
    const open = overview({
      registration_window_status: 'open',
      assistant: { status: 'blocked', blockers: ['registration_open_on_target'] }
    });
    show(overview(), open);
    vi.spyOn(workspaceApi, 'switchRegistration').mockResolvedValue({} as never);
    await fireEvent.click(await screen.findByText('events.registration.openNow'));
    await fireEvent.click(screen.getByText('events.registration.confirmYes'));
    expect(await screen.findByText(/openBlocks/)).toBeTruthy();
    await waitFor(() => expect(chat.stop).toHaveBeenCalled());
    expect(screen.queryByTestId('asked')).toBeNull();
  });

  it('sends a coordinator to an administrator once there are registrations', async () => {
    const blockers = ['registration_open_on_target', 'event_not_empty'];
    show(overview({ registrations: 3, assistant: { status: 'blocked', blockers } }));
    const note = await screen.findByText(/bookedBlocks/);
    expect(note.textContent).toContain('events.assistant.askAdmin');
    expect(chat.mount).not.toHaveBeenCalled();
  });
});
