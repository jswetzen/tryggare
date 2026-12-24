<script lang="ts">
  import { onMount } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { goto } from '$app/navigation';
  import type { ApiError } from '$lib/api/client';
  import { rememberChatOpen } from '$lib/assistant/helpers';
  import { PERMISSION, hasPermission } from '$lib/auth/permissions';
  import { Alert, Badge, Button, Card, EmptyState, Input, PageHeader } from '$lib/components/ui';
  import { STATUS_COLOR, formatDates, splitEvents, workspaceApi } from '$lib/events/workspace';
  import type { EventListItem } from '$lib/events/workspace';

  let { data } = $props();
  const canCreate = $derived(hasPermission(data.user, PERMISSION.addEvent));

  let events = $state<EventListItem[]>([]);
  let loading = $state(true);
  let failed = $state(false);

  let creating = $state(false);
  let saving = $state(false);
  let createError = $state('');
  let name = $state('');
  let startDate = $state('');
  let endDate = $state('');

  const today = new Date().toLocaleDateString('sv-SE');
  const split = $derived(splitEvents(events, today));
  const sections = $derived([
    { id: 'coming', items: split.coming },
    { id: 'past', items: split.past }
  ].filter((section) => section.items.length > 0));

  onMount(load);

  async function load() {
    loading = true;
    failed = false;
    try {
      events = await workspaceApi.list();
    } catch {
      failed = true;
    } finally {
      loading = false;
    }
  }

  async function create(submit: SubmitEvent) {
    submit.preventDefault();
    saving = true;
    createError = '';
    try {
      const event = await workspaceApi.create({ name, start_date: startDate, end_date: endDate || startDate });
      // Describing the event is the next step, so its page opens with the chat.
      rememberChatOpen(event.id, true);
      await goto(`/events/${event.id}`);
    } catch (err) {
      createError = (err as ApiError).message;
    } finally {
      saving = false;
    }
  }
</script>

<svelte:head>
  <title>{$t('events.pageTitle')}</title>
</svelte:head>

<div class="max-w-4xl mx-auto">
  <PageHeader title={$t('events.title')}>
    {#snippet actions()}
      {#if canCreate && !creating}
        <Button onclick={() => (creating = true)}>{$t('events.new')}</Button>
      {/if}
    {/snippet}
  </PageHeader>

  {#if creating}
    <Card class="mb-6">
      <form onsubmit={create} class="space-y-4" aria-label={$t('events.new')}>
        <Input id="event-name" label={$t('events.name')} bind:value={name} required />
        <div class="grid sm:grid-cols-2 gap-4">
          <Input id="event-start" type="date" label={$t('events.startDate')} bind:value={startDate} required />
          <Input
            id="event-end"
            type="date"
            label={$t('events.endDate')}
            bind:value={endDate}
            helperText={$t('events.endDateHint')}
          />
        </div>
        <p class="text-sm text-neutral-600">{$t('events.newHint')}</p>
        {#if createError}<Alert type="error">{createError}</Alert>{/if}
        <div class="flex flex-wrap gap-2">
          <Button type="submit" loading={saving} disabled={saving}>{$t('events.create')}</Button>
          <Button variant="ghost" onclick={() => (creating = false)}>{$t('events.cancel')}</Button>
        </div>
      </form>
    </Card>
  {/if}

  {#if failed}
    <Alert type="error">
      <p class="mb-2">{$t('events.loadError')}</p>
      <Button size="sm" variant="secondary" onclick={load}>{$t('events.retry')}</Button>
    </Alert>
  {:else if loading}
    <p class="text-neutral-600">{$t('events.loading')}</p>
  {:else if events.length === 0}
    <EmptyState title={$t('events.none')} />
  {/if}

  {#each sections as section (section.id)}
    <section class="mb-6">
      <h2 class="text-lg font-semibold text-neutral-700 mb-3">{$t(`events.${section.id}`)}</h2>
      <ul class="space-y-3">
        {#each section.items as event (event.id)}
          <li>
            <a
              href="/events/{event.id}"
              class="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 bg-white rounded-card border-2 border-neutral-300 p-4 hover:border-primary-500 transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <span class="min-w-0">
                <span class="block font-semibold text-neutral-900 break-words">{event.name}</span>
                <span class="block text-sm text-neutral-600">{formatDates(event, $locale)}</span>
              </span>
              {#key event.registration_window_status}
                <Badge variant="soft" color={STATUS_COLOR[event.registration_window_status]}>
                  {$t(`events.status.${event.registration_window_status}`)}
                </Badge>
              {/key}
            </a>
          </li>
        {/each}
      </ul>
    </section>
  {/each}
</div>
