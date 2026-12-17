<script setup lang="ts">
import { label } from '../locales'
import Icon from './Icon.vue'
defineProps<{ state?: string }>()
const icons: Record<string, string> = {
  RUNNING: 'running', PENDING: 'clock', DONE: 'done', STOPPED: 'stopped', FAILED: 'failed',
  CONVERGED: 'done', GENERATED: 'viewer', NONCONVERGED: 'stopped', INVALID: 'alert', GENERATION_FAILED: 'failed',
}
</script>
<template>
  <span class="badge" :class="state"><Icon :name="icons[state || ''] || 'info'" :size="16"/>{{ label(state) }}</span>
</template>
