/**
 * Loads the chat for a page that shows an event: the registration preview and
 * the event page. Both open the same conversation and draft, which live on the
 * server, so moving between the two pages loses nothing.
 */
import { assistantApi } from '$lib/api/assistantService';
import type { AssistantStore } from './assistantStore';

export interface Chat {
  Host: typeof import('./AssistantHost.svelte').default;
  store: AssistantStore;
}

/** Calls `onready` once the chat can be rendered. Returns the teardown for an `$effect`. */
export function mountChat(
  eventId: string,
  { onready, ondraft }: { onready: (chat: Chat | null) => void; ondraft: () => void }
): () => void {
  let cancelled = false;
  let teardown = () => {};
  Promise.all([import('./AssistantHost.svelte'), import('./assistantStore')])
    .then(([host, mod]) => {
      if (cancelled) return;
      const store = mod.createAssistantStore({
        eventId,
        fetchConversation: () => assistantApi.getConversation(eventId),
        fetchFeatureRequests: () => assistantApi.listFeatureRequests(eventId).then((r) => r.drafts)
      });
      const off = store.onDraftUpdated(ondraft);
      store.connect();
      teardown = () => {
        off();
        store.disconnect();
      };
      onready({ Host: host.default, store });
    })
    .catch((err) => console.error('Could not load the assistant:', err));
  return () => {
    cancelled = true;
    teardown();
    onready(null);
  };
}
