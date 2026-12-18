<script setup lang="ts">
import { label, t, time } from '../locales'
import { selected, current, experiments, connected, refresh, working, candidateId, activeTask, runTitle } from '../stores/workspace'
import Icon from './Icon.vue'
import Badge from './Badge.vue'
</script>
<template>
  <div class="run-select">
    <span class="divider"></span>
    <select :value="current?.id" :aria-label="label('experiments')" @change="selected=($event.target as HTMLSelectElement).value;candidateId=activeTask=''">
      <option v-if="!experiments.length" value="">{{t('暂无实验','No experiments')}}</option>
      <option v-for="e in experiments" :key="e.id" :value="e.id">{{e.name}} · {{runTitle(e)}} · {{e.run_id.slice(0,8)}}</option>
    </select>
    <Badge v-if="current" :state="current.state?.status"/>
    <span class="grow"></span>
    <small v-if="current?.incomplete">{{ t('正在同步索引','Indexing') }}</small>
    <small v-else>{{t('上次同步','Last synced')}} {{time(current?.state?.updated)}}</small>
    <button class="icon" :title="t('刷新','Refresh')" :disabled="!connected || working" @click="refresh(true)">
      <Icon name="refresh" :class="{spin:working}"/>
    </button>
  </div>
</template>
