<script lang="ts">
  import { t } from 'svelte-i18n';
  import { Badge } from '$lib/components/ui';
  import { adminUrl, registrationAdminUrl } from '$lib/api/adminUrl';
  import { formatKronor } from './roster';
  import type { BookingStatus, RosterFamily, RosterPerson, RosterTicket } from './roster';

  interface Props {
    family: RosterFamily;
    /** Links into Django admin, for the few users who can open it. */
    canOpenBooking?: boolean;
    canChangeTicket?: boolean;
  }

  let { family, canOpenBooking = false, canChangeTicket = false }: Props = $props();

  // Green is reserved for the one state where nothing is left to do.
  const STATUS_COLOR: Record<BookingStatus, 'success' | 'warning' | 'info' | 'secondary'> = {
    confirmed: 'success',
    pending_payment: 'warning',
    pending_verification: 'info',
    pending_review: 'info',
    cancelled: 'secondary'
  };

  function ticketLabel(ticket: RosterTicket): string {
    const type = ticket.type_name ?? $t('roster.untypedTicket');
    return ticket.session_name ? `${type} (${ticket.session_name})` : type;
  }

  // The ticket list in admin is where the guarded "change ticket type" action is.
  function ticketAdminUrl(person: RosterPerson): string {
    return adminUrl(`/admin/events/eventticket/?q=${encodeURIComponent(person.name)}`);
  }
</script>

<article class="bg-white rounded-card border-2 border-neutral-300 overflow-hidden" data-testid="roster-family">
  <header class="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
    <h2 class="text-lg font-semibold text-primary-900">{family.name || $t('roster.unnamedFamily')}</h2>
    {#if family.owed}
      <Badge color="danger" variant="soft">
        {$t('roster.owes', { values: { amount: formatKronor(family.owed) } })}
      </Badge>
    {/if}
  </header>

  <ul class="border-t border-neutral-200 divide-y divide-neutral-200">
    {#each family.people as person (person.id)}
      <li class="px-4 py-2 sm:grid sm:grid-cols-2 sm:gap-4">
        <div class="flex items-baseline gap-2">
          <span class="font-medium text-neutral-900">{person.name}</span>
          {#if person.age !== null}
            <span class="text-sm text-neutral-600">{$t('roster.age', { values: { age: person.age } })}</span>
          {:else if person.is_child}
            <span class="text-sm text-neutral-600">{$t('roster.ageUnknown')}</span>
          {/if}
        </div>
        <div class="text-sm text-neutral-700">
          {#each person.tickets as ticket (ticket.id)}
            <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span class={ticket.cancelled ? 'line-through text-neutral-500' : ''}>{ticketLabel(ticket)}</span>
              {#if ticket.age_mismatch}
                <Badge color="warning" variant="soft" size="sm">{$t('roster.ageMismatch')}</Badge>
                {#if canChangeTicket && !ticket.session_name}
                  <a class="font-semibold text-primary-700 hover:underline" href={ticketAdminUrl(person)}>
                    {$t('roster.changeTicket')}
                  </a>
                {/if}
              {/if}
            </div>
          {:else}
            <span class="text-neutral-500">
              {$t(person.guardian_only ? 'roster.guardianOnly' : 'roster.noTicket')}
            </span>
          {/each}
        </div>
      </li>
    {/each}
  </ul>

  <footer class="border-t border-neutral-200 bg-neutral-50 px-4 py-2 space-y-2 text-sm text-neutral-700">
    {#each family.bookings as booking (booking.id)}
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Badge color={STATUS_COLOR[booking.status]} variant="soft" size="sm">
          {$t(`roster.status.${booking.status}`)}
        </Badge>
        <span>{$t('roster.reference')} <span class="font-semibold">{booking.reference_code}</span></span>
        {#if family.bookings.length > 1 && Number(booking.balance) > 0}
          <span>{$t('roster.owes', { values: { amount: formatKronor(booking.balance ?? 0) } })}</span>
        {/if}
        {#if Number(booking.balance) < 0}
          <span>{$t('roster.credit', { values: { amount: formatKronor(-Number(booking.balance)) } })}</span>
        {/if}
        <a class="text-primary-700 hover:underline break-all" href="mailto:{booking.contact_email}">
          {booking.contact_email}
        </a>
        {#if canOpenBooking}
          <a class="font-semibold text-primary-700 hover:underline" href={registrationAdminUrl(booking.id)}>
            {$t('roster.openBooking')}
          </a>
        {/if}
      </div>
    {:else}
      <span class="text-neutral-500">{$t('roster.noBooking')}</span>
    {/each}
  </footer>
</article>
