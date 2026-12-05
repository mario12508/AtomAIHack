import { useEffect, useState } from 'react';
import { request } from './api.js';
import { formatDate, formatNumber, formatTime, fruitInfo, getLocalDate } from './nutrition.js';
import { formatFrameTime } from './video.js';
import { DateField, EmptyState, ErrorNote, FruitIcon, Icon, Modal, NutritionBalance, Status } from './ui.jsx';

const pageSize = 12;

function useEntries(path, revision) {
  const [state, setState] = useState(null);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (!path) {
      setState(null);
      return;
    }
    const controller = new AbortController();
    request(path, { signal: controller.signal }).then(
      (data) => { if (!controller.signal.aborted) setState({ path, data }); },
      (failure) => { if (!controller.signal.aborted) setState({ path, error: failure.message }); },
    );
    return () => controller.abort();
  }, [path, reload, revision]);

  return {
    data: state?.path === path ? state.data : null,
    error: state?.path === path ? state.error : '',
    refresh: () => { setState(null); setReload((count) => count + 1); },
  };
}

export function RecentHistory({ user, revision, onOpen, onLogin }) {
  const { data, error } = useEntries(user ? '/history?limit=3&offset=0' : null, revision);
  return (
    <section className="card recent-history" aria-labelledby="recent-title">
      <div className="recent-heading">
        <h2 id="recent-title">История анализов</h2>
        {user && <a className="recent-link" href="#history">Вся история <Icon name="arrow" size={17} /></a>}
      </div>
      {!user && <div className="recent-empty"><span>Войдите, чтобы сохранять фото и открывать результаты позже.</span>
        <button type="button" className="button secondary" onClick={onLogin}>Войти</button></div>}
      {user && error && <ErrorNote>{error}</ErrorNote>}
      {user && !error && !data && <Status>Загружаем историю…</Status>}
      {data && !data.items.length && <p className="muted">Здесь появятся сохранённые фото и кадры.</p>}
      {!!data?.items.length && (
        <div className="recent-grid">
          {data.items.map((item) => (
            <button type="button" className="recent-item" key={item.id} onClick={() => onOpen(item)}>
              <img src={item.image_url} alt="" loading="lazy" />
              <span className="recent-item-copy">
                <strong title={item.filename}>{item.filename}</strong>
                <span>{formatDate(item.created_at)} · {formatTime(item.created_at)}</span>
                <span>{item.detections.length} шт. · {formatNumber(item.totals.kcal)} ккал</span>
              </span>
              <Icon name="chevron" size={16} />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function DeleteButton({ label, onClick }) {
  return (
    <button className="icon-button delete-button" type="button" aria-label={label} title={label} onClick={onClick}>
      <Icon name="trash" size={18} />
    </button>
  );
}

function DeleteDialog({ title, children, endpoint, onClose, onDeleted }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function remove() {
    setBusy(true);
    setError('');
    try {
      await request(endpoint, { method: 'DELETE' });
      onDeleted();
      onClose();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={title} onClose={onClose} busy={busy}>
      <p className="muted">{children}</p>
      <ErrorNote>{error}</ErrorNote>
      <div className="action-group">
        <button type="button" className="button secondary" onClick={onClose} disabled={busy}>Отмена</button>
        <button type="button" className="button danger" onClick={remove} disabled={busy}>{busy ? 'Удаляем…' : 'Удалить'}</button>
      </div>
    </Modal>
  );
}

export function LockedPage({ title, icon, description, onLogin }) {
  return (
    <section className="page">
      <div className="page-heading"><h1>{title}</h1></div>
      <EmptyState icon={icon} title="Войдите в аккаунт" action={
        <button type="button" className="button primary" onClick={onLogin}>Войти <Icon name="arrow" size={17} /></button>
      }>{description}</EmptyState>
    </section>
  );
}

export function History({ onOpen, onDelete }) {
  const [offset, setOffset] = useState(0);
  const [remove, setRemove] = useState(null);
  const { data, error, refresh } = useEntries(`/history?limit=${pageSize}&offset=${offset}`);

  return (
    <section className="page library">
      <div className="page-heading">
        <div><h1>История</h1><p>Сохранённые фото и кадры</p></div>
        <a className="button secondary" href="#home"><Icon name="analysis" size={18} /> К анализу</a>
      </div>
      {error && <div className="card section-state"><ErrorNote>{error}</ErrorNote><button className="button secondary" onClick={refresh}>Повторить</button></div>}
      {!error && !data && <div className="card section-state"><Status>Загружаем историю…</Status></div>}
      {data && !data.items.length && (
        <EmptyState icon="history" title="История пока пуста"
          action={<a className="button primary" href="#home">Анализировать фото <Icon name="arrow" size={17} /></a>}>
          Новые анализы фото сохранятся здесь автоматически.
        </EmptyState>
      )}
      {!!data?.items.length && (
        <div className="history-grid">
          {data.items.map((item) => (
            <article className="card history-card" key={item.id}>
              <button type="button" className="history-open" onClick={() => onOpen(item)}>
                <div className="history-image">
                  <img src={item.image_url} alt="" loading="lazy" />
                  <span className="history-kind">
                    <Icon name={item.kind === 'video' ? 'film' : 'photo'} size={15} />
                    {item.kind === 'video' ? `Кадр${item.time_seconds == null ? '' : ` · ${formatFrameTime(item.time_seconds)}`}` : 'Фото'}
                  </span>
                </div>
                <div className="history-caption">
                  <strong title={item.filename}>{item.filename}</strong>
                  <span>{formatDate(item.created_at)} · {formatNumber(item.totals.kcal)} ккал</span>
                </div>
              </button>
              <DeleteButton label={`Удалить из истории: ${item.filename}`} onClick={() => setRemove(item)} />
            </article>
          ))}
        </div>
      )}
      {!!data && data.total > pageSize && (
        <div className="pagination">
          <button type="button" className="button secondary" disabled={offset === 0} onClick={() => setOffset(offset - pageSize)}>Назад</button>
          <span>{offset + 1}–{Math.min(offset + pageSize, data.total)} из {data.total}</span>
          <button type="button" className="button secondary" disabled={offset + pageSize >= data.total} onClick={() => setOffset(offset + pageSize)}>Далее</button>
        </div>
      )}
      {remove && (
        <DeleteDialog title="Удалить анализ?" endpoint={`/history/${encodeURIComponent(remove.id)}`} onClose={() => setRemove(null)}
          onDeleted={() => {
            onDelete(remove.id);
            if (data.items.length === 1 && offset > 0) setOffset(offset - pageSize);
            else refresh();
          }}>
          Фото и результат будут удалены из истории.
        </DeleteDialog>
      )}
    </section>
  );
}

export function Diary({ date, setDate }) {
  const [remove, setRemove] = useState(null);
  const { data, error, refresh } = useEntries(`/diary?date=${encodeURIComponent(date)}`);
  function shiftDate(step) {
    const value = new Date(`${date}T12:00:00`);
    value.setDate(value.getDate() + step);
    setDate(getLocalDate(value));
  }

  return (
    <section className="page library">
      <div className="page-heading">
        <div><h1>Дневник питания</h1><p>Фрукты и КБЖУ по дням</p></div>
        <div className="date-nav">
          <button type="button" className="icon-button previous-date" aria-label="Предыдущий день" onClick={() => shiftDate(-1)}><Icon name="chevron" size={18} /></button>
          <DateField label="Дата дневника" value={date} onChange={setDate} />
          <button type="button" className="icon-button" aria-label="Следующий день" onClick={() => shiftDate(1)}><Icon name="chevron" size={18} /></button>
        </div>
      </div>
      {error && <div className="card section-state"><ErrorNote>{error}</ErrorNote><button type="button" className="button secondary" onClick={refresh}>Повторить</button></div>}
      {!data && !error && <div className="card section-state"><Status>Загружаем дневник…</Status></div>}
      {data && (
        <>
          <div className="card diary-totals">
            <h2><Icon name="calendar" size={21} /> {formatDate(date)}</h2>
            <NutritionBalance totals={data.totals} energyLabel="ккал за день" />
          </div>
          {!data.items.length ? (
            <EmptyState icon="diary" title="На этот день записей нет"
              action={<a className="button primary" href="#home">Перейти к анализу <Icon name="arrow" size={17} /></a>}>
              Откройте сохранённый анализ и добавьте порцию в дневник.
            </EmptyState>
          ) : (
            <div className="card diary-section">
              <h2>Записи</h2>
              <ul className="diary-entries">
                {data.items.map((item) => (
                  <li className="diary-entry" key={item.id}>
                    <FruitIcon className={item.servings[0]?.class_name ?? 'apple'} />
                    <div className="diary-entry-text">
                      <strong>{item.servings.map((serving) => fruitInfo(serving.class_name).name).join(', ') || item.filename}</strong>
                      <span>{formatTime(item.created_at)} · {formatNumber(item.totals.grams)} г</span>
                    </div>
                    <dl className="diary-entry-nutrition">
                      <div><dt>Калории</dt><dd>{formatNumber(item.totals.kcal)} ккал</dd></div>
                      <div><dt>Белки</dt><dd>{formatNumber(item.totals.protein)} г</dd></div>
                      <div><dt>Жиры</dt><dd>{formatNumber(item.totals.fat)} г</dd></div>
                      <div><dt>Углеводы</dt><dd>{formatNumber(item.totals.carbs)} г</dd></div>
                    </dl>
                    <DeleteButton label="Удалить запись из дневника" onClick={() => setRemove(item)} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {remove && (
        <DeleteDialog title="Удалить запись?" endpoint={`/diary/${encodeURIComponent(remove.id)}`}
          onClose={() => setRemove(null)} onDeleted={refresh}>
          Порция будет удалена из дневника, итог за день пересчитается.
        </DeleteDialog>
      )}
    </section>
  );
}
