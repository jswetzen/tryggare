<script lang="ts">
  import { t } from 'svelte-i18n';
  import { Alert } from '$lib/components/ui';
  import { WAITING, type Blocked } from './mailouts';

  let { reason }: { reason: Blocked } = $props();
  const title = $derived((WAITING as readonly string[]).includes(reason) ? 'waitingTitle' : 'title');
</script>

<Alert type="warning" title={$t(`mailouts.blocked.${title}`)}>{$t(`mailouts.blocked.${reason}`)}</Alert>
