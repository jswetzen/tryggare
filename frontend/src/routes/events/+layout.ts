import { redirect } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';
import { PERMISSION, hasPermission } from '$lib/auth/permissions';

/**
 * Same shape as the /reports guard; the API enforces the permissions itself.
 * A signed-out visitor passes: the root layout is already sending them to
 * /login with the way back here, which a second redirect would lose.
 */
export const load: LayoutLoad = async ({ parent }) => {
  const { user } = await parent();
  if (user && !hasPermission(user, PERMISSION.viewEventSetup)) {
    throw redirect(302, '/?denied=events');
  }
  return {};
};
