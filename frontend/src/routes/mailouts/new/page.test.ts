/** Who gets the mail must be what was approved, and nothing written may get lost. */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import userEvent from '@testing-library/user-event';
import { addMessages, init, locale } from 'svelte-i18n';
import en from '$lib/i18n/locales/en.json';
import sv from '$lib/i18n/locales/sv.json';

const nav = vi.hoisted(() => ({ goto: vi.fn(), replaceState: vi.fn(), leaving: (_: unknown) => {}, search: '' }));
vi.mock('$app/navigation', () => ({
  goto: nav.goto,
  replaceState: nav.replaceState,
  beforeNavigate: (callback: (navigation: unknown) => void) => (nav.leaving = callback)
}));
vi.mock('$app/stores', () => ({
  page: {
    subscribe: (run: (value: unknown) => void) => {
      run({ url: new URL(`http://x/mailouts/new${nav.search}`), params: {} });
      return () => {};
    }
  }
}));

import NewMailout from './+page.svelte';
import { eventApi } from '$lib/api/services';
import { mailoutApi, type Audience, type AudienceSetup, type Mailout, type Preview } from '$lib/mailouts/mailouts';

addMessages('sv', sv);
addMessages('en', en);
void init({ fallbackLocale: 'en', initialLocale: 'sv' });

const setup = (over: Partial<AudienceSetup> = {}): AudienceSetup => ({
  fields: [
    { key: 'session', label: 'Session', choices: [{ value: 's1', label: 'Fredag' }] },
    {
      key: 'payment',
      label: 'Betalning',
      choices: [
        { value: 'unpaid', label: 'Inte betalat hela' },
        { value: 'paid', label: 'Betalat hela' }
      ]
    }
  ],
  presets: [
    { key: 'everyone', name: 'Alla på evenemanget', criteria: {}, people: 3 },
    { key: 'unpaid', name: 'Inte betalat hela', criteria: { payment: ['unpaid'] }, people: 1 }
  ],
  saved: [],
  recent: [],
  blocked: null,
  information_closed: false,
  ...over
});
const berg = { name: 'Eva', family: 'Berg', email: 'eva@example.com', people: ['Ida Berg'] };
const audience = (over: Partial<Audience> = {}): Audience => ({
  sentence: 'Alla på Lägret',
  people: 1,
  addresses: 1,
  reachable: [berg],
  unreachable: [],
  token: 'approved',
  ...over
});
const preview = (over: Partial<Preview> = {}): Preview => ({
  ...audience(),
  example: { to: berg.email, subject: 'Snart', body: 'Hej Eva!' },
  blocked: null,
  hours: 0,
  ...over
});
const mailout = (over: Partial<Mailout> = {}): Mailout => ({
  id: 'm1',
  event: 'e1',
  event_name: 'Lägret',
  kind: 'information',
  criteria: {},
  sentence: 'Alla på Lägret',
  subject: '',
  body: '',
  status: 'draft',
  results: {},
  blocked: null,
  can_retry: 0,
  created_at: '2027-01-01T10:00:00Z',
  queued_at: null,
  finished_at: null,
  ...over
});

const user = userEvent.setup();
const api = {} as Record<keyof typeof mailoutApi, ReturnType<typeof vi.fn>>;

beforeEach(() => {
  void locale.set('sv');
  nav.search = '?event=e1';
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  for (const name of Object.keys(mailoutApi) as (keyof typeof mailoutApi)[])
    api[name] = vi.spyOn(mailoutApi, name).mockRejectedValue({ status: 500 } as never) as never;
  api.setup.mockResolvedValue(setup());
  api.audience.mockResolvedValue(audience());
  api.create.mockResolvedValue(mailout());
  api.update.mockResolvedValue(mailout());
  api.preview.mockResolvedValue(preview());
  vi.spyOn(eventApi, 'list').mockResolvedValue([
    { id: 'e1', name: 'Lägret', start_date: '2027-02-22', end_date: '2027-02-24' }
  ]);
});

const show = () =>
  render(NewMailout, {
    data: { user: { permissions: ['mailouts.add_savedfilter'], is_staff: false } }
  } as never);

async function toStep3(confirmed = true) {
  show();
  await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
  await user.type(screen.getByLabelText('Ämne'), 'Snart');
  await user.type(screen.getByLabelText('Text'), 'Hej');
  await user.click(screen.getByRole('button', { name: 'Fortsätt till kontroll' }));
  const confirm = await screen.findByRole('checkbox', { name: /praktisk information om Lägret/ }).catch(() => null);
  if (confirm && confirmed) await user.click(confirm);
  return screen.findByRole('button', { name: 'Skicka till 1 mailadress' });
}

