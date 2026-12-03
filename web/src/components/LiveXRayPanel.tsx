import { Activity, ArrowRight, ChevronDown, ChevronUp, Compass, Cpu, Layers } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { imageUrl, IS_STATIC_DEMO } from '../api';
import { useShopper } from '../context/ShopperContext';
import { formatInt, labelEs } from '../i18n';

const GEN_CHIP_META: Record<string, { short: string; tone: string }> = {
  history_decay: { short: 'Historial', tone: 'recent' },
  product_code_variants: { short: 'Variante', tone: 'variant' },
  cooccurrence: { short: 'Co-oc BM25', tone: 'cooc' },
  latent_svd: { short: 'SVD 64-D', tone: 'latent' },
  content_tfidf: { short: 'TF-IDF 16K', tone: 'content' },
  segment_popularity: { short: 'Segmento', tone: 'popular' },
  global_pop7d: { short: 'Pop 7d', tone: 'popular' },
  live_session: { short: '★ Sesión viva', tone: 'live' },
};

export function LiveXRayPanel() {
  const { lastTrace, articlesById, openDrawer, loadingRecs } = useShopper();
  const [open, setOpen] = useState(false);

  const scoreRange = useMemo(() => {
    const items = lastTrace?.stage2_ranker.top_items || [];
    if (!items.length) return { min: 0, span: 1 };
    const vals = items.map((x) => x.score);
    const min = Math.min(...vals);
    const max = Math.max(...vals);
    return { min, span: Math.max(0.0001, max - min) };
  }, [lastTrace]);

  if (!lastTrace) {
    if (!IS_STATIC_DEMO) return null;
    return (
      <section className="xray-shell xray-shell--static" aria-label="Rayos X en vivo">
        <div className="xray-header" style={{ cursor: 'default' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="xray-badge">
              <Activity size={13} /> RAYOS X EN VIVO
            </span>
            <span style={{ fontSize: '0.84rem', color: 'var(--ink-soft)' }}>
              La telemetría milisegundo a milisegundo (embudo de 5 buscadores + scores LightGBM LambdaRank por
              petición) se activa en la instancia con backend real FastAPI.
            </span>
          </div>
          <Link to="/modelo" className="link-arrow" style={{ fontSize: '0.82rem' }}>
            Ver métricas y features del modelo <ArrowRight size={14} />
          </Link>
        </div>
      </section>
    );
  }

  const { timings_ms, pipeline, stage1_generators, stage2_ranker } = lastTrace;
  const maxGenCount = Math.max(1, ...stage1_generators.map((g) => g.count));

  return (
    <section className="xray-shell" aria-label="Rayos X en vivo del recomendador">
      <button
        type="button"
        className="xray-header"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        <div className="xray-header__left">
          <span className="xray-badge">
            <Activity size={13} /> RAYOS X EN VIVO
          </span>
          <span className="xray-header__title">Ver cómo se calculó este Top-{pipeline.returned_k}</span>
        </div>

        <div className="xray-header__right">
          <span className="xray-pill">{timings_ms.total_ms.toFixed(1)} ms</span>
          <span className="xray-pill">
            {formatInt(pipeline.pool_unique_candidates)} candidatas
          </span>
          <span className="xray-pill">
            {stage2_ranker.cold_start_routed
              ? 'Carril Cold-Start'
              : `LightGBM · ${stage2_ranker.n_trees} árboles`}
          </span>
          <span className="xray-chevron" aria-hidden="true">
            {open ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
          </span>
        </div>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            className="xray-body"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: loadingRecs ? 0.55 : 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.26, ease: [0.22, 1, 0.36, 1] }}
          >
            <div className="xray-body__inner">
              {/* 1. Embudo en vivo */}
              <div className="xray-block">
                <div className="xray-block__head">
                  <div>
                    <p className="eyebrow" style={{ marginBottom: 2 }}>
                      <Layers size={12} /> 01 · Embudo de esta petición
                    </p>
                    <h3 style={{ fontSize: '1rem', fontWeight: 620 }}>
                      Reducción en vivo de {formatInt(pipeline.catalog_size)} prendas a Top-{pipeline.returned_k}
                    </h3>
                  </div>
                  <div className="xray-timings">
                    <span>
                      Etapa 1: <strong>{timings_ms.stage1_ms.toFixed(1)} ms</strong>
                    </span>
                    <span>
                      Etapa 2: <strong>{timings_ms.stage2_ms.toFixed(1)} ms</strong>
                    </span>
                    <span>
                      Total: <strong>{timings_ms.total_ms.toFixed(1)} ms</strong>
                    </span>
                  </div>
                </div>

                <div className="xray-funnel">
                  <div className="xray-funnel__step">
                    <div className="xray-funnel__k">Catálogo activo</div>
                    <div className="xray-funnel__v">{formatInt(pipeline.catalog_size)}</div>
                    <div className="xray-funnel__sub">prendas indexadas</div>
                  </div>
                  <ArrowRight size={16} className="xray-funnel__arrow" />
                  <div className="xray-funnel__step">
                    <div className="xray-funnel__k">Pool Etapa 1</div>
                    <div className="xray-funnel__v">{formatInt(pipeline.pool_unique_candidates)}</div>
                    <div className="xray-funnel__sub">
                      {formatInt(pipeline.filtered_candidates)} elegibles tras filtros
                    </div>
                  </div>
                  <ArrowRight size={16} className="xray-funnel__arrow" />
                  <div className="xray-funnel__step">
                    <div className="xray-funnel__k">Carril Etapa 2</div>
                    <div className="xray-funnel__v" style={{ fontSize: '1.05rem' }}>
                      {stage2_ranker.cold_start_routed ? 'Cold-Start' : 'LightGBM LambdaRank'}
                    </div>
                    <div className="xray-funnel__sub">
                      {stage2_ranker.cold_start_routed
                        ? `Segmento: ${pipeline.segment_key}`
                        : `${stage2_ranker.n_trees} árboles · ${stage2_ranker.n_features} features`}
                    </div>
                  </div>
                  <ArrowRight size={16} className="xray-funnel__arrow" />
                  <div className="xray-funnel__step xray-funnel__step--final">
                    <div className="xray-funnel__k">Selección final</div>
                    <div className="xray-funnel__v">Top-{pipeline.returned_k}</div>
                    <div className="xray-funnel__sub">
                      {pipeline.base_history_count} base · {pipeline.live_events_count} eventos vivos
                    </div>
                  </div>
                </div>
              </div>

              {/* 2. Contribución real de los 5 buscadores */}
              <div className="xray-block">
                <div className="xray-block__head">
                  <div>
                    <p className="eyebrow" style={{ marginBottom: 2 }}>
                      <Cpu size={12} /> 02 · Aportación real de los generadores (Etapa 1)
                    </p>
                    <h3 style={{ fontSize: '1rem', fontWeight: 620 }}>
                      Candidatas recuperadas por cada buscador para este comprador
                    </h3>
                  </div>
                  <Link to="/mapa" className="link-arrow" style={{ fontSize: '0.82rem' }}>
                    <Compass size={14} /> Ver arcos en Mapa SVD <ArrowRight size={13} />
                  </Link>
                </div>

                <div className="xray-gens">
                  {stage1_generators.map((g) => {
                    const pct = Math.max(g.count > 0 ? 4 : 0, (g.count / maxGenCount) * 100);
                    return (
                      <div key={g.key} className="xray-gen-row">
                        <span className="xray-gen-row__label">{g.label}</span>
                        <div className="bar-track" style={{ marginTop: 0, height: 9 }}>
                          <div
                            className="bar-fill"
                            style={{
                              width: `${pct}%`,
                              background: g.count > 0 ? 'var(--ink)' : 'var(--line)',
                            }}
                          />
                        </div>
                        <span className="xray-gen-row__val">
                          {g.count} <span style={{ opacity: 0.55 }}>/ {g.limit}</span>
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* 3. Matriz de decisión de LightGBM (Top-12) */}
              {stage2_ranker.top_items.length > 0 && (
                <div className="xray-block">
                  <div className="xray-block__head">
                    <div>
                      <p className="eyebrow" style={{ marginBottom: 2 }}>
                        03 · Matriz de decisión de LightGBM LambdaRank (Etapa 2)
                      </p>
                      <h3 style={{ fontSize: '1rem', fontWeight: 620 }}>
                        Puntaje final y consenso de buscadores en el Top-{stage2_ranker.top_items.length}
                      </h3>
                    </div>
                    <span
                      style={{
                        fontFamily: 'var(--f-mono)',
                        fontSize: '0.72rem',
                        color: 'var(--ink-muted)',
                      }}
                    >
                      MODO: {pipeline.mode === 'discovery' ? 'SOLO DESCUBRIMIENTO' : 'EQUILIBRADO'}
                    </span>
                  </div>

                  <div className="xray-table-wrap">
                    <table className="xray-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>Prenda</th>
                          <th>Puntaje Etapa 2</th>
                          <th>Buscadores que votaron (consenso)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {stage2_ranker.top_items.map((item) => {
                          const meta = articlesById[item.article_id];
                          const normPct =
                            stage2_ranker.top_items.length === 1
                              ? 100
                              : Math.max(8, ((item.score - scoreRange.min) / scoreRange.span) * 100);
                          return (
                            <tr
                              key={item.article_id}
                              onClick={() => openDrawer(item.article_id, false)}
                              style={{ cursor: 'pointer' }}
                            >
                              <td className="xray-table__rank">
                                #{String(item.rank).padStart(2, '0')}
                              </td>
                              <td>
                                <div className="xray-item-cell">
                                  <img
                                    src={imageUrl(item.article_id)}
                                    alt={item.article_id}
                                    className="xray-item-cell__img"
                                    loading="lazy"
                                  />
                                  <div style={{ minWidth: 0 }}>
                                    <div className="xray-item-cell__name">
                                      {meta?.prod_name || labelEs(meta?.product_type_name)}
                                    </div>
                                    <div className="xray-item-cell__sub">
                                      {labelEs(meta?.product_type_name)} · {labelEs(meta?.colour_group_name, '')}
                                    </div>
                                  </div>
                                </div>
                              </td>
                              <td style={{ minWidth: 150 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                  <div className="bar-track" style={{ flex: 1, marginTop: 0, height: 8 }}>
                                    <div
                                      className="bar-fill"
                                      style={{
                                        width: `${normPct}%`,
                                        background: 'linear-gradient(90deg, #1d4268, #8c5a36)',
                                      }}
                                    />
                                  </div>
                                  <span className="xray-score">{item.score.toFixed(2)}</span>
                                </div>
                              </td>
                              <td>
                                <div className="xray-votes">
                                  {item.generators.map((gk) => {
                                    const m = GEN_CHIP_META[gk] || { short: gk, tone: 'popular' };
                                    return (
                                      <span
                                        key={gk}
                                        className={`xray-vote-chip xray-vote-chip--${m.tone}`}
                                      >
                                        {m.short}
                                      </span>
                                    );
                                  })}
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </section>
  );
}
