<script lang="ts">
  /** The public sign-up page for invitations, to share after an event. */
  import { onMount } from 'svelte';
  import { t } from 'svelte-i18n';
  import { Button, ExpandableSection, Input } from '$lib/components/ui';
  import { mailoutApi } from './mailouts';

  let url = $state<string | null>(null);
  let qr = $state<string | null>(null);
  let copied = $state(false);

  onMount(async () => {
    try {
      ({ url, qr } = await mailoutApi.signupPage());
    } catch {
      // An extra on this page: without it, the mailouts still work.
    }
  });

  async function copy() {
    try {
      await navigator.clipboard.writeText(url ?? '');
      copied = true;
    } catch {
      // No clipboard without https: select the link instead.
      (document.getElementById('signup-page-url') as HTMLInputElement | null)?.select();
    }
  }
</script>

{#if url}
  <ExpandableSection title={$t('mailouts.signupPage.title')} class="mt-8 bg-white">
    <div class="space-y-4 pt-4">
      <p class="text-neutral-700">{$t('mailouts.signupPage.text')}</p>
      <div><Input id="signup-page-url" type="url" label={$t('mailouts.signupPage.link')} value={url} /></div>
      <div class="flex flex-wrap gap-2" aria-live="polite">
        <Button class="min-h-11" onclick={copy}>{$t(copied ? 'mailouts.signupPage.copied' : 'mailouts.signupPage.copy')}</Button>
        <Button class="min-h-11" variant="secondary" href={url}>{$t('mailouts.signupPage.open')}</Button>
      </div>
      {#if qr}<img src={qr} alt={$t('mailouts.signupPage.qr')} class="w-56 max-w-full" />{/if}
    </div>
  </ExpandableSection>
{/if}
