<script setup lang="ts">
import type { Generation } from '../api/types'
import { t } from '../locales'
import { targetLabel } from './parameterText'

defineProps<{ generation?: Generation }>()
// Results and saved experiments can be opened offline, without the agent catalog.
const units: Record<string, string> = {
  dft_band_gap: 'eV', dft_mag_density: 'μB/Å³', pressure: 'GPa', ml_bulk_modulus: 'GPa',
  energy_above_hull: 'eV/atom', formation_energy_per_atom: 'eV/atom',
}
</script>

<template>
  <div v-if="generation?.mode==='property'" class="notice target-summary" data-test="target-summary">
    <b>{{generation.model_id}}</b>
    <p>{{t('以下为生成目标，尚未实测。','These are generation targets. Properties have not been evaluated.')}}</p>
    <div class="target-values">
      <div v-for="task in generation.tasks" :key="task.task_id" class="row wrap">
        <code>{{task.task_id}}</code>
        <span v-for="(value,key) in task.conditions" :key="key">
          {{targetLabel(String(key))}} {{Array.isArray(value)?value.join(' '):value}} {{units[key]}}
        </span>
      </div>
    </div>
  </div>
</template>
