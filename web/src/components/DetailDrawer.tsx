import { Compass, Heart, ShoppingBag, X } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { useNavigate } from 'react-router-dom';
import { imageUrl } from '../api';
import { useShopper } from '../context/ShopperContext';
import { colourHex, formatHmPrice, formatInt, formatPct, labelEs, sectionEs } from '../i18n';

export function DetailDrawer() {
  const { drawerArticleId, articlesById, closeDrawer, triggerAction, favorites, purchases, busyAction } =
    useShopper();
  const navigate = useNavigate();

  const meta = drawerArticleId ? articlesById[drawerArticleId] : null;
  const isFav = drawerArticleId ? favorites.has(drawerArticleId) : false;
  const isBought = drawerArticleId ? purchases.has(drawerArticleId) : false;

  return (
    <AnimatePresence>
      {drawerArticleId && (
        <motion.div
          className="drawer-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          onClick={closeDrawer}
        >
          <motion.aside
            className="drawer-panel"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
            onClick={(e) => e.stopPropagation()}
            aria-label="Ficha de la prenda"
          >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="eyebrow" style={{ marginBottom: 0 }}>
                ART. {drawerArticleId}
              </span>
              <button
                type="button"
                onClick={closeDrawer}
                className="chip"
                style={{ padding: '6px 10px' }}
                aria-label="Cerrar detalle"
              >
                <X size={16} />
              </button>
            </div>

            <div className="drawer-photo">
              <img src={imageUrl(drawerArticleId)} alt={meta?.prod_name || drawerArticleId} />
            </div>

            <div>
              <p style={{ fontSize: '0.84rem', color: 'var(--ink-muted)', marginBottom: 4 }}>
                {sectionEs(meta?.index_group_name, 'Colección H&M')} · {labelEs(meta?.product_type_name)}
              </p>
              <h2 style={{ fontSize: '1.55rem', fontWeight: 620, letterSpacing: '-0.02em' }}>
                {meta?.prod_name || labelEs(meta?.product_type_name)}
              </h2>
              {formatHmPrice(meta?.item_price) && (
                <p
                  style={{
                    marginTop: 6,
                    fontFamily: 'var(--f-mono)',
                    fontSize: '0.95rem',
                    fontWeight: 600,
                    color: 'var(--ink-2)',
                  }}
                >
                  {formatHmPrice(meta?.item_price)}{' '}
                  <span style={{ fontWeight: 400, fontSize: '0.78rem', color: 'var(--ink-muted)' }}>
                    (referencia escalada del catálogo)
                  </span>
                </p>
              )}
            </div>

            {meta?.detail_desc && (
              <p style={{ fontSize: '0.92rem', color: 'var(--ink-soft)', lineHeight: 1.6 }}>
                {meta.detail_desc}
              </p>
            )}

            <div className="spec-grid">
              <div>
                <div className="spec-item__k">Tono cromático</div>
                <div className="spec-item__v swatch-inline">
                  <i className="swatch-dot" style={{ background: colourHex(meta?.colour_group_name) }} />
                  {labelEs(meta?.colour_group_name, 'Neutro')}
                </div>
              </div>
              <div>
                <div className="spec-item__k">Textura / Acabado</div>
                <div className="spec-item__v">{labelEs(meta?.graphical_appearance_name, 'Liso')}</div>
              </div>
              <div>
                <div className="spec-item__k">Demanda 7d / 28d</div>
                <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                  {formatInt(meta?.item_count7)} / {formatInt(meta?.item_count28)} compras
                </div>
              </div>
              <div>
                <div className="spec-item__k">Tasa de recompra</div>
                <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                  {formatPct(meta?.item_repurchase_rate, 1)}
                </div>
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 'auto' }}>
              <div style={{ display: 'flex', gap: 10 }}>
                <button
                  type="button"
                  className="btn btn--secondary"
                  style={{ flex: 1 }}
                  disabled={busyAction}
                  onClick={() => void triggerAction('click', drawerArticleId)}
                >
                  <Heart size={16} fill={isFav ? 'currentColor' : 'none'} />
                  <span>{isFav ? 'En favoritos' : 'Favorito'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn--primary"
                  style={{ flex: 1.25 }}
                  disabled={busyAction}
                  onClick={() => {
                    void triggerAction('purchase', drawerArticleId);
                    closeDrawer();
                    navigate('/para-ti');
                  }}
                >
                  <ShoppingBag size={16} />
                  <span>{isBought ? 'Volver a comprar' : 'Simular compra'}</span>
                </button>
              </div>

              <button
                type="button"
                className="btn btn--secondary"
                style={{ width: '100%' }}
                onClick={() => {
                  const id = drawerArticleId;
                  closeDrawer();
                  navigate(`/mapa?article=${id}`);
                }}
              >
                <Compass size={16} />
                <span>Ubicar esta prenda en el Mapa SVD</span>
              </button>
            </div>
          </motion.aside>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
