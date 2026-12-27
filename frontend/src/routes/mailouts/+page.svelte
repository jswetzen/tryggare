<script lang="ts">
  /** An event's mailouts: drafts to finish, and what has been sent. */
  import { onMount } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { replaceState } from '$app/navigation';
  import { page } from '$app/stores';
  import { eventApi } from '$lib/api/services';
  import type { Event as AppEvent } from '$lib/api/types';
  import { PERMISSION, hasPermission } from '$lib/auth/permissions';
  import { Alert, Button, EmptyState, PageHeader, Select } from '$lib/components/ui';
  import SignupPageLink from '$lib/mailouts/SignupPageLink.svelte';
  import { formatDay, mailoutApi, titleOf, type Mailout } from '$lib/mailouts/mailouts';
  import { fillInWords } from '$lib/mailouts/words';
  import { defaultEvent } from '$lib/roster/roster';

  let { data } = $props();
  const canAdd = $derived(hasPermission(data.user, PERMISSION.addMailout));

  let events = $state<AppEvent[]>([]);
  let eventId = $state('');
  let mailouts = $state<Mailout[]>([]);
  let loading = $state(true);
  let failed = $state(false);
  let deleteFailed = $state(false);
  // Only the newest answer counts when someone switches event quickly.
  let requestNumber = 0;

  const drafts = $derived(mailouts.filter((mailout) => mailout.status === 'draft'));
  const sent = $derived(
    mailouts
      .filter((mailout) => mailout.status !== 'draft')
      .sort((a, b) => (b.queued_at ?? '').localeCompare(a.queued_at ?? ''))
  );

  onMount(start);

  async function start() {
    loading = true;
    failed = false;
    try {
      events = await eventApi.list();
    } catch {
      failed = true;
      loading = false;
      return;
    }
    const asked = events.find((event) => event.id === $page.url.searchParams.get('event'));
    eventId = (asked ?? defaultEvent(events, new Date().toLocaleDateString('sv-SE')))?.id ?? '';
    await load();
  }

  async function load() {
    if (!eventId) {
      loading = false;
      return;
    }
    const request = ++requestNumber;
    loading = true;
    failed = deleteFailed = false;
    try {
      const list = await mailoutApi.list(eventId);
      if (request === requestNumber) mailouts = list;
    } catch {
      if (request === requestNumber) failed = true;
    } finally {
      if (request === requestNumber) loading = false;
    }
  }

  function onEventChange() {
    mailouts = [];
    const url = new URL($page.url);
    url.searchParams.set('event', eventId);
    replaceState(url, {});
    void load();
  }

  async function removeDraft(draft: Mailout) {
    deleteFailed = false;
    try {
      await mailoutApi.remove(draft.id);
      mailouts = mailouts.filter((mailout) => mailout.id !== draft.id);
    } catch {
      deleteFailed = true;
    }
  }

  const nameOf = (mailout: Mailout) => titleOf(mailout, $fillInWords) || $t('mailouts.noSubject');

  function status(mailout: Mailout) {
    const day = mailout.queued_at ? formatDay(mailout.queued_at, $locale, true) : '';
    const count = $t('mailouts.sentCount', { values: { count: mailout.results.sent ?? 0 } });
    const captured = mailout.results.captured
      ? `, ${$t('mailouts.capturedCount', { values: { count: mailout.results.captured } })}`
      : '';
    if (mailout.status === 'sending') return `${day}, ${$t('mailouts.sendingNow')}`;
    return `${day}, ${count}${captured}${mailout.status === 'stopped' ? `, ${$t('mailouts.stopped')}` : ''}`;
  }
</script>

<svelte:head>
  <title>{$t('mailouts.pageTitle')} - Tryggare</title>
</svelte:head>

<div class="max-w-3xl mx-auto">
  <PageHeader title={$t('mailouts.title')} />

  {#if events.length > 0}
    <div class="mb-4">
      <Select
        id="mailouts-event"
        label={$t('mailouts.event')}
        bind:value={eventId}
        options={events.map((event) => ({ value: event.id, label: event.name }))}
        onchange={onEventChange}
      />
    </div>
    {#if canAdd}
      <div class="mb-6"><Button fullWidth class="min-h-12" href="/mailouts/new?event={eventId}">{$t('mailouts.new')}</Button></div>
    {/if}
  {/if}

  {#if failed}
    <Alert type="error">
      <p class="mb-2">{$t('mailouts.loadError')}</p>
      <Button size="sm" variant="secondary" onclick={() => (events.length ? load() : start())}>{$t('mailouts.retry')}</Button>
    </Alert>
  {:else if loading}
    <p class="text-neutral-600">{$t('mailouts.loading')}</p>
  {:else if events.length === 0}
    <EmptyState title={$t('mailouts.noEvents')} />
  {:else if mailouts.length === 0}
    <EmptyState title={$t('mailouts.none')} description={$t('mailouts.noneHint')} />
  {/if}

  {#if drafts.length > 0}
    <section class="mb-6">
      <h2 class="text-lg font-semibold text-neutral-700 mb-3">{$t('mailouts.drafts')}</h2>
      {#if deleteFailed}<div class="mb-3"><Alert type="error">{$t('mailouts.deleteError')}</Alert></div>{/if}
      <ul class="space-y-3">
        {#each drafts as draft (draft.id)}
          <li class="p-4 rounded-card border border-neutral-300 bg-white break-words">
            <p class="font-semibold text-neutral-900">{nameOf(draft)}</p>
            <p class="text-neutral-700">{draft.sentence ?? $t('mailouts.who.needsAttention')}</p>
            {#if canAdd}
              <div class="mt-2 flex flex-wrap items-center gap-2">
                <Button href="/mailouts/new?draft={draft.id}" class="min-h-11">{$t('mailouts.continueDraft')}</Button>
                <button
                  type="button"
                  onclick={() => removeDraft(draft)}
                  aria-label={$t('mailouts.deleteDraftLabel', { values: { name: nameOf(draft) } })}
                  class="min-h-11 px-3 rounded-button font-semibold text-neutral-700 hover:bg-neutral-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
                >
                  {$t('mailouts.deleteDraft')}
                </button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if sent.length > 0}
    <section>
      <h2 class="text-lg font-semibold text-neutral-700 mb-3">{$t('mailouts.sentList')}</h2>
      <ul class="space-y-3">
        {#each sent as mailout (mailout.id)}
          <li>
            <a
              href="/mailouts/{mailout.id}"
              class="block p-4 rounded-card border border-neutral-300 bg-white break-words hover:border-primary-500 transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <span class="block font-semibold text-neutral-900">{nameOf(mailout)}</span>
              <span class="block text-neutral-700">{mailout.sentence ?? $t('mailouts.brokenFilter')}</span>
              <span class="block mt-1 text-sm text-neutral-600">{status(mailout)}</span>
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  <SignupPageLink />
</div>
