import { expect, it } from 'vitest';
import { load } from './+layout';
import { PERMISSION } from '$lib/auth/permissions';

const visit = (user: unknown) => (load as (event: never) => unknown)({ parent: async () => ({ user }) } as never);

it('lets a coordinator in and sends a volunteer home with an explanation', async () => {
  await expect(visit({ permissions: [PERMISSION.viewMailouts] })).resolves.toEqual({});
  await expect(visit({ permissions: [] })).rejects.toMatchObject({ location: '/?denied=mailouts' });
});

it('leaves a signed-out visitor to the root layout, which remembers the way back', async () => {
  await expect(visit(null)).resolves.toEqual({});
});
