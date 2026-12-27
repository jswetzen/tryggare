<script lang="ts">
  /** Who gets the mail: the filter in words, and the numbers. */
  import { t } from 'svelte-i18n';
  import Counts from './Counts.svelte';
  import { fullName, type Audience, type Person } from './mailouts';

  let { audience, note = '' }: { audience: Audience; note?: string } = $props();

  const everyone = $derived([...audience.reachable, ...audience.unreachable]);
  const row = (person: Person) => ({
    title: fullName(person),
    detail: person.email || $t('mailouts.lists.noEmail'),
    people: person.people,
    note: person.opted_out ? $t('mailouts.lists.optedOut') : undefined
  });
  const counts = $derived([
    {
      id: 'people',
      count: audience.people,
      label: $t('mailouts.counts.people', { values: { count: audience.people } }),
      title: $t('mailouts.lists.people'),
      rows: everyone
        .flatMap((person) =>
          // An invitation goes to the person who agreed, not to somebody's family.
          (person.people?.length ? person.people : [fullName(person)]).map((name) => ({
            title: name,
            note: person.email && !person.opted_out ? undefined : $t('mailouts.lists.unreachable')
          }))
        )
        .sort((a, b) => a.title.localeCompare(b.title, 'sv'))
    },
    {
      id: 'addresses',
      count: audience.addresses,
      label: $t('mailouts.counts.addresses', { values: { count: audience.addresses } }),
      title: $t('mailouts.lists.addresses'),
      rows: audience.reachable.map(row)
    },
    {
      id: 'unreachable',
      count: audience.unreachable.length,
      label: $t('mailouts.counts.unreachable'),
      title: $t('mailouts.lists.unreachable'),
      rows: audience.unreachable.map(row),
      tone: 'bad' as const
    }
  ]);
</script>

<div class="p-4 space-y-3 rounded-button bg-primary-100">
  <p class="text-lg leading-snug font-semibold break-words" aria-live="polite">{audience.sentence}.</p>
  <Counts {counts} />
  {#if note}<p class="text-sm text-neutral-700">{note}</p>{/if}
</div>
