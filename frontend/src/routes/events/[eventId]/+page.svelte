<script lang="ts">
  import { tick, untrack } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { goto } from '$app/navigation';
  import { page } from '$app/stores';
  import type { ApiError } from '$lib/api/client';
  import { adminUrl } from '$lib/api/adminUrl';
  import { PERMISSION, hasPermission } from '$lib/auth/permissions';
  import { Alert, Button, Card, Input, PageHeader } from '$lib/components/ui';
  import { mountChat, type Chat } from '$lib/assistant/mountChat';
  import EventTabs from '$lib/events/EventTabs.svelte';
  import RegistrationPanel from '$lib/events/RegistrationPanel.svelte';
  import SetupRows from '$lib/events/SetupRows.svelte';
  import { formatDates, formatMoment, hasSetup, setupWarnings, workspaceApi } from '$lib/events/workspace';
  import type { EventOverview, SetupIssue, SetupKind } from '$lib/events/workspace';
  import { formatKronor } from '$lib/roster/roster';

  let { data } = $props();
  const eventId = $derived($page.params.eventId ?? '');
  const isStaff = $derived(Boolean(data.user?.is_staff));
  const canChange = $derived(hasPermission(data.user, PERMISSION.changeEvent));
  const canCopy = $derived(hasPermission(data.user, PERMISSION.addEvent));

  let event = $state<EventOverview | null>(null);
  let failure = $state<'notFound' | 'loadError' | null>(null);

  let copying = $state(false);
  let copyBusy = $state(false);
  let copyError = $state('');
  let copyName = $state('');
  let copyStart = $state('');

  let chat = $state<Chat | null>(null);
  let host = $state<{ ask: (text?: string) => Promise<void> } | null>(null);
  // The newest request wins: a draft can arrive while an older answer is on its way.
  let requestNumber = 0;

  // Copying leads from one event's page to another's without a remount.
  $effect(() => {
    void eventId;
    untrack(() => {
      event = null;
      copying = false;
      void load().then(showLinkedSection);
    });
  });

  async function load() {
    const request = ++requestNumber;
    failure = null;
    try {
      const loaded = await workspaceApi.overview(eventId);
      if (request === requestNumber) event = loaded;
    } catch (err) {
      if (request === requestNumber) failure = (err as ApiError).status === 404 ? 'notFound' : 'loadError';
    }
  }

  // The section a link names does not exist until the event has loaded.
  async function showLinkedSection() {
    await tick();
    if ($page.url.hash) document.getElementById($page.url.hash.slice(1))?.scrollIntoView();
  }

  // The same chat as on the registration page, over this page. It leaves when
  // registration opens, since the assistant may not change an open event.
  const chatFor = $derived(event?.assistant.status === 'ready' ? event.id : null);
  $effect(() => {
    if (!chatFor) return;
    return mountChat(chatFor, { onready: (ready) => (chat = ready), ondraft: () => void load() });
  });

  function askToFix(list: SetupIssue[]) {
    const lines = list.map((issue) => `- ${issue.row ? `${issue.row}: ` : ''}${issue.message}`);
    void host?.ask([$t('events.assistant.fixPrompt'), ...lines].join('\n'));
  }

  function assistantNote({ assistant }: EventOverview) {
    if (assistant.status !== 'blocked') return assistant.status;
    return assistant.blockers.includes('event_not_empty') ? 'bookedBlocks' : 'openBlocks';
  }

  const removed = (kind: SetupKind) =>
    (event?.draft?.removed ?? []).filter((row) => row.kind === kind).map((row) => row.name);

  function startCopy() {
    copyName = event?.name ?? '';
    copyStart = '';
    copyError = '';
    copying = true;
  }

  async function copy(submit: SubmitEvent) {
    submit.preventDefault();
    copyBusy = true;
    copyError = '';
    try {
      const created = await workspaceApi.copy(eventId, copyName, copyStart);
      await goto(`/events/${created.id}`);
    } catch (err) {
      copyError = (err as ApiError).message;
    } finally {
      copyBusy = false;
    }
  }

  const editUrl = (model: string) =>
    isStaff ? adminUrl(`/admin/events/${model}/?event__id__exact=${eventId}`) : null;

  const warnings = $derived(event ? setupWarnings(event) : []);
