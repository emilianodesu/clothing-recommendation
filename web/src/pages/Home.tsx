import { ArrowRight, Compass, Layers, Sparkles } from 'lucide-react';
import { motion } from 'motion/react';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api, type ArticleMeta } from '../api';
import { ProductCard } from '../components/ProductCard';
import { useShopper } from '../context/ShopperContext';
import { formatInt } from '../i18n';

const COLLECTIONS = [
  { key: 'Ladieswear', name: 'Mujer · Ladieswear', count: 39356 },
  { key: 'Baby/Children', name: 'Niños y Bebé', count: 34303 },
  { key: 'Divided', name: 'Divided · Urbano y joven', count: 15050 },
  { key: 'Menswear', name: 'Hombre · Menswear', count: 12457 },
  { key: 'Sport', name: 'H&M Move · Deportivo', count: 3381 },
];

export function Home() {
  const navigate = useNavigate();
  const { recommendations, articlesById, profiles, setActiveCustomerId, visitorId } = useShopper();
  const [featured, setFeatured] = useState<ArticleMeta[]>([]);

  useEffect(() => {
    let alive = true;
    api
      .catalog({ offset: 0, limit: 8 })
      .then((res) => {
        if (alive) setFeatured(res.items.slice(0, 4));
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const showcaseItems =
    recommendations.length >= 4
      ? recommendations.slice(0, 4).map((r, i) => ({
          id: r.article_id,
          meta: articlesById[r.article_id],
          rank: i + 1,
          reason: r.reason,
        }))
      : featured.map((f, i) => ({
          id: f.article_id,
          meta: f,
          rank: i + 1,
          reason: 'popular_7d',
        }));

  return (
    <div>
      {/* Editorial Hero */}
      <section className="hero">
        <div className="container hero__inner">
          <motion.span
            className="eyebrow"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.45 }}
          >
            <Sparkles size={13} /> Recomendador H&amp;M · Modelo en dos etapas
          </motion.span>

          <motion.h1
            className="display-hero"
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.05, ease: [0.22, 1, 0.36, 1] }}
          >
            Recomendaciones de ropa{' '}
            <span className="muted-span">
              donde puedes ver <em>por qué</em> sale cada prenda.
            </span>
          </motion.h1>

          <motion.p
            className="lead"
            initial={{ opacity: 0, y: 14 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.55, delay: 0.12 }}
          >
            Entrenado con 31.78 millones de compras reales y 104,547 artículos del catálogo de H&amp;M. Junta cinco
            generadores de candidatos, similitud en espacio latente SVD y un ranker LightGBM LambdaRank.
          </motion.p>

          <motion.div
            className="hero__cta-row"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, delay: 0.18 }}
          >
            <Link to="/para-ti" className="btn btn--primary">
              Probar el recomendador
            </Link>
            <Link to="/perfiles" className="btn btn--secondary">
              Ver perfiles reales ({profiles.length || 9})
            </Link>
            <Link to="/mapa" className="link-arrow" style={{ marginLeft: 6 }}>
              Explorar el mapa SVD <ArrowRight size={15} />
            </Link>
          </motion.div>

          <div className="metrics-ribbon" style={{ width: '100%' }}>
            <div className="metric-cell">
              <div className="metric-cell__value">31.78M</div>
              <div className="metric-cell__label">Compras históricas procesadas</div>
            </div>
            <div className="metric-cell">
              <div className="metric-cell__value">104,547</div>
              <div className="metric-cell__label">Prendas indexadas con SVD 64-D y TF-IDF</div>
            </div>
            <div className="metric-cell">
              <div className="metric-cell__value">+163%</div>
              <div className="metric-cell__label">Ganancia en MAP@12 frente al baseline (clientes 29–90d)</div>
            </div>
            <div className="metric-cell">
              <div className="metric-cell__value">&lt;19 ms</div>
              <div className="metric-cell__label">Tiempo de respuesta p95 con 61 variables</div>
            </div>
          </div>
        </div>
      </section>

      {/* How it works in 3 crisp editorial steps */}
      <section className="home-section home-section--alt">
        <div className="container">
          <p className="eyebrow">Cómo funciona</p>
          <h2 className="section-title">
            Qué pasa detrás de cada recomendación{' '}
            <span style={{ color: 'var(--ink-muted)' }}>de principio a fin.</span>
          </h2>

          <div className="steps-grid">
            <div className="step-card">
              <div className="step-card__num">01 · PERFIL</div>
              <h3 className="step-card__title">Elige un comprador real o empieza desde cero</h3>
              <p className="step-card__desc">
                Puedes revisar 9 perfiles anónimos con fotos de sus compras anteriores, o entrar como visitante nuevo
                eligiendo sección y rango de edad.
              </p>
            </div>
            <div className="step-card">
              <div className="step-card__num">02 · CANDIDATOS Y RANKING</div>
              <h3 className="step-card__title">Cinco señales proponen y LightGBM decide el orden</h3>
              <p className="step-card__desc">
                Primero filtramos el catálogo con historial reciente, variantes de color, co-ocurrencia BM25,
                similitud SVD 64-D y tendencias por segmento. Después LightGBM evalúa 61 variables para armar el
                Top 12.
              </p>
            </div>
            <div className="step-card">
              <div className="step-card__num">03 · ACTUALIZACIÓN AL MOMENTO</div>
              <h3 className="step-card__title">Cada clic, favorito o compra ajusta el Top 12</h3>
              <p className="step-card__desc">
                Si interactúas con cualquier prenda, el modelo recalcula el perfil en vivo con{' '}
                <code>fold_in_user</code> y te muestra qué artículos entraron nuevos o subieron de lugar.
              </p>
            </div>
          </div>

          <div style={{ marginTop: 28 }}>
            <Link to="/modelo" className="link-arrow">
              Ver arquitectura, métricas y variables del modelo <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </section>

      {/* Live Sample Selection */}
      <section className="home-section">
        <div className="container">
          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              justifyContent: 'space-between',
              alignItems: 'flex-end',
              gap: 16,
              marginBottom: 28,
            }}
          >
            <div>
              <p className="eyebrow">Ejemplo en vivo</p>
              <h2 className="section-title">Así se ven las recomendaciones con su motivo.</h2>
            </div>
            <Link to="/para-ti" className="link-arrow">
              Abrir el recomendador completo <ArrowRight size={15} />
            </Link>
          </div>

          <div className="product-grid">
            {showcaseItems.map((it) => (
              <ProductCard
                key={it.id}
                articleId={it.id}
                meta={it.meta}
                rank={it.rank}
                reason={it.reason}
              />
            ))}
          </div>
        </div>
      </section>

      {/* Explore by Collection (Apple/Huella clean typographic list) */}
      <section className="home-section home-section--alt">
        <div className="container">
          <p className="eyebrow">Catálogo</p>
          <h2 className="section-title">Explora por sección de H&amp;M.</h2>

          <div className="collection-list">
            {COLLECTIONS.map((col) => (
              <Link
                key={col.key}
                to={`/tienda?section=${encodeURIComponent(col.key)}`}
                className="collection-row"
              >
                <span className="collection-row__name">{col.name}</span>
                <span className="collection-row__meta">
                  {formatInt(col.count)} prendas <ArrowRight size={15} />
                </span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Dark Obsidian Callout: SVD Galaxy Map + Cold-Start */}
      <section className="galaxy-callout">
        <div className="container galaxy-callout__grid">
          <div>
            <span className="eyebrow">
              <Compass size={14} /> Espacio Latente SVD · 64 Dimensiones
            </span>
            <h2 className="section-title" style={{ color: '#ffffff' }}>
              Las 104,547 prendas proyectadas en un mapa interactivo.
            </h2>
            <p className="lead">
              Cada punto representa una prenda del catálogo, ubicada cerca de otras que suelen comprar las mismas
              personas. Puedes activar las conexiones para ver cómo el modelo liga las compras previas de un cliente
              con su Top 12.
            </p>
            <div style={{ marginTop: 28, display: 'flex', flexWrap: 'wrap', gap: 12 }}>
              <Link to="/mapa" className="btn btn--light">
                Abrir mapa del catálogo
              </Link>
              <button
                type="button"
                className="btn btn--ghost-light"
                onClick={() => {
                  setActiveCustomerId(visitorId);
                  navigate('/para-ti');
                }}
              >
                <Layers size={15} />
                Probar como visitante nuevo
              </button>
            </div>
          </div>

          <div className="galaxy-mini-preview">
            <div className="galaxy-mini-dots" aria-hidden="true">
              <svg viewBox="0 0 400 210" style={{ width: '100%', height: '100%' }}>
                <path
                  d="M 92 142 Q 185 38 288 84"
                  fill="none"
                  stroke="#7FC4FF"
                  strokeWidth="1.8"
                  strokeDasharray="4 3"
                  opacity="0.85"
                />
                <path
                  d="M 118 152 Q 210 74 312 128"
                  fill="none"
                  stroke="#A8C99F"
                  strokeWidth="1.8"
                  opacity="0.85"
                />
                <path
                  d="M 92 142 Q 148 92 234 58"
                  fill="none"
                  stroke="#F2C6A0"
                  strokeWidth="1.6"
                  opacity="0.8"
                />
                <circle cx="92" cy="142" r="5" fill="#E6B88A" />
                <circle cx="118" cy="152" r="4.5" fill="#E6B88A" />
                <circle cx="288" cy="84" r="5.5" fill="#7FC4FF" />
                <circle cx="312" cy="128" r="5" fill="#A8C99F" />
                <circle cx="234" cy="58" r="4.5" fill="#F2C6A0" />
              </svg>
            </div>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                fontSize: '0.78rem',
                fontFamily: 'var(--f-mono)',
                color: 'rgba(245,244,240,0.7)',
              }}
            >
              <span>● Historial del cliente</span>
              <span>● Co-ocurrencia BM25</span>
              <span>● Estilo SVD</span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
