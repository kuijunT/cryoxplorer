import { computed } from 'vue'
import { theme } from '../stores/workspace'

// ECharts renders on canvas. Read the same tokens as the surrounding HTML after a theme change.
export const chartColors = computed(() => {
  const dark = theme.value === 'dark'
  const style = getComputedStyle(document.documentElement)
  const css = (name: string) => style.getPropertyValue(name).trim()
  return {
    text: css('--text'), muted: css('--muted'), grid: css('--edge'), surface: css('--surface'),
    series: css('--series'), remaining: css('--bar-track'), generated: css('--green'),
    bar: dark ? '#829aed' : '#657ee0', emphasis: dark ? '#b3c5ff' : '#354eb8',
    selection: dark ? '#ffb577' : '#ce6c33', failed: dark ? '#dfa477' : '#dc9764',
    area: dark ? '#2e3a60' : '#e6ebff',
  }
})
