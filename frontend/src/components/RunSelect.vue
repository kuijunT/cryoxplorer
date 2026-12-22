<script setup lang="ts">
import { label, t } from '../locales'
import { current, experiments, openExperiment, runTitle } from '../stores/workspace'
import Icon from './Icon.vue'
import Badge from './Badge.vue'
</script>
<template>
  <div v-if="current" class="run-heading row wrap">
    <div class="experiment-title">
      <h1 :title="current.name">{{current.name}}</h1>
      <Icon name="down"/>
      <select :value="current.id" :aria-label="t('切换实验','Switch experiment')" @change="openExperiment(($event.target as HTMLSelectElement).value)">
        <option v-for="e in experiments" :key="e.id" :value="e.id">{{e.name}} · {{runTitle(e)}} · {{e.id.slice(0,8)}}</option>
      </select>
    </div>
    <Badge :state="current.state?.status"/>
    <span class="muted">{{runTitle(current)}}</span>
    <small v-if="current.imported">{{t('只读','Read-only')}}</small>
    <small v-if="current.incomplete">{{t('正在同步索引','Indexing')}}</small>
    <small v-if="current.state?.status==='UNKNOWN'">{{label('UNKNOWN')}}</small>
  </div>
</template>
