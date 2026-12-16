import PlaceInput from './PlaceInput';
import { fmtLbs } from '../lib/format';

const EXAMPLES = [
  {
    name: 'Denver to Salt Lake City',
    origin: { label: 'Denver, Colorado, US', lat: 39.7392, lon: -104.9903 },
    destination: { label: 'Salt Lake City, Utah, US', lat: 40.7608, lon: -111.891 },
  },
  {
    name: 'Seattle to Boise',
    origin: { label: 'Seattle, Washington, US', lat: 47.6062, lon: -122.3321 },
    destination: { label: 'Boise, Idaho, US', lat: 43.615, lon: -116.2023 },
  },
  {
    name: 'Chicago to Minneapolis',
    origin: { label: 'Chicago, Illinois, US', lat: 41.8781, lon: -87.6298 },
    destination: { label: 'Minneapolis, Minnesota, US', lat: 44.9778, lon: -93.265 },
  },
  {
    name: 'Dallas to Atlanta',
    origin: { label: 'Dallas, Texas, US', lat: 32.7767, lon: -96.797 },
    destination: { label: 'Atlanta, Georgia, US', lat: 33.749, lon: -84.388 },
  },
];

const LOAD_PRESETS = [10000, 30000, 42000, 80000];
const INTERVALS = [
  { value: 'auto', label: 'Auto' },
  { value: '10', label: '10 mi' },
  { value: '25', label: '25 mi' },
  { value: '50', label: '50 mi' },
];

export default function TripForm({ form, setForm, onSubmit, loading }) {
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const ready = form.origin && form.destination;
  const load = Number(form.load);

  return (
    <form
      className="tripform"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
    >
      <div className="places">
        <PlaceInput
          label="Origin"
          placeholder="City or address"
          value={form.origin}
          onChange={(origin) => set({ origin })}
        />
        <button
          type="button"
          className="swap"
          title="Swap origin and destination"
          aria-label="Swap origin and destination"
          onClick={() => set({ origin: form.destination, destination: form.origin })}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M5 2v11M5 13l-2.5-2.5M5 13l2.5-2.5M11 14V3M11 3L8.5 5.5M11 3l2.5 2.5" />
          </svg>
        </button>
        <PlaceInput
          label="Destination"
          placeholder="City or address"
          value={form.destination}
          onChange={(destination) => set({ destination })}
        />
      </div>

      <div className="row2">
        <div className="field">
          <label htmlFor="dep">Departure</label>
          <input id="dep" type="datetime-local" value={form.departure} required onChange={(e) => set({ departure: e.target.value })} />
        </div>
        <div className="field">
          <label htmlFor="load">Load weight (lb)</label>
          <input
            id="load"
            type="number"
            inputMode="numeric"
            min="0"
            max="150000"
            step="500"
            value={form.load}
            required
            onChange={(e) => set({ load: e.target.value })}
          />
        </div>
      </div>

      <div className="chips" aria-label="Typical load weights">
        {LOAD_PRESETS.map((p) => (
          <button type="button" key={p} className={load === p ? 'chip on' : 'chip'} onClick={() => set({ load: String(p) })}>
            {fmtLbs(p)}
          </button>
        ))}
      </div>
      <p className="hint-text">
        {load > 40000
          ? 'Over 40,000 lb: 35 mph wind counts as Severe, and 45 mph or more is No Travel.'
          : load > 30000
            ? 'Over 30,000 lb: 45 mph wind is No Travel. Over 40,000 lb, 35 mph is already Severe.'
            : 'Under 30,000 lb: only the standard wind, rain and snow thresholds apply.'}
      </p>

      <fieldset className="field seg">
        <legend>Weather checkpoint spacing</legend>
        <div className="segmented">
          {INTERVALS.map((o) => (
            <label key={o.value} className={form.interval === o.value ? 'on' : ''}>
              <input type="radio" name="interval" value={o.value} checked={form.interval === o.value} onChange={() => set({ interval: o.value })} />
              {o.label}
            </label>
          ))}
        </div>
      </fieldset>

      <label className="check">
        <input type="checkbox" checked={form.hos} onChange={(e) => set({ hos: e.target.checked })} />
        <span>
          Add required rest stops to ETAs
          <small>30 min after 8 h of driving, 10 h off after 11 h</small>
        </span>
      </label>

      <button type="submit" className="primary" disabled={!ready || loading}>
        {loading ? 'Comparing routes…' : 'Compare routes'}
      </button>

      <div className="examples">
        <span>Try</span>
        {EXAMPLES.map((ex) => (
          <button type="button" key={ex.name} onClick={() => set({ origin: ex.origin, destination: ex.destination })}>
            {ex.name}
          </button>
        ))}
      </div>
    </form>
  );
}
