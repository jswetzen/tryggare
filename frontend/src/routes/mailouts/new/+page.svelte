<script lang="ts">
  /**
   * A mailout in three steps on one page: who, what, check and send.
   *
   * ?event= starts a new one, ?draft= continues a saved one, and ?copy= starts
   * from the filter and text of a sent one. The draft is saved on the way to
   * the last step, and when leaving with something written.
   */
  import { onMount, tick } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { beforeNavigate, goto, replaceState } from '$app/navigation';
  import { page } from '$app/stores';
  import { eventApi } from '$lib/api/services';
  import type { Event as AppEvent } from '$lib/api/types';
  import { PERMISSION, hasPermission } from '$lib/auth/permissions';
  import { Alert, Button } from '$lib/components/ui';
  import { formatDates } from '$lib/events/workspace';
  import AudienceSummary from '$lib/mailouts/AudienceSummary.svelte';
  import BlockedNotice from '$lib/mailouts/BlockedNotice.svelte';
  import CheckStep from '$lib/mailouts/CheckStep.svelte';
  import FilterPicker from '$lib/mailouts/FilterPicker.svelte';
  import MailoutStep from '$lib/mailouts/MailoutStep.svelte';
  import KindPicker from '$lib/mailouts/KindPicker.svelte';
  import ManageFilters from '$lib/mailouts/ManageFilters.svelte';
  import SaveFilter from '$lib/mailouts/SaveFilter.svelte';
  import WriteStep from '$lib/mailouts/WriteStep.svelte';
  import {
    existingChoices,
    isWhole,
    mailoutApi,
    refusalCode,
    type Audience,
    type AudienceSetup,
    type Criteria,
    type Kind,
    type Mailout,
    type Preview
  } from '$lib/mailouts/mailouts';

  let { data } = $props();
  const canManage = $derived(hasPermission(data.user, PERMISSION.addSavedFilter));

  let event = $state<AppEvent | null>(null);
  let setup = $state<AudienceSetup | null>(null);
  let loadFailed = $state(false);

  let step = $state(1);
  let reached = $state(1);

  let kind = $state<Kind>('information');
  let criteria = $state<Criteria>({});
  /** The saved filter the person started from; changing a choice keeps it. */
  let baseId = $state<string | null>(null);
  let audience = $state<Audience | null>(null);
  let whoError = $state('');
  let managing = $state(false);
  // The newest request wins: choices are often ticked faster than they are counted.
  let countNumber = 0;

  let draftId = $state<string | null>(null);
  let subject = $state('');
  let body = $state('');
  let saving = $state(false);
  let writeError = $state('');

  let preview = $state<Preview | null>(null);
  let sending = $state(false);
  let sendError = $state('');

  const contents = () => JSON.stringify([kind, criteria, subject, body]);
  let savedContents = contents();
  /** Set once there is nothing left to keep, or keeping it has failed. */
  let leaveFreely = false;

  onMount(load);

  async function load() {
    loadFailed = false;
    const params = $page.url.searchParams;
    try {
      const from = params.get('draft') ?? params.get('copy');
      const source: Mailout | null = from ? await mailoutApi.get(from) : null;
      const isDraft = Boolean(source && params.get('draft'));
      if (source && isDraft && source.status !== 'draft') {
        leaveFreely = true;
        await goto(`/mailouts/${source.id}`, { replaceState: true });
        return;
      }
      const eventId = source?.event ?? params.get('event') ?? '';
      const [events, described] = await Promise.all([eventApi.list(), mailoutApi.setup(eventId)]);
      event = events.find((entry) => entry.id === eventId) ?? null;
      setup = described;
      if (source) {
        subject = source.subject;
        body = source.body;
        kind = source.kind;
        criteria = source.criteria;
        if (isDraft) draftId = source.id;
        savedContents = contents();
        if (!isWhole(source.criteria, described.fields)) {
          criteria = existingChoices(source.criteria, described.fields);
          whoError = $t('mailouts.who.broken');
        }
      }
      if (described.information_closed) kind = 'invitation';
      if (!whoError) await count();
    } catch {
      loadFailed = true;
    }
  }

  async function count() {
    const request = ++countNumber;
    audience = null;
    try {
      const found = await mailoutApi.audience(event!.id, criteria, kind);
      if (request === countNumber) audience = found;
    } catch {
      if (request === countNumber) whoError = $t('mailouts.who.countError');
    }
  }

  function chooseKind(chosen: Kind) {
    kind = chosen;
    whoError = '';
    void count();
  }

  function choose(chosen: Criteria, savedId?: string | null) {
    criteria = chosen;
    if (savedId !== undefined) baseId = savedId;
    whoError = '';
    void count();
  }

  async function refreshSetup() {
    if (event) setup = await mailoutApi.setup(event.id);
  }

  async function show(number: number) {
    step = number;
    reached = Math.max(reached, number);
    await tick();
    const heading = document.getElementById(`step-${number}`);
    heading?.focus({ preventScroll: true });
    heading?.closest('section')?.scrollIntoView?.({ block: 'start' });
  }

  function continueToText() {
    if (!audience) return;
    if (audience.addresses === 0) whoError = $t(kind === 'invitation' ? 'mailouts.who.nobodyInvited' : 'mailouts.who.nobody');
    else void show(2);
  }

  async function save() {
    const now = contents();
    const draft = { event: event!.id, kind, criteria: $state.snapshot(criteria), subject, body };
    const saved = draftId ? await mailoutApi.update(draftId, draft) : await mailoutApi.create(draft);
    savedContents = now;
    if (!draftId) {
      draftId = saved.id;
      // So that a reload continues with this draft instead of starting over.
      const url = new URL($page.url);
      url.search = `?draft=${saved.id}`;
      replaceState(url, {});
    }
  }

  async function continueToCheck() {
    saving = true;
    writeError = sendError = '';
    try {
      await save();
      preview = await mailoutApi.preview(draftId!);
      await show(3);
    } catch {
      writeError = $t('mailouts.what.saveError');
    } finally {
      saving = false;
    }
  }

  async function showExample(email: string) {
    try {
      preview = await mailoutApi.preview(draftId!, email);
    } catch {
      sendError = $t('mailouts.loadError');
    }
  }

  async function send() {
    if (!preview || !draftId) return;
    sending = true;
    sendError = '';
    const result = `/mailouts/${draftId}`;
    try {
      await mailoutApi.send(draftId, preview.token);
      leaveFreely = true;
      await goto(result, { replaceState: true });
    } catch (err) {
      const code = refusalCode(err);
      if (code === 'not_a_draft') {
        // It was sent after all: the answer to an earlier press got lost, or a colleague sent it.
        leaveFreely = true;
        await goto(result, { replaceState: true });
      } else {
        const known: Record<string, string> = {
          audience_changed: 'mailouts.check.changed',
          event_over: 'mailouts.kind.informationClosed'
        };
        sendError = $t(known[code ?? ''] ?? 'mailouts.check.sendError');
        // Without a fresh look there is nothing approved to send.
        preview = await mailoutApi.preview(draftId).catch(() => preview);
      }
    } finally {
      sending = false;
    }
  }

  beforeNavigate((navigation) => {
    const hasText = subject.trim() !== '' || body.trim() !== '';
    if (leaveFreely || !event || !hasText || contents() === savedContents) return;
    navigation.cancel();
    // Closing the tab: the browser asks. There is no time to save.
    if (navigation.type === 'leave' || !navigation.to) return;
    const target = navigation.to.url;
    save()
      .then(() => {
        leaveFreely = true;
        return goto(target);
      })
      .catch(() => {
        // Say so once; pressing again leaves without saving.
        leaveFreely = true;
        writeError = $t('mailouts.what.saveError');
        void show(2);
      });
  });