describe('who', () => {
  it('counts the newest choice even when an older answer comes last', async () => {
    show();
    await screen.findByRole('button', { name: 'Fortsätt med 1 person' });
    let answerOld = (_: Audience) => {};
    api.audience.mockReturnValueOnce(new Promise<Audience>((resolve) => (answerOld = resolve)));
    api.audience.mockResolvedValueOnce(audience({ people: 7 }));
    await user.click(screen.getByRole('radio', { name: /Inte betalat hela/ }));
    await user.click(screen.getByRole('checkbox', { name: 'Fredag' }));
    await screen.findByRole('button', { name: 'Fortsätt med 7 personer' });
    answerOld(audience({ people: 99 }));
    await new Promise((resolve) => setTimeout(resolve));
    expect(screen.queryByText(/99/)).toBeNull();
    expect(api.audience).toHaveBeenLastCalledWith('e1', { payment: ['unpaid'], session: ['s1'] }, 'information');
  });

  it('does not go on when nobody can be reached', async () => {
    api.audience.mockResolvedValue(audience({ addresses: 0, reachable: [], unreachable: [{ ...berg, email: '' }] }));
    show();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Ingen av dem går att nå');
    expect(screen.queryByLabelText('Ämne')).toBeNull();
  });

  it('saves a filter under a suggested name, and then offers to change it', async () => {
    show();
    await user.click(await screen.findByRole('checkbox', { name: 'Fredag' }));
    await user.click(await screen.findByRole('button', { name: 'Spara filtret' }));
    expect(screen.getByLabelText('Namn på filtret')).toHaveValue('Fredag');
    const saved = { id: 'f1', name: 'Fredag', criteria: { session: ['s1'] }, sentence: 'x', people: 1 };
    api.saveFilter.mockResolvedValue(saved);
    api.setup.mockResolvedValue(setup({ saved: [saved] }));
    await user.click(screen.getByRole('button', { name: 'Spara' }));
    expect(api.saveFilter).toHaveBeenCalledWith('e1', 'Fredag', { session: ['s1'] });
    expect(await screen.findByRole('radio', { name: /^Fredag/ })).toBeChecked();
    expect(screen.getByRole('status')).toHaveTextContent('”Fredag” är sparat');

    await user.selectOptions(screen.getByLabelText('Lägg till filter'), 'payment');
    await user.click(screen.getByRole('checkbox', { name: 'Betalat hela' }));
    api.changeFilter.mockResolvedValue(saved);
    await user.click(await screen.findByRole('button', { name: 'Spara ändringen' }));
    expect(api.changeFilter).toHaveBeenCalledWith('f1', { criteria: { session: ['s1'], payment: ['paid'] } });
  });

  it('shows a saved filter that is broken, without letting anyone use it', async () => {
    api.setup.mockResolvedValue(
      setup({ saved: [{ id: 'f1', name: 'Gammal', criteria: { session: ['gone'] }, sentence: null }] })
    );
    show();
    expect(await screen.findByRole('radio', { name: /Gammal.*Behöver ses över/ })).toBeDisabled();
  });

  it('makes the person choose again when a copied filter is broken', async () => {
    nav.search = '?copy=m0';
    api.get.mockResolvedValue(mailout({ status: 'sent', criteria: { session: ['gone'] }, subject: 'S', body: 'B' }));
    show();
    expect(await screen.findByRole('alert')).toHaveTextContent('Välj på nytt');
    expect(api.audience).not.toHaveBeenCalled();
    await user.click(screen.getByRole('checkbox', { name: 'Fredag' }));
    expect(await screen.findByRole('button', { name: 'Fortsätt med 1 person' })).toBeEnabled();
    expect(api.audience).toHaveBeenCalledWith('e1', { session: ['s1'] }, 'information');
  });
});

describe('kind', () => {
  it('sends an invitation only to those who agreed, whatever was filtered before', async () => {
    show();
    await user.click(await screen.findByRole('radio', { name: /Inte betalat hela/ }));
    await user.click(screen.getByRole('radio', { name: /^Inbjudan/ }));
    expect(api.audience).toHaveBeenLastCalledWith('e1', { payment: ['unpaid'] }, 'invitation');
    expect(screen.queryByText('Börja från')).toBeNull();
    expect(screen.queryByRole('button', { name: 'Spara filtret' })).toBeNull();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
    expect(screen.getByText(/Går bara till dem som har sagt ja\./)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Ämne'), 'Välkommen');
    await user.type(screen.getByLabelText('Text'), 'Hej');
    await user.click(screen.getByRole('button', { name: 'Fortsätt till kontroll' }));
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ kind: 'invitation' }));
    // Nothing to confirm: the group itself is the safeguard.
    api.send.mockResolvedValue(mailout({ status: 'sending' }));
    await user.click(await screen.findByRole('button', { name: 'Skicka till 1 mailadress' }));
    expect(api.send).toHaveBeenCalled();
  });

  it('is only an invitation long after the event', async () => {
    api.setup.mockResolvedValue(setup({ information_closed: true }));
    api.audience.mockResolvedValue(audience({ people: 0, addresses: 0, reachable: [] }));
    show();
    expect(await screen.findByRole('radio', { name: /^Information.*mer än 30 dagar sedan/ })).toBeDisabled();
    expect(screen.getByRole('radio', { name: /^Inbjudan/ })).toBeChecked();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 0 personer' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Ingen har sagt ja till inbjudningar än');
  });

  it('has to be confirmed when it is event information', async () => {
    const send = await toStep3(false);
    await user.click(send);
    expect(api.send).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('Är det en inbjudan');
    expect(screen.getByRole('checkbox', { name: /praktisk information/ })).toHaveFocus();
  });
});

