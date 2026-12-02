import { Check, Eye, Heart, ShoppingBag } from 'lucide-react';
import { type ArticleMeta, imageUrl } from '../api';
import { useShopper } from '../context/ShopperContext';
import { colourHex, formatHmPrice, getReasonMeta, labelEs, sectionEs } from '../i18n';

interface ProductCardProps {
  articleId: string;
  meta?: ArticleMeta;
  rank?: number;
  reason?: string;
  previousRank?: number | null; // 1-based previous rank, or -1 if brand new in list
}

export function ProductCard({ articleId, meta, rank, reason, previousRank }: ProductCardProps) {
  const { favorites, purchases, busyAction, openDrawer, triggerAction } = useShopper();

  const isFav = favorites.has(articleId);
  const isBought = purchases.has(articleId);

  const typeLabel = labelEs(meta?.product_type_name);
  const rawName = meta?.prod_name?.trim();
  const displayTitle = rawName && rawName !== meta?.product_type_name ? `${typeLabel} · ${rawName}` : typeLabel;
  const colourLabel = labelEs(meta?.colour_group_name, 'Tono neutro');
  const swatch = colourHex(meta?.colour_group_name);
  const priceTag = formatHmPrice(meta?.item_price);
  const reasonInfo = reason ? getReasonMeta(reason) : null;

  let deltaLabel: string | null = null;
  let deltaUp = false;
  if (previousRank !== undefined && previousRank !== null && rank !== undefined) {
    if (previousRank === -1) {
      deltaLabel = 'NUEVA EN TU SELECCIÓN';
    } else if (previousRank > rank) {
      deltaLabel = `↑ SUBIÓ DESDE #${previousRank}`;
      deltaUp = true;
    }
  }

  return (
    <article className="garment-card">
      <div
        className="garment-card__media"
        onClick={() => openDrawer(articleId, true)}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            openDrawer(articleId, true);
          }
        }}
        aria-label={`Ver detalle de ${displayTitle}`}
      >
        <img
          src={imageUrl(articleId)}
          alt={displayTitle}
          loading={rank === undefined || rank <= 12 ? 'eager' : 'lazy'}
          decoding="async"
          className="garment-card__img"
          onError={(e) => {
            const target = e.currentTarget;
            if (!target.dataset.fallback) {
              target.dataset.fallback = '1';
              target.src =
                "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='360' viewBox='0 0 300 360'%3E%3Crect width='300' height='360' fill='%23f2f1ed'/%3E%3Ctext x='150' y='185' text-anchor='middle' fill='%2385827a' font-family='sans-serif' font-size='13'%3EART. " +
                articleId +
                '%3C/text%3E%3C/svg%3E';
            }
          }}
        />

        {rank !== undefined && <span className="garment-card__rank">#{String(rank).padStart(2, '0')}</span>}

        <button
          type="button"
          className={`garment-card__fav${isFav ? ' garment-card__fav--active' : ''}`}
          disabled={busyAction}
          onClick={(e) => {
            e.stopPropagation();
            void triggerAction('click', articleId);
          }}
          aria-label={isFav ? 'En tus favoritos' : 'Guardar en favoritos'}
          title={isFav ? 'Guardado en favoritos (clic para reforzar señal)' : 'Guardar en favoritos'}
        >
          <Heart size={15} fill={isFav ? 'currentColor' : 'none'} />
        </button>

        {deltaLabel && (
          <span className={`garment-card__delta${deltaUp ? ' garment-card__delta--up' : ''}`}>{deltaLabel}</span>
        )}
      </div>

      <div className="garment-card__body">
        {reasonInfo ? (
          <span className={`reason-pill reason-pill--${reasonInfo.tone}`} title={reasonInfo.explanation}>
            {reasonInfo.short}
          </span>
        ) : (
          <span className="reason-pill reason-pill--popular">
            {sectionEs(meta?.index_group_name, 'Catálogo H&M')}
          </span>
        )}

        <h3 className="garment-card__title" onClick={() => openDrawer(articleId, true)} title={displayTitle}>
          {displayTitle}
        </h3>

        <div className="garment-card__meta">
          <span className="swatch-inline">
            <i className="swatch-dot" style={{ background: swatch }} />
            {colourLabel}
          </span>
          <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.73rem' }}>
            {priceTag ?? `ART. ${articleId.slice(-6)}`}
          </span>
        </div>

        <div className="garment-card__footer">
          <button
            type="button"
            className="card-btn card-btn--ghost"
            disabled={busyAction}
            onClick={() => openDrawer(articleId, true)}
          >
            <Eye size={13} />
            <span>Detalle</span>
          </button>

          <button
            type="button"
            className="card-btn card-btn--buy"
            disabled={busyAction}
            onClick={() => void triggerAction('purchase', articleId)}
          >
            {isBought ? <Check size={13} /> : <ShoppingBag size={13} />}
            <span>{isBought ? 'Comprada' : 'Comprar'}</span>
          </button>
        </div>
      </div>
    </article>
  );
}
