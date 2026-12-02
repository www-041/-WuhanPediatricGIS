<script setup lang="ts">
withDefaults(defineProps<{
  title?: string
  kicker?: string
  desc?: string
  variant?: 'default' | 'accent' | 'dark' | 'teal'
  hover?: boolean
  flat?: boolean
  pad?: 'default' | 'sm'
}>(), { variant: 'default', hover: false, flat: false, pad: 'default' })
</script>

<template>
  <section
    class="bento-card"
    :class="[
      variant === 'accent' ? 'is-accent' : variant === 'dark' ? 'is-dark' : variant === 'teal' ? 'is-teal' : '',
      hover ? 'is-hover' : '',
      flat ? 'is-flat' : '',
      pad === 'sm' ? 'pad-sm' : '',
    ]"
  >
    <header v-if="title || kicker || $slots.actions" class="card-head">
      <div>
        <p v-if="kicker" class="card-kicker">{{ kicker }}</p>
        <h3 v-if="title" class="card-title">{{ title }}</h3>
        <p v-if="desc" class="card-desc">{{ desc }}</p>
      </div>
      <slot name="actions" />
    </header>
    <slot />
  </section>
</template>