describe('what', () => {
  it('stores fill-ins in one form and refuses unknown ones', async () => {
    show();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
    await fireEvent.input(screen.getByLabelText('Ämne'), { target: { value: 'Till {evenemang}' } });
    await fireEvent.input(screen.getByLabelText('Text'), { target: { value: 'Hej {nman}' } });
    await user.click(screen.getByRole('button', { name: 'Fortsätt till kontroll' }));
    expect(screen.getByRole('alert')).toHaveTextContent('{nman} går inte att fylla i');
    await fireEvent.input(screen.getByLabelText('Text'), { target: { value: 'Hej ' } });
    await user.click(screen.getByRole('button', { name: 'Namn' }));
    expect(screen.getByLabelText('Text')).toHaveValue('Hej {namn}');
    await user.click(screen.getByRole('button', { name: 'Fortsätt till kontroll' }));
    expect(api.create).toHaveBeenCalledWith({ event: 'e1', kind: 'information', criteria: {}, subject: 'Till {event}', body: 'Hej {name}' });
  });
});

describe('send', () => {
  it('sends what was approved and goes to the result', async () => {
    const send = await toStep3();
    api.send.mockResolvedValue(mailout({ status: 'sending' }));
    await user.click(send);
    expect(api.send).toHaveBeenCalledWith('m1', 'approved');
    expect(nav.goto).toHaveBeenCalledWith('/mailouts/m1', { replaceState: true });
  });

  it('asks for another look when the audience has changed', async () => {
    const send = await toStep3();
    api.send.mockRejectedValueOnce({ status: 409, details: { code: 'audience_changed' } });
    api.preview.mockResolvedValue(preview({ addresses: 2, token: 'new' }));
    await user.click(send);
    expect(await screen.findByRole('alert')).toHaveTextContent('har ändrats');
    expect(nav.goto).not.toHaveBeenCalled();
    api.send.mockResolvedValue(mailout({ status: 'sending' }));
    await user.click(await screen.findByRole('button', { name: 'Skicka till 2 mailadresser' }));
    expect(api.send).toHaveBeenLastCalledWith('m1', 'new');
  });

  it('goes to the result when it turns out to be sent already', async () => {
    const send = await toStep3();
    api.send.mockRejectedValueOnce({ status: 409, details: { code: 'not_a_draft' } });
    await user.click(send);
    await waitFor(() => expect(nav.goto).toHaveBeenCalledWith('/mailouts/m1', { replaceState: true }));
  });

  it('cannot be pressed when the mail server does not allow it', async () => {
    api.preview.mockResolvedValue(preview({ blocked: 'bulk_not_allowed' }));
    expect(await toStep3()).toBeDisabled();
    expect(screen.getByText(/inte godkänd för utskick/)).toBeInTheDocument();
  });

  it('says how long a big mailout takes', async () => {
    api.preview.mockResolvedValue(preview({ hours: 8 }));
    expect(await toStep3()).toBeEnabled();
    expect(screen.getByText(/ungefär 8 timmar/)).toBeInTheDocument();
  });
});

describe('leaving', () => {
  const leave = () => {
    const cancel = vi.fn();
    nav.leaving({ cancel, type: 'link', to: { url: new URL('http://x/checkin') } });
    return cancel;
  };

  it('saves what is written on the way out', async () => {
    show();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
    expect(leave()).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText('Text'), 'Halvfärdigt');
    expect(leave()).toHaveBeenCalled();
    expect(api.create).toHaveBeenCalledWith(expect.objectContaining({ body: 'Halvfärdigt' }));
    await waitFor(() => expect(nav.goto).toHaveBeenCalledWith(new URL('http://x/checkin')));
  });

  it('says so once when saving fails, and lets the person leave after that', async () => {
    show();
    await user.click(await screen.findByRole('button', { name: 'Fortsätt med 1 person' }));
    await user.type(screen.getByLabelText('Text'), 'X');
    api.create.mockRejectedValue({ status: 500 });
    leave();
    expect(await screen.findByRole('alert')).toHaveTextContent('Det gick inte att spara utkastet');
    expect(leave()).not.toHaveBeenCalled();
  });
});

it('works in English too', async () => {
  void locale.set('en');
  show();
  await user.click(await screen.findByRole('button', { name: 'Continue with 1 person' }));
  await fireEvent.input(screen.getByLabelText('Text'), { target: { value: 'Hi {name}' } });
  await user.type(screen.getByLabelText('Subject'), 'Soon');
  await user.click(screen.getByRole('button', { name: 'Continue to check' }));
  expect(await screen.findByRole('button', { name: 'Send to 1 address' })).toBeEnabled();
});
