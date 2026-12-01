// Fails if openapi.yaml (generated) does not match what `redocly bundle` produces from src/.
// Run with: npm run check   (also used by `make api-check` and CI)
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const normalise = (text) => text.replace(/\r\n/g, '\n')
const temporaryDirectory = mkdtempSync(join(tmpdir(), 'qscope-api-'))
const freshBundlePath = join(temporaryDirectory, 'openapi.yaml')

try {
  // Run the CLI with the current Node binary: no shell, so it behaves the same on every OS.
  execFileSync(
    process.execPath,
    ['node_modules/@redocly/cli/bin/cli.js', 'bundle', 'src/openapi.yaml', '--output', freshBundlePath],
    { stdio: 'ignore' },
  )
  const committed = normalise(readFileSync('openapi.yaml', 'utf8'))
  const fresh = normalise(readFileSync(freshBundlePath, 'utf8'))
  if (committed !== fresh) {
    console.error(
      'docs/api/openapi.yaml is out of date with docs/api/src/.\n' +
        'Edit files under docs/api/src/ (never openapi.yaml itself), then run: make api-bundle',
    )
    process.exitCode = 1
  } else {
    console.log('docs/api/openapi.yaml matches docs/api/src/.')
  }
} finally {
  rmSync(temporaryDirectory, { recursive: true, force: true })
}
