import { Link } from 'react-router-dom';
import { IS_STATIC_DEMO } from '../api';

export function Footer() {
  return (
    <footer className="site-footer">
      <div className="container site-footer__inner">
        <div>
          <strong style={{ color: 'var(--ink)', letterSpacing: '0.1em', fontSize: '0.82rem' }}>
            ATELIER · H&amp;M RECOMMENDER v2
          </strong>
          <p style={{ marginTop: 6, maxWidth: '64ch', lineHeight: 1.5 }}>
            Plataforma académica de Datos Masivos sobre el catálogo histórico de H&amp;M Personalized Fashion
            Recommendations (31.78M transacciones, 104,547 artículos). Las compras e interacciones son simuladas;
            los perfiles son ejemplos anónimos por patrón de compra observado.
            {IS_STATIC_DEMO && ' · Vista estática interactiva publicada en GitHub Pages.'}
          </p>
        </div>

        <nav style={{ display: 'flex', gap: 20, alignItems: 'center', flexWrap: 'wrap' }}>
          <Link to="/para-ti">Para ti</Link>
          <Link to="/perfiles">Perfiles</Link>
          <Link to="/tienda">Catálogo</Link>
          <Link to="/mapa">Mapa SVD</Link>
          <Link to="/modelo">Cómo funciona</Link>
        </nav>
      </div>
    </footer>
  );
}
