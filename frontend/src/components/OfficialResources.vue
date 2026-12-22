<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { t } from '../locales'
import Icon from './Icon.vue'

const props = defineProps<{ kind: string }>()
const manual = ref('')
const links = computed(() => {
  const mg = props.kind === 'mattergen'
  const source = mg ? 'https://github.com/microsoft/mattergen' : 'https://github.com/ixsluo/CrystalFlow'
  return [
    { label: t('GitHub 源码', 'GitHub source'), url: source },
    { label: mg ? t('模型下载', 'Model downloads') : t('下载模型 ZIP', 'Model ZIP'),
      url: mg ? 'https://huggingface.co/microsoft/mattergen/tree/main/checkpoints'
        : source + '/releases/download/v1.0.0-alpha.1/ckpt-v1.0.0.zip' },
    { label: t('官方说明', 'Official guide'),
      url: source + (mg ? '#get-started-with-a-pre-trained-model' : '/releases/tag/v1.0.0-alpha.1') },
  ]
})

async function copy(url: string) {
  manual.value = ''
  try {
    await navigator.clipboard.writeText(url)
    ElMessage.success(t('链接已复制', 'Link copied'))
  } catch { manual.value = url }
}
</script>

<template>
  <div class="official-resources" data-test="official-resources">
    <span v-for="item in links" :key="item.url">
      <a :href="item.url" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{{item.label}} ↗</a>
      <button type="button" class="link" :aria-label="t('复制链接 · ','Copy link · ')+item.label" :title="t('复制链接','Copy link')" @click="copy(item.url)"><Icon name="copy"/></button>
    </span>
    <label v-if="manual">{{t('请选择并复制链接','Select and copy the link')}}<input readonly :value="manual" @focus="($event.target as HTMLInputElement).select()"></label>
  </div>
</template>

<style scoped>
.official-resources { display: flex; gap: 4px 18px; flex-wrap: wrap; align-items: center; font-size: 13px }
span { display: inline-flex; align-items: center; gap: 3px }
a { color: var(--accent); text-decoration: none }
a:hover, a:focus-visible { text-decoration: underline }
.link { padding: 5px; color: var(--muted) }
.link:hover { color: var(--accent) }
label { width: 100%; min-width: 0 }
</style>
