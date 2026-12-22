import { reactive } from 'vue'

/** Each list keeps its own filters and scroller when leaving for an experiment. */
const lists = new Map<string, ReturnType<typeof newList>>()
function newList() {
  return reactive({ search: '', filter: '', sort: 'created', scroll: 0, pageScroll: 0 })
}

export function experimentList(environment: string, page: string) {
  const key = environment + '/' + page
  let entry = lists.get(key)
  if (!entry) {
    entry = newList()
    lists.set(key, entry)
  }
  return entry
}
