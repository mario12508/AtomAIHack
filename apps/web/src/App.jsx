import { useEffect, useState } from 'react';
import { request } from './api.js';
import { Analysis } from './Analysis.jsx';
import { Diary, History, LockedPage } from './Library.jsx';
import { getLocalDate } from './nutrition.js';
import { Brand, ErrorNote, Icon, Modal, Status } from './ui.jsx';

const nav = [
  { page: 'home', label: 'Главная', icon: 'analysis' },
  { page: 'history', label: 'История', icon: 'history' },
  { page: 'diary', label: 'Дневник', icon: 'diary' },
];

function getPage() {
  const hash = window.location.hash.slice(1);
  return ['analysis', 'history', 'diary', 'account'].includes(hash) ? hash : 'home';
}

function AuthDialog({ onClose, onUser }) {
  const [register, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(event) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    body.email = body.email.trim();
    if (register) body.name = body.name.trim();
    setBusy(true);
    setError('');
    try {
      const { user } = await request(register ? '/auth/register' : '/auth/login', { method: 'POST', body });
      onUser(user);
      onClose();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={register ? 'Создать аккаунт' : 'Войти в аккаунт'} onClose={onClose} busy={busy}>
      <form className="form" onSubmit={submit}>
        {register && <label>Имя<input name="name" autoComplete="name" placeholder="Например, Анна" maxLength={100} required /></label>}
        <label>Электронная почта<input type="email" name="email" autoComplete="email" placeholder="name@example.com" required /></label>
        <label>
          Пароль
          <input type="password" name="password" autoComplete={register ? 'new-password' : 'current-password'}
            placeholder={register ? 'Минимум 8 символов' : undefined} minLength={8} maxLength={256} required />
        </label>
        <ErrorNote>{error}</ErrorNote>
        <button className="button primary" type="submit" disabled={busy}>
          {busy ? 'Подождите…' : register ? 'Создать аккаунт' : 'Войти'}
        </button>
      </form>
      <div className="auth-switch">
        <span>{register ? 'Уже есть аккаунт?' : 'Первый раз в FruitLens?'}</span>
        <button type="button" className="text-button" disabled={busy} onClick={() => { setError(''); setRegister(!register); }}>
          {register ? 'Войти' : 'Зарегистрироваться'}
        </button>
      </div>
    </Modal>
  );
}

function Account({ user, onLogout }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function logout() {
    setBusy(true);
    setError('');
    try {
      await request('/auth/logout', { method: 'POST' });
      onLogout();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="page">
      <div className="page-heading"><h1>Аккаунт</h1></div>
      <div className="card account-card">
        <span className="feature-icon"><Icon name="user" size={25} /></span>
        <dl><div><dt>Имя</dt><dd>{user.name}</dd></div><div><dt>Электронная почта</dt><dd>{user.email}</dd></div></dl>
        <ErrorNote>{error}</ErrorNote>
        <button className="button secondary" type="button" onClick={logout} disabled={busy}>
          <Icon name="logout" size={18} /> {busy ? 'Выходим…' : 'Выйти'}
        </button>
      </div>
    </section>
  );
}

export function App() {
  const [page, setPage] = useState(getPage);
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(true);
  const [authOpen, setAuthOpen] = useState(false);
  const [historyEntry, setHistoryEntry] = useState(null);
  const [deletedId, setDeletedId] = useState(null);
  const [diaryDate, setDiaryDate] = useState(getLocalDate);

  useEffect(() => {
    function onRoute() {
      setPage(getPage());
      window.scrollTo({ top: 0, behavior: 'instant' });
    }
    window.addEventListener('hashchange', onRoute);
    return () => window.removeEventListener('hashchange', onRoute);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    request('/auth/me', { signal: controller.signal }).then(
      (data) => { if (!controller.signal.aborted) setUser(data.user); },
      () => {},
    ).finally(() => { if (!controller.signal.aborted) setChecking(false); });
    return () => controller.abort();
  }, []);

  function openHistory(item) {
    setHistoryEntry({ ...item });
    window.location.hash = 'analysis';
  }

  function logout() {
    setUser(null);
    setHistoryEntry(null);
    setDeletedId(null);
    setDiaryDate(getLocalDate());
    window.location.hash = 'home';
  }

  const showAuth = () => setAuthOpen(true);
  return (
    <>
      <a className="skip-link" href="#main-content" onClick={(event) => {
        event.preventDefault();
        document.getElementById('main-content').focus();
      }}>К содержимому</a>
      <header className="site-header">
        <div className="shell header-layout">
          <div className="sidebar-brand"><Brand /><span>AtomAI Hack</span></div>
          <nav className="nav" aria-label="Основная навигация">
            {nav.map(({ page: target, label, icon }) => (
              <a href={`#${target}`} aria-current={page === target || (target === 'home' && page === 'analysis') ? 'page' : undefined} key={target}>
                <Icon name={icon} size={17} />{label}
              </a>
            ))}
            <a href="#account" className="mobile-account" aria-current={page === 'account' ? 'page' : undefined}>
              <Icon name="user" size={19} />Аккаунт
            </a>
          </nav>
          {user ? (
            <a className="button secondary account-link" href="#account" aria-current={page === 'account' ? 'page' : undefined}>
              <Icon name="user" size={18} /> <span>Аккаунт</span>
            </a>
          ) : (
            <button type="button" className="button secondary account-link" onClick={showAuth} disabled={checking}>
              <Icon name="user" size={18} /> <span>Войти</span>
            </button>
          )}
          <div className="sidebar-photo" aria-hidden="true" />
        </div>
      </header>
      <main className="shell main-layout" id="main-content" tabIndex={-1}>
        <Analysis active={page === 'home' || page === 'analysis'} home={page === 'home'}
          onAnalyze={() => { window.location.hash = 'analysis'; }} user={user} historyEntry={historyEntry}
          deletedId={deletedId} onLogin={showAuth} onOpenHistory={openHistory}
          diaryDate={diaryDate} onDiaryAdded={setDiaryDate} />
        {page !== 'home' && page !== 'analysis' && checking && <div className="section-state"><Status>Проверяем вход…</Status></div>}
        {page === 'history' && !checking && (user
          ? <History onOpen={openHistory} onDelete={setDeletedId} />
          : <LockedPage title="История" icon="history" onLogin={showAuth} description="В аккаунте доступны сохранённые фото и кадры." />)}
        {page === 'diary' && !checking && (user
          ? <Diary date={diaryDate} setDate={setDiaryDate} />
          : <LockedPage title="Дневник питания" icon="diary" onLogin={showAuth} description="В аккаунте можно записывать порции и смотреть КБЖУ за день." />)}
        {page === 'account' && !checking && (user
          ? <Account user={user} onLogout={logout} />
          : <LockedPage title="Аккаунт" icon="user" onLogin={showAuth} description="Храните результаты анализа и ведите дневник питания." />)}
      </main>
      <footer className="site-footer">
        <div className="shell footer-layout">
          <Brand compact />
          <p>Калорийность и БЖУ рассчитаны приблизительно.</p>
        </div>
      </footer>
      {authOpen && <AuthDialog onClose={() => setAuthOpen(false)} onUser={setUser} />}
    </>
  );
}
