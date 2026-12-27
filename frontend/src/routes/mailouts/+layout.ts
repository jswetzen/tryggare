import { redirect } from '@sveltejs/kit';
import type { LayoutLoad } from './$types';
import { PERMISSION, hasPermission } from '$lib/auth/permissions';

/**
 * Same shape as the /events guard: the API enforces the permission itself, and
 * a signed-out visitor passes because the root layout is already sending them
 * to /login with the way back here.
 */
export const load: LayoutLoad = async ({ parent }) => {
  const { user } = await parent();
  if (user && !hasPermission(user, PERMISSION.viewMailouts)) {
    throw redirect(302, '/?denied=mailouts');
  }
  return {};
};
