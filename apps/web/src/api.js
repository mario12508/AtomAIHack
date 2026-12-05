const messages = {
  401: 'Проверьте почту и пароль или войдите снова.',
  403: 'Войдите в аккаунт, чтобы продолжить.',
  404: 'Запись не найдена. Возможно, она уже удалена.',
  409: 'Не удалось сохранить: запись уже существует.',
  413: 'Файл слишком большой.',
  415: 'Выберите изображение в поддерживаемом формате.',
  422: 'Проверьте введённые данные и попробуйте ещё раз.',
  429: 'Слишком много запросов. Попробуйте чуть позже.',
  503: 'Анализатор запускается. Попробуйте через несколько секунд.',
};

export async function request(path, { method = 'GET', body, signal } = {}) {
  const json = body !== undefined && !(body instanceof FormData);
  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: json ? { 'Content-Type': 'application/json' } : undefined,
      body: json ? JSON.stringify(body) : body,
      signal,
    });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error('Связь с сервером прервалась. Попробуйте ещё раз.');
  }

  if (response.status === 204) return null;
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === 'string' && /[А-Яа-яЁё]/u.test(data.detail)
      ? data.detail
      : null;
    const message = detail ?? messages[response.status] ?? (
      response.status >= 500 ? 'Сервис временно недоступен. Попробуйте ещё раз.' : 'Запрос не выполнен. Попробуйте ещё раз.'
    );
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return response.json();
}

export function analyze(file, { kind, time, save, signal }) {
  const body = new FormData();
  body.set('image', file);
  body.set('kind', kind);
  body.set('save', String(save));
  if (time != null) body.set('time_seconds', String(time));
  return request('/analyses', { method: 'POST', body, signal });
}
