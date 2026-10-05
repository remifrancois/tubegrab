<script setup>
import { computed } from 'vue'
import { useStore } from '../composables/useStore'
import DownloadForm from '../components/DownloadForm.vue'
import JobCard from '../components/JobCard.vue'
import Icon from '../components/Icon.vue'

const { jobs, startAll } = useStore()
const ACTIVE = ['held', 'paused', 'queued', 'fetching', 'downloading', 'processing']
const attention = computed(() => jobs.value.filter((j) => ['error', 'cancelled'].includes(j.status)))
const heldCount = computed(() => jobs.value.filter((j) => j.status === 'held').length)
const active = computed(() => [...jobs.value].filter((j) => ACTIVE.includes(j.status)).sort((a, b) => a.id - b.id))
</script>

<template>
  <main>
    <section class="bg-gradient-to-b from-navy-900 via-navy-900 to-navy-800 px-4 pt-10 pb-28 sm:px-6">
      <div class="mx-auto max-w-6xl">
        <h1 class="animate-float-in text-3xl font-bold tracking-tight text-white sm:text-4xl">Download YouTube in the best quality</h1>
        <p class="animate-float-in mt-2 max-w-2xl text-navy-200" style="animation-delay:.08s">Up to 4K video with audio, MP3 / M4A audio, live replays and live recordings. Everything runs locally on your machine.</p>
      </div>
    </section>

    <div class="mx-auto -mt-20 max-w-6xl space-y-10 px-4 pb-16 sm:px-6">
      <DownloadForm />

      <section v-if="attention.length" aria-labelledby="h-attn">
        <h2 id="h-attn" class="mb-3 flex items-center gap-2 text-lg font-semibold text-red-700">
          Needs attention <span class="rounded-full bg-red-600 px-2 py-0.5 text-xs text-white">{{ attention.length }}</span>
        </h2>
        <TransitionGroup name="list" tag="div" class="space-y-3"><JobCard v-for="j in attention" :key="j.id" :job="j" /></TransitionGroup>
      </section>

      <section aria-labelledby="h-active">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 id="h-active" class="flex items-center gap-2 text-lg font-semibold text-navy-900">
            In progress <span v-if="active.length" class="rounded-full bg-navy-800 px-2 py-0.5 text-xs text-white">{{ active.length }}</span>
          </h2>
          <button v-if="heldCount" type="button" @click="startAll().catch(() => {})"
                  class="inline-flex items-center gap-1.5 rounded-lg bg-navy-800 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-navy-700">
            <Icon name="play" class="size-4" /> Start all ({{ heldCount }} on hold)
          </button>
        </div>
        <TransitionGroup v-if="active.length" name="list" tag="div" class="space-y-3"><JobCard v-for="j in active" :key="j.id" :job="j" /></TransitionGroup>
        <p v-else class="rounded-2xl border-2 border-dashed border-navy-200 bg-white/60 py-10 text-center text-sm text-navy-400">
          <Icon name="download" class="mx-auto mb-2 size-8 text-navy-300" />No active downloads. Finished ones are in History and Library.
        </p>
      </section>
    </div>
  </main>
</template>
