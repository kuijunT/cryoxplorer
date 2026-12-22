<script setup lang="ts">
import { computed } from 'vue'
import type { ProjectReport } from '../api/types'
import { t } from '../locales'
import type { InstallPurpose } from './installation'

const props = defineProps<{ report: ProjectReport; busy: boolean }>()
defineEmits<{ repair: [purpose: InstallPurpose] }>()
const rows = computed(() => {
  const { environment, source_root, adapter, environment_file } = props.report.checks
  return [
    {
      id: 'environment', title: t('Python 环境', 'Python environment'), check: environment,
      message: environment.reason === 'ambiguous'
        ? t('找到多个环境，请从上方列表选择。', 'Several environments match. Select one above.')
        : t('请选择安装生成器的独立环境，其中应有 bin/python。', 'Select the separate environment containing bin/python.'),
    },
    {
      id: 'source', title: t('项目源码', 'Project source'), check: source_root,
      message: source_root.reason?.includes('revision')
        ? t('源码版本不匹配。请在新目录获取兼容版本。', 'This revision differs. Use the supported version in a new folder.')
        : t('请检查项目根目录。普通 ZIP 缺少隐藏的 .git 目录，建议用助手的克隆命令。', 'Check the project root. Source ZIPs omit .git. Use the clone command in the assistant.'),
      action: t('查看兼容版本', 'Supported version'),
    },
    {
      id: 'adapter', title: t('生成器连接组件', 'Generator connector'), check: adapter,
      message: t('这个 Python 环境缺少匹配的连接组件。请使用配套发行包中的 .whl 文件。', 'Install the matching connector wheel in this Python environment.'),
      action: t('查看安装步骤', 'Installation steps'),
    },
    {
      id: 'inventory', title: t('环境依赖清单', 'Environment inventory'), check: environment_file,
      message: environment_file.state === 'invalid'
        ? t('清单格式不正确。请选择含 versions 的 JSON 文件，或在空闲环境中重新生成。', 'Select a JSON inventory containing versions or create one in an idle environment.')
        : t('尚未找到清单。可单独生成，或在高级配置中选择已有 JSON 文件。', 'No inventory found. Create one here or choose an existing JSON file under Advanced.'),
      action: t('生成环境清单', 'Create inventory'),
    },
  ] as const
})
</script>

<template>
  <section class="project-checks" data-test="project-checks" aria-live="polite">
    <div v-for="row in rows" :key="row.id" class="check" :data-state="row.check.state">
      <div class="row wrap">
        <span class="setup-state" :class="row.check.state==='invalid'?'blocked':row.check.state">
          {{row.check.state==='ready' ? t('✓ 通过','✓ Passed') : row.check.state==='unknown' ? t('待确认','Pending') : t('需处理','Check')}}
        </span>
        <b>{{row.title}}</b>
        <template v-if="row.check.state!=='ready' && row.check.state!=='unknown' && 'action' in row">
          <span class="grow"/><button type="button" :disabled="busy" class="link" @click="$emit('repair',row.id)">{{row.action}}</button>
        </template>
      </div>
      <template v-if="row.check.state!=='ready' && row.check.state!=='unknown'">
        <p>{{row.message}}</p>
        <small v-if="row.check.expected">{{t('兼容版本','Supported commit')}} · <code>{{row.check.expected}}</code></small>
        <details v-if="row.check.reason && !['not_found','ambiguous'].includes(row.check.reason)">
          <summary>{{t('查看检查详情','Check details')}}</summary>
          <code>{{row.check.reason}}</code>
        </details>
      </template>
    </div>
  </section>
</template>

<style scoped>
.project-checks { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%,245px),1fr)); gap: 8px; align-items: start }
.check { min-width: 0; background: var(--tint); padding: 9px 11px; border-radius: 8px; font-size: 13px; overflow-wrap: anywhere }
.check[data-state=missing], .check[data-state=invalid] { grid-column: 1/-1 }
p, small, details { display: block; margin: 7px 0 0; line-height: 1.5 }
summary { cursor: pointer; color: var(--accent) }
</style>
