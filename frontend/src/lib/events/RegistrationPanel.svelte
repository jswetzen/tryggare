<script lang="ts">
  /**
   * Opening and closing registration. The assistant never does this, whatever
   * it is asked, so this panel is the one way in the app for an event to go live.
   */
  import { locale, t } from 'svelte-i18n';
  import type { ApiError } from '$lib/api/client';
  import { Alert, Badge, Button, Card, Input } from '$lib/components/ui';
  import { STATUS_COLOR, formatMoment, wallClock, workspaceApi } from './workspace';
  import type { EventOverview, RegistrationWindow } from './workspace';

  let {
    event,
    canChange,
    onchanged
  }: { event: EventOverview; canChange: boolean; onchanged: () => Promise<void> } = $props();

  let mode = $state<'view' | 'times' | 'confirmOpen'>('view');
  let opens = $state('');
  let closes = $state('');
  let busy = $state(false);
  let error = $state('');

  const status = $derived(event.registration_window_status);
  // The check covers the draft while there is one; opening is about what is saved.
  const problems = $derived(event.draft ? 0 : event.setup.check.errors.length);

  function editTimes() {
    opens = wallClock(event.registration_opens_at);
    closes = wallClock(event.registration_closes_at);
    error = '';
    mode = 'times';
  }

  async function run(change: () => Promise<RegistrationWindow>) {
    busy = true;
    error = '';
    try {
      await change();
      await onchanged();
      mode = 'view';
    } catch (err) {
      error = (err as ApiError).message;
    } finally {
      busy = false;
    }
  }
</script>

<Card>
  <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
    <h2 class="text-lg font-semibold text-neutral-900">{$t('events.registration.title')}</h2>
    {#key status}
      <Badge variant="soft" color={STATUS_COLOR[status]}>{$t(`events.status.${status}`)}</Badge>
    {/key}
  </div>

  <p class="text-neutral-700">{$t('events.registration.count', { values: { count: event.registrations } })}</p>
  {#if event.registration_opens_at}
    <p class="text-sm text-neutral-600">
      {$t(`events.registration.${status === 'not_open_yet' ? 'opensAt' : 'openedAt'}`, { values: { time: formatMoment(event.registration_opens_at, $locale) } })}
    </p>
  {/if}
  {#if event.registration_closes_at}
    <p class="text-sm text-neutral-600">
      {$t(`events.registration.${status === 'closed' ? 'closedAt' : 'closesAt'}`, { values: { time: formatMoment(event.registration_closes_at, $locale) } })}
    </p>
  {/if}

  {#if error}
    <div class="mt-3"><Alert type="error">{error}</Alert></div>
  {/if}

  {#if mode === 'times'}
    <form
      class="mt-4 space-y-4"
      aria-label={$t('events.registration.times')}
      onsubmit={(submit) => {
        submit.preventDefault();
        void run(() => workspaceApi.setWindow(event.id, opens, closes));
      }}
    >
      <div class="grid sm:grid-cols-2 gap-4">
        <Input id="opens-at" type="datetime-local" label={$t('events.registration.opens')} bind:value={opens} />
        <Input id="closes-at" type="datetime-local" label={$t('events.registration.closes')} bind:value={closes} />
      </div>
      <p class="text-sm text-neutral-600">{$t('events.registration.timesHint')}</p>
      <div class="flex flex-wrap gap-2">
        <Button type="submit" loading={busy} disabled={busy}>{$t('events.registration.save')}</Button>
        <Button variant="ghost" onclick={() => (mode = 'view')}>{$t('events.cancel')}</Button>
      </div>
    </form>
  {:else if mode === 'confirmOpen'}
    <div class="mt-4">
      <Alert type={problems || event.draft ? 'warning' : 'info'}>
        <p>{$t('events.registration.confirmOpen')}</p>
        {#if event.draft}
          <p class="mt-1 font-semibold">{$t('events.registration.confirmDraft')}</p>
        {/if}
        {#if problems}
          <p class="mt-1 font-semibold">{$t('events.registration.confirmProblems', { values: { count: problems } })}</p>
        {/if}
        <div class="mt-3 flex flex-wrap gap-2">
          <Button
            loading={busy}
            disabled={busy}
            onclick={() => run(() => workspaceApi.switchRegistration(event.id, 'open'))}
          >
            {$t('events.registration.confirmYes')}
          </Button>
          <Button variant="ghost" onclick={() => (mode = 'view')}>{$t('events.cancel')}</Button>
        </div>
      </Alert>
    </div>
  {:else}
    <div class="mt-4 flex flex-wrap gap-2">
      {#if canChange}
        {#if status === 'open'}
          <Button
            variant="secondary"
            loading={busy}
            disabled={busy}
            onclick={() => run(() => workspaceApi.switchRegistration(event.id, 'close'))}
          >
            {$t('events.registration.closeNow')}
          </Button>
        {:else}
          <Button onclick={() => (mode = 'confirmOpen')}>{$t('events.registration.openNow')}</Button>
        {/if}
        <Button variant="ghost" onclick={editTimes}>{$t('events.registration.times')}</Button>
      {/if}
      {#if status === 'open'}
        <Button variant="ghost" newTab href="/register/{event.id}">{$t('events.registration.openPage')}</Button>
      {/if}
    </div>
  {/if}
</Card>
