import { fmtBrowser } from '../lib/format';
import { LEVELS, worstLevel } from '../lib/risk';

export default function DepartureAdvisor({ advisor, routes, onPick, disabled }) {
  const byId = Object.fromEntries(routes.map((r) => [r.id, r]));
  return (
    <section className="advisor" aria-labelledby="adv-h">
      <h3 id="adv-h">Should you leave later?</h3>
      <p>{advisor.message}</p>
      <ul className="advbars">
        {advisor.options.map((o) => {
          const level = worstLevel(o.miles_by_level);
          const best = o.offset_h === advisor.best_offset_h;
          return (
            <li key={o.offset_h}>
              <button
                type="button"
                disabled={disabled}
                className={best ? 'best' : ''}
                title={`${fmtBrowser(Date.parse(o.departure))}: best route is ${byId[o.route_id]?.label}, worst conditions ${LEVELS[level].label}`}
                onClick={() => onPick(o.departure)}
              >
                <i style={{ background: LEVELS[level].color }} />
                <span>{o.offset_h === 0 ? 'Plan' : `+${o.offset_h}h`}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <small>Each bar is the best route if you leave that many hours after your planned departure. Click one to re-run the trip.</small>
    </section>
  );
}
