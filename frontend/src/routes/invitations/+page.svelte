<script lang="ts">
  /**
   * Where anybody can agree to invitations without registering for an event.
   * The link in the mail leads back here with a token after #, which stays out
   * of server logs. backend/mailouts/signup.py
   */
  import { onMount } from 'svelte';
  import { locale, t } from 'svelte-i18n';
  import { page } from '$app/stores';
  import { apiClient } from '$lib/api/client';
  import { postWithProofOfWork } from '$lib/api/proofOfWork';
  import LanguageSwitcher from '$lib/components/LanguageSwitcher.svelte';
  import { Button, Card, Input } from '$lib/components/ui';

  type Step = 'ask' | 'check' | 'confirm' | 'done' | 'expired' | 'closed';
  type Problem = 'needName' | 'needEmail' | 'tooMany' | 'error';

  let token = $state('');
  let step = $state<Step>('ask');
  let question = $state<{ label: string; help: string } | null>(null);
  let loadFailed = $state(false);
  let name = $state('');
  let email = $state('');
  let saving = $state(false);
  let problem = $state<Problem | null>(null);

  const status = (reason: unknown) => (reason as { status?: number } | null)?.status;

  const refusedEmail = (reason: unknown) =>
    Boolean((reason as { details?: { email?: unknown } } | null)?.details?.email);

  onMount(() => {
    token = $page.url.hash.slice(1);
    if (token) step = 'confirm';
  });

  // What the person reads is what is saved, so it follows the language.
  $effect(() => {
    if ($locale) void load();
  });

  async function load() {
    loadFailed = false;
    try {
      question = await apiClient.get<{ label: string; help: string }>('/invitations/');
    } catch (reason) {
      if (status(reason) === 404) step = 'closed';
      else loadFailed = true;
    }
  }

  async function send(post: () => Promise<unknown>, next: Step) {
    saving = true;
    problem = null;
    try {
      await post();
      step = next;
    } catch (reason) {
      if (status(reason) === 410) step = 'expired';
      else if (status(reason) === 429) problem = 'tooMany';
      else problem = refusedEmail(reason) ? 'needEmail' : 'error';
    } finally {
      saving = false;
    }
  }

  function ask(event: SubmitEvent) {
    event.preventDefault();
    problem = !name.trim() ? 'needName' : !/^\S+@\S+\.\S+$/.test(email.trim()) ? 'needEmail' : null;
    if (problem) {
      document.getElementById(problem === 'needName' ? 'invitations-name' : 'invitations-email')?.focus();
      return;
    }
    const answers = { name: name.trim(), email: email.trim() };
    void send(() => postWithProofOfWork('/invitations/', answers), 'check');
  }

  function startOver() {
    problem = null;
    step = 'ask';
  }
</script>

<svelte:head>
  <title>{$t('invitations.pageTitle')}</title>
</svelte:head>

{#snippet wording()}
  <p class="font-semibold text-neutral-900">{question?.label}</p>
  <p class="text-neutral-700">{question?.help}</p>
{/snippet}

{#snippet alert()}
  {#if problem}<p role="alert" class="font-semibold text-danger-700">{$t(`invitations.${problem}`)}</p>{/if}
{/snippet}

<div class="mx-auto max-w-xl sm:pt-6">
  <div class="mb-2 flex justify-end"><LanguageSwitcher /></div>
  <Card>
    <div class="space-y-4" aria-live="polite">
      {#if step === 'closed'}
        <p>{$t('invitations.closed')}</p>
      {:else if step === 'check'}
        <h1 class="text-2xl font-bold text-primary-900">{$t('invitations.checkTitle')}</h1>
        <p class="break-words">{$t('invitations.checkText', { values: { email: email.trim() } })}</p>
        <p class="text-neutral-600">{$t('invitations.checkHint')}</p>
        <Button variant="ghost" fullWidth class="min-h-12 border border-neutral-400" onclick={startOver}>{$t('invitations.again')}</Button>
      {:else if step === 'done'}
        <h1 class="text-2xl font-bold text-success-800">{$t('invitations.doneTitle')}</h1>
        <p>{$t('invitations.doneText')}</p>
      {:else if step === 'expired'}
        <p role="alert">{$t('invitations.expired')}</p>
        <Button fullWidth class="min-h-12" onclick={startOver}>{$t('invitations.askAgain')}</Button>
      {:else if !question}
        {#if loadFailed}
          <p role="alert">{$t('invitations.error')}</p>
          <Button class="min-h-12" onclick={load}>{$t('invitations.retry')}</Button>
        {:else}
          <p class="text-neutral-600">{$t('invitations.loading')}</p>
        {/if}
      {:else if step === 'confirm'}
        <h1 class="text-2xl font-bold text-primary-900">{$t('invitations.confirmTitle')}</h1>
        {@render wording()}
        {@render alert()}
        <Button fullWidth class="min-h-12" loading={saving} onclick={() => send(() => apiClient.post('/invitations/confirm/', { token }), 'done')}>
          {$t('invitations.confirm')}
        </Button>
      {:else}
        <h1 class="text-2xl font-bold text-primary-900">{$t('invitations.title')}</h1>
        {@render wording()}
        <form class="space-y-4" novalidate onsubmit={ask}>
          <div><Input id="invitations-name" label={$t('invitations.name')} bind:value={name} required /></div>
          <div><Input id="invitations-email" type="email" label={$t('invitations.email')} bind:value={email} required /></div>
          {@render alert()}
          <Button type="submit" fullWidth class="min-h-12" loading={saving}>{$t('invitations.submit')}</Button>
        </form>
      {/if}
      <p class="text-center text-sm">
        <a href="/privacy" target="_blank" rel="noopener" class="text-primary-600 hover:underline">{$t('invitations.privacy')}</a>
      </p>
    </div>
  </Card>
</div>
