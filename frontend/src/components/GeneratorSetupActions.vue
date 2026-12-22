<script setup lang="ts">
import { t } from '../locales'
import { generatorNames } from '../stores/setup'
import Icon from './Icon.vue'

defineProps<{ generator: string; shared?: boolean; discovery?: boolean }>()
defineEmits<{ configure: []; install: [] }>()
</script>

<template>
  <div class="generator-actions">
    <button type="button" :aria-label="t('配置结构生成器','Configure structure generator')" @click="$emit('configure')">
      <Icon name="settings"/>
      <span><b>{{t('配置结构生成器','Configure structure generator')}}</b>
        <small v-if="generator==='tcsp'">{{t('已准备好 TCSP 数据库？填写数据库和模板所在的根目录。','Already have the TCSP files? Enter the root directory for the database and templates.')}}</small>
        <small v-else-if="discovery">{{t('选择 Python 环境和 ','Select the Python environment and ')}}{{generatorNames[generator]}}{{t(' 项目目录，自动识别模型和依赖清单。',' project folder to detect models and the inventory.')}}</small>
        <small v-else-if="shared">{{t('填写环境、源码、模型根目录和依赖清单。升级计算端后可自动识别。','Enter the environment, source, model root and inventory. Upgrade Core for automatic discovery.')}}</small>
        <small v-else>{{t('按生成模式配置单个模型。升级计算端后可共用一套配置。','Configure a single model per mode. Upgrade Core to share a profile.')}}</small>
      </span>
    </button>
    <button type="button" :aria-label="t('查看安装步骤','View installation steps')" @click="$emit('install')">
      <Icon name="templates"/>
      <span><b>{{t('查看安装步骤','View installation steps')}}</b>
        <small>{{t('尚未安装？用安装助手生成命令，在计算端手动执行。','Need to install it? Generate commands and run them in a terminal on the computing host.')}}</small>
      </span>
    </button>
  </div>
</template>
