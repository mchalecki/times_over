import { Link } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';
import { useI18n } from '../i18n/I18nContext';

interface BrandHeaderProps {
  roomCode?: string;
}

export function BrandHeader({ roomCode }: BrandHeaderProps) {
  const { t } = useI18n();
  const { user } = useAuth();

  return (
    <header className="brand">
      <Link to="/" className="brand-link">
        <img src="/assets/hourglass.svg" alt="" />
        <span>{t('brand.name')}</span>
      </Link>
      {roomCode ? (
        <span className="brand-meta">#{roomCode}</span>
      ) : user ? (
        <Link
          to={user.role === 'admin' ? '/admin' : '/settings'}
          className="brand-account"
          title={user.email}
        >
          <span>{user.displayName}</span>
          {user.role !== 'user' ? (
            <span className={`role-badge role-${user.role}`}>{user.role}</span>
          ) : null}
        </Link>
      ) : null}
    </header>
  );
}
