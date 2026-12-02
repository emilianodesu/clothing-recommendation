import { ArrowLeft, ArrowRight, Search, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, type ArticleMeta, IS_STATIC_DEMO } from '../api';
import { ProductCard } from '../components/ProductCard';
import { useShopper } from '../context/ShopperContext';
import { formatInt, sectionEs } from '../i18n';

const SECTIONS = ['', 'Ladieswear', 'Divided', 'Menswear', 'Sport', 'Baby/Children'];
const PAGE_SIZE = 12;

export function Tienda() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { sessionCount } = useShopper();

  const [query, setQuery] = useState(searchParams.get('q') || '');
  const [debouncedQuery, setDebouncedQuery] = useState(query);
  const [section, setSection] = useState(searchParams.get('section') || '');
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<ArticleMeta[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setDebouncedQuery(query);
      setPage(1);
    }, 220);
    return () => window.clearTimeout(t);
  }, [query]);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .catalog({
        offset: (page - 1) * PAGE_SIZE,
        limit: PAGE_SIZE,
        q: debouncedQuery,
        indexGroup: section,
      })
      .then((res) => {
        if (!alive) return;
        setItems(res.items);
        setTotal(res.total);
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [page, debouncedQuery, section]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="container" style={{ paddingBottom: 80 }}>
      <header className="page-header">
        <p className="eyebrow">Boutique H&amp;M · Exploración Directa</p>
        <h1 className="section-title" style={{ fontSize: 'clamp(2.1rem, 4.5vw, 3.3rem)' }}>
          Explora el catálogo e impulsa tu perfil.
        </h1>
        <p className="lead" style={{ marginTop: 8 }}>
          Busca por tipo de prenda, color o descripción. Cada prenda que guardes en favoritos o compres aquí
          alimenta inmediatamente tus recomendaciones en <em>Para ti</em>.
          {IS_STATIC_DEMO && ' (Mostrando muestra curada de alta rotación en la edición estática).'}
        </p>
      </header>

      {sessionCount > 0 && (
        <div className="delta-banner">
          <span>
            Has registrado <strong>{sessionCount}</strong> interacción(es) en esta sesión.
          </span>
          <Link to="/para-ti" className="btn btn--primary" style={{ padding: '7px 16px', fontSize: '0.8rem' }}>
            <Sparkles size={13} />
            <span>Ver recomendaciones actualizadas</span>
          </Link>
        </div>
      )}

      <div className="search-bar">
        <div className="search-input-wrap">
          <Search size={17} />
          <input
            type="search"
            className="search-input"
            placeholder="Buscar prenda, corte o color (ej. Dress, Blazer, Linen, Black)…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div className="chip-row" style={{ marginBottom: 26 }}>
        {SECTIONS.map((sec) => (
          <button
            key={sec || 'all'}
            type="button"
            className={`chip${section === sec ? ' chip--active' : ''}`}
            onClick={() => {
              setSection(sec);
              setPage(1);
              if (sec) setSearchParams({ section: sec });
              else setSearchParams({});
            }}
          >
            {sec ? sectionEs(sec) : 'Todas las colecciones'}
          </button>
        ))}
        <span
          style={{
            marginLeft: 'auto',
            fontFamily: 'var(--f-mono)',
            fontSize: '0.76rem',
            color: 'var(--ink-muted)',
          }}
        >
          {formatInt(total)} artículos
        </span>
      </div>

      {items.length === 0 && !loading ? (
        <div
          style={{
            padding: '56px 24px',
            textAlign: 'center',
            background: 'var(--surface)',
            borderRadius: 'var(--r-md)',
            border: '1px solid var(--line)',
          }}
        >
          <h3 style={{ fontSize: '1.1rem', fontWeight: 600 }}>Sin coincidencias para esa búsqueda</h3>
          <p style={{ color: 'var(--ink-soft)', marginTop: 6 }}>
            Prueba términos en inglés del catálogo oficial (ej. <em>Sweater</em>, <em>Trousers</em>, <em>Dress</em>,{' '}
            <em>Blue</em>) o selecciona todas las colecciones.
          </p>
        </div>
      ) : (
        <div className="product-grid" style={{ opacity: loading ? 0.55 : 1, transition: 'opacity 0.18s ease' }}>
          {items.map((item) => (
            <ProductCard key={item.article_id} articleId={item.article_id} meta={item} />
          ))}
        </div>
      )}

      <div className="pagination-bar">
        <button
          type="button"
          className="btn btn--secondary"
          style={{ padding: '8px 18px', fontSize: '0.84rem' }}
          disabled={page <= 1}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
        >
          <ArrowLeft size={15} /> Anterior
        </button>
        <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.78rem', color: 'var(--ink-muted)' }}>
          PÁGINA {page} DE {formatInt(totalPages)}
        </span>
        <button
          type="button"
          className="btn btn--secondary"
          style={{ padding: '8px 18px', fontSize: '0.84rem' }}
          disabled={page >= totalPages}
          onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
        >
          Siguiente <ArrowRight size={15} />
        </button>
      </div>
    </div>
  );
}
