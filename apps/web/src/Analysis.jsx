import { useCallback, useEffect, useRef, useState } from 'react';
import { analyze, request } from './api.js';
import { downloadAnalysis } from './export.js';
import { RecentHistory } from './Library.jsx';
import { formatNumber, fruitInfo, getGramOverrides, getLocalDate, getNutrition, maxGrams, minGrams, validGrams } from './nutrition.js';
import { captureFrame, formatFrameTime } from './video.js';
import { DateField, ErrorNote, FruitIcon, Icon, Modal, NutritionBalance, Status } from './ui.jsx';

const demoUrl = '/workspace-fruit.jpg';
const fruitClasses = ['apple', 'banana', 'pear', 'orange'];
const maxImageMiB = 12;
const maxImageBytes = maxImageMiB * 1024 * 1024;
const allowedFiles = 'image/jpeg,image/png,image/webp,video/*,.jpg,.jpeg,.png,.webp,.mp4,.mov,.webm';

function getFileKind(file) {
  if (file.type.startsWith('video/') || /\.(mp4|mov|webm|m4v|ogv|avi|mkv)$/i.test(file.name)) return 'video';
  if (['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || /\.(jpe?g|png|webp)$/i.test(file.name)) return 'photo';
  return null;
}

function formatFruitCount(count) {
  const tens = count % 100;
  const ones = count % 10;
  if (tens >= 11 && tens <= 14) return `${count} фруктов`;
  if (ones === 1) return `${count} фрукт`;
  if (ones >= 2 && ones <= 4) return `${count} фрукта`;
  return `${count} фруктов`;
}

function UploadArea({ onPick, onOpen, error }) {
  const [dragging, setDragging] = useState(false);
  return (
    <div
      className={`upload-area${dragging ? ' is-dragging' : ''}`}
      onDragOver={(event) => {
        event.preventDefault();
        event.dataTransfer.dropEffect = 'copy';
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        const file = event.dataTransfer.files[0];
        if (file) onPick(file);
      }}
    >
      <button className="upload-pick" type="button" onClick={onOpen}>
        <span className="feature-icon upload-icon"><Icon name="photo" size={23} /></span>
        <span><strong>Загрузить фото или видео</strong>
          <small>JPEG, PNG, WebP до {maxImageMiB} МБ · можно перетащить файл</small></span>
        <Icon className="upload-arrow" name="upload" size={21} />
      </button>
      <ErrorNote>{error}</ErrorNote>
    </div>
  );
}

function DemoImage({ onDemo }) {
  return (
    <div className="demo">
      <img src={demoUrl} alt="Яблоки, бананы, груши и апельсины на льняной скатерти" fetchPriority="high" />
      <div className="demo-shade" />
      <span className="demo-caption"><Icon name="photo" size={15} /> Пример кадра</span>
      <span className="demo-corner top-left" /><span className="demo-corner top-right" />
      <span className="demo-corner bottom-left" /><span className="demo-corner bottom-right" />
      <button type="button" className="mobile-demo" aria-label="Анализировать пример" onClick={onDemo}>
        <Icon name="analysis" size={29} />
      </button>
    </div>
  );
}

function IdleResult({ onDemo }) {
  return (
    <div className="card result-panel idle-result">
      <h2>Результат анализа</h2>
      <p className="muted result-intro">Загрузите файл или запустите пример.</p>
      <ul className="idle-fruits">
        {fruitClasses.map((name) => <li key={name}>
          <FruitIcon className={name} /><strong>{fruitInfo(name).name}</strong><span>—</span>
        </li>)}
      </ul>
      <button className="button primary run-demo" type="button" onClick={onDemo}>
        <Icon name="play" size={19} /> Анализировать пример
      </button>
    </div>
  );
}

function DetectionImage({ analysis, boxes }) {
  const stageRatio = analysis.width / analysis.height || 1;
  return (
    <div className="detection-image" style={{ width: `min(100%, ${Math.round(stageRatio * 540)}px)`, aspectRatio: stageRatio }}>
      <img src={analysis.image_url} alt={analysis.kind === 'video' ? 'Выбранный кадр видео' : 'Проанализированное фото'} />
      {boxes && analysis.detections.map((detection, index) => {
        const [x1, y1, x2, y2] = detection.bbox;
        const fruit = fruitInfo(detection.class_name);
        const top = 100 * y1 / analysis.height;
        const style = {
          left: `${100 * x1 / analysis.width}%`,
          top: `${top}%`,
          width: `${100 * (x2 - x1) / analysis.width}%`,
          height: `${100 * (y2 - y1) / analysis.height}%`,
        };
        return (
          <div className={`detection-box fruit-${fruit.color}`} key={index} style={style} aria-hidden="true">
            <span className={top < 10 ? 'label-inside' : ''}>{fruit.name} {Math.round(detection.confidence * 100)}%</span>
          </div>
        );
      })}
    </div>
  );
}

function ResultPanel({
  result, values, setValues, user, working, error, onRetry, onSave, onAdd, onLogin, notice,
}) {
  if (!result) {
    if (working) return <div className="card result-panel result-waiting"><Status>Распознаём фрукты…</Status></div>;
    if (error) {
      return (
        <div className="card result-panel">
          <h2>Анализ не завершён</h2>
          <ErrorNote>{error}</ErrorNote>
          <button className="button secondary" onClick={onRetry}>Повторить анализ</button>
        </div>
      );
    }

    return null;
  }

  const nutrition = getNutrition(result, values);
  const { servings, totals } = nutrition;
  const count = result.detections.length;
  const invalidGrams = Object.values(values).some((value) => value !== '' && !validGrams(value));
  return (
    <div className="card result-panel">
      <div className="result-heading">
        <div>
          <h2>Результат анализа</h2>
          <p>{count ? `Найдено: ${formatFruitCount(count)}` : 'Фрукты не обнаружены'}</p>
        </div>
        <span className="feature-icon result-icon"><Icon name="analysis" size={21} /></span>
      </div>
      {count > 0 ? (
        <>
          <div className="result-fruit">
            <div className="list-heading"><h3>Распознанные фрукты</h3><span>Вес порции</span></div>
            <ul className="serving-list">
              {servings.map((item) => {
                const { class_name: name } = item;
                const label = fruitInfo(name).name;
                return (
                  <li className="serving-row" key={name}>
                    <FruitIcon className={name} />
                    <div className="serving-name">
                      <strong>{label}</strong>
                      <span>{item.count} шт. · {formatNumber(item.kcal)} ккал</span>
                    </div>
                    <label className="grams-field">
                      <span className="visually-hidden">Вес порции ({label}) в граммах</span>
                      <input type="number" inputMode="decimal" min={minGrams} max={maxGrams} step="any"
                        aria-invalid={values[name] !== undefined && values[name] !== '' && !validGrams(values[name])}
                        value={values[name] ?? item.grams}
                        onChange={(event) => setValues({ ...values, [name]: event.target.value })}
                        onBlur={() => {
                          if (values[name] === '') {
                            const next = { ...values };
                            delete next[name];
                            setValues(next);
                          }
                        }} />
                      <span aria-hidden="true">г</span>
                    </label>
                  </li>
                );
              })}
            </ul>
          </div>
          <NutritionBalance totals={totals} energyLabel="ккал в порции" />
          <p className="nutrition-note">Оценка по съедобной массе и данным <a href="https://fdc.nal.usda.gov/" target="_blank" rel="noreferrer">USDA на 100 г</a>.</p>
        </>
      ) : <p className="muted result-tip">Попробуйте фото, где фрукты видны крупнее, или выберите другой кадр.</p>}
      {invalidGrams && <ErrorNote>Укажите вес порции от 0,01 до 50 000 г.</ErrorNote>}
      <ErrorNote>{error}</ErrorNote>
      {notice && <p className="success-note" role="status"><Icon name="check" size={17} />{notice}</p>}
      <div className="action-group">
        {user && result.id && count > 0 && (
          <button className="button primary" type="button" onClick={onAdd} disabled={Boolean(working) || invalidGrams}>
            <Icon name="plus" size={18} /> В дневник
          </button>
        )}
        {user && !result.id && (
          <button className="button primary" type="button" onClick={onSave} disabled={Boolean(working)}>
            {working === 'save' ? 'Сохраняем…' : <><Icon name="bookmark" size={17} /> Сохранить {result.kind === 'video' ? 'кадр' : 'фото'}</>}
          </button>
        )}
        {!user && count > 0 && (
          <button className="button secondary" type="button" onClick={onLogin}>
            <Icon name="user" size={17} /> Войти и сохранить
          </button>
        )}
        {user && result.id && <span className="saved-label"><Icon name="check" size={15} /> В истории</span>}
        <div className="export-actions" role="group" aria-label="Экспорт результата">
          {['csv', 'json'].map((format) => (
            <button type="button" className="button secondary" key={format}
              aria-label={`Скачать ${format.toUpperCase()}`} disabled={invalidGrams || Boolean(working)}
              onClick={() => downloadAnalysis(result, nutrition, format)}>
              <Icon name="download" size={16} /> {format.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export function Analysis({ active, home, onAnalyze, user, historyEntry, deletedId, onLogin, onOpenHistory, diaryDate, onDiaryAdded }) {
  const fileInput = useRef(null);
  const video = useRef(null);
  const requestRef = useRef(null);
  const [source, setSource] = useState(null);
  const [entry, setEntry] = useState(null);
  const [working, setWorking] = useState(null);
  const [error, setError] = useState('');
  const [uploadError, setUploadError] = useState('');
  const [notice, setNotice] = useState('');
  const [values, setValues] = useState({});
  const [boxes, setBoxes] = useState(true);
  const [duration, setDuration] = useState(null);
  const [selection, setSelection] = useState(0);
  const [retry, setRetry] = useState(0);
  const [diaryModal, setDiaryModal] = useState(null);
  const [diaryBusy, setDiaryBusy] = useState(false);
  const [diaryError, setDiaryError] = useState('');
  const result = entry?.analysis;
  const localUrl = source?.url;

  const begin = useCallback((mode) => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    setWorking(mode);
    setError('');
    setNotice('');
    return controller;
  }, []);

  const reset = useCallback(() => {
    requestRef.current?.abort();
    setSource(null);
    setEntry(null);
    setWorking(null);
    setDuration(null);
    setSelection(0);
    setError('');
    setNotice('');
    setValues({});
    setBoxes(true);
    setUploadError('');
    setDiaryModal(null);
  }, []);

  useEffect(() => () => { if (localUrl?.startsWith('blob:')) URL.revokeObjectURL(localUrl); }, [localUrl]);
  useEffect(() => () => requestRef.current?.abort(), []);

  useEffect(() => {
    if (!historyEntry) return;
    reset();
    setEntry({ analysis: historyEntry });
  }, [historyEntry, reset]);

  useEffect(() => {
    if (!user && result?.id) reset();
  }, [user, result?.id, reset]);

  useEffect(() => {
    if (deletedId && result?.id === deletedId) reset();
  }, [deletedId, result?.id, reset]);

  const runAnalysis = useCallback(async (file, { kind, time, save }, controller) => {
    const { signal } = controller;
    try {
      const analysis = await analyze(file, { kind, time, save, signal });
      if (!signal.aborted) setEntry({ analysis, file, time });
    } catch (failure) {
      if (!signal.aborted) setError(failure.message);
    } finally {
      if (!signal.aborted) setWorking(null);
    }
  }, []);

  useEffect(() => {
    if (home || source?.kind !== 'video' || !duration) return;
    const controller = begin('video');
    const timer = setTimeout(async () => {
      try {
        const { blob, time } = await captureFrame(video.current, selection, controller.signal);
        const name = source.file.name.replace(/\.[^.]*$/, '');
        const file = new File([blob], `${name} — ${formatFrameTime(time).replace(':', '-')}.jpg`, { type: 'image/jpeg' });
        await runAnalysis(file, { kind: 'video', time, save: false }, controller);
      } catch (failure) {
        if (!controller.signal.aborted) {
          setError(failure.message);
          setWorking(null);
        }
      }
    }, selection === 0 ? 0 : 280);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [home, source, duration, selection, retry, begin, runAnalysis]);

  function chooseFile(file) {
    const kind = getFileKind(file);
    if (!kind || !file.size || (kind === 'photo' && file.size > maxImageBytes)) {
      setUploadError(!file.size ? 'Файл пуст.' : kind ? `Фото должно быть не больше ${maxImageMiB} МБ.` : 'Выберите JPEG, PNG, WebP или видео.');
      return;
    }
    reset();
    onAnalyze();
    const asset = { kind, file, url: URL.createObjectURL(file) };
    setSource(asset);
    if (kind === 'photo') {
      const controller = begin('photo');
      runAnalysis(file, { kind, save: true }, controller);
    } else {
      setWorking('video');
    }
  }

  async function runDemo() {
    reset();
    onAnalyze();
    setSource({ kind: 'photo', url: demoUrl });
    const controller = begin('demo');
    try {
      const response = await fetch(demoUrl, { signal: controller.signal });
      if (!response.ok) throw new Error('Не удалось загрузить фото примера.');
      const blob = await response.blob();
      if (!blob.type.startsWith('image/')) throw new Error('Не удалось загрузить фото примера.');
      if (controller.signal.aborted) return;
      const file = new File([blob], 'Пример FruitLens.jpg', { type: 'image/jpeg' });
      setSource({ kind: 'photo', url: demoUrl, file });
      await runAnalysis(file, { kind: 'photo', save: true }, controller);
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure.message);
        setWorking(null);
      }
    }
  }

  function repeat() {
    if (source?.kind === 'video') {
      if (duration) setRetry((value) => value + 1);
      else chooseFile(source.file);
    } else if (source?.file) {
      runAnalysis(source.file, { kind: 'photo', save: true }, begin('photo'));
    } else {
      runDemo();
    }
  }

  function setFrame(value) {
    if (value === selection) return;
    requestRef.current?.abort();
    setEntry(null);
    setValues({});
    setWorking('video');
    setError('');
    setNotice('');
    setSelection(value);
  }

  async function saveResult() {
    if (!entry?.file) return;
    await runAnalysis(entry.file, { kind: result.kind, time: entry.time, save: true }, begin('save'));
  }

  async function addToDiary(event) {
    event.preventDefault();
    setDiaryBusy(true);
    setDiaryError('');
    try {
      await request('/diary', {
        method: 'POST',
        body: { analysis_id: result.id, date: diaryModal, grams_by_class: getGramOverrides(values) },
      });
      onDiaryAdded(diaryModal);
      setDiaryModal(null);
      setNotice('Запись добавлена в дневник.');
    } catch (failure) {
      setDiaryError(failure.message);
    } finally {
      setDiaryBusy(false);
    }
  }

  const openFile = () => fileInput.current.click();
  const mediaPresent = !home && Boolean(source || entry);
  const videoSource = mediaPresent && source?.kind === 'video';
  const videoStep = duration ? Math.min(duration / 10, 0.1) : 0.1;
  return (
    <div hidden={!active}>
      <input ref={fileInput} type="file" accept={allowedFiles} className="visually-hidden" tabIndex={-1}
        aria-label="Загрузить фото или видео"
        onChange={(event) => {
          const file = event.target.files[0];
          if (file) chooseFile(file);
          event.target.value = '';
        }} />
      <section className="workspace page" aria-labelledby="workspace-title">
        {mediaPresent && <a className="back-home" href="#home">
          <Icon name="arrow" size={18} /> На главную
        </a>}
        <div className="page-heading workspace-heading">
          <div>
            <h1 id="workspace-title">{videoSource ? 'Анализ кадра' : 'Анализ фруктов'}</h1>
            <p>Распознавайте фрукты, считайте их и узнавайте КБЖУ.</p>
          </div>
          <div className="workspace-mode"><Icon name={videoSource ? 'film' : 'analysis'} size={19} />
            <span>{videoSource ? 'Один кадр' : 'Фото и видео'}</span>
          </div>
        </div>
        <div className="workspace-grid">
          <div className="media-column">
            {!mediaPresent ? <DemoImage onDemo={runDemo} /> : (
            <div className="card media-card">
              <div className="media-toolbar">
                <span className="media-filename" title={source?.file?.name ?? result?.filename}>
                  <Icon name={videoSource || result?.kind === 'video' ? 'film' : 'photo'} size={18} />
                  <span>{source?.file?.name ?? result?.filename ?? 'Пример FruitLens.jpg'}</span>
                </span>
                {!!result?.detections.length && (
                  <button className="toggle-button" type="button" aria-pressed={boxes} onClick={() => setBoxes(!boxes)}>
                    <span className="toggle-track" /> Рамки
                  </button>
                )}
              </div>
              <div className="media-stage">
                {videoSource && (
                  <video key={source.url} ref={video} src={source.url} className={result ? 'video-behind-image' : ''}
                    playsInline muted preload="auto" aria-label="Предпросмотр видео"
                    onLoadedMetadata={(event) => {
                      const length = event.currentTarget.duration;
                      if (Number.isFinite(length) && length > 0) setDuration(length);
                      else {
                        setError('Не удалось определить длительность видео.');
                        setWorking(null);
                      }
                    }}
                    onError={() => {
                      requestRef.current?.abort();
                      setError('Браузер не может открыть это видео. Попробуйте MP4 или WebM.');
                      setWorking(null);
                    }} />
                )}
                {result ? <DetectionImage analysis={result} boxes={boxes} /> : !videoSource && (
                  <img className="pending-photo" src={source?.url} alt="Загруженное фото" />
                )}
              </div>
              {videoSource && (
                <div className="frame-control">
                  <label htmlFor="frame-time">Выберите кадр</label>
                  <input id="frame-time" type="range" min="0" max={duration ?? 0} step={videoStep}
                    value={selection} disabled={!duration || working === 'save'}
                    aria-valuetext={formatFrameTime(selection)}
                    onChange={(event) => setFrame(Number(event.target.value))} />
                  <div className="frame-times"><output htmlFor="frame-time">{formatFrameTime(selection)}</output><span>{formatFrameTime(duration ?? 0)}</span></div>
                  <p>На сервер отправляется только выбранный кадр.</p>
                </div>
              )}
              {!videoSource && result?.kind === 'video' && result.time_seconds != null && (
                <p className="stored-frame-time">Кадр на отметке {formatFrameTime(result.time_seconds)}</p>
              )}
            </div>
            )}
            <UploadArea onPick={chooseFile} onOpen={openFile} error={uploadError} />
          </div>
          {!mediaPresent ? <IdleResult onDemo={runDemo} /> : (
            <ResultPanel result={result} values={values} setValues={setValues} user={user} working={working}
              error={error} onRetry={repeat} onSave={saveResult} onLogin={onLogin} notice={notice}
              onAdd={() => { setDiaryError(''); setDiaryModal(diaryDate || getLocalDate()); }} />
          )}
        </div>
        <RecentHistory user={user} revision={`${result?.id ?? ''}|${deletedId ?? ''}`}
          onOpen={onOpenHistory} onLogin={onLogin} />
      </section>
      {active && !home && diaryModal !== null && (
        <Modal title="Добавить в дневник" onClose={() => setDiaryModal(null)} busy={diaryBusy}>
          <form className="form" onSubmit={addToDiary}>
            <DateField label="Дата записи" value={diaryModal} onChange={setDiaryModal} showLabel />
            <ErrorNote>{diaryError}</ErrorNote>
            <button type="submit" className="button primary" disabled={diaryBusy}>
              {diaryBusy ? 'Добавляем…' : 'Добавить запись'}
            </button>
          </form>
        </Modal>
      )}
    </div>
  );
}
