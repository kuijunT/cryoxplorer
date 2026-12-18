<script setup lang="ts">
import type { NodeSnapshot } from '../api/types'
import { t } from '../locales'
import { bytes, stamp } from './measurements'
import Icon from './Icon.vue'

defineProps<{
  node?: NodeSnapshot; cpus: number; remote: boolean; demo: boolean; slurm: boolean
  loading: boolean; supported: boolean; problem: string
}>()
defineEmits<{ refresh: [] }>()
</script>

<template>
  <div class="section-title row wrap">
    <h3>{{t('计算资源','Resources')}}</h3>
    <span class="grow"></span>
    <button v-if="supported" type="button" class="button small" :disabled="loading" @click="$emit('refresh')">
      <Icon name="refresh" :class="{spin:loading}" :size="14"/>{{t('刷新节点信息','Refresh node')}}
    </button>
  </div>
  <div class="resource-node">
    <b v-if="demo">{{t('模拟资源，不会提交真实作业','Simulated resources. No real job will be submitted.')}}</b>
    <b v-else>{{slurm ? t('Slurm · 登录节点','Slurm · login node') : remote ? t('远程 Linux · 直接计算','Remote Linux · direct') : t('本机 Linux · 直接计算','Local Linux · direct')}}</b>
    <span v-if="node"> · {{node.host}} · {{t('最近检查','Checked')}} {{stamp(node.timestamp,false)}}</span>
    <p>{{t('可见逻辑 CPU','Visible logical CPUs')}} {{node?.cores ?? cpus}} · {{t('cgroup 上限','cgroup cap')}} {{node?.cpu_limit ?? t('未验证','Unverified')}}
      · {{t('主机可用内存','Available host memory')}} {{node?.available == null ? t('未验证','Unverified') : bytes(node.available)}}</p>
    <p v-if="node?.memory_limit != null">{{t('cgroup 内存用量 / 上限','cgroup memory used / limit')}} {{bytes(node.memory_current)}} / {{bytes(node.memory_limit)}}</p>
    <p v-for="gpu in node?.gpus" :key="gpu.index">GPU {{gpu.index}} · {{gpu.name}} · {{t('显存用量 / 总量','VRAM used / total')}} {{bytes(gpu.used)}} / {{gpu.total == null ? t('未验证','Unverified') : bytes(gpu.total)}}</p>
    <p v-if="!node?.gpus.length">{{t('GPU 与显存未验证','GPU and VRAM unverified')}}</p>
    <small>{{slurm ? t('登录节点不代表计算节点。剩余配额未验证。','Login resources do not determine compute capacity. Remaining quota unverified.') :
      t('可见资源由其他任务共享，瞬时余量不代表个人配额。','Resources are shared. Free capacity does not guarantee a quota.')}}</small>
    <p v-if="problem" class="notice warn">{{problem}}</p>
  </div>
</template>
<style scoped>
.resource-node { padding: 12px 15px; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; border-radius: 9px; background: var(--tint) }
.resource-node span { color: var(--muted) }
</style>
