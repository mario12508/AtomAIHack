import { useEffect, useRef, useState } from 'react';
import { formatDate, formatNumber, fruitInfo, parseDate } from './nutrition.js';

const icons = {
  scan: <><path d="M8 3H5a2 2 0 0 0-2 2v3m13-5h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m8 0h3a2 2 0 0 0 2-2v-3"/><path d="M12 17c-2.7-1-4-3-4-6 3.2 0 5 1.1 5 4 0-2.8 1.3-4.3 3.4-5.3.8 3.3-.7 6.1-4.4 7.3Z"/></>,
  analysis: <><path d="M8 3H5a2 2 0 0 0-2 2v3m13-5h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m8 0h3a2 2 0 0 0 2-2v-3M7 12h10"/></>,
  history: <><path d="M3 12a9 9 0 1 1 2.6 6.4M3 12V6m0 6h6"/><path d="M12 7v5l3 2"/></>,
  diary: <><path d="M5 4h13a1 1 0 0 1 1 1v15H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2m-2 13a2 2 0 0 1 2-2h13M8 8h7m-7 3h4"/></>,
  user: <><circle cx="12" cy="8" r="3.3"/><path d="M5 20v-1a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v1"/></>,
  upload: <><path d="M12 15V4m-4 4 4-4 4 4M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/></>,
  download: <path d="M12 4v11m-4-4 4 4 4-4M4 16v4h16v-4"/>,
  play: <path d="m8 5 12 7-12 7V5Z"/>,
  camera: <><path d="M4 7h4l2-3h4l2 3h4v13H4z"/><circle cx="12" cy="13" r="3.3"/></>,
  photo: <><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="9" r="1.5"/><path d="m3 17 4-4 4 4 4-5 6 6"/></>,
  film: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 5v14M17 5v14M3 10h4m-4 4h4m10-4h4m-4 4h4"/></>,
  arrow: <path d="M4 12h15m-6-6 6 6-6 6"/>,
  chevron: <path d="m9 6 6 6-6 6"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
  trash: <><path d="M4 7h16m-14 0 1 13h10l1-13M9 7V4h6v3m-5 4v5m4-5v5"/></>,
  check: <path d="m5 12 4 4L19 6"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  calendar: <><rect x="4" y="6" width="16" height="14" rx="2"/><path d="M8 4v4m8-4v4M4 11h16m-11 4h1m4 0h1"/></>,
  bookmark: <path d="M6 4h12v17l-6-4-6 4V4Z"/>,
  logout: <><path d="M10 5H5v14h5m5-12 5 5-5 5m5-5H9"/></>,
  info: <><circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/></>,
  apple: <><path d="M12 7c-.1-2 1.2-3.5 3.6-4-.2 2-1.6 3.6-3.6 4ZM12 8c-2.2-1.4-5.1-1.4-6.7.7-2 2.7-.7 7.3 1.2 9.8 1.2 1.5 2.5 2 4.1 1.4l1.4-.5 1.4.5c1.6.6 2.9.1 4.1-1.4 1.9-2.5 3.2-7.1 1.2-9.8C17.1 6.6 14.2 6.6 12 8Z"/></>,
  banana: <path d="M18 4c-.5 7.8-4.3 12.1-12.7 12.5L4 18.8c8.3 2.6 15.8-2.6 16-12.8l1-1-2-2-1 1Z"/>,
  pear: <><path d="M12 6c.4-1.8 1.5-2.9 3.4-3.3M12 6c-3.3 0-3.6 2.9-4.8 4.7C6 12.6 4.5 14 4.5 16.3c0 3 2.4 4.7 7.5 4.7s7.5-1.7 7.5-4.7c0-2.3-1.5-3.7-2.7-5.6C15.6 8.9 15.3 6 12 6Z"/></>,
  orange: <><circle cx="12" cy="13" r="7.5"/><path d="M12 5.5c.3-1.8 1.5-3 3.8-3.5-.4 2.1-1.7 3.3-3.8 3.5Zm2 11.5h.01m2-2h.01"/></>,
};

export function Icon({ name, size = 20, className = '' }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {icons[name] ?? icons.scan}
    </svg>
  );
}

