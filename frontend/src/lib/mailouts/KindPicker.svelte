<script lang="ts">
  /** Event information or invitation. Decides who the mail can go to, so it comes first. */
  import { t } from 'svelte-i18n';
  import type { Kind } from './mailouts';

  interface Props {
    kind: Kind;
    informationClosed: boolean;
    onchange: (kind: Kind) => void;
  }

  let { kind, informationClosed, onchange }: Props = $props();

  const KINDS: Kind[] = ['information', 'invitation'];
</script>

<fieldset>
  <legend class="font-semibold mb-2">{$t('mailouts.kind.title')}</legend>
  <div class="space-y-2">
    {#each KINDS as value (value)}
      {@const closed = value === 'information' && informationClosed}
      <label
        class="flex items-start gap-3 px-3.5 py-3 rounded-button border border-neutral-400 transition-colors has-[:checked]:border-primary-600 has-[:checked]:ring-1 has-[:checked]:ring-primary-600 has-[:checked]:bg-primary-100 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-primary-500 {closed
          ? 'cursor-not-allowed'
          : 'cursor-pointer'}"
      >
        <input
          type="radio"
          name="kind"
          class="mt-0.5 w-5 h-5 text-primary-600 border-neutral-500 focus:ring-0 focus:ring-offset-0"
          {value}
          checked={kind === value}
          disabled={closed}
          onchange={() => onchange(value)}
        />
        <span class="flex-1 min-w-0">
          <span class="block font-semibold {closed ? 'text-neutral-600' : ''}">{$t(`mailouts.kind.${value}`)}</span>
          <span class="block text-sm text-neutral-600">
            {$t(closed ? 'mailouts.kind.informationClosed' : `mailouts.kind.${value}Hint`)}
          </span>
        </span>
      </label>
    {/each}
  </div>
</fieldset>
