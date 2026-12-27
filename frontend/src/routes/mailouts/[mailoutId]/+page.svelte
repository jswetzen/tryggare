<script lang="ts">
  /** How a mailout went: who got it, and who has to be told in another way. */
  import { onDestroy, onMount } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { goto } from '$app/navigation';
  import { page } from '$app/stores';
  import { PERMISSION, hasPermission } from '$lib/auth/permissions';
  import { Alert, Button, Card } from '$lib/components/ui';
  import BlockedNotice from '$lib/mailouts/BlockedNotice.svelte';
  import Counts from '$lib/mailouts/Counts.svelte';
  import {
    formatDay,
    fullName,
    mailoutApi,
    titleOf,
    toShown,
    type Mailout,
    type Recipient,
    type RecipientStatus
  } from '$lib/mailouts/mailouts';
  import { fillInWords } from '$lib/mailouts/words';

  // Often while someone is likely to watch, then seldom: a big mailout takes hours.
  const POLL_MS = 3000;
  const POLL_LATER_MS = 30000;
  const WATCHED_MS = 60000;

  let { data } = $props();
  const canAdd = $derived(hasPermission(data.user, PERMISSION.addMailout));

  let mailout = $state<Mailout | null>(null);
  let recipients = $state<Recipient[]>([]);
  let failed = $state(false);
  let askingToStop = $state(false);
  let stopping = $state(false);
  let stopFailed = $state(false);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let gone = false;
  let pollingSince = Date.now();
  let retrying = $state(false);
  let retryFailed = $state(false);

  onMount(load);
  onDestroy(() => {
    gone = true;
    clearTimeout(timer);
  });

  async function load() {
    clearTimeout(timer);
    const id = $page.params.mailoutId ?? '';
    try {
      const [latest, list] = await Promise.all([mailoutApi.get(id), mailoutApi.recipients(id)]);
      if (gone) return;
      if (latest.status === 'draft') {
        await goto(`/mailouts/new?draft=${id}`, { replaceState: true });
        return;
      }
      mailout = latest;
      recipients = list;
      failed = false;
    } catch {
      if (gone) return;
      // A failed refresh keeps what is on screen, and tries again.
      failed = mailout === null;
    }
    if (mailout?.status === 'sending') {
      timer = setTimeout(load, Date.now() - pollingSince < WATCHED_MS ? POLL_MS : POLL_LATER_MS);
    }
  }

  async function stop() {
    if (!mailout) return;
    stopping = true;
    stopFailed = false;
    try {
      await mailoutApi.stop(mailout.id);
      askingToStop = false;
      await load();
    } catch {
      stopFailed = true;
    } finally {
      stopping = false;
    }
  }

  async function retry() {
    if (!mailout) return;
    retrying = true;
    retryFailed = false;
    try {
      await mailoutApi.retry(mailout.id);
      pollingSince = Date.now();
      await load();
    } catch {
      retryFailed = true;
    } finally {
      retrying = false;
    }
  }

  const withStatus = (...statuses: RecipientStatus[]) => recipients.filter((person) => statuses.includes(person.status));
  const waiting = $derived(withStatus('pending', 'sending'));
  const unreachable = $derived(withStatus('no_address', 'opted_out'));
  const missed = $derived(withStatus('failed', 'no_address', 'opted_out'));
  const total = $derived(recipients.length - unreachable.length);
  const done = $derived(total - waiting.length);

  const row = (person: Recipient) => ({
    title: fullName(person),
    detail: person.email || $t('mailouts.lists.noEmail'),
    note: person.status === 'opted_out' ? $t('mailouts.lists.optedOut') : person.reason || undefined
  });
  const count = (id: 'sent' | 'captured' | 'failed' | 'unreachable', list: Recipient[], tone?: 'good' | 'bad') => ({
    id,
    count: list.length,
    label: $t(`mailouts.counts.${id}`, { values: { count: list.length } }),
    title: $t(`mailouts.lists.${id}`),
    rows: list.map(row),
    tone
  });
  const counts = $derived([
    count('sent', withStatus('sent'), 'good'),
    // Only in test mode.
    ...(withStatus('captured').length > 0 ? [count('captured', withStatus('captured'))] : []),
    count('failed', withStatus('failed'), 'bad'),
    count('unreachable', unreachable, 'bad')
  ]);
  const HEADINGS = { sent: 'done', stopped: 'stopped' } as const;
