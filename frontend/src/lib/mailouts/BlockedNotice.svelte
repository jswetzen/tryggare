<script lang="ts">
  import { t } from 'svelte-i18n';
  import { Alert } from '$lib/components/ui';
  import type { Blocked } from './mailouts';

  let { reason }: { reason: Blocked } = $props();
</script>

<Alert type="warning" title={$t('mailouts.blocked.title')}>{$t(`mailouts.blocked.${reason}`)}</Alert>
