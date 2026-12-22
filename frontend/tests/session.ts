import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createInterface } from 'node:readline'
import { expect, test as base } from '@playwright/test'

export const test = base.extend<{ launch: string; serverEnv: NodeJS.ProcessEnv }>({
  serverEnv: {},
  launch: async ({ serverEnv }, use) => {
    const root = await mkdtemp(join(tmpdir(), 'matcsg-test-'))
    const app = process.env.MATCSG_WORKBENCH_EXECUTABLE
    const args = app ? [] : ['-m', 'matcsg_client.launcher']
    const server = spawn(app || process.env.MATCSG_WORKBENCH_PYTHON || 'python', [...args, '--no-browser', '--data-dir', root], {
      stdio: ['ignore', 'pipe', 'inherit'], env: { ...process.env, ...serverEnv },
    })
    try {
      const lines = createInterface({ input: server.stdout })
      for await (const line of lines) {
        const match = line.match(/http:\/\/127\.0\.0\.1:\d+\/#session=\S+/)
        if (match) {
          await use(match[0])
          return
        }
      }
      throw Error('Local client exited before startup')
    } finally {
      if (server.exitCode === null && !server.signalCode) {
        const closed = once(server, 'exit')
        server.kill(process.platform === 'win32' ? 'SIGTERM' : 'SIGINT')
        const timer = setTimeout(() => server.kill('SIGKILL'), 10_000)
        await closed
        clearTimeout(timer)
      }
      await rm(root, { recursive: true, force: true })
    }
  },
})
export { expect }
