import { describe, it, expect } from 'vitest';
import { MENU, currentGroup, isCurrent, menuFor } from './menu';
import en from '$lib/i18n/locales/en.json';
import sv from '$lib/i18n/locales/sv.json';

const ids = (user: Parameters<typeof menuFor>[0]) =>
  Object.fromEntries(menuFor(user).map((group) => [group.id, group.items.map((item) => item.id)]));

const everyPermission = MENU.flatMap((group) => group.items.flatMap((item) => item.permission ?? []));

describe('menuFor', () => {
  it('gives a volunteer the on-site screens only', () => {
    // The Volontär role does hold some view permissions; without is_staff the
    // admin pages behind them would just be a login wall.
    const volunteer = { is_staff: false, permissions: ['families.view_family', 'registrations.view_payment'] };
    expect(ids(volunteer)).toEqual({ onSite: ['checkin', 'checkout', 'callList', 'printQueue'] });
  });

  it('gives a coordinator the app screens and no Django admin links', () => {
    expect(ids({ is_staff: false, permissions: everyPermission })).toEqual({
      onSite: ['checkin', 'checkout', 'callList', 'printQueue'],
      registrations: ['roster', 'mailouts'],
      events: ['allEvents', 'reports'],
      settings: ['import']
    });
  });

  it('gives an administrator only the admin pages their permissions cover', () => {
    const menu = ids({ is_staff: true, permissions: ['events.view_session'] });
    expect(menu.events).toEqual(['sessions']);
    expect(menu.settings).toEqual(['allAdmin']);
    expect(menu.registrations).toBeUndefined();
  });

  it('shows nothing when signed out', () => {
    expect(menuFor(null)).toEqual([]);
  });
});

describe('current page', () => {
  const groups = menuFor({ is_staff: true, permissions: everyPermission });

  it('finds the group from a page beneath an entry', () => {
    expect(currentGroup(groups, '/import/sources')?.id).toBe('settings');
    expect(currentGroup(groups, '/')).toBeUndefined();
  });

  it('does not mistake /checkout-compare for /checkout', () => {
    const checkout = groups[0].items[1];
    expect(isCurrent(checkout, '/checkout')).toBe(true);
    expect(isCurrent(checkout, '/checkout-compare')).toBe(false);
  });
});

it('has a name for every group and entry in both languages', () => {
  for (const { nav } of [en, sv]) {
    expect(Object.keys(nav.group).sort()).toEqual(MENU.map((group) => group.id).sort());
    expect(Object.keys(nav.item).sort()).toEqual(MENU.flatMap((g) => g.items.map((i) => i.id)).sort());
  }
});
