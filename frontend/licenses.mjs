/** Include installed dependency notices in the offline client, including 3Dmol and ECharts. */
import { copyFileSync, readFileSync, writeFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const lock = JSON.parse(readFileSync('package-lock.json', 'utf8'))
const notices = []
for (const [folder, meta] of Object.entries(lock.packages)) {
  if (!folder || meta.dev || meta.optional) continue
  const name = folder.split('node_modules/').at(-1)
  const files = readdirSync(folder, { withFileTypes: true })
    .filter(f => f.isFile() && /^(license|notice|copying)(\..+)?$/i.test(f.name))
  const lines = [name + ' ' + meta.version + ' · ' + meta.license]
  for (const file of files) lines.push(readFileSync(join(folder, file.name), 'utf8'))
  if (!files.length) {
    if (name !== 'lodash-unified') throw Error('Check license for ' + name)
    // The package is a single re-export. Its manifest identifies the author and MIT license.
    const manifest = JSON.parse(readFileSync(join(folder, 'package.json'), 'utf8'))
    lines.push(manifest.author + ' · MIT. See the MIT license text above.')
  }
  notices.push(lines.join('\n\n'))
}
writeFileSync('../client/src/cryox_client/static/THIRD_PARTY_NOTICES.txt', notices.join('\n\n' + '='.repeat(74) + '\n\n'))
// Ship the same standard-library probe as the Linux core, outside the served web root.
copyFileSync('../src/cryoxplorer/agent/node.py', '../client/src/cryox_client/remote_node.txt')
