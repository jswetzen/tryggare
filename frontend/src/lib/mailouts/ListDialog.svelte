<script lang="ts">
  /** A list on top of the page: a sheet from the bottom on a phone. */
  import type { Snippet } from 'svelte';
  import { t } from 'svelte-i18n';

  let { title, onclose, children }: { title: string; onclose: () => void; children: Snippet } = $props();

  function open(dialog: HTMLDialogElement) {
    dialog.showModal();
  }
</script>

<!-- The margins are forced: a parent's space-y would push the sheet to the top. -->
<dialog
  use:open
  {onclose}
  onclick={(event) => {
    // The dialog itself is only hit outside its content: on the backdrop.
    if (event.target === event.currentTarget) event.currentTarget.close();
  }}
  aria-labelledby="list-dialog-title"
  class="w-full max-w-xl max-h-[82dvh] p-0 mx-auto !mt-auto !mb-0 sm:!mb-auto rounded-card bg-white text-neutral-900 shadow-elevation-5 backdrop:bg-neutral-900/50"
>
  <div class="sticky top-0 flex items-center justify-between gap-3 px-4 py-3 bg-white border-b border-neutral-200">
    <h2 id="list-dialog-title" class="text-xl font-semibold">{title}</h2>
    <form method="dialog">
      <button
        class="min-h-11 px-4 rounded-button border border-neutral-400 font-semibold hover:bg-neutral-100 focus:outline-none focus:ring-2 focus:ring-primary-500"
      >
        {$t('common.close')}
      </button>
    </form>
  </div>
  <div class="px-4 pb-6">{@render children()}</div>
</dialog>
