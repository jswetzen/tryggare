import { redirect } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';
import { PERMISSION, hasPermission } from '$lib/auth/permissions';

/** Same shape as the /reports guard; the API enforces the same permission. */
export const load: LayoutLoad = async ({ parent }) => {
  const { user } = await parent();
  if (!hasPermission(user, PERMISSION.viewRoster)) {
    throw redirect(302, '/?denied=roster');
  }
  return {};
};
