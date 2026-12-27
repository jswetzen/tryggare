<script lang="ts">
  /**
   * Who gets the mail: a filter to start from, and its choices. The fields come
   * from the backend, so a new one needs nothing here.
   */
  import { tick } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { formatDay, sameCriteria, withChoice, type AudienceSetup, type Criteria } from './mailouts';

  interface Props {
    setup: AudienceSetup;
    criteria: Criteria;
    canManage: boolean;
    /** `savedId` is set when a saved filter was picked, null when another was, and left out when a choice changed. */
    onchange: (criteria: Criteria, savedId?: string | null) => void;
    onmanage: () => void;
  }

  let { setup, criteria, canManage, onchange, onmanage }: Props = $props();

  // Saved filters beyond this many are folded away; the newest come first.
  const FOLD_AT = 4;
  let showAll = $state(false);
  // Fields the person has opened without choosing anything in them yet.
  let opened = $state<string[]>([]);

  const matching = $derived(
    [
      ...setup.presets.map((entry) => ({ id: entry.key, criteria: entry.criteria })),
      ...setup.saved.filter((entry) => entry.sentence !== null),
      ...setup.recent
    ].find((entry) => sameCriteria(entry.criteria, criteria))?.id
  );
  const visibleSaved = $derived(
    showAll || setup.saved.length <= FOLD_AT
      ? setup.saved
      : setup.saved.filter((entry, index) => index < FOLD_AT - 1 || entry.id === matching)
  );
  const isShown = (key: string) => key === 'session' || key in criteria || opened.includes(key);
  const shownFields = $derived(setup.fields.filter((field) => isShown(field.key) && field.choices.length > 0));
  const hiddenFields = $derived(setup.fields.filter((field) => !isShown(field.key) && field.choices.length > 0));

  function start(chosen: Criteria, savedId: string | null) {
    opened = [];
    onchange(chosen, savedId);
  }

  async function addField(event: Event & { currentTarget: HTMLSelectElement }) {
    const key = event.currentTarget.value;
    event.currentTarget.value = '';
    opened = [...opened, key];
    await tick();
    document.querySelector<HTMLInputElement>(`input[data-field="${key}"]`)?.focus();
  }

  function removeField(key: string) {
    opened = opened.filter((entry) => entry !== key);
    const { [key]: removed, ...rest } = criteria;
    if (removed) onchange(rest);
    document.getElementById('add-filter')?.focus();
  }
</script>

