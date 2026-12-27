<script lang="ts" module>
  export interface CountRow {
    title: string;
    detail?: string;
    people?: string[];
    note?: string;
  }

  export interface Count {
    id: string;
    count: number;
    /** Under the number. */
    label: string;
    /** Heading of the list behind it. */
    title: string;
    rows: CountRow[];
    tone?: 'good' | 'bad';
  }
</script>

<script lang="ts">
  /** Numbers that each open the list of names behind them. */
  import { t } from 'svelte-i18n';
  import ListDialog from './ListDialog.svelte';

  let { counts }: { counts: Count[] } = $props();
  let openId = $state<string | null>(null);
  const shown = $derived(counts.find((entry) => entry.id === openId));

  const TONE = { good: 'text-success-700', bad: 'text-danger-700' };
</script>

<div class="grid gap-2 {counts.length === 4 ? 'grid-cols-2' : 'grid-cols-3'}">
  {#each counts as entry (entry.id)}
    <button
      type="button"
      onclick={() => (openId = entry.id)}
      class="min-w-0 min-h-[76px] px-2 py-2.5 flex flex-col justify-center text-left break-words rounded-button border border-neutral-300 bg-white hover:border-primary-500 transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500"
    >
      <span class="text-2xl leading-tight font-extrabold tabular-nums {entry.tone && entry.count > 0 ? TONE[entry.tone] : ''}">
        {entry.count}
      </span>
      <span class="text-xs min-[380px]:text-sm leading-tight underline underline-offset-4 decoration-neutral-400">{entry.label}</span>
    </button>
  {/each}
</div>

{#if shown}
  <ListDialog title="{shown.title}, {shown.count}" onclose={() => (openId = null)}>
    <ul class="divide-y divide-neutral-200">
      {#each shown.rows as row}
        <li class="py-3 break-words">
          <span class="block">{row.title}</span>
          {#if row.detail}<span class="block text-sm text-neutral-600">{row.detail}</span>{/if}
          {#if row.people?.length}<span class="block text-sm text-neutral-600">{row.people.join(', ')}</span>{/if}
          {#if row.note}<span class="block text-sm font-semibold text-danger-700">{row.note}</span>{/if}
        </li>
      {:else}
        <li class="py-3">{$t('mailouts.lists.empty')}</li>
      {/each}
    </ul>
  </ListDialog>
{/if}
