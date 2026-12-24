<script lang="ts">
  import { t } from 'svelte-i18n';
  import { Alert } from '$lib/components/ui';

  let { reason }: { reason: 'not_configured' | 'bulk_not_allowed' } = $props();
</script>

<Alert type="warning" title={$t('mailouts.blocked.title')}>{$t(`mailouts.blocked.${reason}`)}</Alert>
