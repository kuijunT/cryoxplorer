<script setup lang="ts">
import { computed } from 'vue'
import { label, t } from '../locales'
import type { SlurmPartition } from '../api/types'
import type { SlurmForm } from '../stores/slurm'
import { allowedAccounts, defaultAccount, gpuFlag, gpuLabel, gpuRequest } from './slurm'
import Icon from './Icon.vue'

const props = defineProps<{ form: SlurmForm; limits?: boolean }>()
const inventory = computed(() => props.form.discovery.info)
const values = computed(() => props.form.fields)
const partition = computed(() => inventory.value?.partitions.find(p =>
  p.name === (values.value.partition || (props.form.gpu ? undefined : inventory.value?.default_partition))))
const accounts = computed(() => allowedAccounts(inventory.value, partition.value))
const gpu = computed(() => gpuRequest(String(values.value.gres || '')))
const types = computed(() => Object.keys(partition.value?.gpus || {}).sort())
const maximum = computed(() => gpu.value?.type
  ? partition.value?.gpus[gpu.value.type] : partition.value?.max_gpus)
const gpuCount = computed(() => gpu.value?.count || 1)
const gpuName = computed(() => gpu.value?.type || '')
const warning = computed(() => {
  const { failed, supported, info, loading } = props.form.discovery
  if (loading) return ''
  if (!supported) return t('此计算端未提供资源列表。可手动填写，升级计算端并重连后可从列表选择。',
    'Enter resources manually. Upgrade the Linux core and reconnect to use server lists.')
  if (failed || !info?.partitions.length) return t('未能读取分区列表，可刷新重试或手动填写。', 'No partitions found. Refresh or use manual entry.')
  const messages: Record<string, string> = {
    gpu_inventory: t('GPU 型号', 'GPU models'), accounts: t('账户列表', 'accounts'),
    default_account: t('默认账户', 'default account'), partitions: t('分区限制', 'partition limits'),
    incomplete: t('部分资源信息', 'some resources'),
  }
  return info.warnings.length ? t('未能完整读取', 'Incomplete data for ') +
    info.warnings.map(w => messages[w] || messages.incomplete).join(t('、', ', ')) +
    t('。可刷新或手动填写。', '. Refresh or use manual entry.') : ''
})
function description(p: SlurmPartition) {
  const parts = [p.name]
  if (p.name === inventory.value?.default_partition) parts.push(t('默认分区', 'Default'))
  if (p.gpu_nodes) parts.push(t('GPU 分区','GPU partition'))
  if (p.nodes != null) parts.push(p.nodes + t(' 个节点', ' nodes'))
  if (p.state !== 'up') parts.push(p.state === 'unknown' ? t('状态未知', 'Unknown state') : p.state.toUpperCase())
  if (!p.accounts?.length && p.accounts) parts.push(t('无匹配账户', 'No matching account'))
  return parts.join(' · ')
}
function selectPartition(name: string) {
  const selected = inventory.value?.partitions.find(p => p.name === name)
  const update: Record<string, string> = { partition: name }
  if (selected?.accounts && !selected.accounts.includes(String(values.value.account))) {
    update.account = defaultAccount(inventory.value, selected)
  }
  props.form.change(update)
}
function setGpu(type: string, count: number) {
  props.form.change({ gres: props.form.automatic && !type ? '' : gpuFlag(type, count) })
}
function update(key: string, event: Event) {
  const value = (event.target as HTMLInputElement).value.trim()
  props.form.change({ [key]: key === 'cpus_per_task' && value ? Number(value) : value })
}
</script>

