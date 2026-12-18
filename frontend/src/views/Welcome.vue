<script setup lang="ts">
import { ref } from 'vue'
import { language, t } from '../locales'
import { config, connect, connecting, failure, setTheme, theme } from '../stores/workspace'
import Icon from '../components/Icon.vue'
import SshWizard from '../components/SshWizard.vue'
import LocalSetup from '../components/LocalSetup.vue'
defineEmits<{ language: [] }>()
const local=ref(false)
const remote = ref(false)
</script>
<template>
  <div class="welcome-page">
    <header class="toolbar">
      <div class="brand"><img src="/crystal.svg" alt=""><strong>CryoXplorer</strong></div>
      <span class="grow"></span>
      <button class="icon theme-toggle" @click="setTheme(theme==='dark'?'light':'dark')"
        :title="theme==='dark' ? t('切换到浅色','Switch to light mode') : t('切换到深色','Switch to dark mode')">
        <Icon :name="theme==='dark'?'light':'dark'" :size="18"/>
      </button>
      <button class="language" @click="$emit('language')"><Icon name="globe"/>{{ language==='zh' ? 'EN' : '中文' }}</button>
    </header>
    <div class="welcome-body">
      <SshWizard v-if="remote" @close="remote=false"/>
      <div class="welcome-choice" v-else>
        <h1>{{ t('选择你的计算环境','Choose a computing environment') }}</h1>
        <p class="muted">{{t('连接已有的 Linux 环境，开始晶体结构搜索与分析。','Connect to a Linux environment to search and analyze crystal structures.')}}</p>
        <button class="welcome-option" data-test="welcome-ssh" :disabled="connecting" @click="failure='';remote=true">
          <Icon name="environments" :size="23"/><span><strong>{{t('连接远程服务器','Connect to a server')}}</strong>
            <small>{{t('通过 SSH 使用 Linux 服务器或 Slurm 集群','Use a Linux server or Slurm cluster over SSH')}}</small></span>
          <Icon name="arrow"/>
        </button>
        <button v-if="config?.environments.some(e=>e.kind==='local')" class="welcome-option" data-test="welcome-local" :disabled="connecting" @click="connect('local')">
          <Icon name="desktop" :size="23"/><span><strong>{{t('使用本机计算','Compute locally')}}</strong>
            <small>{{t('使用本机安装的 CryoXplorer 计算端','Use the CryoXplorer core installed on this Linux computer')}}</small></span>
          <Icon name="arrow"/>
        </button>
        <button v-if="config?.environments.some(e=>e.kind==='local')" class="link" @click="local=true">{{t('本机环境选择与安装助手','Select or install a local environment')}}</button>
        <LocalSetup v-if="local" @close="local=false"/>
        <p v-if="failure" class="notice error" role="alert">{{failure}}</p>
        <div class="welcome-demo">
          <button class="link" data-test="welcome-demo" :disabled="connecting" @click="connect('demo')">{{t('体验演示环境','Explore demo mode')}}<Icon name="right" :size="16"/></button>
          <small>{{t('使用离线模拟实验、结构和资源曲线，无需连接服务器。','Try simulated runs, structures and resource charts offline.')}}</small>
        </div>
      </div>
    </div>
    <footer> CryoXplorer {{config?.version}}</footer>
  </div>
</template>
