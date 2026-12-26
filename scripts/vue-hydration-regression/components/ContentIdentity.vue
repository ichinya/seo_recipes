<script setup>
// Fixed local content only. This component is not an HTML sanitization example.
const html = '<span data-testid="stable-child">Stable fixture child</span>';
</script>

<template>
  <section data-testid="html-container" v-html="html" />
</template>
