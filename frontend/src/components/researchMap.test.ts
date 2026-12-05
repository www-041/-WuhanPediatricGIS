import { describe, expect, it, vi } from 'vitest'
import Feature from 'ol/Feature'
import MultiPolygon from 'ol/geom/MultiPolygon'
import View from 'ol/View'
import type Map from 'ol/Map'
import { fitShared, researchExtents } from './researchMap'

describe('research map location', () => {
  it('identifies the mainland by area independent of polygon order', () => {
    const island = [[100, 100], [102, 100], [102, 102], [100, 102], [100, 100]]
    const mainland = [[0, 0], [20, 0], [20, 10], [0, 10], [0, 0]]
    const geometry = new MultiPolygon([[island], [mainland]])
    const extents = researchExtents([new Feature(geometry)])
    expect(extents.main).toEqual([0, 0, 20, 10])
    expect(extents.enclave).toEqual([100, 100, 102, 102])
    expect(extents.all).toEqual([0, 0, 102, 102])
    expect(geometry.getPolygons()).toHaveLength(2)
  })
  it('fits one shared view using the smaller display area', () => {
    const view = new View()
    const fit = vi.spyOn(view, 'fit').mockImplementation(() => {})
    const maps = [{ getSize: () => [520, 360] }, { getSize: () => [510, 350] }] as Map[]
    expect(fitShared(view, maps, [0, 0, 20, 10])).toBe(true)
    expect(fit).toHaveBeenCalledExactlyOnceWith([0, 0, 20, 10], expect.objectContaining({ size: [510, 350] }))
  })
})
