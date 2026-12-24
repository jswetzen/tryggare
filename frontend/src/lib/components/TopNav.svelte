<script lang="ts">
  import { page } from '$app/stores';
  import { goto } from '$app/navigation';
  import { t } from 'svelte-i18n';
  import { currentGroup, isCurrent, type NavGroup } from '$lib/nav/menu';
  import NavLink from './NavLink.svelte';
  import SessionIndicator from './SessionIndicator.svelte';
  import LanguageSwitcher from './LanguageSwitcher.svelte';
  import Icon from './ui/Icon.svelte';
  import Logo from './ui/Logo.svelte';
  import Wordmark from './ui/Wordmark.svelte';

  interface Props {
    userName?: string;
    /** What this user can open, from `menuFor`. */
    menu?: NavGroup[];
    currentEvent?: string;
    currentSession?: string;
    sessionTime?: string;
    onChangeSession?: () => void;
  }

  let {
    userName = 'User',
    menu = [],
    currentEvent,
    currentSession,
    sessionTime,
    onChangeSession
  }: Props = $props();

  let mobileMenuOpen = $state(false);
  // On a phone one group is unfolded at a time, so the menu fits the screen
  // however many pages it grows to.
  let expandedGroup = $state<string | undefined>();
  let currentPath = $derived($page.url.pathname);
  let activeGroup = $derived(currentGroup(menu, currentPath));
  // Someone with a single group (a door volunteer) gets its pages directly:
  // one level is all they need, and check-in to check-out stays one tap.
  let flat = $derived(menu.length === 1);

  function toggleMobileMenu() {
    mobileMenuOpen = !mobileMenuOpen;
    expandedGroup = (activeGroup ?? menu[0])?.id;
  }

  function closeMobileMenu() {
    mobileMenuOpen = false;
  }

  function handleLogout() {
    goto('/logout');
  }
</script>

<nav class="bg-white border-b-2 border-neutral-300 shadow-sm">
  <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
    <!-- Top Bar -->
    <div class="flex justify-between items-center h-16">
      <!-- Logo/Title -->
      <div class="flex items-center">
        <a
          href="/checkin"
          class="flex items-center gap-2.5 rounded-button focus:outline-none focus:ring-2 focus:ring-primary-500 focus:ring-offset-2"
          aria-label={$t('nav.title')}
        >
          <Logo size={32} />
          <Wordmark class="text-xl" />
        </a>
      </div>

      <!-- Desktop Navigation -->
      <div class="hidden lg:flex items-center space-x-1">
        {#if flat}
          {#each menu[0].items as item (item.id)}
            <NavLink href={item.href} inAdmin={item.inAdmin} current={isCurrent(item, currentPath)}>
              {$t(`nav.item.${item.id}`)}
            </NavLink>
          {/each}
        {:else}
          {#each menu as group (group.id)}
            <!-- A group opens on its first page; the rest are in the row below. -->
            <NavLink href={group.items[0].href} current={group.id === activeGroup?.id}>
              {$t(`nav.group.${group.id}`)}
            </NavLink>
          {/each}
        {/if}

        <div class="border-l border-neutral-300 pl-3 ml-1 flex items-center space-x-3">
          <span class="hidden xl:inline text-sm text-neutral-600">
            {$t('nav.welcomeMobile')}, <span class="font-semibold text-primary-900">{userName}</span>
          </span>
          <button
            onclick={handleLogout}
            class="text-sm text-danger-600 font-semibold hover:underline whitespace-nowrap"
          >
            {$t('nav.logout')}
          </button>
          <LanguageSwitcher />
        </div>
      </div>

      <!-- Mobile menu button -->
      <div class="lg:hidden">
        <button
          onclick={toggleMobileMenu}
          class="inline-flex items-center justify-center p-2 rounded-button text-neutral-700 hover:bg-neutral-100 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-primary-500"
          aria-expanded={mobileMenuOpen}
        >
          <span class="sr-only">{$t('nav.openMenu')}</span>
          {#if !mobileMenuOpen}
            <!-- Hamburger icon -->
            <svg class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
          {:else}
            <!-- Close icon -->
            <svg class="h-6 w-6" fill="none" viewBox="0 0 24 24" stroke="currentColor">
              <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          {/if}
        </button>
      </div>
    </div>

    <!-- Pages of the current group. One page alone needs no row of its own. -->
    {#if !flat && activeGroup && activeGroup.items.length > 1}
      <div
        class="hidden lg:flex flex-wrap items-center gap-1 border-t border-neutral-200 py-1.5 text-sm"
        role="group"
        aria-label={$t(`nav.group.${activeGroup.id}`)}
      >
        {#each activeGroup.items as item (item.id)}
          <NavLink level="page" href={item.href} inAdmin={item.inAdmin} current={isCurrent(item, currentPath)}>
            {$t(`nav.item.${item.id}`)}
          </NavLink>
        {/each}
      </div>
    {/if}

    <!-- Session Indicator (minimal, only shown if session is active) -->
    {#if currentEvent && currentSession && sessionTime}
      <div class="py-2">
        <SessionIndicator
          eventName={currentEvent}
          sessionName={currentSession}
          {sessionTime}
          {onChangeSession}
        />
      </div>
    {/if}
  </div>

  <!-- Mobile menu -->
  {#if mobileMenuOpen}
    <div class="lg:hidden border-t border-neutral-200">
      <div class="px-2 pt-2 pb-3 space-y-1">
        {#each menu as group (group.id)}
          {@const expanded = flat || group.id === expandedGroup}
          {#if !flat}
            <button
              type="button"
              onclick={() => (expandedGroup = expanded ? undefined : group.id)}
              aria-expanded={expanded}
              class="flex w-full items-center justify-between px-3 py-3 rounded-button font-semibold text-primary-900 hover:bg-neutral-100 focus:outline-none focus:ring-2 focus:ring-inset focus:ring-primary-500"
            >
              {$t(`nav.group.${group.id}`)}
              <Icon name={expanded ? 'chevron-up' : 'chevron-down'} size="sm" class="text-neutral-500" />
            </button>
          {/if}
          {#if expanded}
            <div role="group" aria-label={$t(`nav.group.${group.id}`)} class={flat ? '' : 'pl-3 pb-2'}>
              {#each group.items as item (item.id)}
                <NavLink
                  href={item.href}
                  inAdmin={item.inAdmin}
                  current={isCurrent(item, currentPath)}
                  onclick={closeMobileMenu}
                >
                  {$t(`nav.item.${item.id}`)}
                </NavLink>
              {/each}
            </div>
          {/if}
        {/each}
      </div>
      <div class="pt-4 pb-3 border-t border-neutral-200">
        <div class="px-5">
          <div class="mb-3">
            <LanguageSwitcher align="left" />
          </div>
          <div class="text-sm text-neutral-600 mb-2">
            {$t('nav.loggedInAs')} <span class="font-semibold text-primary-900">{userName}</span>
          </div>
          <button
            onclick={() => {
              closeMobileMenu();
              handleLogout();
            }}
            class="w-full text-left px-3 py-2 rounded-button text-danger-600 font-semibold hover:bg-danger-50"
          >
            {$t('nav.logout')}
          </button>
        </div>
      </div>
    </div>
  {/if}
</nav>
