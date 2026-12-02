import type { Facility } from '../types/api'

function normalize(text: string) {
  return text.normalize('NFKC').toLowerCase().replace(/武汉市/g, '武汉').replace(/[\s·()（）\-]/g, '')
}

export function matchFacilities(items: Facility[], query: string, district: string) {
  const name = normalize(query)
  const area = normalize(district)
  return items.flatMap(item => {
    if (area && !normalize(`${item.district ?? ''} ${item.address ?? ''}`).includes(area)) return []
    const title = normalize(item.name)
    const id = normalize(item.facility_id)
    if (!name || title === name || id === name) return [{ item, rank: 0 }]
    if (title.startsWith(name)) return [{ item, rank: 1 }]
    if (title.includes(name) || id.includes(name)) return [{ item, rank: 2 }]
    return []
  }).sort((a, b) => a.rank - b.rank).map(result => result.item)
}
