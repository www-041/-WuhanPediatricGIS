export type PageId = 'overview' | 'spatial' | 'optimization' | 'gallery'

export interface NavItem {
  id: PageId
  label: string
  en: string
  icon: string
}
