export interface UsageData {
  sessionPct: number
  sessionReset: string
  weeklyPct: number
  weeklyReset: string
  scopedPct: number
  scopedLabel: string
  scopedReset: string
  todayTokens: number
  weekTokens: number
  todayCost: number
  weekCost: number
  todayMessages: number
  weekMessages: number
  activeSessions: number
  liveTokensPerMin: number
  isLive: boolean
  modelBreakdown: Array<{ model: string; tokens: number; cost: number }>
  topProjects: Array<{ name: string; tokens: number }>
  error: string
  lastRefresh: number
}

declare module 'claude-code' {
  interface PluginState {
    'usage-dashboard': {
      usage: Shaped<UsageData>
    }
  }
}
