<script lang="ts">
  /** Offers to save the filter on screen, when it is not one that already exists. */
  import { tick } from 'svelte';
  import { t } from 'svelte-i18n';
  import type { ApiError } from '$lib/api/client';
  import { Button, Input } from '$lib/components/ui';
  import { mailoutApi, sameCriteria, suggestName, type AudienceSetup, type Criteria } from './mailouts';

  interface Props {
    eventId: string;
    setup: AudienceSetup;
    criteria: Criteria;
    /** The saved filter the person started from, if any. */
    baseId: string | null;
    onsaved: (id: string) => Promise<void>;
  }

  let { eventId, setup, criteria, baseId, onsaved }: Props = $props();

  let naming = $state(false);
  let name = $state('');
  let busy = $state(false);
  let error = $state('');
  let done = $state<{ message: string; criteria: Criteria } | null>(null);

  const exists = $derived(
    [...setup.presets, ...setup.saved.filter((saved) => saved.sentence !== null)].some((entry) =>
      sameCriteria(entry.criteria, criteria)
    )
  );
  const base = $derived(setup.saved.find((saved) => saved.id === baseId));

  async function startNaming() {
    error = '';
    name = suggestName(criteria, setup.fields);
    naming = true;
    await tick();
    const input = document.getElementById('filter-name') as HTMLInputElement | null;
    input?.focus();
    input?.select();
  }

  async function run(work: () => Promise<{ id: string }>, message: string) {
    busy = true;
    error = '';
    try {
      const { id } = await work();
      done = { message, criteria };
      naming = false;
      await onsaved(id);
    } catch (err) {
      const { status, message: reason } = err as ApiError;
      error = status === 400 ? reason : $t('mailouts.save.error');
    } finally {
      busy = false;
    }
  }

  function saveNew(event: SubmitEvent) {
    event.preventDefault();
    const chosen = name.trim();
    if (!chosen) {
      error = $t('mailouts.save.nameMissing');
      return;
    }
    void run(
      () => mailoutApi.saveFilter(eventId, chosen, criteria),
      $t('mailouts.save.saved', { values: { name: chosen } })
    );
  }

  function saveChange() {
    if (!base) return;
    const { id, name: old } = base;
    void run(() => mailoutApi.changeFilter(id, { criteria }), $t('mailouts.save.updated', { values: { name: old } }));
  }
</script>

{#if exists}
  {#if done && sameCriteria(done.criteria, criteria)}
    <p role="status" class="px-3.5 py-2.5 rounded-button bg-success-100 text-success-800 font-semibold">✓ {done.message}</p>
  {/if}
{:else if naming}
  <form onsubmit={saveNew} class="p-3.5 space-y-3 rounded-button border border-neutral-300">
    <Input id="filter-name" label={$t('mailouts.save.name')} bind:value={name} />
    {#if error}<p role="alert" class="text-sm font-semibold text-danger-700">{error}</p>{/if}
    <div class="flex flex-wrap gap-2">
      <Button type="submit" loading={busy}>{$t('mailouts.save.save')}</Button>
      <Button variant="ghost" onclick={() => (naming = false)}>{$t('mailouts.save.cancel')}</Button>
    </div>
  </form>
{:else if base}
  <div class="p-3.5 space-y-3 rounded-button border border-neutral-300">
    <p>{$t('mailouts.save.changed', { values: { name: base.name } })}</p>
    {#if error}<p role="alert" class="text-sm font-semibold text-danger-700">{error}</p>{/if}
    <div class="flex flex-wrap gap-2">
      <Button variant="ghost" class="border border-neutral-400" disabled={busy} onclick={saveChange}>{$t('mailouts.save.update')}</Button>
      <Button variant="ghost" class="border border-neutral-400" onclick={startNaming}>{$t('mailouts.save.asNew')}</Button>
    </div>
  </div>
{:else}
  <Button variant="ghost" fullWidth class="min-h-12 border border-neutral-400" onclick={startNaming}>
    {$t('mailouts.save.button')}
  </Button>
{/if}
