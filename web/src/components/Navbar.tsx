import { Search, Sparkles } from 'lucide-react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { IS_STATIC_DEMO } from '../api';
import { useShopper } from '../context/ShopperContext';

const NAV_ITEMS = [
  { to: '/', label: 'Inicio' },
  { to: '/para-ti', label: 'Para ti' },
  { to: '/perfiles', label: 'Perfiles' },
  { to: '/tienda', label: 'Catálogo' },
  { to: '/mapa', label: 'Mapa SVD' },
  { to: '/modelo', label: 'Cómo funciona' },
];

export function Navbar() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { sessionCount } = useShopper();

  return (
    <header className="topbar">
      <div className="topbar__inner">
        <Link to="/" className="topbar__brand" aria-label="ATELIER Inicio">
          <span>ATELIER</span>
          <span className="topbar__tag">H&amp;M v2</span>
        </Link>

        <nav className="topbar__links" aria-label="Navegación principal">
          {NAV_ITEMS.map((item) => {
            const active =
              item.to === '/' ? pathname === '/' : pathname === item.to || pathname.startsWith(`${item.to}/`);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`topbar__link${active ? ' topbar__link--active' : ''}`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="topbar__actions">
          <button
            type="button"
            className="topbar__icon-btn"
            onClick={() => navigate('/tienda')}
            title="Buscar en el catálogo"
          >
            <Search size={13} />
            <span>Buscar</span>
          </button>

          <Link to="/para-ti" className="topbar__cta">
            <Sparkles size={13} />
            <span>Recomiéndame{sessionCount > 0 ? ` · ${sessionCount}` : ''}</span>
          </Link>

          {!IS_STATIC_DEMO && (
            <a href="/logout" className="topbar__logout">
              Salir
            </a>
          )}
        </div>
      </div>
    </header>
  );
}
