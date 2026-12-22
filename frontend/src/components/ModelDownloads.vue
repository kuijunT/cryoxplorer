<script setup lang="ts">
import { computed } from 'vue'
import { t } from '../locales'
import { generatorNames } from '../stores/setup'
import { officialModels } from './installation'
import { modelTitle } from './modelProfiles'
import OfficialResources from './OfficialResources.vue'

const props = defineProps<{
  kind: 'mattergen'|'crystalflow'; root: string; offline: boolean; dedicated: boolean
  repair?: boolean; verify: boolean; custom: boolean
}>()
const chosen = defineModel<string[]>('chosen', { required: true })
const method = defineModel<'lfs'|'direct'>('method', { required: true })
defineEmits<{ scope: [selection: 'all'|'custom'|'verify'] }>()
const models = computed(() => Object.values(officialModels[props.kind]).flat())
const mattergen = computed(() => props.kind === 'mattergen')
const scope = computed(() => props.verify ? 'verify' : props.custom ? 'custom' : 'all')
</script>

<template>
  <section class="downloads" :data-test="'download-'+kind">
    <div class="row wrap">
      <b>{{generatorNames[kind]}} · {{t('预训练模型','Pretrained models')}}</b>
      <span class="grow"/>
      <small>{{models.length}} {{t('个模型','models')}}</small>
    </div>
    <OfficialResources v-if="!dedicated" :kind="kind"/>
    <div class="choices" v-if="mattergen || dedicated">
      <label class="inline">
        <input type="radio" :name="kind+'-scope'" :checked="scope==='all'" @change="$emit('scope','all')">
        {{offline?t('准备全部模型','Use all models'):repair?t('补齐缺失模型','Get missing models'):t('下载全部模型','Download all models')}}{{mattergen && !offline?t('（约 4.3 GiB）',' (~4.3 GiB)'):''}}
      </label>
      <label v-if="mattergen || repair" class="inline">
        <input type="radio" :name="kind+'-scope'" :checked="scope==='custom'" @change="$emit('scope','custom')">
        {{t('自行选择模型','Select models')}}
      </label>
      <label v-if="dedicated" class="inline">
        <input type="radio" :name="kind+'-scope'" :checked="scope==='verify'" @change="$emit('scope','verify')">
        {{t('已有模型，仅检查完整性','Verify existing files only')}}
      </label>
    </div>
    <div v-if="scope==='custom'" class="model-choices">
      <label v-for="id in models" :key="id" class="inline">
        <input type="checkbox" :aria-label="id" v-model="chosen" :value="id">
        <span>{{t(...modelTitle(id))}}<small>{{id}}</small></span>
      </label>
      <small v-if="!chosen.length" role="status">{{t('请至少选择一个模型。','Select at least one model.')}}</small>
    </div>
    <label v-if="mattergen && !offline && !verify">{{t('下载方式','Download method')}}
      <select v-model="method" data-test="download-method">
        <option value="lfs">{{t('Git LFS 官方下载（推荐）','Git LFS (recommended)')}}</option>
        <option value="direct">{{t('官方文件直连 · SHA-256 校验','Direct official files · SHA-256')}}</option>
      </select>
    </label>
    <small v-if="verify">{{t('只检查已有文件，不下载、不解压、不改动任何模型。','Read-only verification. No downloads, extraction or model changes.')}}</small>
    <small v-else-if="mattergen && offline">{{t('请提前上传每个模型的 config.yaml 和完整的 checkpoints/last.ckpt。Git LFS 占位文件无法使用。','Transfer config.yaml and the complete checkpoints/last.ckpt for each model. Git LFS pointers are incomplete.')}}</small>
    <small v-else-if="mattergen">{{t('普通克隆可能只有占位文件。未安装 Git LFS 或选用自定义目录时，命令会用官方文件直连。','A clone may contain pointers. The command uses official direct files when Git LFS is unavailable or the destination is custom.')}}</small>
    <small v-else>{{offline?t('请将官方 ckpt-v1.0.0.zip 上传至项目目录，或提前解压。','Place ckpt-v1.0.0.zip in the project folder or extract it there first.'):
      t('源码不含权重。缺少文件时下载官方完整压缩包，只提取需要的文件。','Weights ship separately. Missing files require the full official ZIP. Only needed files are extracted.')}}</small>
    <div class="destination">
      <span>{{verify?t('检查位置','Check folder'):t('模型存放位置','Model destination')}}</span> <code>{{root}}</code>
      <small>{{t('完整模型自动跳过。遇到损坏文件时保留原件，请改用空目录。','Verified models are skipped. Invalid files are preserved. Use an empty destination for repairs.')}}</small>
    </div>
    <slot/>
  </section>
</template>

<style scoped>
.downloads { display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; border-top: 1px solid var(--rule); padding-top: 15px }
.choices { display: flex; flex-wrap: wrap; gap: 12px 18px; font-size: 14px }
.model-choices { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(205px,100%),1fr)); gap: 10px; font-size: 13px }
.model-choices .inline { justify-content: start; min-width: 0 }
.model-choices span { min-width: 0 }
small { display: block; line-height: 1.5; overflow-wrap: anywhere }
.model-choices small { font-size: 11.5px }
.destination { background: var(--tint); border-radius: 8px; padding: 11px 13px; font-size: 13px; overflow-wrap: anywhere }
.destination code { margin-left: 4px; color: var(--code); user-select: text }
.destination small { margin-top: 5px }
</style>