<template>
  <section class="slurm-selector" data-test="slurm-selector" :aria-busy="form.discovery.loading">
    <div class="row wrap selector-head">
      <small v-if="form.discovery.loading" role="status">{{ t('正在读取 Slurm 资源…', 'Reading Slurm resources…') }}</small>
      <small v-else-if="inventory?.partitions.length">
        {{ t('已读取 ', 'Found ') + inventory.partitions.length + t(' 个分区、', ' partitions and ') +
          inventory.accounts.length + t(' 个账户', inventory.accounts.length===1?' account':' accounts') }}
      </small>
      <span v-if="form.source" class="selector-source">{{form.source}}</span>
      <span class="grow"/>
      <button v-if="form.discovery.supported" type="button" class="link" @click="form.load(true)" :disabled="form.discovery.loading">
        <Icon name="refresh" :size="14"/>{{t('刷新资源','Refresh resources')}}
      </button>
    </div>
    <p v-if="warning" class="notice warn" role="status">{{warning}}</p>
    <div v-if="!form.discovery.loading || inventory" class="selector-grid">
      <label>{{t('计算分区','Partition')}}
        <input v-if="form.manual" :aria-label="label('partition')" name="partition" :value="values.partition" maxlength="128"
          :placeholder="t('留空使用集群默认分区','Blank for cluster default')" @input="update('partition',$event)">
        <select v-else :aria-label="label('partition')" name="partition" :value="values.partition" @change="selectPartition(($event.target as HTMLSelectElement).value)">
          <option value="" :disabled="form.gpu">{{form.gpu?t('请选择 GPU 分区','Choose a GPU partition'):t('跟随集群默认','Cluster default')}}</option>
          <option v-if="values.partition && !partition" name="partition" :value="values.partition">{{values.partition}} · {{t('未列出','Not listed')}}</option>
          <option v-for="p in inventory?.partitions" :key="p.name" :value="p.name"
            :disabled="!['up','unknown'].includes(p.state) || p.accounts?.length===0 || (form.gpu && p.gpu_nodes===0)">{{description(p)}}</option>
        </select>
        <small>{{t('选择运行任务的节点分区。','Select the partition that will run the task.')}}</small>
      </label>
      <label>{{t('计算账户','Account')}}
        <input v-if="form.manual || !accounts.length" :aria-label="label('account')" name="account" :value="values.account" maxlength="128"
          :placeholder="t('留空使用集群默认账户','Blank for cluster default')" @input="update('account',$event)">
        <select v-else :aria-label="label('account')" name="account" :value="values.account" @change="update('account',$event)">
          <option value="">{{t('跟随集群默认','Cluster default')}}</option>
          <option v-if="values.account && !accounts.includes(String(values.account))" name="account" :value="values.account">{{values.account}} · {{t('未列出','Not listed')}}</option>
          <option v-for="name in accounts" :key="name" :value="name">{{name}}{{name===inventory?.default_account?t('（默认）',' (default)'):''}}</option>
        </select>
        <small>{{form.manual&&accounts.length ? t('可见账户 · ','Visible accounts · ')+accounts.join(', '):
          t('使用集群分配给你的计费账户。','Use the billing account assigned by the cluster.')}}</small>
      </label>
      <label v-if="form.manual && form.gpu" class="selector-full">{{label('gres')}} · GRES
        <input :aria-label="label('gres')" name="gres" :value="values.gres" :placeholder="form.automatic?'gpu:5090:1':'gpu:1'"
          maxlength="128" @input="update('gres',$event)">
        <small>{{form.automatic?t('每个作业指定一张卡，例如 gpu:5090:1。','One GPU of a specific model per job, e.g. gpu:5090:1.'):
          t('例如 gpu:1 申请一张不限型号的显卡。可填写站点要求的完整 GRES。','For example, gpu:1 requests one GPU of any model. Custom GRES is supported.')}}</small>
      </label>
      <label v-else-if="form.manual && !form.automatic" class="selector-full">{{t('其他资源（可选）','Other resources (optional)')}} · GRES
        <input name="gres" :value="values.gres" :placeholder="t('一般留空','Usually blank')" maxlength="128" @input="update('gres',$event)">
        <small>{{t('仅在集群要求时填写非 GPU 资源。','Only enter non-GPU resources required by your cluster.')}}</small>
      </label>
      <template v-else-if="form.gpu">
        <label>{{t('GPU 型号','GPU model')}}
          <select :aria-label="t('GPU 型号','GPU model')" name="gres" :value="gpuName" @change="setGpu(($event.target as HTMLSelectElement).value,gpuCount)">
            <option value="" :disabled="form.automatic">{{form.automatic?t('请指定型号','Select a model'):t('不限型号','Any model')}}</option>
            <option v-if="gpuName && !types.includes(gpuName)" :value="gpuName">{{gpuName}} · {{t('未列出','Not listed')}}</option>
            <option v-for="type in types" :key="type" :value="type">{{gpuLabel(type)}}</option>
          </select>
          <small>{{!values.partition?t('请先选择 GPU 分区。','Choose a GPU partition first.'):
            form.automatic?t('自动计算要求使用同一种显卡。','Automatic jobs require one specific model.'):
            types.length?t('可选型号随分区变化。','Models depend on the partition.'):t('未读取到具体型号，可手动填写。','No model names reported. Manual entry is available.')}}</small>
        </label>
        <label>{{t('GPU 数量','GPU count')}}
          <select v-if="form.automatic || maximum && maximum<=64" :aria-label="t('GPU 数量','GPU count')" :disabled="form.automatic"
            :value="gpuCount" @change="setGpu(gpuName,Number(($event.target as HTMLSelectElement).value))">
            <option v-if="gpuCount > (form.automatic?1:maximum || 0)" :value="gpuCount">{{gpuCount}} · {{t('请核对','Check count')}}</option>
            <option v-for="n in (form.automatic?1:maximum || 0)" :key="n" :value="n">{{n}}{{t(' 张',n===1?' GPU':' GPUs')}}</option>
          </select>
          <input v-else type="number" min="1" :aria-label="t('GPU 数量','GPU count')" :value="gpuCount"
            @change="setGpu(gpuName,Number(($event.target as HTMLInputElement).value))">
          <small>{{t('每个作业申请的显卡数量。','GPUs requested per job.')}}</small>
        </label>
      </template>
      <template v-if="limits">
        <label v-if="!form.automatic">{{label('cpus_per_task')}}
          <input type="number" min="1" max="65536" :aria-label="label('cpus_per_task')" name="cpus_per_task" :value="values.cpus_per_task"
            :placeholder="t('自动匹配线程数','Match threads')" @input="update('cpus_per_task',$event)">
          <small>{{t('留空时按任务的线程数申请。','Leave blank to match the task’s thread count.')}}</small>
        </label>
        <label>{{label('memory')}}<input :aria-label="label('memory')" name="memory" :value="values.memory" placeholder="8G" maxlength="128" @input="update('memory',$event)">
          <small>{{t('每个作业的内存，留空使用集群默认值。','Memory per job. Leave blank for the cluster default.')}}</small>
        </label>
        <label>{{label('time_limit')}}<input :aria-label="label('time_limit')" name="time_limit" :value="values.time_limit" placeholder="02:00:00" maxlength="128" @input="update('time_limit',$event)">
          <small>{{t('按时、分、秒填写，留空使用集群默认值。','Use hours, minutes and seconds. Blank uses the cluster default.')}}</small>
        </label>
      </template>
    </div>
    <div class="row wrap">
      <small class="grow">{{ t('资源列表显示集群配置，实际分配取决于权限和排队情况。','Listed resources depend on cluster access and scheduling.') }}</small>
      <small v-if="inventory?.partitions.length && form.customOnly">{{t('当前手动配置无法用列表表示。简化分区和资源申请后可切回列表。','Simplify the custom partition or GRES to return to the lists.')}}</small>
      <button v-else-if="inventory?.partitions.length" type="button" class="link" @click="form.toggle">
        {{form.manual?t('从列表选择','Use lists'):t('高级手动填写','Advanced manual entry')}}
      </button>
    </div>
    <p v-if="form.issue && !form.discovery.loading" class="notice warn" role="alert">{{form.issue}}</p>
  </section>
</template>

<style scoped>
.slurm-selector { display:grid; gap:12px; min-width:0; container-type:inline-size; margin: 8px 0 }
.selector-head { min-height:26px }
.selector-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px 18px }
.selector-grid label { min-width:0 }
.selector-grid small { line-height:1.45; font-weight:400 }
.selector-full { grid-column:1/-1 }
.selector-source { color:var(--accent); background:var(--soft); border-radius:5px; font-size:12px; padding:2px 6px }
.slurm-selector .link { display:inline-flex; gap:5px; align-items:center }
@container (width < 480px) { .selector-grid { grid-template-columns: minmax(0,1fr) } }
</style>
