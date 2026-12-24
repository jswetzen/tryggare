<script lang="ts">
  /**
   * The two views of one event: its overview and the registration page as
   * families will see it. Both show the assistant's draft while there is one.
   */
  import { t } from 'svelte-i18n';
  import { setupRedirectUrl } from '$lib/assistant/helpers';
  import type { EventView } from './workspace';

  let {
    eventId,
    current,
    onselect
  }: { eventId: string; current: EventView; onselect?: () => void } = $props();

  const tabs = $derived([
    { id: 'overview', href: `/events/${eventId}` },
    { id: 'form', href: setupRedirectUrl(eventId) }
  ]);
</script>

<nav aria-label={$t('events.tabs.label')} class="flex gap-1 p-1 rounded-button bg-neutral-200">
  {#each tabs as tab (tab.id)}
    <a
      href={tab.href}
      aria-current={tab.id === current ? 'page' : undefined}
      onclick={() => onselect?.()}
      class="flex-1 px-3 py-2 rounded-button text-center text-sm font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500 {tab.id ===
      current
        ? 'bg-white text-primary-700'
        : 'text-neutral-700 hover:text-neutral-900'}"
    >
      {$t(`events.tabs.${tab.id}`)}
    </a>
  {/each}
</nav>
