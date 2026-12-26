/**
 * The staff menu, as data.
 *
 * Groups follow *when* the work happens, not which table it touches: on the
 * day, handling registrations, preparing an event, looking after the system.
 * New screens join a group; the top level is meant to stay at four.
 *
 * Tasks that still live in Django admin are listed here too, so the menu shows
 * the whole product and an entry keeps its place when its screen is built:
 * replace `admin` with `href` and nothing else about the menu changes. See
 * docs/roadmap/staff_ui_plan.md for which tasks are worth moving.
 */
import { adminUrl } from '$lib/api/adminUrl';
import { PERMISSION, hasPermission, type SessionUser } from '$lib/auth/permissions';

interface MenuItem {
  /** Also the translation key, `nav.item.<id>`. */
  id: string;
  /** A screen in this app. */
  href?: string;
  /** A page in Django admin, shown only to users who can open that admin. */
  admin?: string;
  /** Leave out only for screens every signed-in user may open. */
  permission?: string;
}

interface MenuGroup {
  /** Also the translation key, `nav.group.<id>`. */
  id: string;
  items: MenuItem[];
}

export const MENU: MenuGroup[] = [
  {
    id: 'onSite',
    items: [
      { id: 'checkin', href: '/checkin' },
      { id: 'checkout', href: '/checkout' },
      { id: 'callList', href: '/call-list' },
      { id: 'printQueue', href: '/print-queue' }
    ]
  },
  {
    id: 'registrations',
    items: [
      { id: 'roster', href: '/roster', permission: PERMISSION.viewRoster },
      { id: 'mailouts', href: '/mailouts', permission: PERMISSION.viewMailouts },
      { id: 'bookings', admin: '/admin/registrations/registration/', permission: 'registrations.view_registration' },
      { id: 'payments', admin: '/admin/registrations/payment/', permission: 'registrations.view_payment' },
      { id: 'families', admin: '/admin/families/family/', permission: 'families.view_family' },
      { id: 'tickets', admin: '/admin/events/eventticket/', permission: 'events.view_eventticket' }
    ]
  },
  {
    id: 'events',
    items: [
      { id: 'allEvents', href: '/events', permission: PERMISSION.viewEventSetup },
      { id: 'reports', href: '/reports', permission: PERMISSION.viewReports },
      { id: 'sessions', admin: '/admin/events/session/', permission: 'events.view_session' },
      { id: 'ticketTypes', admin: '/admin/events/tickettype/', permission: 'events.view_tickettype' },
      { id: 'extras', admin: '/admin/events/extra/', permission: 'events.view_extra' },
      { id: 'promoCodes', admin: '/admin/events/promocode/', permission: 'events.view_promocode' }
    ]
  },
  {
    id: 'settings',
    items: [
      { id: 'import', href: '/import', permission: PERMISSION.viewImportSources },
      { id: 'users', admin: '/admin/accounts/adminuser/', permission: 'accounts.view_adminuser' },
      { id: 'roles', admin: '/admin/auth/group/', permission: 'auth.view_group' },
      { id: 'printers', admin: '/admin/printing/printer/', permission: 'printing.view_printer' },
      { id: 'mailProviders', admin: '/admin/notifications/mailprovider/', permission: 'notifications.view_mailprovider' },
      { id: 'mailTestMode', admin: '/admin/notifications/mailtestmode/', permission: 'notifications.view_mailtestmode' },
      { id: 'auditLog', admin: '/admin/checkins/auditlog/', permission: 'checkins.view_auditlog' },
      // Everything not listed above, so nothing becomes unreachable.
      { id: 'allAdmin', admin: '/admin/' }
    ]
  }
];

export interface NavItem {
  id: string;
  href: string;
  inAdmin: boolean;
}

export interface NavGroup {
  id: string;
  items: NavItem[];
}

/** The groups and items this user can open. A group with nothing in it is dropped. */
export function menuFor(user: Pick<SessionUser, 'permissions' | 'is_staff'> | null | undefined): NavGroup[] {
  if (!user) return [];
  const visible = (item: MenuItem) =>
    (item.href || user.is_staff) && (!item.permission || hasPermission(user, item.permission));
  return MENU.map((group) => ({
    id: group.id,
    items: group.items.filter(visible).map((item) => ({
      id: item.id,
      href: item.href ?? adminUrl(item.admin ?? '/admin/'),
      inAdmin: !item.href
    }))
  })).filter((group) => group.items.length > 0);
}

/** True on the item's own page and anything beneath it (/import/sources). */
export function isCurrent(item: NavItem, path: string): boolean {
  return !item.inAdmin && (path === item.href || path.startsWith(`${item.href}/`));
}

export function currentGroup(groups: NavGroup[], path: string): NavGroup | undefined {
  return groups.find((group) => group.items.some((item) => isCurrent(item, path)));
}
