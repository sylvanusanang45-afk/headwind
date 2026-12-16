/** Where the truck is on a route at a given instant (straight-line between checkpoint ETAs). */
export function truckPositionAt(route, tsMs) {
  const cps = route.checkpoints;
  const last = cps.length - 1;
  const t = cps.map((c) => Date.parse(c.eta));
  if (tsMs <= t[0]) return [cps[0].lat, cps[0].lon];
  if (tsMs >= t[last]) return [cps[last].lat, cps[last].lon];
  let i = 1;
  while (i < last && t[i] < tsMs) i++;
  const span = t[i] - t[i - 1] || 1;
  const f = (tsMs - t[i - 1]) / span;
  return [
    cps[i - 1].lat + (cps[i].lat - cps[i - 1].lat) * f,
    cps[i - 1].lon + (cps[i].lon - cps[i - 1].lon) * f,
  ];
}
