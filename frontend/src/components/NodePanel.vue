<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { api } from '../api'
import type { NodeSnapshot } from '../api/types'
import { t } from '../locales'
import Icon from './Icon.vue'
import { bytes, stamp, value } from './measurements'

const props = defineProps<{ id: string; initial?: NodeSnapshot; active: boolean }>()
const node = shallowRef(props.initial)
const busy = ref(false)
const problem = ref('')
const used = computed(() => {
  const n = node.value
  return n?.memory != null && n.available != null ? n.memory - n.available : null
})
let timer: number
async function read() {
  if (!props.active || busy.value || document.hidden) return
  busy.value = true
  try {
    node.value = await api<NodeSnapshot>(`/environments/${props.id}/resources`)
    problem.value = ''
  } catch (e) { problem.value = String(e) }
  finally { busy.value = false }
}
onMounted(() => {
  if (!node.value) void read()
  timer = window.setInterval(() => { if (!problem.value) void read() }, 5000)
})
watch(() => props.active, ready => { if (ready) void read() })
onBeforeUnmount(() => window.clearInterval(timer))
</script>
<template>
  <div class="node-panel card padded" data-test="node-panel">
    <div class="row wrap">
      <h2>{{t('当前连接节点','Connected node')}}</h2>
      <span class="grow"></span>
      <small v-if="node">{{node.demo ? t('模拟数据','Simulated') : ''}} {{stamp(node.timestamp, false)}}</small>
      <button type="button" class="icon" :title="t('刷新节点资源','Refresh node resources')" :disabled="busy || !active" @click="read">
        <Icon name="refresh" :class="{spin:busy}" :size="15"/>
      </button>
    </div>
    <div v-if="problem || !active" class="notice warn">{{problem || t('连接已断开，显示最后一次读数。','Offline. Showing last readings.')}}</div>
    <template v-if="node">
      <div class="row node-identity"><i class="dot" :class="{live:active&&!problem}"></i><b>{{node.host}}</b><span class="muted">{{node.os}}</span></div>
      <div class="node-meter">
        <div class="row wrap"><strong>CPU</strong><span>{{node.cores}} {{t('个可见逻辑核','visible logical CPUs')}}</span>
          <b>{{value(node.busy,'%',1)}}</b></div>
        <progress :value="node.busy??0" max="100"></progress>
        <small>{{node.cpu}} <template v-if="node.cpu_limit!=null">· cgroup {{t('上限','cap')}} {{value(node.cpu_limit)}} {{t('核','cores')}}</template></small>
      </div>
      <div class="node-meter">
        <div class="row wrap"><strong>{{t('内存','Memory')}}</strong><span>{{bytes(used)}} / {{bytes(node.memory)}}</span>
          <b>{{value(used!=null && node.memory ? used*100/node.memory : null,'%',1)}}</b></div>
        <progress :value="used??0" :max="node.memory||1"></progress>
        <small v-if="node.memory_limit!=null">cgroup {{bytes(node.memory_current)}} / {{bytes(node.memory_limit)}}</small>
      </div>
      <div class="node-meter" v-for="gpu in node.gpus" :key="gpu.index">
        <div class="row wrap"><strong>GPU {{gpu.index}}</strong><span>{{gpu.name}}</span><b>{{value(gpu.utilization,'%')}}</b></div>
        <progress :value="gpu.utilization??0" max="100"></progress>
        <small>{{t('显存','VRAM')}} {{bytes(gpu.used)}} / {{bytes(gpu.total)}}</small>
      </div>
      <div v-if="!node.gpus.length" class="node-meter">
        <strong>GPU</strong> · {{ t('当前节点未检测到可见 GPU，或驱动未提供读数。','No visible GPU or driver readings on this node.') }}
      </div>
      <dl>
        <dt>{{t('磁盘可用','Disk free')}}</dt><dd>{{bytes(node.disk_free)}}</dd>
        <dt>{{t('检测路径','Path checked')}}</dt><dd>{{node.disk_path}}</dd>
        <dt>Python / Slurm</dt><dd>{{node.python}} · {{node.slurm?t('检测到 Slurm','Slurm detected'):t('未检测到 Slurm','Slurm not found')}}</dd>
      </dl>
      <div class="chips" v-if="node.tools">
        <span v-for="(ok,key) in node.tools" :key="key" :class="{missing:!ok}">{{key}} {{ok?'✓':'—'}}</span>
      </div>
      <p class="muted">{{t('节点读数包含其他负载，空闲资源不代表个人配额。登录节点没有 GPU 时，计算节点仍可能提供 GPU。','Node readings include other workloads. Free resources do not imply a quota. Compute nodes can offer GPUs even if this host has none.')}}</p>
    </template>
    <p v-else-if="busy" class="muted">{{t('正在读取节点资源…','Reading node resources…')}}</p>
  </div>
</template>
