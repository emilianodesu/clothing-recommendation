import { ArrowRight, UserPlus } from 'lucide-react';
import { motion } from 'motion/react';
import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { imageUrl } from '../api';
import { useShopper } from '../context/ShopperContext';
import { labelEs } from '../i18n';

const FILTER_TABS = [
  { key: 'all', label: 'Todos los estilos' },
  { key: 'ladies', label: 'Femenina y vestidos' },
  { key: 'mens', label: 'Masculina' },
  { key: 'tones', label: 'Paletas monocromáticas' },
  { key: 'textures', label: 'Estampados, capas y variedad' },
];

function matchesTab(profileKey: string, tab: string): boolean {
  if (tab === 'all') return true;
  if (tab === 'ladies') return profileKey === 'ladies-light' || profileKey === 'dresses';
  if (tab === 'mens') return profileKey === 'mens-dark';
  if (tab === 'tones') return ['dark', 'light', 'one-colour'].includes(profileKey);
  if (tab === 'textures') return ['patterns', 'layers', 'varied'].includes(profileKey);
  return true;
}

export function Perfiles() {
  const navigate = useNavigate();
  const { profiles, activeCustomerId, setActiveCustomerId, visitorId, articlesById } = useShopper();
  const [tab, setTab] = useState('all');

  const filtered = useMemo(
    () => profiles.filter((p) => matchesTab(p.key, tab)),
    [profiles, tab],
  );

  return (
    <div className="container" style={{ paddingBottom: 72 }}>
      <header className="page-header">
        <p className="eyebrow">Perfiles reales anonimizados</p>
        <h1 className="display-hero" style={{ fontSize: 'clamp(2.2rem, 5vw, 3.8rem)' }}>
          Prueba con clientes reales.
        </h1>
        <p className="lead" style={{ marginTop: 12 }}>
          Cada perfil proviene de un comprador real del dataset oficial de H&amp;M con un patrón de estilo
          reconocible en sus compras previas al corte temporal. Elige uno para inspeccionar su armario y ver qué le
          recomienda LightGBM v2.
        </p>

        <div style={{ marginTop: 22, display: 'flex', flexWrap: 'wrap', gap: 10 }}>
          <button
            type="button"
            className="btn btn--secondary"
            onClick={() => {
              setActiveCustomerId(visitorId);
              navigate('/para-ti');
            }}
          >
            <UserPlus size={15} />
            <span>Empezar como nuevo visitante (Cold-Start)</span>
          </button>
        </div>

        <div className="chip-row" style={{ marginTop: 24 }}>
          {FILTER_TABS.map((t) => (
            <button
              key={t.key}
              type="button"
              className={`chip${tab === t.key ? ' chip--active' : ''}`}
              onClick={() => setTab(t.key)}
            >
              {t.label}
            </button>
          ))}
        </div>
      </header>

      <motion.div
        className="profiles-list"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.35 }}
      >
        {filtered.map((p, idx) => {
          const thumbIds = (p.history_ids && p.history_ids.length > 0
            ? p.history_ids
            : p.examples.map((e) => e.article_id)
          ).slice(0, 5);
          const isCurrent = activeCustomerId === p.customer_id;

          return (
            <div
              key={p.customer_id}
              className="profile-row"
              onClick={() => {
                setActiveCustomerId(p.customer_id);
                navigate('/para-ti');
              }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  setActiveCustomerId(p.customer_id);
                  navigate('/para-ti');
                }
              }}
            >
              <div>
                <div className="profile-row__title">
                  <span className="profile-row__num">PERFIL {String(idx + 1).padStart(2, '0')}</span>
                  <span>{p.label}</span>
                  {isCurrent && (
                    <span
                      style={{
                        fontSize: '0.7rem',
                        fontFamily: 'var(--f-mono)',
                        padding: '2px 8px',
                        borderRadius: 999,
                        background: 'var(--sage-bg)',
                        color: 'var(--sage)',
                      }}
                    >
                      ACTIVO
                    </span>
                  )}
                </div>
                <p className="profile-row__desc">
                  {p.description} ({p.history_count} prendas registradas en historial reciente).
                </p>
                <p style={{ marginTop: 6, fontSize: '0.78rem', color: 'var(--ink-muted)' }}>
                  Ejemplos:{' '}
                  {p.examples
                    .slice(0, 3)
                    .map((ex) => {
                      const m = articlesById[ex.article_id] || ex;
                      return `${labelEs(m.product_type_name)} ${labelEs(m.colour_group_name, '').toLowerCase()}`.trim();
                    })
                    .join(' · ')}
                </p>
              </div>

              <div className="profile-row__thumbs">
                {thumbIds.map((aid) => (
                  <img
                    key={aid}
                    src={imageUrl(aid)}
                    alt={aid}
                    loading="eager"
                    className="mini-thumb"
                  />
                ))}
                <span style={{ marginLeft: 6, color: 'var(--ink-muted)', display: 'inline-flex' }}>
                  <ArrowRight size={18} />
                </span>
              </div>
            </div>
          );
        })}
      </motion.div>
    </div>
  );
}
