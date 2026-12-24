<script lang="ts">
  /** One kind of row in an event's setup, read-only; editing is a link to Django admin. */
  import { t } from 'svelte-i18n';
  import { Badge } from '$lib/components/ui';

  interface SetupRow {
    id: string;
    name: string;
    detail: string;
    inactive?: boolean;
    change?: 'added' | 'changed';
  }

  let {
    title,
    rows,
    removed = [],
    editUrl
  }: { title: string; rows: SetupRow[]; removed?: string[]; editUrl: string | null } = $props();
</script>

<section class="py-4">
  <div class="flex items-baseline justify-between gap-4 mb-1">
    <h3 class="font-semibold text-neutral-900">{title} ({rows.length})</h3>
    {#if editUrl}
      <a href={editUrl} class="shrink-0 text-sm font-semibold text-primary-600 hover:underline">
        {$t('events.setup.edit')}<span class="sr-only">: {title} {$t('nav.inAdmin')}</span>
      </a>
    {/if}
  </div>
  {#if rows.length + removed.length === 0}
    <p class="text-sm text-neutral-600">{$t('events.setup.empty')}</p>
  {:else}
    <ul class="divide-y divide-neutral-200">
      {#each rows as row (row.id)}
        <li class="flex flex-wrap justify-between gap-x-4 py-2 text-sm">
          <span class="min-w-0 break-words {row.inactive ? 'text-neutral-500' : 'text-neutral-900'}">
            {row.name}{row.inactive ? ` (${$t('events.setup.inactive')})` : ''}
            {#if row.change}
              <Badge size="sm" variant="soft">{$t(`events.setup.change.${row.change}`)}</Badge>
            {/if}
          </span>
          <span class="text-neutral-600">{row.detail}</span>
        </li>
      {/each}
      {#each removed as name}
        <li class="py-2 text-sm text-neutral-600">
          <span class="line-through">{name}</span>
          <Badge size="sm" variant="soft" color="danger">{$t('events.setup.change.removed')}</Badge>
        </li>
      {/each}
    </ul>
  {/if}
</section>
