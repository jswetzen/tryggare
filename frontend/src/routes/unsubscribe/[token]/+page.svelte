<script lang="ts">
  /**
   * Where the link at the end of a mailout leads. Opening it changes nothing,
   * since mail filters open links too. backend/mailouts/public_views.py
   */
  import { onMount } from 'svelte';
  import { t } from 'svelte-i18n';
  import { page } from '$app/stores';
  import { apiClient } from '$lib/api/client';
  import { Button, Card } from '$lib/components/ui';

  const url = `/unsubscribe/${encodeURIComponent($page.params.token ?? '')}/`;

  let optedOut = $state<boolean | null>(null);
  let resumed = $state(false);
  let saving = $state(false);
  let error = $state<'invalid' | 'error' | null>(null);

  onMount(load);

  const failure = (reason: unknown) =>
    (reason as { status?: number } | null)?.status === 404 ? 'invalid' : 'error';

  async function load() {
    error = null;
    try {
      optedOut = (await apiClient.get<{ opted_out: boolean }>(url)).opted_out;
    } catch (reason) {
      error = failure(reason);
    }
  }

  async function choose(value: boolean) {
    saving = true;
    error = null;
    try {
      await apiClient.post(url, { opted_out: value });
      optedOut = value;
      resumed = !value;
    } catch (reason) {
      error = failure(reason);
    } finally {
      saving = false;
    }
  }
</script>

<svelte:head>
  <title>{$t('unsubscribe.pageTitle')}</title>
  <meta name="robots" content="noindex" />
</svelte:head>

<div class="mx-auto max-w-xl sm:pt-6">
  <Card>
    <div class="space-y-4" aria-live="polite">
      {#if optedOut === null}
        {#if error}
          <p role="alert">{$t(`unsubscribe.${error}`)}</p>
          {#if error === 'error'}
            <Button class="min-h-12" onclick={load}>{$t('unsubscribe.retry')}</Button>
          {/if}
        {:else}
          <p class="text-neutral-600">{$t('unsubscribe.loading')}</p>
        {/if}
      {:else}
        <h1 class="text-2xl font-bold text-primary-900">
          {$t(optedOut ? 'unsubscribe.stopped' : 'unsubscribe.title')}
        </h1>
        {#if resumed}
          <p class="px-3.5 py-2.5 rounded-button bg-success-100 text-success-800 font-semibold">{$t('unsubscribe.resumed')}</p>
        {/if}
        <p>{$t(optedOut ? 'unsubscribe.stoppedText' : 'unsubscribe.text')}</p>
        {#if error}<p role="alert" class="font-semibold text-danger-700">{$t(`unsubscribe.${error}`)}</p>{/if}
        {#key optedOut}
          <Button
            variant={optedOut ? 'ghost' : 'primary'}
            fullWidth
            class="min-h-12 {optedOut ? 'border border-neutral-400' : ''}"
            loading={saving}
            onclick={() => choose(!optedOut)}
          >
            {$t(optedOut ? 'unsubscribe.undo' : 'unsubscribe.stop')}
          </Button>
        {/key}
      {/if}
    </div>
  </Card>
</div>
