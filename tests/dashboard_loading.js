// Runs dashboard.html's script against a web server that drops requests, as `python3 -m http.server`
// does when too many arrive at once. Prints what the page loaded as JSON; tests/test_dashboard.py checks it.
const fs = require('fs')
const vm = require('vm')

const JOBS = Array.from({ length: 30 }, (_, i) => `${String(i + 1).padStart(3, '0')}-job`)
let open = 0
let peak = 0
let dropping = false
let listingDown = false

async function fetchStub(url) {
  peak = Math.max(peak, ++open)
  await new Promise((done) => setTimeout(done, 1))
  open--
  if (listingDown || (dropping && url.endsWith('job.json') && Number(url.match(/\d+/)[0]) % 2)) throw new TypeError('Failed to fetch')
  if (url === 'jobs/') return { ok: true, status: 200, text: async () => [...JOBS, 'learning'].join('\n') }
  const id = url.split('/')[1]
  if (!JOBS.includes(id)) return { ok: false, status: 404, text: async () => '' }
  return { ok: true, status: 200, text: async () => JSON.stringify({ id, stage: 'build', round: 1 }) }
}

class DOMParser {
  parseFromString(text) {
    return { querySelectorAll: () => text.split('\n').map((id) => ({ getAttribute: () => `${id}/` })) }
  }
}

const element = { addEventListener() {}, classList: { add() {}, remove() {} }, setAttribute() {} }
const context = vm.createContext({
  DOMParser, URL, console, fetch: fetchStub, setTimeout,
  setInterval() {},
  document: { getElementById: () => element, addEventListener() {}, querySelector: () => element, body: element },
})
const script = fs.readFileSync(process.argv[2], 'utf8').match(/<script>([\s\S]*)<\/script>/)[1]
// Leave out the first poll: this drives loadJobs itself.
vm.runInContext(script.replace(/\npoll\(\)\nsetInterval\([^\n]*\n/, '\n'), context)

async function main() {
  const load = async () => (await vm.runInContext('loadJobs()', context)).length
  const first = await load()
  dropping = true
  const dropped = await load()
  listingDown = true
  const down = await load().catch(() => 'error')
  console.log(JSON.stringify({ first, dropped, down, peak }))
}
main()
