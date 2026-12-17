<script setup lang="ts">
const makeBlob = (s: string) => new Blob([s], { type: "application/json" })
import { ref, watch } from 'vue'
import { api, download, query } from '../api'
import { config, experiments, report, savePreferences, setTheme, theme } from '../stores/workspace'
import { language, t } from '../locales'
import Icon from '../components/Icon.vue'
const level = ref('')
const since = ref('')
const experiment = ref('')
const preview = ref('')
async function read() {
  try {
    const date = since.value ? new Date(since.value).toISOString() : ''
    const result = await api('/diagnostics' + query({ level: level.value, experiment: experiment.value, since: date }))
    preview.value = JSON.stringify(result, null, 2)
  } catch (error) { report(error) }
}
watch([level, since, experiment], read, { immediate: true })
</script>
<template>
  <div class="card padded">
    <h2>{{ t('界面偏好','Appearance') }}</h2>
    <div class="preference">
      <div>{{ t('主题','Theme') }}</div>
      <div class="segmented">
        <button :aria-pressed="theme==='light'" :class="{chosen:theme==='light'}" @click="setTheme('light')"><Icon name="light" :size="16"/>{{ t('浅色','Light') }}</button>
        <button :aria-pressed="theme==='dark'" :class="{chosen:theme==='dark'}" @click="setTheme('dark')"><Icon name="dark" :size="16"/>{{ t('深色','Dark') }}</button>
      </div>
    </div>
    <label class="preference">{{t('语言','Language')}}
        <select v-model="language" @change="savePreferences().catch(report)">
          <option value="zh">简体中文</option><option value="en">English</option>
        </select>
    </label>
  </div>
  <section class="card padded space">
    <h2>{{t('客户端诊断','Client diagnostics')}}</h2>
    <p class="muted space">{{t('保留 30 天，最多约 10 MB。导出内容与下方预览一致，不含原始日志。','Retained for 30 days, up to about 10 MB. Export includes only the preview below, without raw logs.')}}</p>
    <div class="filters inset">
      <select v-model="experiment"><option value="">{{t('全部实验','All experiments')}}</option><option v-for="e in experiments" :key="e.id" :value="e.id">{{e.name}}</option></select>
      <select v-model="level"><option value="">{{ t('全部级别','All levels') }}</option><option>ERROR</option><option>INFO</option></select>
      <input type="datetime-local" v-model="since">
      <button class="icon" @click="read" :title="t('刷新','Refresh')"><Icon name="refresh"/></button>
      <button class="button" @click="download(makeBlob(preview),'cryox-diagnostics.json')"><Icon name="download"/>{{ t('导出诊断','Export diagnostics') }}</button>
    </div>
    <pre class="code">{{preview}}</pre>
  </section>
  <section class="card padded space">
    <div class="row wrap">
      <h2>CryoXplorer {{config?.version}}</h2>
      <small>API v{{config?.protocol}} · {{t('离线安装，手动升级','Offline installation, manual updates')}}</small>
    </div>
    <p class="muted space">{{t('升级前保留旧版本和用户数据目录。请勿升级仍有作业运行或排队的计算环境。','Keep the previous client and data directory. Do not replace a core environment with pending or running jobs.')}}</p>
  </section>
</template>