</script>

<svelte:head>
  <title>{$t('mailouts.new')} - Tryggare</title>
</svelte:head>

<div class="max-w-3xl mx-auto">
  <a
    href={event ? `/mailouts?event=${event.id}` : '/mailouts'}
    class="inline-flex items-center min-h-11 text-sm font-semibold text-primary-600 hover:underline"
  >
    {$t('mailouts.all')}
  </a>
  {#if event}
    <p class="text-sm text-neutral-600">{event.name}, {formatDates(event, $locale)}</p>
  {/if}
  <h1 class="mb-4 text-3xl font-bold text-primary-900">{$t('mailouts.new')}</h1>

  {#if loadFailed}
    <Alert type="error">
      <p class="mb-2">{$t('mailouts.loadError')}</p>
      <Button size="sm" variant="secondary" onclick={load}>{$t('mailouts.retry')}</Button>
    </Alert>
  {:else if !setup || !event}
    <p class="text-neutral-600">{$t('mailouts.loading')}</p>
  {:else}
    <div class="space-y-4">
      {#if setup.blocked && step < 3}<BlockedNotice reason={setup.blocked} />{/if}

      <MailoutStep
        number={1}
        title={$t('mailouts.who.title')}
        current={step}
        {reached}
        summary={audience
          ? `${audience.sentence}. ${$t('mailouts.addresses', { values: { count: audience.addresses } })}.`
          : ''}
        onedit={() => show(1)}
      >
        <KindPicker {kind} informationClosed={setup.information_closed} onchange={chooseKind} />
        {#if kind === 'information'}
          <FilterPicker {setup} {criteria} {canManage} onchange={choose} onmanage={() => (managing = true)} />
        {/if}
        <!-- Its height stays while a new count is on its way, so nothing jumps. -->
        <div class="min-h-[180px]" aria-busy={!audience}>
          {#if audience}
            <AudienceSummary {audience} note={kind === 'invitation' || criteria.status?.includes('cancelled') ? '' : $t('mailouts.who.noCancelled')} />
          {:else if !whoError}
            <p class="text-neutral-600">{$t('mailouts.loading')}</p>
          {/if}
          {#if whoError}<p role="alert" class="mt-3 font-semibold text-danger-700">{whoError}</p>{/if}
        </div>
        {#if canManage && audience && kind === 'information'}
          <SaveFilter
            eventId={event.id}
            {setup}
            {criteria}
            {baseId}
            onsaved={async (id) => {
              baseId = id;
              await refreshSetup();
            }}
          />
        {/if}
        <!-- In reach on a phone however long the list is, with the live count. -->
        <div class="sticky bottom-0 z-10 -mx-4 px-4 py-3 bg-white">
          <Button fullWidth class="min-h-12" disabled={!audience} onclick={continueToText}>
            {audience
              ? $t('mailouts.who.continue', { values: { count: audience.people } })
              : $t('mailouts.loading')}
          </Button>
        </div>
      </MailoutStep>

      <MailoutStep
        number={2}
        title={$t('mailouts.what.title')}
        current={step}
        {reached}
        summary={preview?.example?.subject}
        onedit={() => show(2)}
      >
        <WriteStep {kind} bind:subject bind:body busy={saving} error={writeError} oncontinue={continueToCheck} />
      </MailoutStep>

      <MailoutStep number={3} title={$t('mailouts.check.title')} current={step} {reached}>
        {#if preview && draftId}
          <CheckStep {draftId} {kind} eventName={event.name} {preview} {sending} error={sendError} onexample={showExample} onsend={send} />
        {/if}
      </MailoutStep>
    </div>
  {/if}
</div>

{#if managing && setup && event}
  <ManageFilters eventId={event.id} saved={setup.saved} onchanged={refreshSetup} onclose={() => (managing = false)} />
{/if}
