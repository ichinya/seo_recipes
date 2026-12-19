<script setup>
import { ref, useId } from 'vue';
const model = ref('initial');
const id = useId();
defineExpose({ model });
</script>

<template>
  <section>
    <label :for="id">Fixture input</label>
    <input :id="id" v-model="model" data-testid="input" />
    <output data-testid="model">{{ model }}</output>
  </section>
</template>