export function Brand({ compact = false }) {
  return (
    <a className={compact ? 'brand brand-small' : 'brand'} href="#home" aria-label="FruitLens — главная">
      <span className="brand-icon"><Icon name="pear" size={compact ? 17 : 29} /></span>
      <span>Fruit<span className="brand-accent">Lens</span></span>
    </a>
  );
}

export function ErrorNote({ children }) {
  return children ? <p className="error-note" role="alert"><Icon name="info" size={17} />{children}</p> : null;
}

export function Status({ children }) {
  return <div className="status" role="status"><span className="spinner" />{children}</div>;
}

export function DateField({ value, onChange, label, showLabel = false }) {
  const field = useRef(null);
  const [text, setText] = useState(() => formatDate(value));
  const [invalid, setInvalid] = useState(false);

  useEffect(() => {
    setText(formatDate(value));
    setInvalid(false);
    field.current.setCustomValidity('');
  }, [value]);

  function update(event) {
    const input = event.currentTarget;
    const date = parseDate(input.value);
    setText(input.value);
    setInvalid(!date);
    input.setCustomValidity(date ? '' : 'Введите существующую дату в формате ДД/ММ/ГГГГ.');
    if (date) onChange(date);
  }

  return (
    <div className="date-field">
      <label>
        <span className={showLabel ? undefined : 'visually-hidden'}>{label}</span>
        <input ref={field} type="text" value={text} onChange={update} placeholder="дд/мм/гггг"
          title="Формат ДД/ММ/ГГГГ" aria-invalid={invalid} autoComplete="off" maxLength={10} required />
      </label>
      <span className="calendar-control">
        <Icon name="calendar" size={18} />
        <input type="date" value={value} aria-label={`Выбрать в календаре: ${label.toLowerCase()}`}
          min="0001-01-01" max="9999-12-31"
          onClick={(event) => event.currentTarget.showPicker?.()}
          onChange={(event) => {
            if (!event.currentTarget.value || !event.currentTarget.validity.valid) return;
            setText(formatDate(event.currentTarget.value));
            setInvalid(false);
            field.current.setCustomValidity('');
            onChange(event.currentTarget.value);
          }} />
      </span>
    </div>
  );
}

export function EmptyState({ icon, title, children, action }) {
  return (
    <div className="empty-state card">
      <span className="feature-icon"><Icon name={icon} size={25} /></span>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Modal({ title, children, onClose, busy = false }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog.open) dialog.showModal();
    return () => { if (dialog.open) dialog.close(); };
  }, []);

  return (
    <dialog
      className="modal"
      ref={ref}
      aria-labelledby="modal-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <div className="modal-content">
        <button type="button" className="icon-button modal-close" aria-label="Закрыть" onClick={onClose} disabled={busy}>
          <Icon name="close" />
        </button>
        <h2 id="modal-title">{title}</h2>
        {children}
      </div>
    </dialog>
  );
}

export function NutritionBalance({ totals, energyLabel }) {
  const { protein, fat, carbs, kcal } = totals;
  const total = protein + fat + carbs;
  const proteinEnd = total ? (protein / total) * 100 : 0;
  const fatEnd = total ? ((protein + fat) / total) * 100 : 0;
  const fill = total
    ? `conic-gradient(#c27b90 0 ${proteinEnd}%, #e0a76b ${proteinEnd}% ${fatEnd}%, #9a8bc1 ${fatEnd}% 100%)`
    : 'var(--line)';
  return (
    <div className="nutrition-balance">
      <div className="balance-ring" style={{ background: fill }}>
        <div><strong>{formatNumber(kcal)}</strong><span>{energyLabel}</span></div>
      </div>
      <div className="balance-values">
        <h3>БЖУ по массе</h3>
        <dl>
          <div className="metric-protein"><dt>Белки</dt><dd>{formatNumber(protein)} г</dd></div>
          <div className="metric-fat"><dt>Жиры</dt><dd>{formatNumber(fat)} г</dd></div>
          <div className="metric-carbs"><dt>Углеводы</dt><dd>{formatNumber(carbs)} г</dd></div>
        </dl>
      </div>
    </div>
  );
}

export function FruitIcon({ className }) {
  const fruit = fruitInfo(className);
  return <span className={`fruit-icon fruit-${fruit.color}`}><Icon name={fruit.color} size={21} /></span>;
}
