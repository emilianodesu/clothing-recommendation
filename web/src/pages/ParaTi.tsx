import { Compass, RotateCcw, Sparkles, Users } from 'lucide-react';
import { motion } from 'motion/react';
import { Link } from 'react-router-dom';
import { imageUrl } from '../api';
import { LiveXRayPanel } from '../components/LiveXRayPanel';
import { ProductCard } from '../components/ProductCard';
import { useShopper } from '../context/ShopperContext';
import { labelEs, sectionEs } from '../i18n';

const SECTIONS = ['Ladieswear', 'Divided', 'Menswear', 'Sport', 'Baby/Children'];
const AGE_BINS = ['<25', '25-34', '35-44', '45-54', '55+'];

export function ParaTi() {
  const {
    ready,
    error,
    visitorId,
    profiles,
    activeCustomerId,
    setActiveCustomerId,
    mode,
    setMode,
    filters,
    setFilters,
    preferences,
    setPreferences,
    filterOptions,
    recommendations,
    articlesById,
    customerHistory,
    fallbackUsed,
    loadingRecs,
    comparison,
    openDrawer,
  } = useShopper();

  const isVisitor = activeCustomerId === visitorId;
  const activeProfile = profiles.find((p) => p.customer_id === activeCustomerId);

  if (error) {
    return (
      <div className="container" style={{ padding: '72px 0' }}>
        <p className="eyebrow">Estado del servicio</p>
        <h1 className="section-title">No pudimos conectar con la demostración.</h1>
        <p className="lead" style={{ marginTop: 10 }}>
          {error}
        </p>
      </div>
    );
  }

  return (
    <div className="container" style={{ paddingBottom: 80 }}>
      <header className="page-header">
        <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 16 }}>
          <div>
            <p className="eyebrow">
              <Sparkles size={13} /> Estudio Personalizado · Motor v2
            </p>
            <h1 className="section-title" style={{ fontSize: 'clamp(2rem, 4.4vw, 3.2rem)' }}>
              {isVisitor ? 'Tu selección de bienvenida.' : activeProfile?.label || 'Selección personalizada.'}
            </h1>
            <p className="lead" style={{ marginTop: 8 }}>
              {isVisitor
                ? 'Configura tus preferencias iniciales o interactúa con cualquier prenda para construir tu vector de estilo en vivo.'
                : activeProfile?.description}
            </p>
          </div>

          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10, flexWrap: 'wrap' }}>
            <Link to="/perfiles" className="btn btn--secondary" style={{ padding: '9px 18px', fontSize: '0.85rem' }}>
              <Users size={15} />
              <span>Ver los {profiles.length || 9} perfiles con fotos</span>
            </Link>
            <Link to="/mapa" className="btn btn--secondary" style={{ padding: '9px 18px', fontSize: '0.85rem' }}>
              <Compass size={15} />
              <span>Ver arcos en Mapa SVD</span>
            </Link>
          </div>
        </div>
      </header>

      {/* Compact Studio Control Card */}
      <section className="studio-toolbar" aria-label="Controles de perfil y modo">
        <div className="studio-toolbar__top">
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--ink-muted)' }}>COMPRADOR:</span>
            <select
              className="select-pill"
              value={activeCustomerId}
              onChange={(e) => setActiveCustomerId(e.target.value)}
              aria-label="Seleccionar comprador"
            >
              <option value={visitorId}>✦ Nuevo visitante (Cold-Start)</option>
              {profiles.map((p, idx) => (
                <option key={p.customer_id} value={p.customer_id}>
                  Perfil {String(idx + 1).padStart(2, '0')} · {p.label}
                </option>
              ))}
            </select>
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 10 }}>
            <div className="segmented" role="group" aria-label="Modo de recomendación">
              <button
                type="button"
                className={`segmented__btn${mode === 'balanced' ? ' segmented__btn--active' : ''}`}
                onClick={() => setMode('balanced')}
              >
                Equilibrado
              </button>
              <button
                type="button"
                className={`segmented__btn${mode === 'discovery' ? ' segmented__btn--active' : ''}`}
                onClick={() => setMode('discovery')}
              >
                Solo descubrimiento
              </button>
            </div>

            <select
              className="select-pill"
              value={filters.product_type_name || ''}
              onChange={(e) => {
                const val = e.target.value;
                setFilters(
                  val
                    ? { ...filters, product_type_name: val }
                    : Object.fromEntries(Object.entries(filters).filter(([k]) => k !== 'product_type_name')),
                );
              }}
              aria-label="Filtrar por tipo de prenda"
            >
              <option value="">Prenda: Todas</option>
              {(filterOptions.product_type_name || []).map((t) => (
                <option key={t} value={t}>
                  {labelEs(t)}
                </option>
              ))}
            </select>

            <select
              className="select-pill"
              value={filters.colour_group_name || ''}
              onChange={(e) => {
                const val = e.target.value;
                setFilters(
                  val
                    ? { ...filters, colour_group_name: val }
                    : Object.fromEntries(Object.entries(filters).filter(([k]) => k !== 'colour_group_name')),
                );
              }}
              aria-label="Filtrar por color"
            >
              <option value="">Color: Todos</option>
              {(filterOptions.colour_group_name || []).map((c) => (
                <option key={c} value={c}>
                  {labelEs(c)}
                </option>
              ))}
            </select>

            {Object.keys(filters).length > 0 && (
              <button type="button" className="chip" onClick={() => setFilters({})}>
                <RotateCcw size={13} /> Quitar filtros
              </button>
            )}
          </div>
        </div>

        {/* Cold-start visual pill selectors (only when Nuevo visitante is active) */}
        {isVisitor && (
          <div
            style={{
              paddingTop: 14,
              borderTop: '1px solid var(--line)',
              display: 'flex',
              flexDirection: 'column',
              gap: 12,
            }}
          >
            <div className="chip-row">
              <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--ink-muted)', marginRight: 4 }}>
                COLECCIÓN:
              </span>
              <button
                type="button"
                className={`chip${!preferences.index_group_name ? ' chip--active' : ''}`}
                onClick={() => {
                  const next = { ...preferences };
                  delete next.index_group_name;
                  setPreferences(next);
                }}
              >
                Sin preferencia
              </button>
              {SECTIONS.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  className={`chip${preferences.index_group_name === sec ? ' chip--active' : ''}`}
                  onClick={() => setPreferences({ ...preferences, index_group_name: sec })}
                >
                  {sectionEs(sec)}
                </button>
              ))}
            </div>

            <div className="chip-row">
              <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--ink-muted)', marginRight: 4 }}>
                EDAD:
              </span>
              <button
                type="button"
                className={`chip${!preferences.age_bin ? ' chip--active' : ''}`}
                onClick={() => {
                  const next = { ...preferences };
                  delete next.age_bin;
                  setPreferences(next);
                }}
              >
                Cualquiera
              </button>
              {AGE_BINS.map((ab) => (
                <button
                  key={ab}
                  type="button"
                  className={`chip${preferences.age_bin === ab ? ' chip--active' : ''}`}
                  onClick={() => setPreferences({ ...preferences, age_bin: ab })}
                >
                  {ab} años
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Reference Wardrobe Carousel + Live Session Interactions */}
      {((customerHistory?.history && customerHistory.history.length > 0) ||
        (customerHistory?.live_events && customerHistory.live_events.length > 0)) && (
        <section className="wardrobe-strip" aria-label="Historial de referencia e interacciones">
          <div className="wardrobe-strip__head">
            <div>
              <h2 style={{ fontSize: '1.02rem', fontWeight: 620 }}>
                {customerHistory.history.length > 0
                  ? 'Armario de partida (lo que este cliente ya compró)'
                  : 'Señales capturadas en tu sesión en vivo'}
              </h2>
              <p style={{ fontSize: '0.8rem', color: 'var(--ink-muted)', marginTop: 2 }}>
                Haz clic en cualquier prenda para inspeccionarla. Tus favoritos y compras simuladas actualizan el
                vector latente en tiempo real.
              </p>
            </div>
            {customerHistory.live_events.length > 0 && (
              <span
                style={{
                  fontFamily: 'var(--f-mono)',
                  fontSize: '0.74rem',
                  color: 'var(--cobalt)',
                  background: 'var(--cobalt-bg)',
                  padding: '3px 10px',
                  borderRadius: 999,
                }}
              >
                {customerHistory.live_events.length} evento(s) en sesión
              </span>
            )}
          </div>

          <div className="wardrobe-carousel">
            {customerHistory.live_events.slice(0, 6).map((ev, i) => {
              const m = articlesById[ev.article_id] || ev.article;
              const kindBadge =
                ev.kind === 'purchase' ? '★ Comprada' : ev.kind === 'click' ? '♥ Favorito' : 'Vista';
              return (
                <div
                  key={`live-${ev.article_id}-${i}`}
                  className="wardrobe-item"
                  style={{ borderColor: 'var(--cobalt)', background: 'var(--cobalt-bg)' }}
                  onClick={() => openDrawer(ev.article_id, false)}
                >
                  <img src={imageUrl(ev.article_id)} alt={ev.article_id} loading="lazy" />
                  <div className="wardrobe-item__name" style={{ color: 'var(--cobalt)' }}>
                    {kindBadge}
                  </div>
                  <div className="wardrobe-item__sub">{labelEs(m?.product_type_name)}</div>
                </div>
              );
            })}

            {customerHistory.history.map((h) => {
              const m = articlesById[h.article_id] || h;
              return (
                <div
                  key={h.article_id}
                  className="wardrobe-item"
                  onClick={() => openDrawer(h.article_id, false)}
                >
                  <img src={imageUrl(h.article_id)} alt={h.article_id} loading="eager" />
                  <div className="wardrobe-item__name">{labelEs(m.product_type_name)}</div>
                  <div className="wardrobe-item__sub">{labelEs(m.colour_group_name, '')}</div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Live X-Ray per-request inspection panel */}
      <LiveXRayPanel />

      {/* Live Re-ranking Delta Banner */}
      {comparison && (
        <div className="delta-banner" role="status">
          <span>
            {comparison.newCount > 0 || comparison.movedCount > 0
              ? `Re-ranking en vivo completado: ${comparison.newCount} prenda(s) nueva(s) entraron al Top 12 y ${comparison.movedCount} cambiaron de posición.`
              : 'Señal registrada. El Top 12 actual sigue siendo el óptimo para este perfil.'}
          </span>
          <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.75rem' }}>LightGBM LambdaRank</span>
        </div>
      )}

      {/* Mode Explanation Caption */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'baseline',
          marginBottom: 18,
          gap: 12,
          flexWrap: 'wrap',
        }}
      >
        <p style={{ fontSize: '0.86rem', color: 'var(--ink-soft)' }}>
          {fallbackUsed
            ? 'Mostrando tendencias personalizadas de arranque en frío (aún sin compras previas).'
            : mode === 'discovery'
              ? 'Modo Solo descubrimiento: excluye prendas ya compradas y deduplica variantes del mismo modelo.'
              : 'Modo Equilibrado: combina afinidad de recompra, co-ocurrencia de canasta y descubrimiento latente.'}
        </p>
        <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.75rem', color: 'var(--ink-muted)' }}>
          TOP {recommendations.length} RECOMENDACIONES
        </span>
      </div>

      {/* Recommendations Grid */}
      {!ready && recommendations.length === 0 ? (
        <div style={{ padding: '60px 0', textAlign: 'center', color: 'var(--ink-muted)' }}>
          Preparando selección personalizada…
        </div>
      ) : recommendations.length === 0 ? (
        <div
          style={{
            padding: '56px 24px',
            textAlign: 'center',
            background: 'var(--surface)',
            borderRadius: 'var(--r-md)',
            border: '1px solid var(--line)',
          }}
        >
          <h3 style={{ fontSize: '1.15rem', fontWeight: 600 }}>
            No encontramos prendas con esa combinación de filtros
          </h3>
          <p style={{ color: 'var(--ink-soft)', marginTop: 6 }}>
            Prueba limpiar el filtro de color o cambiar a modo Equilibrado.
          </p>
          <button
            type="button"
            className="btn btn--secondary"
            style={{ marginTop: 16 }}
            onClick={() => setFilters({})}
          >
            Restablecer filtros
          </button>
        </div>
      ) : (
        <motion.div
          className="product-grid"
          animate={{ opacity: loadingRecs ? 0.52 : 1 }}
          transition={{ duration: 0.18 }}
        >
          {recommendations.map((item, idx) => {
            let prevRank: number | null = null;
            if (comparison) {
              const oldIdx = comparison.previousOrder.indexOf(item.article_id);
              prevRank = oldIdx === -1 ? -1 : oldIdx + 1;
            }
            return (
              <ProductCard
                key={item.article_id}
                articleId={item.article_id}
                meta={articlesById[item.article_id]}
                rank={idx + 1}
                reason={item.reason}
                previousRank={prevRank}
              />
            );
          })}
        </motion.div>
      )}
    </div>
  );
}
