<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { t } from 'svelte-i18n';
  import { page } from '$app/stores';
  import { replaceState } from '$app/navigation';
  import { eventApi } from '$lib/api/services';
  import type { Event as AppEvent } from '$lib/api/types';
  import { PERMISSION, canOpenRegistrationAdmin, hasPermission } from '$lib/auth/permissions';
  import { Alert, Button, EmptyState, PageHeader, Select, StickySearchBox } from '$lib/components/ui';
  import FamilyCard from '$lib/roster/FamilyCard.svelte';
  import { ROSTER_FILTERS, defaultEvent, fetchRoster, parseFilter } from '$lib/roster/roster';
  import type { RosterFamily, RosterFilter, RosterPage } from '$lib/roster/roster';

  const SEARCH_DELAY_MS = 250;

  let { data } = $props();

  const canOpenBooking = $derived(canOpenRegistrationAdmin(data.user));
  const canChangeTicket = $derived(
    Boolean(data.user?.is_staff) && hasPermission(data.user, PERMISSION.changeEventTicket)
  );

  let events = $state<AppEvent[]>([]);
  let eventId = $state('');
  let search = $state('');
  let show = $state<RosterFilter>('all');

  let families = $state<RosterFamily[]>([]);
  let latest = $state<RosterPage | null>(null);
  let pageNumber = 1;
  let loading = $state(true);
  let failed = $state(false);

  // Answers can arrive out of order while someone types; only the newest counts.
  let requestNumber = 0;
  let searchTimer: ReturnType<typeof setTimeout> | undefined;

  onMount(async () => {
    const params = $page.url.searchParams;
    show = parseFilter(params.get('show'));
    try {
      events = await eventApi.list();
    } catch {
      failed = true;
      loading = false;
      return;
    }
    const today = new Date().toLocaleDateString('sv-SE');
    const asked = events.find((event) => event.id === params.get('event'));
    eventId = (asked ?? defaultEvent(events, today))?.id ?? '';
    await load();
  });

  onDestroy(() => clearTimeout(searchTimer));

  async function load(nextPage = 1) {
    clearTimeout(searchTimer);
    if (!eventId) {
      loading = false;
      return;
    }
    const request = ++requestNumber;
    loading = true;
    failed = false;
    try {
      const result = await fetchRoster(eventId, { search, show, page: nextPage });
      if (request !== requestNumber) return;
      families = nextPage === 1 ? result.results : [...families, ...result.results];
      latest = result;
      pageNumber = nextPage;
    } catch {
      if (request === requestNumber) failed = true;
    } finally {
      if (request === requestNumber) loading = false;
    }
  }

  // The search text stays out of the address: it is usually a child's name, and
  // addresses end up in browser history and shared links.
  function applyChoice() {
    const url = new URL($page.url);
    url.searchParams.set('event', eventId);
    if (show === 'all') url.searchParams.delete('show');
    else url.searchParams.set('show', show);
    replaceState(url, {});
    void load();
  }

  function onEventChange() {
    families = [];
    latest = null;
    applyChoice();
  }

  function onSearch() {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => load(), SEARCH_DELAY_MS);
  }

  function choose(filter: RosterFilter) {
    show = filter;
    applyChoice();
  }
</script>

<svelte:head>
  <title>{$t('roster.pageTitle')}</title>
</svelte:head>

<div class="max-w-4xl mx-auto">
  <PageHeader title={$t('roster.title')} />

  {#if events.length > 0}
    <div class="mb-4">
      <Select
        id="roster-event"
        label={$t('roster.event')}
        bind:value={eventId}
        options={events.map((event) => ({ value: event.id, label: event.name }))}
        onchange={onEventChange}
      />
    </div>

    <StickySearchBox bind:value={search} placeholder={$t('roster.searchPlaceholder')} onInput={onSearch} />

    <div class="flex flex-wrap gap-2 pt-1 mb-4" role="group" aria-label={$t('roster.filterLabel')}>
      {#each ROSTER_FILTERS as filter}
        <button
          type="button"
          aria-pressed={show === filter}
          onclick={() => choose(filter)}
          class="px-3 py-2 rounded-button border text-sm font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500 {show ===
          filter
            ? 'bg-primary-600 border-primary-600 text-white'
            : 'bg-white border-neutral-300 text-neutral-700 hover:bg-neutral-100'}"
        >
          {$t(`roster.filter.${filter}`)}{latest ? ` (${latest.counts[filter]})` : ''}
        </button>
      {/each}
    </div>
  {/if}

  {#if failed}
    <div class="mb-4">
      <Alert type="error">
        <p class="mb-2">{$t('roster.loadError')}</p>
        <Button size="sm" variant="secondary" onclick={() => load()}>{$t('roster.retry')}</Button>
      </Alert>
    </div>
  {/if}

  <div class="space-y-3" aria-busy={loading}>
    {#each families as family (family.id)}
      <FamilyCard {family} {canOpenBooking} {canChangeTicket} />
    {/each}
  </div>

  {#if !failed && families.length === 0}
    {#if loading}
      <p class="text-neutral-600">{$t('roster.loading')}</p>
    {:else if events.length === 0}
      <EmptyState title={$t('roster.noEvents')} />
    {:else}
      <EmptyState title={$t('roster.empty')} description={search ? $t('roster.emptySearchHint') : undefined} />
    {/if}
  {/if}

  {#if latest?.has_more && !failed && families.length > 0}
    <div class="mt-4 text-center">
      <Button variant="secondary" {loading} onclick={() => load(pageNumber + 1)}>
        {$t('roster.showMore', { values: { shown: families.length, total: latest.count } })}
      </Button>
    </div>
  {/if}
</div>
