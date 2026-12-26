<script lang="ts">
  /**
   * Shared frame for the public registration pages: the reading width, and a
   * language switch for visitors who have no TopNav (it is only shown to
   * signed-in staff, and carries its own switch).
   */
  import type { Snippet } from 'svelte';
  import MailTestNotice from '$lib/components/MailTestNotice.svelte';
  import LanguageSwitcher from '$lib/components/LanguageSwitcher.svelte';

  let { data, children }: { data: { user?: unknown }; children: Snippet } = $props();
</script>

<div class="mx-auto max-w-2xl sm:p-6">
  {#if !data.user}
    <div class="mb-2 flex justify-end">
      <LanguageSwitcher />
    </div>
  {/if}
  <MailTestNotice />
  {@render children()}
</div>
