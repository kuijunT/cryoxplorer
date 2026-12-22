<script setup lang="ts">
import { ref } from 'vue'
import { t } from '../locales'

defineProps<{ label: string; optional?: boolean }>()
const seconds = defineModel<number | ''>({ required: true })
const unit = ref(1)

function edit(event: Event) {
  const input = event.target as HTMLInputElement
  seconds.value = input.value === '' && !input.validity.badInput ? '' : input.valueAsNumber * unit.value
}
</script>

<template>
  <div class="duration-field">
    <label>{{label}}
      <input type="number" :name="optional?'max_running_time':'candidate_timeout'" step="any" :required="!optional" :value="seconds === '' ? '' : seconds / unit"
        :placeholder="optional ? t('不另设时限','No additional limit') : ''" @input="edit">
    </label>
    <select v-model.number="unit" :aria-label="label + t('单位',' unit')">
      <option :value="1">{{t('秒','s')}}</option>
      <option :value="60">{{t('分钟','min')}}</option>
      <option :value="3600">{{t('小时','h')}}</option>
    </select>
    <small><template v-if="seconds !== '' && Number.isFinite(seconds)">{{seconds}} s · </template><slot/></small>
  </div>
</template>

<style scoped>
.duration-field { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 7px; align-content: start }
select { align-self: end }
small { grid-column: 1/-1 }
</style>
