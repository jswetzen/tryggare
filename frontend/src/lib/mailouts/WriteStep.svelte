<script lang="ts">
  /** Subject and text. The writer sees the fill-ins in their own language; what is kept is the stored form. */
  import { t } from 'svelte-i18n';
  import { Button } from '$lib/components/ui';
  import { FILL_INS, toShown, toStored, unknownFillIn, type FillIn, type Kind } from './mailouts';
  import { fillInWords } from './words';

  interface Props {
    kind: Kind;
    subject: string;
    body: string;
    busy: boolean;
    error: string;
    oncontinue: () => void;
  }

  let { kind, subject = $bindable(), body = $bindable(), busy, error, oncontinue }: Props = $props();

  let problem = $state('');
  let bodyInput = $state<HTMLTextAreaElement | null>(null);

  function insert(key: FillIn) {
    if (!bodyInput) return;
    bodyInput.focus();
    bodyInput.setRangeText(`{${$fillInWords[key]}}`, bodyInput.selectionStart, bodyInput.selectionEnd, 'end');
    body = toStored(bodyInput.value, $fillInWords);
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    const unknown = unknownFillIn(subject) ?? unknownFillIn(body);
    const missing = !subject.trim() ? 'subject' : !body.trim() ? 'body' : null;
    if (missing) problem = $t(`mailouts.what.${missing}Missing`);
    else if (unknown) problem = $t('mailouts.what.unknown', { values: { name: unknown } });
    else problem = '';
    if (!problem) oncontinue();
    else document.getElementById(missing === 'subject' || unknownFillIn(subject) ? 'mail-subject' : 'mail-body')?.focus();
  }

  const FIELD =
    'w-full rounded-input border-neutral-400 bg-white text-base focus:ring-2 focus:ring-primary-500 focus:border-primary-600';
</script>

<form onsubmit={submit} class="space-y-4">
  <p class="text-sm text-neutral-600">{$t(`mailouts.what.about.${kind}`)}</p>
  <div>
    <label for="mail-subject" class="block font-semibold mb-1.5">{$t('mailouts.what.subject')}</label>
    <input
      id="mail-subject"
      type="text"
      maxlength="200"
      autocomplete="off"
      value={toShown(subject, $fillInWords)}
      oninput={(event) => (subject = toStored(event.currentTarget.value, $fillInWords))}
      class="{FIELD} min-h-12"
    />
  </div>
  <div>
    <label for="mail-body" class="block font-semibold mb-1.5">{$t('mailouts.what.body')}</label>
    <textarea
      id="mail-body"
      rows="9"
      maxlength="20000"
      bind:this={bodyInput}
      value={toShown(body, $fillInWords)}
      oninput={(event) => (body = toStored(event.currentTarget.value, $fillInWords))}
      class={FIELD}
    ></textarea>
  </div>
  <div role="group" aria-labelledby="fill-ins">
    <span id="fill-ins" class="block font-semibold mb-1.5">{$t('mailouts.what.insert')}</span>
    <div class="flex flex-wrap gap-2">
      {#each FILL_INS as key}
        <Button variant="ghost" class="min-h-11 border border-neutral-400" onclick={() => insert(key)}>
          {$t(`mailouts.fill.${key}`)}
        </Button>
      {/each}
    </div>
    <p class="mt-1.5 text-sm text-neutral-600">{$t('mailouts.what.insertHint')}</p>
  </div>
  <p class="text-sm text-neutral-600">{$t('mailouts.what.health')}</p>
  {#if problem || error}<p role="alert" class="font-semibold text-danger-700">{problem || error}</p>{/if}
  <Button type="submit" fullWidth class="min-h-12" loading={busy}>{$t('mailouts.what.continue')}</Button>
</form>
