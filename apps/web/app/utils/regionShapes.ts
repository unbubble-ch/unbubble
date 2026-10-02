/**
 * The document id of one region's shape, as `RegionMapShapes` defines it and
 * `RegionMap` references it. `country` is the outline painted underneath.
 */
export function regionShapeId(code: string): string {
  return `region-map-${code}`
}
