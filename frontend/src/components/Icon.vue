<script setup lang="ts">
defineProps<{ name: string; size?: number }>()
const paths: Record<string, string> = {
  edit: 'm15 5 4 4 M4 20l5-1 12-12a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z',
  folder: 'M3 6a2 2 0 0 1 2-2h5l2.5 3H19a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2Z M3 10h18',
  overview: 'M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1z M15 3h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1V4q0-1 1-1Z M4 14h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1v-5q0-1 1-1Z M15 14h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1v-5q0-1 1-1Z',
  experiments: 'M8 3h8 M9.5 3v6l-5.9 9.4A1.7 1.7 0 0 0 5.1 21h13.8a1.7 1.7 0 0 0 1.5-2.6L14.5 9V3 M6.5 14.2q2.4-1.3 5.5 0t5.5 0',
  analysis: 'M3 3v16a2 2 0 0 0 2 2h16 M8 16v-4 M13 16V5 M18 16V9',
  viewer: 'm12 2 9 5v10l-9 5-9-5V7z M3 7l9 5 9-5 M12 12v10',
  environments: 'M4.5 3.5h15q2 0 2 2v3q0 2-2 2h-15q-2 0-2-2v-3q0-2 2-2Z M4.5 13.5h15q2 0 2 2v3q0 2-2 2h-15q-2 0-2-2v-3q0-2 2-2Z M6.5 7h.4 M6.5 17h.4',
  templates: 'M6.5 2.5h8l5 5v12q0 2-2 2h-11q-2 0-2-2v-15q0-2 2-2Z M14 3v5h5 M8.5 12h7 M8.5 16h4.5',
  logs: 'M4.5 4h15q2 0 2 2v12q0 2-2 2h-15q-2 0-2-2V6q0-2 2-2Z M7 9l3 3-3 3 M13 15h4',
  settings: 'm9.5 4 .8-2h3.4l.8 2 2.8 1.6 2.2-.3 1.7 3-1.4 1.8v3.7l1.4 1.9-1.7 3-2.2-.3-2.8 1.6-.8 2h-3.4l-.8-2-2.8-1.6-2.2.3-1.7-3 1.4-1.9v-3.7L2.8 8.3l1.7-3 2.2.3z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  layers: 'M12 2.5 22 8l-10 5.5L2 8z M2 12l10 5.5L22 12 M2 16l10 5.5L22 16',
  info: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0 M12 11v5 M12 7.6v.3',
  minus: 'M5 12h14',
  light: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0 M12 2v2 M12 20v2 M2 12h2 M20 12h2 M5 5l1.4 1.4 M17.6 17.6 19 19 M5 19l1.4-1.4 M17.6 6.4 19 5',
  dark: 'M20.6 14.6A9 9 0 0 1 9.4 3.4a9 9 0 1 0 11.2 11.2Z',
  enter: 'M20 5v9H4 M9 9l-5 5 5 5',
  histogram: 'M4 19v-6 M9.3 19V4 M14.7 19V9 M20 19v-4',
  trend: 'm2 6 7 7 4-4 9 9 M16 18h6v-6',
  scatter: 'M4 16h.1 M8 9h.1 M11 14h.1 M15 6h.1 M17 12h.1 M20 17h.1',
  plus: 'M12 5v14 M5 12h14', arrow: 'm9 6 6 6-6 6', down: 'm6 9 6 6 6-6',
  right: 'M4 12h16 M14 6l6 6-6 6', back: 'M20 12H4 M10 6l-6 6 6 6',
  refresh: 'M20 10a8 8 0 0 0-14-3L4 9 M4 4v5h5 M4 14a8 8 0 0 0 14 3l2-2 M20 20v-5h-5',
  close: 'M6 6l12 12 M18 6 6 18', check: 'm5 12 4 4L19 6',
  menu: 'M5 3.5h14q2.5 0 2.5 2.5v12q0 2.5-2.5 2.5H5q-2.5 0-2.5-2.5V6Q2.5 3.5 5 3.5Z M9 4v16',
  running: 'M21.5 12a9.5 9.5 0 1 1-9.5-9.5 M16 3.4l.8.4 M20 6.8l.4.8 M10 8.5l5 3.5-5 3.5Z',
  done: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0 M8 12l2.7 2.8 5.4-5.5',
  stopped: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0 M10 9v6 M14 9v6',
  failed: 'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0 M9 9l6 6 M15 9l-6 6',
  alert: 'M12 3 2 20h20z M12 9v4 M12 16h.1', pause: 'M8 5v14 M16 5v14',
  expand: 'M8 4H4v4 M16 4h4v4 M4 16v4h4 M20 16v4h-4',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  download: 'M12 3v12 M7 10l5 5 5-5 M4 16v4h16v-4',
  upload: 'M12 15V3 M7 8l5-5 5 5 M4 16v4h16v-4',
  copy: 'M8 8h12v13H8z M4 16V3h11', trash: 'M3 6H21 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 10v7 M14 10v7',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 6v6l4 2',
  save: 'M4 3h12l4 4v14H4z M8 3v6h7V3 M8 21v-7h8v7',
  pulse: 'M2 12h5l3-8 4 16 3-8h5', filter: 'M3 4h18l-7 9v6l-4 2v-8z',
  globe: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M3 12h18 M12 3q-8 9 0 18 8-9 0-18z',
  desktop: 'M3 4h18v13H3z M12 17v4 M8 21h8',
}
</script>
<template>
  <svg :width="size || 18" :height="size || 18" viewBox="0 0 24 24" fill="none" stroke="currentColor" :stroke-width="name==='scatter'?3.2:1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path :d="paths[name]"/>
  </svg>
</template>
