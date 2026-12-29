<script setup lang="ts">
import { computed, reactive } from 'vue'
import offers from './offers.json'

const defaults = { kind: '', region: '', cpu: '', ram: '', disk: '', budget: '', traffic: '', unknown: true }
const filter = reactive({ ...defaults })
const regions = [...new Set(offers.flatMap(row => row.region?.trim() ? [row.region] : []))]
const numeric = [['cpu','vCPU от'],['ram','RAM от, ГБ'],['disk','Диск от, ГБ'],['budget','До ₽/месяц']] as const
const source = 'https://github.com/ichinya/seo_recipes/blob/a083593179badd2eea8c03fe30c61f3e0d4b2113/docs/hosting/providers/'
const visible = computed(() => offers.filter(row => {
  if ('promotional' in row && row.promotional) return false
  if (row.price !== null && (row.currency !== 'RUB' || row.period !== 'month')) return false
  if (filter.kind && row.kind !== filter.kind) return false
  if (filter.region && row.region !== filter.region) return false
  if (!filter.unknown && (!row.region || !row.network || row.price === null)) return false
  if (filter.traffic && !row.network?.includes(filter.traffic)) return false
  for (const [field] of numeric) {
    if (filter[field] === '') continue
    const limit = Number(filter[field])
    if (field === 'budget') {
      if (row.currency !== 'RUB' || row.period !== 'month' || row.price === null || row.price > limit) return false
    } else if (row[field] < limit) return false
  }
  return true
}))
</script>

<template>
  <div class="history-compare">
    <div class="filters">
      <label>Услуга<select v-model="filter.kind"><option value="">Все</option><option>VDS</option><option>VPS</option></select></label>
      <label>Локация
        <select v-model="filter.region">
          <option value="">Все</option>
          <option v-for="region in regions" :key="region" :value="region">{{ region }}</option>
        </select>
      </label>
      <label v-for="[field, title] in numeric" :key="field">{{title}}
        <input v-model="filter[field]" type="number" min="0" step="any">
      </label>
      <label>Канал<select v-model="filter.traffic"><option value="">Любой</option><option>300 Мбит/с</option><option>1 Гбит/с</option><option>3 Гбит/с</option></select></label>
    </div>
    <label><input v-model="filter.unknown" type="checkbox"> Показать неполные записи</label>
    <button type="button" @click="Object.assign(filter, defaults)">Сбросить</button>
    <p aria-live="polite">Записей в выборке — {{visible.length}} из {{offers.length}}</p>
    <table v-if="visible.length">
      <caption>Архив наблюдений за 2026 год</caption>
      <thead><tr><th>Карточка</th><th>Услуга и регион</th><th>vCPU / RAM / диск, ГБ</th><th>₽ в месяц</th><th>Канал</th><th>Источник и дата</th></tr></thead>
      <tbody>
        <tr v-for="row in visible" :key="row.slug">
          <th scope="row"><a :href="'./'+row.slug+'.html'">{{row.name}}</a></th>
          <td>{{row.kind}} · {{row.region ?? 'нет данных'}}</td>
          <td>{{row.cpu}} / {{row.ram}} / {{row.disk}}</td>
          <td>{{row.price ?? 'нет данных'}}</td><td>{{row.network ?? 'нет данных'}}</td>
          <td><a :href="source+row.slug+'.md'+(row.line?'#L'+row.line:'')">{{row.checked}}</a> · {{row.note}}</td>
        </tr>
      </tbody>
    </table>
    <p v-else>Нет записей с подтверждёнными параметрами. Уберите один из фильтров.</p>
  </div>
</template>

<style scoped>
.filters { display:grid; gap:.75rem; grid-template-columns:repeat(auto-fit,minmax(9rem,1fr)); margin:1rem 0 }
.filters label { display:grid; gap:.3rem }
.filters input, select, button { min-width:0; color:inherit; background:transparent; padding:.45rem; border:1px solid currentColor; border-radius:.4rem }
button { margin:.6rem; cursor:pointer }
table { display:block; overflow-x:auto; font-size:.9rem }
th,td { min-width:6rem; vertical-align:top }
caption { padding:.6rem; font-weight:bold }
</style>