</script>

<svelte:head>
  <title>{mailout ? titleOf(mailout, $fillInWords) : $t('mailouts.pageTitle')} - Tryggare</title>
</svelte:head>

<div class="max-w-3xl mx-auto">
  <a
    href={mailout ? `/mailouts?event=${mailout.event}` : '/mailouts'}
    class="inline-flex items-center min-h-11 text-sm font-semibold text-primary-600 hover:underline"
  >
    {$t('mailouts.all')}
  </a>

  {#if failed}
    <Alert type="error">
      <p class="mb-2">{$t('mailouts.loadError')}</p>
      <Button size="sm" variant="secondary" onclick={load}>{$t('mailouts.retry')}</Button>
    </Alert>
  {:else if !mailout}
    <p class="text-neutral-600">{$t('mailouts.loading')}</p>
  {:else}
    {#if mailout.queued_at}
      <p class="text-sm text-neutral-600">{$t('mailouts.who.usedAt', { values: { date: formatDay(mailout.queued_at, $locale, true) } })}</p>
    {/if}
    <h1 class="mb-4 text-3xl font-bold text-primary-900 break-words">{titleOf(mailout, $fillInWords)}</h1>

    <div class="space-y-4">
      {#if mailout.blocked}<BlockedNotice reason={mailout.blocked} />{/if}
      <Card variant="bordered">
        <div class="space-y-4">
          <h2 class="text-xl font-bold" aria-live="polite">
            {mailout.status === 'sending'
              ? $t('mailouts.result.sending', { values: { done, total } })
              : $t(`mailouts.result.${HEADINGS[mailout.status as keyof typeof HEADINGS]}`)}
          </h2>
          {#if mailout.status === 'sending'}
            <div class="h-2 rounded-pill bg-neutral-200 overflow-hidden" aria-hidden="true">
              <div class="h-full bg-primary-600 transition-[width]" style="width: {total ? (100 * done) / total : 0}%"></div>
            </div>
            <p class="text-sm text-neutral-600">{$t('mailouts.result.sendingHint')}</p>
          {/if}
          <p class="break-words">{mailout.sentence ? `${mailout.sentence}.` : $t('mailouts.brokenFilter')}</p>
          <Counts {counts} />
          {#if missed.length > 0 && mailout.status !== 'sending'}
            <Alert type="warning">{$t('mailouts.result.contact')}</Alert>
          {/if}

          {#if canAdd}
            {#if mailout.can_retry > 0}
              {#if retryFailed}<p role="alert" class="font-semibold text-danger-700">{$t('mailouts.result.retryError')}</p>{/if}
              <Button fullWidth class="min-h-12" loading={retrying} onclick={retry}>
                {$t('mailouts.result.retry', { values: { count: mailout.can_retry } })}
              </Button>
            {/if}
            {#if mailout.status !== 'sending'}
              <Button variant="ghost" fullWidth class="min-h-12 border border-neutral-400" href="/mailouts/new?copy={mailout.id}">
                {$t('mailouts.result.reuse')}
              </Button>
            {:else if askingToStop}
              <div class="space-y-3">
                <p class="font-semibold">{$t('mailouts.result.stopQuestion')}</p>
                {#if stopFailed}<p role="alert" class="font-semibold text-danger-700">{$t('mailouts.result.stopError')}</p>{/if}
                <div class="flex flex-wrap gap-2">
                  <Button variant="danger" class="min-h-11" loading={stopping} onclick={stop}>{$t('mailouts.result.stopYes')}</Button>
                  <Button variant="ghost" class="min-h-11" onclick={() => (askingToStop = false)}>{$t('mailouts.result.stopNo')}</Button>
                </div>
              </div>
            {:else}
              <Button variant="ghost" fullWidth class="min-h-12 border border-neutral-400" onclick={() => (askingToStop = true)}>
                {$t('mailouts.result.stop')}
              </Button>
            {/if}
          {/if}
        </div>
      </Card>

      <Card variant="bordered">
        <h2 class="mb-3 text-xl font-bold">{$t('mailouts.result.mail')}</h2>
        <p class="font-semibold break-words">{toShown(mailout.subject, $fillInWords)}</p>
        <p class="mt-2 whitespace-pre-wrap break-words">{toShown(mailout.body, $fillInWords)}</p>
      </Card>
    </div>
  {/if}
</div>
