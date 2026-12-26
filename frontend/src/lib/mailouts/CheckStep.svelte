<script lang="ts">
  /** The last look: who, the mail as one of them gets it, a test, and the send button. */
  import { t } from 'svelte-i18n';
  import { Button, Input } from '$lib/components/ui';
  import AudienceSummary from './AudienceSummary.svelte';
  import BlockedNotice from './BlockedNotice.svelte';
  import { fullName, mailoutApi, refusalCode, type Kind, type Preview } from './mailouts';

  interface Props {
    draftId: string;
    kind: Kind;
    eventName: string;
    preview: Preview;
    sending: boolean;
    error: string;
    onexample: (email: string) => void;
    onsend: () => void;
  }

  let { draftId, kind, eventName, preview, sending, error, onexample, onsend }: Props = $props();

  // Staff say so themselves: this is where an invitation would otherwise slip through.
  let isInformation = $state(false);
  let unconfirmed = $state(false);

  function send() {
    unconfirmed = kind === 'information' && !isInformation;
    if (unconfirmed) document.getElementById('is-information')?.focus();
    else onsend();
  }

  let testTo = $state('');
  let testing = $state(false);
  let testError = $state('');
  let testedTo = $state('');
  let captured = $state(false);

  async function sendTest(event: SubmitEvent) {
    event.preventDefault();
    const to = testTo.trim();
    testedTo = testError = '';
    if (!/^\S+@\S+\.\S+$/.test(to)) {
      testError = $t('mailouts.check.testInvalid');
      document.getElementById('test-to')?.focus();
      return;
    }
    testing = true;
    try {
      captured = (await mailoutApi.test(draftId, to)).captured ?? false;
      testedTo = to;
    } catch (reason) {
      if (refusalCode(reason) === 'opted_out') testError = $t('mailouts.check.testOptedOut', { values: { email: to } });
      else if ((reason as { status?: number } | null)?.status === 429) testError = $t('mailouts.check.testTooMany');
      else testError = $t('mailouts.check.testError');
    } finally {
      testing = false;
    }
  }
</script>

<AudienceSummary audience={preview} />

{#if preview.example}
  <div>
    <label for="example" class="block font-semibold mb-1.5">{$t('mailouts.check.example')}</label>
    <select
      id="example"
      value={preview.example.to}
      onchange={(event) => onexample(event.currentTarget.value)}
      class="w-full min-h-12 rounded-input border-neutral-400 bg-white focus:ring-2 focus:ring-primary-500 focus:border-primary-600"
    >
      {#each preview.reachable as person (person.email)}
        <option value={person.email}>{fullName(person)}</option>
      {/each}
    </select>
  </div>
  <div class="rounded-button border border-neutral-300 bg-white break-words">
    <div class="px-4 py-3 border-b border-neutral-200">
      <p class="text-sm text-neutral-600">{$t('mailouts.check.to', { values: { email: preview.example.to } })}</p>
      <p class="font-semibold">{preview.example.subject}</p>
    </div>
    <p class="p-4 whitespace-pre-wrap" data-testid="example-body">{preview.example.body}</p>
  </div>
{/if}

{#if preview.blocked}
  <BlockedNotice reason={preview.blocked} />
{:else}
  <form onsubmit={sendTest} novalidate class="pt-4 space-y-3 border-t border-neutral-200">
    <Input
      id="test-to"
      type="email"
      size="lg"
      label={$t('mailouts.check.testTo')}
      placeholder={$t('mailouts.check.testPlaceholder')}
      bind:value={testTo}
    />
    <Button type="submit" variant="ghost" fullWidth class="min-h-12 border border-neutral-400" loading={testing}>
      {$t('mailouts.check.testSend')}
    </Button>
    {#if testError}<p role="alert" class="font-semibold text-danger-700">{testError}</p>{/if}
    {#if testedTo}
      <p role="status" class="px-3.5 py-2.5 rounded-button font-semibold break-words {captured ? 'bg-warning-50 text-warning-800' : 'bg-success-100 text-success-800'}">
        {$t(captured ? 'mailouts.check.testCaptured' : 'mailouts.check.testSent', { values: { email: testedTo } })}
      </p>
    {/if}
  </form>
{/if}

<div class="pt-4 space-y-2 border-t border-neutral-200">
  {#if kind === 'information' && !preview.blocked}
    <label class="flex items-start gap-3 py-2 cursor-pointer">
      <input
        id="is-information"
        type="checkbox"
        bind:checked={isInformation}
        aria-describedby={unconfirmed && !isInformation ? 'is-information-error' : undefined}
        class="mt-0.5 w-5 h-5 rounded text-primary-600 border-neutral-500 focus:ring-2 focus:ring-primary-500"
      />
      <span>{$t('mailouts.check.isInformation', { values: { event: eventName } })}</span>
    </label>
    {#if unconfirmed && !isInformation}
      <p id="is-information-error" role="alert" class="font-semibold text-danger-700">
        {$t('mailouts.check.isInformationMissing')}
      </p>
    {/if}
  {/if}
  {#if preview.hours > 0 && !preview.blocked}
    <p class="font-semibold">{$t('mailouts.check.takesHours', { values: { hours: preview.hours } })}</p>
  {/if}
  {#if error}<p role="alert" class="font-semibold text-danger-700">{error}</p>{/if}
  <Button
    fullWidth
    class="min-h-12"
    loading={sending}
    disabled={preview.blocked !== null || preview.addresses === 0}
    onclick={send}
  >
    {$t('mailouts.check.send', { values: { count: preview.addresses } })}
  </Button>
  <p class="text-sm text-neutral-600">{$t('mailouts.check.noUndo')}</p>
</div>
