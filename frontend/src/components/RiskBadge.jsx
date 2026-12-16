import { LEVELS } from '../lib/risk';

export default function RiskBadge({ level }) {
  return <span className={`badge lvl${level}`}>{LEVELS[level].label}</span>;
}