{#snippet option(id: string, name: string, people: number | undefined, chosen: Criteria, savedId: string | null, detail = '')}
  <label
    class="flex items-center gap-3 min-h-[52px] px-3.5 py-2 rounded-button border border-neutral-400 cursor-pointer transition-colors has-[:checked]:border-primary-600 has-[:checked]:ring-1 has-[:checked]:ring-primary-600 has-[:checked]:bg-primary-100 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary-500 {people ===
    undefined
      ? 'opacity-70 cursor-not-allowed'
      : ''}"
  >
    <input
      type="radio"
      name="start"
      class="w-5 h-5 text-primary-600 border-neutral-500 focus:ring-0 focus:ring-offset-0"
      value={id}
      checked={matching === id}
      disabled={people === undefined}
      onchange={() => start(chosen, savedId)}
    />
    <span class="flex-1 min-w-0 break-words font-semibold">
      {name}
      {#if detail}<span class="block text-sm font-normal text-neutral-600">{detail}</span>{/if}
    </span>
    {#if people !== undefined}
      <span class="text-sm text-neutral-600 whitespace-nowrap">{$t('mailouts.people', { values: { count: people } })}</span>
    {/if}
  </label>
{/snippet}

<fieldset>
  <legend class="font-semibold mb-2">{$t('mailouts.who.startFrom')}</legend>
  <div class="space-y-4">
  <div class="space-y-2">
    {#each setup.presets as preset (preset.key)}
      {@render option(preset.key, preset.name, preset.people, preset.criteria, null)}
    {/each}
  </div>

  {#if setup.saved.length > 0}
    <div class="space-y-2" role="group" aria-labelledby="saved-filters">
      <div class="flex items-center justify-between text-sm font-semibold">
        <span id="saved-filters" class="text-neutral-600">{$t('mailouts.who.saved')}</span>
        {#if canManage}
          <button
            type="button"
            onclick={onmanage}
            class="min-h-11 -my-2 text-primary-700 underline underline-offset-4 rounded-button focus:outline-none focus:ring-2 focus:ring-primary-500"
          >
            {$t('mailouts.who.manage')}
          </button>
        {/if}
      </div>
      {#each visibleSaved as saved (saved.id)}
        {@render option(
          saved.id,
          saved.name,
          saved.sentence === null ? undefined : saved.people,
          saved.criteria,
          saved.id,
          saved.sentence === null ? $t('mailouts.who.needsAttention') : ''
        )}
      {/each}
      {#if visibleSaved.length < setup.saved.length}
        <button
          type="button"
          onclick={() => (showAll = true)}
          class="min-h-11 font-semibold text-primary-700 underline underline-offset-4 rounded-button focus:outline-none focus:ring-2 focus:ring-primary-500"
        >
          {$t('mailouts.who.showAll', { values: { count: setup.saved.length } })}
        </button>
      {/if}
    </div>
  {/if}

  {#if setup.recent.length > 0}
    <div class="space-y-2" role="group" aria-labelledby="recent-filters">
      <span id="recent-filters" class="block text-sm font-semibold text-neutral-600">{$t('mailouts.who.recent')}</span>
      {#each setup.recent as recent (recent.id)}
        {@render option(
          recent.id,
          recent.name,
          recent.people,
          recent.criteria,
          null,
          $t('mailouts.who.usedAt', { values: { date: formatDay(recent.used_at, $locale) } })
        )}
      {/each}
    </div>
  {/if}
  </div>
</fieldset>

{#each shownFields as field (field.key)}
  <fieldset>
    <legend class="font-semibold mb-2">{field.label}</legend>
    <div class="flex flex-wrap gap-2">
      {#each field.choices as choice (choice.value)}
        <label
          class="inline-flex items-center gap-2 min-h-11 px-3 py-1.5 rounded-button border border-neutral-400 cursor-pointer transition-colors has-[:checked]:border-primary-600 has-[:checked]:bg-primary-100 has-[:checked]:font-semibold has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary-500"
        >
          <input
            type="checkbox"
            class="w-5 h-5 rounded text-primary-600 border-neutral-500 focus:ring-0 focus:ring-offset-0"
            data-field={field.key}
            checked={criteria[field.key]?.includes(choice.value) ?? false}
            onchange={(event) => onchange(withChoice(criteria, field.key, choice.value, event.currentTarget.checked))}
          />
          {choice.label}
        </label>
      {/each}
    </div>
    {#if field.key === 'session'}
      <p class="mt-2 text-sm text-neutral-600">{$t('mailouts.who.noneChosen')}</p>
    {:else}
      <button
        type="button"
        onclick={() => removeField(field.key)}
        aria-label={$t('mailouts.who.removeFilterLabel', { values: { name: field.label } })}
        class="min-h-11 font-semibold text-primary-700 underline underline-offset-4 rounded-button focus:outline-none focus:ring-2 focus:ring-primary-500"
      >
        {$t('mailouts.who.removeFilter')}
      </button>
    {/if}
  </fieldset>
{/each}

{#if hiddenFields.length > 0}
  <div>
    <label for="add-filter" class="block font-semibold mb-2">{$t('mailouts.who.addFilter')}</label>
    <select
      id="add-filter"
      onchange={addField}
      class="w-full min-h-12 rounded-input border-neutral-400 bg-white focus:ring-2 focus:ring-primary-500 focus:border-primary-600"
    >
      <option value="">{$t('mailouts.who.choose')}</option>
      {#each hiddenFields as field (field.key)}
        <option value={field.key}>{field.label}</option>
      {/each}
    </select>
  </div>
{/if}
