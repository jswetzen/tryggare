<script lang="ts">
  import type { Snippet } from 'svelte';
  import MailTestNotice from '$lib/components/MailTestNotice.svelte';

  let { children }: { children: Snippet } = $props();
</script>

<div class="max-w-3xl mx-auto"><MailTestNotice /></div>
{@render children()}
