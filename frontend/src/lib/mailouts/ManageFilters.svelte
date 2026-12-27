<script lang="ts">
  /** Rename and delete saved filters. A deleted one can be put back until the dialog closes. */
  import { t } from 'svelte-i18n';
  import type { ApiError } from '$lib/api/client';
  import { Button, Input } from '$lib/components/ui';
  import ListDialog from './ListDialog.svelte';
  import { mailoutApi, type SavedFilter } from './mailouts';

  interface Props {
    eventId: string;
    saved: SavedFilter[];
    onchanged: () => Promise<void>;
    onclose: () => void;
  }

  let { eventId, saved, onchanged, onclose }: Props = $props();

  // A copy: a deleted filter stays in the list, with a way back.
  let rows = $state(saved.map((filter) => ({ ...filter, deleted: false })));
  let editing = $state<string | null>(null);
  let name = $state('');
  let error = $state<{ id: string; text: string } | null>(null);
  let busy = $state(false);

  async function run(id: string, work: () => Promise<void>) {
    busy = true;
    error = null;
    try {
      await work();
      await onchanged();
    } catch (err) {
      const { status, message } = err as ApiError;
      error = { id, text: status === 400 ? message : $t('mailouts.save.error') };
    } finally {
      busy = false;
    }
  }

  function rename(event: SubmitEvent, row: (typeof rows)[number]) {
    event.preventDefault();
    const chosen = name.trim();
    if (!chosen) {
      error = { id: row.id, text: $t('mailouts.save.nameMissing') };
      return;
    }
    void run(row.id, async () => {
      row.name = (await mailoutApi.changeFilter(row.id, { name: chosen })).name;
      editing = null;
    });
  }

  const remove = (row: (typeof rows)[number]) =>
    run(row.id, async () => {
      await mailoutApi.deleteFilter(row.id);
      row.deleted = true;
    });

  const restore = (row: (typeof rows)[number]) =>
    run(row.id, async () => {
      row.id = (await mailoutApi.saveFilter(eventId, row.name, row.criteria)).id;
      row.deleted = false;
    });
</script>

{#snippet action(label: string, onclick: () => void, description = label)}
  <button
    type="button"
    {onclick}
    disabled={busy}
    aria-label={description}
    class="min-h-11 font-semibold text-primary-700 underline underline-offset-4 rounded-button disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-primary-500"
  >
    {label}
  </button>
{/snippet}

<ListDialog title={$t('mailouts.manage.title')} {onclose}>
  <ul class="divide-y divide-neutral-200">
    {#each rows as row}
      <li class="py-3 break-words">
        {#if row.deleted}
          <p>{$t('mailouts.manage.deleted', { values: { name: row.name } })}</p>
          {#if row.sentence !== null}{@render action($t('mailouts.manage.undo'), () => restore(row))}{/if}
        {:else if editing === row.id}
          <form onsubmit={(event) => rename(event, row)} class="space-y-3">
            <Input id="rename-filter" label={$t('mailouts.manage.newName')} bind:value={name} />
            <div class="flex flex-wrap gap-2">
              <Button type="submit" loading={busy}>{$t('mailouts.save.save')}</Button>
              <Button variant="ghost" onclick={() => (editing = null)}>{$t('mailouts.save.cancel')}</Button>
            </div>
          </form>
        {:else}
          <p class="font-semibold">{row.name}</p>
          <p class="text-sm text-neutral-600">{row.sentence ?? $t('mailouts.who.needsAttention')}</p>
          <div class="flex flex-wrap gap-4">
            {@render action(
              $t('mailouts.manage.rename'),
              () => {
                error = null;
                name = row.name;
                editing = row.id;
              },
              $t('mailouts.manage.renameLabel', { values: { name: row.name } })
            )}
            {@render action(
              $t('mailouts.manage.delete'),
              () => remove(row),
              $t('mailouts.manage.deleteLabel', { values: { name: row.name } })
            )}
          </div>
        {/if}
        {#if error?.id === row.id}<p role="alert" class="mt-1 text-sm font-semibold text-danger-700">{error.text}</p>{/if}
      </li>
    {:else}
      <li class="py-3">{$t('mailouts.manage.empty')}</li>
    {/each}
  </ul>
</ListDialog>
