<script setup lang="ts">
import { api } from '../api'
import { config, connected, create, report } from '../stores/workspace'
import { t } from '../locales'
import Icon from '../components/Icon.vue'
async function remove(name: string) {
  if (!config.value || !confirm(t('删除参数模板？', 'Delete template?') + ' ' + name)) return
  try { config.value.templates = await api('/templates', { name, value: null }) }
  catch (error) { report(error) }
}
</script>
<template>
  <div class="card">
    <div class="card-head"><h2>{{t('已保存的参数','Saved parameters')}}</h2>
      <button class="button primary" @click="create()" :disabled="!connected"><Icon name="plus"/>{{t('新建模板','New template')}}</button>
    </div>
    <div class="empty" v-if="!Object.keys(config?.templates||{}).length">
      <Icon name="templates" :size="36"/>
      {{t('在新建实验页使用“保存为模板”来复用计算参数。','Use Save template in New experiment to reuse settings.')}}
    </div>
    <div class="host-row padded" v-for="(value,name) in config?.templates" :key="name">
      <Icon name="templates"/><div><strong>{{name}}</strong><small>{{value.profile||'AIRSS'}} · {{value.relaxation.backend||t('只生成','Generation only')}}</small></div>
      <span class="grow"></span>
      <button class="button" :disabled="!connected" @click="create(value)">{{t('使用副本','Use copy')}}</button>
      <button class="icon" :title="t('移除','Remove')" @click="remove(String(name))"><Icon name="trash"/></button>
    </div>
  </div>
</template>
