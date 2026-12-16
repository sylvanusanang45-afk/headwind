import { useEffect, useId, useRef, useState } from 'react';
import { searchPlaces } from '../api';

export default function PlaceInput({ label, value, onChange, placeholder }) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? '');
  const [options, setOptions] = useState([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const [status, setStatus] = useState('idle'); // idle | loading | empty | error

  // When the parent sets a place (swap button, example trips) show its name.
  useEffect(() => {
    if (value && value.label !== text) setText(value.label);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  useEffect(() => {
    const q = text.trim();
    if (q.length < 3 || (value && value.label === text)) {
      setOptions([]);
      setStatus('idle');
      return undefined;
    }
    const ctrl = new AbortController();
    const timer = setTimeout(async () => {
      setStatus('loading');
      try {
        const found = await searchPlaces(q, ctrl.signal);
        setOptions(found);
        setActive(found.length ? 0 : -1);
        setStatus(found.length ? 'idle' : 'empty');
      } catch (err) {
        if (err.name !== 'AbortError') {
          setOptions([]);
          setStatus('error');
        }
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [text, value]);

  function choose(place) {
    setText(place.label);
    setOpen(false);
    setOptions([]);
    onChange(place);
  }

  function onKeyDown(e) {
    if (!open || !options.length) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((a) => (a + 1) % options.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => (a - 1 + options.length) % options.length);
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault();
      choose(options[active]);
    } else if (e.key === 'Escape') {
      setOpen(false);
    }
  }

  const showList = open && (options.length > 0 || status !== 'idle');

  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        autoComplete="off"
        spellCheck="false"
        placeholder={placeholder}
        value={text}
        className={value ? 'picked' : ''}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
          if (value) onChange(null);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {showList && (
        <ul className="suggest" id={`${id}-list`} role="listbox">
          {status === 'loading' && <li className="hint">Searching…</li>}
          {options.map((o, i) => (
            <li
              key={`${o.lat},${o.lon},${o.label}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'on' : ''}
              onMouseDown={(e) => {
                e.preventDefault(); // choose before the input loses focus
                choose(o);
              }}
              onMouseEnter={() => setActive(i)}
            >
              {o.label}
            </li>
          ))}
          {status === 'empty' && <li className="hint">No matches. Try a city and state.</li>}
          {status === 'error' && <li className="hint">Place search isn't responding. Try again in a moment.</li>}
        </ul>
      )}
    </div>
  );
}
