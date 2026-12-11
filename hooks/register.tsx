import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { UsageData } from '../types'

const PANE = 'usage-dashboard'

const EMPTY: UsageData = {
  sessionPct: 0, sessionReset: '',
  weeklyPct: 0, weeklyReset: '',
  scopedPct: 0, scopedLabel: '', scopedReset: '',
  todayTokens: 0, weekTokens: 0,
  todayCost: 0, weekCost: 0,
  todayMessages: 0, weekMessages: 0,
  activeSessions: 0, liveTokensPerMin: 0, isLive: false,
  modelBreakdown: [], topProjects: [],
  error: '', lastRefresh: 0,
}

const usage = atom({ plugin: 'usage-dashboard', key: 'usage' } as const, EMPTY, {
  shape: 'usage-1',
})

async function refresh($: any) {
  const script = `${$.plugin.root}/hooks/collect.py`
  try {
    const { exitCode, stdout } = await $.process.run(
      ['python3', '-I', script],
      { timeout: 15_000 },
    )
    if (exitCode === 0 && stdout.trim()) {
      const data: UsageData = JSON.parse(stdout)
      await update($, usage, () => data)
    }
  } catch {}
}

function fmtTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`
  return String(n)
}

function bar(pct: number, width: number): string {
  const filled = Math.round((pct / 100) * width)
  return '█'.repeat(filled) + '░'.repeat(width - filled)
}

function progressBar(pct: number, width = 10): string {
  const filled = Math.round((pct / 100) * width)
  return '█'.repeat(filled) + '░'.repeat(width - filled)
}

function pctColor(pct: number): string {
  if (pct >= 90) return 'red'
  if (pct >= 50) return 'yellow'
  return 'green'
}

function warnLabel(pct: number): string {
  if (pct >= 95) return ' ⚠ tokens nearly exhausted!'
  if (pct >= 85) return ' ⚠ usage high'
  return ''
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'usage-dash',
      description: 'Show Claude usage dashboard in a pane',
    })

    await refresh($)
    $.clock.every(30_000, () => refresh($))

    return next(e)
  })

  on('command.run', { command: 'usage-dash' }, async ($) => {
    await $.ui.open({ id: PANE, title: 'Usage Dashboard' })
    await refresh($)
    return { text: 'Usage pane opened.' }
  })

  on('turn.complete', async ($, e, next) => {
    await refresh($)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const d = await read($, usage)
    if (!d || !d.lastRefresh) return next(e)

    const { Box, Text } = $.ui.resolve(e)

    return (
      <Box>
        <Text dimColor>{'Session: '}</Text>
        <Text color={pctColor(d.sessionPct)} bold>{d.sessionPct}{'% '}</Text>
        <Text color={pctColor(d.sessionPct)}>{progressBar(d.sessionPct)}</Text>
        {d.sessionReset ? <Text dimColor>{' resets in '}{d.sessionReset}</Text> : null}
        <Text>{'   '}</Text>
        <Text dimColor>{'Weekly: '}</Text>
        <Text color={pctColor(d.weeklyPct)} bold>{d.weeklyPct}{'% '}</Text>
        <Text color={pctColor(d.weeklyPct)}>{progressBar(d.weeklyPct)}</Text>
        {d.weeklyReset ? <Text dimColor>{' resets in '}{d.weeklyReset}</Text> : null}
        {d.isLive ? (
          <Text color="green">{'  ● '}{fmtTokens(d.liveTokensPerMin)}{' tok/min'}</Text>
        ) : null}
        {warnLabel(d.sessionPct) ? <Text color="red" bold>{warnLabel(d.sessionPct)}</Text> : null}
        {!warnLabel(d.sessionPct) && warnLabel(d.weeklyPct) ? <Text color="red" bold>{warnLabel(d.weeklyPct)}</Text> : null}
        {d.error ? <Text color="red">{'  ⚠ '}{d.error}</Text> : null}
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    const d = await read($, usage)

    if (!d || !d.lastRefresh) {
      return (
        <Box flexDirection="column">
          <Text dimColor>Loading usage data...</Text>
        </Box>
      )
    }

    const W = Math.min(30, Math.max(15, (e.viewport?.columns ?? 60) - 30))

    const modelRows = d.modelBreakdown.map(m => (
      <Text key={m.model}>
        {'  '}{m.model.padEnd(18)} {fmtTokens(m.tokens).padStart(8)} tok  ${m.cost.toFixed(3)}
      </Text>
    ))

    const projectRows = d.topProjects.map(p => (
      <Text key={p.name}>
        {'  '}{p.name.replace(/^-home-[^-]+-/, '').padEnd(28)} {fmtTokens(p.tokens)}
      </Text>
    ))

    return (
      <Box flexDirection="column">
        <Text bold> USAGE DASHBOARD </Text>
        <Text> </Text>

        <Text bold>Rate Limits</Text>
        <Box>
          <Text>  5h Session  </Text>
          <Text color={pctColor(d.sessionPct)}>{bar(d.sessionPct, W)}</Text>
          <Text bold> {d.sessionPct}%</Text>
          <Text dimColor> {d.sessionReset ? `resets ${d.sessionReset}` : ''}</Text>
        </Box>
        <Box>
          <Text>  7d Weekly   </Text>
          <Text color={pctColor(d.weeklyPct)}>{bar(d.weeklyPct, W)}</Text>
          <Text bold> {d.weeklyPct}%</Text>
          <Text dimColor> {d.weeklyReset ? `resets ${d.weeklyReset}` : ''}</Text>
        </Box>
        {d.scopedLabel ? (
          <Box>
            <Text>  {d.scopedLabel.padEnd(12)}</Text>
            <Text color={pctColor(d.scopedPct)}>{bar(d.scopedPct, W)}</Text>
            <Text bold> {d.scopedPct}%</Text>
            <Text dimColor> {d.scopedReset ? `resets ${d.scopedReset}` : ''}</Text>
          </Box>
        ) : null}
        <Text> </Text>

        {d.isLive ? (
          <Box>
            <Text color="green" bold>  ● LIVE</Text>
            <Text> {fmtTokens(d.liveTokensPerMin)} tok/min</Text>
          </Box>
        ) : null}

        <Text bold>Session Stats</Text>
        <Text>  Messages   today {d.todayMessages}  ·  week {d.weekMessages}</Text>
        <Text>  Tokens     today {fmtTokens(d.todayTokens)}  ·  week {fmtTokens(d.weekTokens)}</Text>
        <Text>  Cost       today ${d.todayCost.toFixed(2)}  ·  week ${d.weekCost.toFixed(2)}</Text>
        <Text>  Sessions   {d.activeSessions} active</Text>
        <Text> </Text>

        {d.modelBreakdown.length > 0 ? (
          <Box flexDirection="column">
            <Text bold>Model Breakdown (week)</Text>
            {modelRows}
            <Text> </Text>
          </Box>
        ) : null}

        {d.topProjects.length > 0 ? (
          <Box flexDirection="column">
            <Text bold>Top Projects (today)</Text>
            {projectRows}
            <Text> </Text>
          </Box>
        ) : null}

        {d.error ? (
          <Text color="red">  ⚠ {d.error}</Text>
        ) : null}

        <Text dimColor>
          {'  '}Updated {new Date(d.lastRefresh * 1000).toLocaleTimeString()} · /usage-dash to reopen
        </Text>
      </Box>
    )
  })
}
