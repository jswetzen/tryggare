<script lang="ts">
  /** One of the numbered steps on the page. Done ones fold up to a summary. */
  import type { Snippet } from 'svelte';
  import { t } from 'svelte-i18n';

  interface Props {
    number: number;
    title: string;
    /** The step the person is on, and the furthest one they have reached. */
    current: number;
    reached: number;
    summary?: string;
    onedit?: () => void;
    children: Snippet;
  }

  let { number, title, current, reached, summary = '', onedit, children }: Props = $props();

  const open = $derived(current === number);
  const done = $derived(!open && number <= reached);
</script>

<section
  aria-labelledby="step-{number}"
  class="scroll-mt-4 p-4 sm:p-5 space-y-4 rounded-card border {open || done
    ? 'bg-white border-neutral-300 shadow-elevation-1'
    : 'border-neutral-300'}"
>
  <div class="flex items-center gap-3">
    <span
      aria-hidden="true"
      class="flex-none w-8 h-8 rounded-pill grid place-items-center text-sm font-bold {open
        ? 'bg-primary-600 text-white'
        : 'bg-primary-100 text-primary-700'}"
    >
      {number}
    </span>
    <h2
      id="step-{number}"
      tabindex="-1"
      class="flex-1 text-xl font-bold leading-tight focus:outline-none {open || done
        ? 'text-neutral-900'
        : 'text-neutral-600'}"
    >
      {title}
    </h2>
    {#if done && onedit}
      <button
        type="button"
        onclick={onedit}
        aria-label={$t('mailouts.editLabel', { values: { step: title } })}
        class="min-h-11 font-semibold text-primary-700 underline underline-offset-4 rounded-button focus:outline-none focus:ring-2 focus:ring-primary-500"
      >
        {$t('mailouts.edit')}
      </button>
    {/if}
  </div>
  {#if open}
    {@render children()}
  {:else if done && summary}
    <p class="break-words">{summary}</p>
  {/if}
</section>
