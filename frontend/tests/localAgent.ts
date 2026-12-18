import { mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test as base, expect } from './session'

export const test = base.extend({
  serverEnv: async ({ }, use) => {
    const root = await mkdtemp(join(tmpdir(), 'cryox-setup-'))
    try {
      const config = join(root, 'agent.json')
      await writeFile(config, JSON.stringify({ workspace: join(root, 'work'), models: {}, supervisor: 'session' }), { mode: 0o600 })
      await writeFile(join(root, 'test.model'), 'fixture', { mode: 0o600 })
      await use({ CRYOX_AGENT_CONFIG: config, TEST_ROOT: root })
    } finally { await rm(root, { recursive: true, force: true }) }
  },
})

export { expect }