</script>

{#snippet issues(list: SetupIssue[])}
  <ul class="list-disc pl-5 space-y-1">
    {#each list as issue}
      <li>{#if issue.row}<strong>{issue.row}:</strong>{/if} {issue.message}</li>
    {/each}
  </ul>
  {#if host}
    <Button variant="link" size="sm" class="!px-0 mt-1" onclick={() => askToFix(list)}>
      {$t('events.assistant.fix')}
    </Button>
  {/if}
{/snippet}

<svelte:head>
  <title>{event ? `${event.name} - Tryggare` : $t('events.pageTitle')}</title>
</svelte:head>

<!-- Bottom room so that the round chat button never covers the last links. -->
<div class="max-w-4xl mx-auto" class:pb-20={chat !== null}>
  <a href="/events" class="inline-block mb-3 text-sm font-semibold text-primary-600 hover:underline">
    {$t('events.back')}
  </a>

  {#if failure}
    <Alert type="error">
      <p>{$t(`events.${failure}`)}</p>
      {#if failure === 'loadError'}
        <Button class="mt-2" size="sm" variant="secondary" onclick={() => load()}>{$t('events.retry')}</Button>
      {/if}
    </Alert>
  {:else if !event}
    <p class="text-neutral-600">{$t('events.loading')}</p>
  {:else}
    <PageHeader title={event.name} class="!mb-1" />
    <p class="mb-4 text-neutral-600">{formatDates(event, $locale)}</p>
    <div class="mb-4"><EventTabs eventId={event.id} current="overview" /></div>

    <!-- Until something is saved to register for, the setup is the next thing to do. -->
    <div class="flex flex-col gap-4">
      <div id="registration" class="scroll-mt-4" class:order-1={event.draft || !hasSetup(event)}>
        <RegistrationPanel {event} {canChange} onchanged={() => load()} />
      </div>

      <Card>
        <h2 class="text-lg font-semibold text-neutral-900 mb-2">{$t('events.setup.title')}</h2>
        <div class="space-y-3">
          {#if event.draft}
            <Alert
              type="info"
              title={event.draft.usable ? $t('events.draft.title') : undefined}
            >
              {#if !event.draft.usable}
                <p>{$t('events.draft.unusable')}</p>
              {:else if event.draft.stale}
                <p>{$t('events.draft.stale')}</p>
              {/if}
              <Button class="mt-2" size="sm" disabled={!host} onclick={() => host?.ask()}>
                {$t(event.draft.usable ? 'events.draft.review' : 'events.draft.reviewUnusable')}
              </Button>
            </Alert>
          {:else if event.assistant.status === 'ready'}
            {#if !hasSetup(event)}
              <p class="text-neutral-700">{$t('events.assistant.start')}</p>
            {/if}
            <Button disabled={!host} onclick={() => host?.ask()}>
              {$t(hasSetup(event) ? 'events.assistant.changeButton' : 'events.assistant.startButton')}
            </Button>
          {:else}
            <p class="text-sm text-neutral-600">
              {$t(`events.assistant.${assistantNote(event)}`)}
              {#if assistantNote(event) !== 'openBlocks'}
                {$t(isStaff ? 'events.assistant.useAdmin' : 'events.assistant.askAdmin')}
              {/if}
            </p>
          {/if}

          {#if event.setup.check.errors.length > 0}
            <Alert type="error" title={$t('events.setup.errors')}>{@render issues(event.setup.check.errors)}</Alert>
          {/if}
          {#if warnings.length > 0}
            <Alert type="warning" title={$t('events.setup.warnings')}>{@render issues(warnings)}</Alert>
          {/if}
          {#if hasSetup(event) && event.setup.check.errors.length + warnings.length === 0}
            <p class="text-success-700 font-semibold">✓ {$t('events.setup.ok')}</p>
          {/if}
        </div>

        <div class="divide-y divide-neutral-200">
          <SetupRows
            title={$t('nav.item.ticketTypes')}
            editUrl={editUrl('tickettype')}
            removed={removed('ticket_types')}
            rows={event.setup.ticket_types.map((type) => ({
              id: type.id,
              name: type.name,
              detail:
                formatKronor(type.price) +
                (type.capacity === null
                  ? ''
                  : `, ${$t('events.setup.capacity', { values: { count: type.capacity } })}`) +
                (type.is_hidden ? `, ${$t('events.setup.hidden')}` : ''),
              inactive: !type.is_active,
              change: type.change
            }))}
          />
          <SetupRows
            title={$t('nav.item.sessions')}
            editUrl={editUrl('session')}
            removed={removed('sessions')}
            rows={event.setup.sessions.map((session) => ({
              id: session.id,
              name: session.name,
              detail: formatMoment(session.start_time, $locale),
              change: session.change
            }))}
          />
          <SetupRows
            title={$t('nav.item.extras')}
            editUrl={editUrl('extra')}
            removed={removed('extras')}
            rows={event.setup.extras.map((extra) => ({
              id: extra.id,
              name: extra.name,
              detail: formatKronor(extra.price),
              inactive: !extra.is_active,
              change: extra.change
            }))}
          />
          <SetupRows
            title={$t('nav.item.promoCodes')}
            editUrl={editUrl('promocode')}
            removed={removed('promo_codes')}
            rows={event.setup.promo_codes.map((promo) => ({
              id: promo.id,
              name: promo.code,
              detail:
                promo.max_uses === null
                  ? $t('events.setup.used', { values: { count: promo.uses_count } })
                  : $t('events.setup.usedOf', { values: { count: promo.uses_count, max: promo.max_uses } }),
              inactive: !promo.is_active,
              change: promo.change
            }))}
          />
        </div>
      </Card>

      <div class="flex flex-wrap gap-2 order-2">
        {#if hasPermission(data.user, PERMISSION.viewRoster)}
          <Button variant="ghost" href="/roster?event={event.id}">{$t('nav.item.roster')}</Button>
        {/if}
        {#if hasPermission(data.user, PERMISSION.viewMailouts)}
          <Button variant="ghost" href="/mailouts?event={event.id}">{$t('nav.item.mailouts')}</Button>
        {/if}
        {#if canCopy && !copying}
          <Button variant="ghost" onclick={startCopy}>{$t('events.copy.button')}</Button>
        {/if}
        {#if isStaff && canChange}
          <Button variant="ghost" href={adminUrl(`/admin/events/event/${event.id}/change/`)}>
            {$t('events.moreSettings')}
          </Button>
        {/if}
      </div>

      {#if copying}
        <Card class="order-2">
          <form onsubmit={copy} class="space-y-4" aria-label={$t('events.copy.button')}>
            <p class="text-neutral-700">{$t('events.copy.hint')}</p>
            <div class="grid sm:grid-cols-2 gap-4">
              <Input id="copy-name" label={$t('events.copy.name')} bind:value={copyName} required />
              <Input id="copy-start" type="date" label={$t('events.startDate')} bind:value={copyStart} required />
            </div>
            {#if copyError}<Alert type="error">{copyError}</Alert>{/if}
            <div class="flex flex-wrap gap-2">
              <Button type="submit" loading={copyBusy} disabled={copyBusy}>{$t('events.copy.submit')}</Button>
              <Button variant="ghost" onclick={() => (copying = false)}>{$t('events.cancel')}</Button>
            </div>
          </form>
        </Card>
      {/if}
    </div>
  {/if}
</div>

{#if chat && event}
  <chat.Host
    bind:this={host}
    eventId={event.id}
    store={chat.store}
    view="overview"
    previewStale={event.draft?.stale ?? false}
    previewDraftUnusable={event.draft?.usable === false}
    reload={load}
  />
{/if}
