<script lang="ts">
  import type { Snippet } from 'svelte';
  import { t } from 'svelte-i18n';
  import Icon from '$lib/components/ui/Icon.svelte';

  interface Props {
    href: string;
    current?: boolean;
    /** Marks a link that leaves the app for Django admin. */
    inAdmin?: boolean;
    /** `tab` for the top level, `page` for the quieter row beneath it. */
    level?: 'tab' | 'page';
    class?: string;
    onclick?: () => void;
    children: Snippet;
  }

  let {
    href,
    current = false,
    inAdmin = false,
    level = 'tab',
    class: className = '',
    onclick,
    children
  }: Props = $props();

  const currentStyle = $derived(
    level === 'tab' ? 'bg-primary-600 text-white' : 'bg-primary-100 text-primary-900'
  );
</script>

<a
  {href}
  {onclick}
  aria-current={current ? 'page' : undefined}
  class="flex items-center gap-1.5 px-3 py-2 rounded-button font-semibold whitespace-nowrap transition-colors focus:outline-none focus:ring-2 focus:ring-primary-500 {current
    ? currentStyle
    : 'text-neutral-700 hover:bg-neutral-100'} {className}"
>
  {@render children()}
  {#if inAdmin}
    <Icon name="external-link" size="xs" class="opacity-70" />
    <span class="sr-only">{$t('nav.inAdmin')}</span>
  {/if}
</a>
