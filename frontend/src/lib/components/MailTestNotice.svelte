<script lang="ts">
  /** On pages that promise a mail: says so when test mode keeps mail from being
   * sent. backend/notifications/testmode.py */
  import { onMount } from 'svelte';
  import { t } from 'svelte-i18n';
  import { apiClient } from '$lib/api/client';
  import Alert from '$lib/components/ui/Alert.svelte';

  let mode = $state<{ on: boolean; addresses: number } | null>(null);

  onMount(async () => {
    try {
      mode = await apiClient.get<{ on: boolean; addresses: number }>('/mail-test-mode/');
    } catch {
      // Only a notice: the page works without it.
    }
  });
</script>

{#if mode?.on}
  <Alert type="warning" title={$t('mailTestMode.title')} class="mb-4">
    {mode.addresses > 0 ? $t('mailTestMode.some', { values: { count: mode.addresses } }) : $t('mailTestMode.none')}
  </Alert>
{/if}
