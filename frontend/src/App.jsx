import { useCallback, useMemo, useRef, useState } from 'react';
import { analyzeTrip } from './api';
import TripForm from './components/TripForm';
import RouteList from './components/RouteList';
import MileBar from './components/MileBar';
import CheckpointTable from './components/CheckpointTable';
import DepartureAdvisor from './components/DepartureAdvisor';
import MapView from './components/MapView';
import HeatPanel from './components/HeatPanel';
import { LEVELS } from './lib/risk';
import { defaultDeparture, fmtDuration, fmtLocal, fmtMiles, toLocalInput } from './lib/format';

const INITIAL_FORM = {
  origin: null,
  destination: null,
  departure: defaultDeparture(),
  load: '42000',
  interval: 'auto',
  hos: false,
};

export default function App() {
  const [form, setForm] = useState(INITIAL_FORM);
  const [status, setStatus] = useState('idle'); // idle | loading | done | error
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [activeCp, setActiveCp] = useState(null);
  const [hour, setHour] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [showHeat, setShowHeat] = useState(true);
  const abortRef = useRef(null);

  const run = useCallback(
    async (f) => {
      const load = Number(f.load);
      if (!f.origin || !f.destination) return setFailure('Pick both places from the suggestions so we know exactly where you mean.');
      if (!Number.isFinite(load) || load < 0 || load > 150000) return setFailure('Load weight must be between 0 and 150,000 lb.');
      const departure = new Date(f.departure);
      if (Number.isNaN(departure.getTime())) return setFailure('Choose a departure date and time.');

      abortRef.current?.abort();
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      setStatus('loading');
      setError('');
      setPlaying(false);
      try {
        const data = await analyzeTrip(
          {
            origin: f.origin,
            destination: f.destination,
            departure: departure.toISOString(),
            load_lbs: Math.round(load),
            interval: f.interval,
            hos: f.hos,
          },
          ctrl.signal,
        );
        setResult(data);
        setSelectedId(data.recommended_id);
        setActiveCp(null);
        setHour(0);
        setStatus('done');
      } catch (err) {
        if (err.name === 'AbortError') return;
        setFailure(err.message);
      }

      function setFailure(msg) {
        setError(msg);
        setStatus('error');
      }
    },
    [],
  );

  const selectRoute = useCallback((id) => {
    setSelectedId(id);
    setActiveCp(null);
  }, []);

  const pickDeparture = (iso) => {
    const next = { ...form, departure: toLocalInput(new Date(iso)) };
    setForm(next);
    run(next);
  };

  const selected = useMemo(() => result?.routes.find((r) => r.id === selectedId) ?? null, [result, selectedId]);
  const loading = status === 'loading';

  return (
    <div className="app">
      <aside className="side">
        <header className="brand">
          <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
            <rect width="32" height="32" rx="7" fill="#fff" fillOpacity=".12" />
            <path d="M7 21h12.5M7 15.5h17M7 10h9" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" fill="none" />
          </svg>
          <div>
            <h1>Headwind</h1>
            <p>Weather-aware truck routing</p>
          </div>
        </header>

        <div className="sidebody">
          <TripForm form={form} setForm={setForm} onSubmit={() => run(form)} loading={loading} />

          <div aria-live="polite">
            {loading && (
              <div className="notice busy">
                <span className="spinner" aria-hidden="true" />
                <div>
                  <b>Finding routes and pulling forecasts</b>
                  <small>Long trips can take 10 to 20 seconds.</small>
                </div>
              </div>
            )}
            {status === 'error' && <div className="notice error" role="alert">{error}</div>}
          </div>

          {!result && status !== 'loading' && (
            <p className="empty">
              Enter a trip to compare three routes. Headwind checks the forecast at every checkpoint for the hour your truck will
              actually be there, then scores it against your load.
            </p>
          )}

          {result && (
            <div className={loading ? 'results stale' : 'results'}>
              <section className="verdict">
                <h2>
                  Recommended: <span>{result.routes.find((r) => r.id === result.recommended_id).label}</span>
                </h2>
                <p>{result.rationale}</p>
                {result.warnings.map((w) => (
                  <p key={w} className="warn">{w}</p>
                ))}
              </section>

              <RouteList routes={result.routes} recommendedId={result.recommended_id} selectedId={selectedId} onSelect={selectRoute} />

              {selected && (
                <section className="detail" aria-labelledby="detail-h">
                  <h3 id="detail-h">{selected.label} in detail</h3>
                  <dl className="facts">
                    <div><dt>Driving</dt><dd>{fmtDuration(selected.drive_s)}</dd></div>
                    <div><dt>Distance</dt><dd>{fmtMiles(selected.distance_mi)}</dd></div>
                    <div><dt>Average risk</dt><dd>{selected.summary.avg_risk.toFixed(2)} <small>of 4</small></dd></div>
                    <div>
                      <dt>Departs</dt>
                      <dd>{fmtLocal(selected.depart, result.routes[0].checkpoints[0].utc_offset_s, result.routes[0].checkpoints[0].tz)}</dd>
                    </div>
                  </dl>
                  <MileBar miles={selected.summary.miles_by_level} total={selected.distance_mi} legend />
                  {selected.summary.max_level >= 3 && (
                    <p className="warn">
                      Worst spot: mile {selected.checkpoints[selected.summary.worst_index].mile},{' '}
                      {LEVELS[selected.summary.max_level].label.toLowerCase()} conditions.
                    </p>
                  )}
                  <h4>
                    Checkpoints <small>every {result.meta.interval_mi} mi{result.meta.interval_mode === 'auto' ? ' (auto)' : ''}</small>
                  </h4>
                  <CheckpointTable route={selected} activeCp={activeCp} onActive={setActiveCp} />
                </section>
              )}

              <DepartureAdvisor advisor={result.advisor} routes={result.routes} onPick={pickDeparture} disabled={loading} />

              <footer className="credits">
                Weather: {result.meta.weather_source}. Routes: OpenStreetMap data via OSRM. Driving times are scaled by{' '}
                {result.meta.truck_speed_factor}× to approximate a loaded truck.
              </footer>
            </div>
          )}
        </div>
      </aside>

      <main className="stage">
        <MapView
          result={result}
          selectedId={selectedId}
          onSelectRoute={selectRoute}
          hour={hour}
          showHeat={showHeat}
          activeCp={activeCp}
          onActiveCp={setActiveCp}
        />
        <div className="legend" aria-label="Risk legend">
          {LEVELS.map((l) => (
            <span key={l.key}><i style={{ background: l.color }} />{l.label}</span>
          ))}
        </div>
        {result && selected && (
          <HeatPanel
            result={result}
            route={selected}
            hour={hour}
            setHour={setHour}
            playing={playing}
            setPlaying={setPlaying}
            showHeat={showHeat}
            setShowHeat={setShowHeat}
          />
        )}
      </main>
    </div>
  );
}
