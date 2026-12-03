import { ArrowRight, CheckCircle2, Cpu, Database, HardDrive, Lock, PackageCheck, ShieldCheck, TestTube2 } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, type ModelOverview } from '../api';
import { formatInt, formatPct } from '../i18n';

const SEGMENT_LABELS: Record<string, { title: string; subtitle: string }> = {
  recent28d: {
    title: 'Compradores activos (≤ 28 días)',
    subtitle: 'Clientes con compras recientes dentro de las últimas 4 semanas',
  },
  history29_90d: {
    title: 'Historial intermedio (29–90 días)',
    subtitle: 'Clientes cuya última compra ocurrió hace 1 a 3 meses',
  },
  older_history: {
    title: 'Historial lejano (> 90 días)',
    subtitle: 'Reactivación de clientes sin actividad en el último trimestre',
  },
  no_history: {
    title: 'Arranque en frío (Cold-Start)',
    subtitle: 'Clientes sin compras previas en la ventana de entrenamiento',
  },
};

export function Modelo() {
  const [data, setData] = useState<ModelOverview | null>(null);
  const [fold, setFold] = useState<string>('V2');
  const [familyFilter, setFamilyFilter] = useState<string>('all');

  useEffect(() => {
    api
      .modelOverview()
      .then(setData)
      .catch(() => {});
  }, []);

  const foldChecks = useMemo(() => {
    const all = data?.gates?.segment_checks || [];
    return all.filter((c) => c.fold_id === fold);
  }, [data, fold]);

  const families = useMemo(() => {
    const f = new Set<string>();
    for (const item of data?.feature_importances || []) f.add(item.family);
    return Array.from(f);
  }, [data]);

  const visibleFeatures = useMemo(() => {
    const list = data?.feature_importances || [];
    const filtered = familyFilter === 'all' ? list : list.filter((x) => x.family === familyFilter);
    return filtered.slice(0, 14);
  }, [data, familyFilter]);

  const maxGain = useMemo(
    () => Math.max(1, ...(data?.feature_importances.map((f) => f.gain) || [1])),
    [data],
  );

  const testMetrics = data?.test_evaluation?.v2_metrics;
  const repeatMetrics = data?.test_evaluation?.v2_targets?.repeat?.metrics;
  const discMetrics = data?.test_evaluation?.v2_targets?.discovery?.metrics;

  return (
    <div>
      {/* Editorial Header */}
      <section className="hero" style={{ textAlign: 'left', paddingBottom: 40 }}>
        <div className="container">
          <p className="eyebrow">Arquitectura y Evaluación Rigurosa</p>
          <h1 className="display-hero" style={{ maxWidth: '18ch' }}>
            Dos etapas. Cinco señales.{' '}
            <span className="muted-span">
              Cero fugas <em>temporales</em>.
            </span>
          </h1>
          <p className="lead" style={{ marginTop: 18 }}>
            A diferencia de un recomendador estático de una sola matriz, ATELIER ejecuta recuperación híbrida
            multi-generador seguida de un modelo LightGBM LambdaRank de 61 variables entrenado por ventanas
            semanales estrictas.
          </p>
        </div>
      </section>

      {/* Two-Stage Pipeline Visual Diagram */}
      <section className="home-section home-section--alt">
        <div className="container">
          <p className="eyebrow">Etapa 1 + Etapa 2</p>
          <h2 className="section-title">De 104,547 prendas a las 12 exactas en menos de 19 ms.</h2>

          <div className="arch-pipeline">
            <div className="arch-stage">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                <span className="eyebrow" style={{ marginBottom: 4 }}>
                  ETAPA 1 · RETRIEVAL MULTI-GENERADOR
                </span>
                <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.76rem', color: 'var(--ink-muted)' }}>
                  104,547 → ~250 candidatos
                </span>
              </div>
              <h3 style={{ fontSize: '1.25rem', fontWeight: 620 }}>Cinco motores complementarios</h3>

              <div className="gen-list">
                <div className="gen-item">
                  <div>
                    <strong>1. Historial con decaimiento doble</strong>
                    <p style={{ fontSize: '0.8rem', color: 'var(--ink-soft)' }}>
                      Mezcla exponencial corto/largo plazo (τ = 14d y 60d) sobre ventana de 180 días.
                    </p>
                  </div>
                  <span className="reason-pill reason-pill--recent">Top 80</span>
                </div>

                <div className="gen-item">
                  <div>
                    <strong>2. Variantes de modelo (product_code)</strong>
                    <p style={{ fontSize: '0.8rem', color: 'var(--ink-soft)' }}>
                      Descubre nuevos colores y estampados de siluetas ya validadas por el cliente.
                    </p>
                  </div>
                  <span className="reason-pill reason-pill--variant">Top 60</span>
                </div>

                <div className="gen-item">
                  <div>
                    <strong>3. Co-ocurrencia de canasta BM25</strong>
                    <p style={{ fontSize: '0.8rem', color: 'var(--ink-soft)' }}>
                      Grafo disperso (90 días, semivida 14d, k1=1.2, b=0.75) de prendas compradas juntas.
                    </p>
                  </div>
                  <span className="reason-pill reason-pill--cooc">Top 80</span>
                </div>

                <div className="gen-item">
                  <div>
                    <strong>4. Latente SVD 64-D + Contenido TF-IDF</strong>
                    <p style={{ fontSize: '0.8rem', color: 'var(--ink-soft)' }}>
                      Proyección <code>fold_in_user</code> en tiempo real + 16,384 términos morfológicos.
                    </p>
                  </div>
                  <span className="reason-pill reason-pill--latent">Top 60 + 60</span>
                </div>

                <div className="gen-item">
                  <div>
                    <strong>5. Popularidad por segmento demográfico</strong>
                    <p style={{ fontSize: '0.8rem', color: 'var(--ink-soft)' }}>
                      Tendencia semanal estratificada por colección preferida y rango de edad.
                    </p>
                  </div>
                  <span className="reason-pill reason-pill--popular">Top 80</span>
                </div>
              </div>
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: 'var(--ink-muted)',
              }}
              aria-hidden="true"
            >
              <ArrowRight size={28} />
            </div>

            <div className="arch-stage" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
                  <span className="eyebrow" style={{ marginBottom: 4 }}>
                    ETAPA 2 · LEARNING TO RANK
                  </span>
                  <span style={{ fontFamily: 'var(--f-mono)', fontSize: '0.76rem', color: 'var(--ink-muted)' }}>
                    ~250 → Top 12
                  </span>
                </div>
                <h3 style={{ fontSize: '1.25rem', fontWeight: 620 }}>LightGBM LambdaRank ({data?.n_features || 61} features)</h3>
                <p style={{ marginTop: 10, fontSize: '0.9rem', color: 'var(--ink-soft)', lineHeight: 1.55 }}>
                  Optimiza directamente <code>NDCG@15</code> por grupo de usuario usando 5 semanas deslizantes,
                  muestreo inteligente de negativos y consenso entre generadores (<code>n_generators_hit</code>,{' '}
                  <code>min_gen_rank</code>, <code>latent_x_cooc</code>).
                </p>

                <div className="spec-grid" style={{ marginTop: 18 }}>
                  <div>
                    <div className="spec-item__k">Objetivo</div>
                    <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                      lambdarank (@15)
                    </div>
                  </div>
                  <div>
                    <div className="spec-item__k">Árboles óptimos</div>
                    <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                      {data?.best_iteration || 63} hojas=63
                    </div>
                  </div>
                  <div>
                    <div className="spec-item__k">Pesos en vivo</div>
                    <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                      buy 1.0 · fav 0.55 · view 0.25
                    </div>
                  </div>
                  <div>
                    <div className="spec-item__k">Catálogo / Clientes</div>
                    <div className="spec-item__v" style={{ fontFamily: 'var(--f-mono)' }}>
                      {formatInt(data?.catalog_size || 104547)} / 1.37M
                    </div>
                  </div>
                </div>
              </div>

              <div
                style={{
                  marginTop: 20,
                  padding: '12px 16px',
                  borderRadius: 'var(--r-sm)',
                  background: 'var(--sage-bg)',
                  color: 'var(--sage)',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 10,
                  fontSize: '0.84rem',
                  fontWeight: 560,
                }}
              >
                <ShieldCheck size={18} />
                <span>7 de 7 compuertas de calidad superadas sin regresiones de segmento</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Real Validation Metrics & Fold Cohort Comparison */}
      <section className="home-section">
        <div className="container">
          <p className="eyebrow">Resultados en Prueba Temporal Estricta (Cutoff 2020-09-16)</p>
          <h2 className="section-title">Más del doble de precisión cuando el historial se enfría.</h2>
          <p className="lead" style={{ marginTop: 10 }}>
            En un catálogo de 104,547 prendas, acertar las compras exactas de la semana siguiente es un problema
            extremo de cola larga. Así rinde el motor v2 en evaluación ciega fuera de muestra:
          </p>

          <div className="kpi-cards">
            <div className="kpi-card">
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                GLOBAL · MAP@12
              </div>
              <div className="kpi-card__val">{(testMetrics?.map_at_12 ?? 0.03461).toFixed(4)}</div>
              <p style={{ fontSize: '0.82rem', color: 'var(--ink-soft)', marginTop: 6 }}>
                NDCG@12 de <strong>{(testMetrics?.ndcg_at_12 ?? 0.05136).toFixed(4)}</strong> y Recall@300 de{' '}
                <strong>{formatPct(testMetrics?.recall_at_300 ?? 0.2584, 1)}</strong>.
              </p>
            </div>

            <div className="kpi-card">
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                RECOMPRA · RECALL@300
              </div>
              <div className="kpi-card__val">{formatPct(repeatMetrics?.recall_at_300 ?? 0.8622, 1)}</div>
              <p style={{ fontSize: '0.82rem', color: 'var(--ink-soft)', marginTop: 6 }}>
                MAP@12 de <strong>{(repeatMetrics?.map_at_12 ?? 0.3769).toFixed(3)}</strong> en 6,703 clientes con
                recompra semanal.
              </p>
            </div>

            <div className="kpi-card">
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                DESCUBRIMIENTO PURO
              </div>
              <div className="kpi-card__val">{formatPct(discMetrics?.recall_at_300 ?? 0.2279, 1)}</div>
              <p style={{ fontSize: '0.82rem', color: 'var(--ink-soft)', marginTop: 6 }}>
                Recall@300 sobre <strong>205,291 compras nuevas</strong> nunca antes vistas por 67,076 clientes.
              </p>
            </div>

            <div className="kpi-card">
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                CLIENTES 29–90 DÍAS
              </div>
              <div className="kpi-card__val" style={{ color: 'var(--sage)' }}>
                +163.2%
              </div>
              <p style={{ fontSize: '0.82rem', color: 'var(--ink-soft)', marginTop: 6 }}>
                Salto de 0.0065 a <strong>0.0171 MAP@12</strong> (2.6× mejor que el baseline histórico H).
              </p>
            </div>
          </div>

          {/* Interactive Fold Comparison */}
          <div style={{ marginTop: 44 }}>
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 12,
              }}
            >
              <div>
                <h3 style={{ fontSize: '1.25rem', fontWeight: 620 }}>
                  Comparativa por cohorte frente al baseline productivo (H)
                </h3>
                <p style={{ fontSize: '0.86rem', color: 'var(--ink-soft)', marginTop: 2 }}>
                  Explora las tres ventanas de validación temporal cruzada (V1, V2 y V3).
                </p>
              </div>

              <div className="segmented" role="group" aria-label="Ventana de validación">
                {['V1', 'V2', 'V3'].map((f) => (
                  <button
                    key={f}
                    type="button"
                    className={`segmented__btn${fold === f ? ' segmented__btn--active' : ''}`}
                    onClick={() => setFold(f)}
                  >
                    Corte {f}
                  </button>
                ))}
              </div>
            </div>

            <div className="cohort-bars">
              {foldChecks.map((chk) => {
                const info = SEGMENT_LABELS[chk.segment] || { title: chk.segment, subtitle: '' };
                const maxVal = Math.max(chk.v2_map_at_12, chk.h_map_at_12, 0.001);
                return (
                  <div key={`${chk.fold_id}-${chk.segment}`} className="cohort-card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                      <div>
                        <strong style={{ fontSize: '0.98rem' }}>{info.title}</strong>
                        <p style={{ fontSize: '0.78rem', color: 'var(--ink-muted)' }}>
                          {formatInt(chk.users)} clientes evaluados
                        </p>
                      </div>
                      <span
                        className="reason-pill reason-pill--recent"
                        style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}
                      >
                        <CheckCircle2 size={11} /> +{(chk.relative_diff * 100).toFixed(1)}%
                      </span>
                    </div>

                    <div style={{ marginTop: 14 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.78rem' }}>
                        <span>
                          <strong>Motor Híbrido v2</strong>
                        </span>
                        <span style={{ fontFamily: 'var(--f-mono)', fontWeight: 600 }}>
                          {chk.v2_map_at_12.toFixed(4)}
                        </span>
                      </div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{
                            width: `${(chk.v2_map_at_12 / maxVal) * 100}%`,
                            background: 'var(--ink)',
                          }}
                        />
                      </div>
                    </div>

                    <div style={{ marginTop: 10 }}>
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          fontSize: '0.76rem',
                          color: 'var(--ink-muted)',
                        }}
                      >
                        <span>Baseline historial (H)</span>
                        <span style={{ fontFamily: 'var(--f-mono)' }}>{chk.h_map_at_12.toFixed(4)}</span>
                      </div>
                      <div className="bar-track">
                        <div
                          className="bar-fill"
                          style={{
                            width: `${(chk.h_map_at_12 / maxVal) * 100}%`,
                            background: 'var(--line-strong)',
                          }}
                        />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* LightGBM Feature Importance Explorer */}
      <section className="home-section home-section--alt">
        <div className="container">
          <p className="eyebrow">Interpretabilidad del Modelo</p>
          <h2 className="section-title">Qué señales pesan más en LightGBM LambdaRank.</h2>
          <p className="lead" style={{ marginTop: 8 }}>
            Ganancia total de información (<em>Gain</em>) medida directamente en los árboles del paquete productivo{' '}
            <code style={{ fontSize: '0.88em' }}>{data?.release_id.slice(0, 15) || 'v2'}…</code>
          </p>

          <div className="chip-row" style={{ marginTop: 22 }}>
            <button
              type="button"
              className={`chip${familyFilter === 'all' ? ' chip--active' : ''}`}
              onClick={() => setFamilyFilter('all')}
            >
              Todas las familias
            </button>
            {families.map((fam) => (
              <button
                key={fam}
                type="button"
                className={`chip${familyFilter === fam ? ' chip--active' : ''}`}
                onClick={() => setFamilyFilter(fam)}
              >
                {fam}
              </button>
            ))}
          </div>

          <div className="feat-table">
            {visibleFeatures.map((feat) => (
              <div key={feat.name} className="feat-row">
                <div>
                  <div style={{ fontSize: '0.88rem', fontWeight: 600 }}>{feat.label}</div>
                  <div style={{ fontFamily: 'var(--f-mono)', fontSize: '0.72rem', color: 'var(--ink-muted)' }}>
                    {feat.name} · {feat.family}
                  </div>
                </div>

                <div className="bar-track" style={{ marginTop: 0, height: 12 }}>
                  <div
                    className="bar-fill"
                    style={{
                      width: `${Math.max(3, (feat.gain / maxGain) * 100)}%`,
                      background: 'linear-gradient(90deg, #1d4268, #8c5a36)',
                    }}
                  />
                </div>

                <div
                  style={{
                    textAlign: 'right',
                    fontFamily: 'var(--f-mono)',
                    fontSize: '0.78rem',
                    fontWeight: 600,
                  }}
                >
                  {formatPct(feat.gain_share, 1)}
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Stack Tecnológico y Robustez de Producción */}
      <section className="home-section">
        <div className="container">
          <p className="eyebrow">Ingeniería de Sistemas y MLOps</p>
          <h2 className="section-title">Stack Tecnológico y Robustez de Producción.</h2>
          <p className="lead" style={{ marginTop: 10 }}>
            Más allá del notebook: toda la plataforma opera contenerizada en Linux con aislamiento de redes,
            verificación criptográfica de artefactos, pruebas adversariales y despliegue continuo con rollback
            automático.
          </p>

          {/* Container Architecture Diagram */}
          <div className="stack-flow" aria-label="Arquitectura de contenedores en producción">
            <div className="stack-node">
              <span className="stack-node__tag">PERÍMETRO TLS</span>
              <strong>Caddy 2.11 HTTPS</strong>
              <span>forward_auth + headers</span>
            </div>
            <ArrowRight size={18} className="stack-flow__arrow" />
            <div className="stack-node">
              <span className="stack-node__tag">FRONTEND :8501</span>
              <strong>ATELIER React + Vite</strong>
              <span>SPA + Proxy ASGI acotado</span>
            </div>
            <ArrowRight size={18} className="stack-flow__arrow" />
            <div className="stack-node stack-node--highlight">
              <span className="stack-node__tag">MOTOR :8000</span>
              <strong>FastAPI + Polars + LightGBM</strong>
              <span>Zero sklearn · SVD + LambdaRank</span>
            </div>
            <ArrowRight size={18} className="stack-flow__arrow" />
            <div className="stack-node">
              <span className="stack-node__tag">PERSISTENCIA</span>
              <strong>PostgreSQL 17</strong>
              <span>Event streams + advisory leases</span>
            </div>
          </div>

          {/* 6 Executive Engineering Cards */}
          <div className="stack-grid">
            <article className="stack-card">
              <div className="stack-card__icon">
                <Cpu size={18} />
              </div>
              <div className="stack-card__metric">p95 14.7–25.1 ms</div>
              <h3 className="stack-card__title">Latencia CPU sin GPU</h3>
              <p className="stack-card__desc">
                Inferencia estrictamente por debajo de 40 ms en CPU usando NumPy/SciPy disperso, Polars y LightGBM
                monohilo sin dependencias pesadas de <code>scikit-learn</code>.
              </p>
            </article>

            <article className="stack-card">
              <div className="stack-card__icon">
                <TestTube2 size={18} />
              </div>
              <div className="stack-card__metric">336+ pruebas</div>
              <h3 className="stack-card__title">Verificación en 5 niveles</h3>
              <p className="stack-card__desc">
                Más de 184 pruebas unitarias en sandbox aislado sin red, 134 pruebas E2E hasta Tier 5 adversarial
                (payloads malformados y límites) y 24 pruebas de host y gateway.
              </p>
            </article>

            <article className="stack-card">
              <div className="stack-card__icon">
                <PackageCheck size={18} />
              </div>
              <div className="stack-card__metric">SHA-256 + Rollback</div>
              <h3 className="stack-card__title">Paquete portable verificable</h3>
              <p className="stack-card__desc">
                Cada release <code>v2-*</code> se sella con manifiesto de hashes SHA-256, swap atómico en memoria y
                rollback automático en <code>hm-deploy.sh</code> si falla cualquier sonda.
              </p>
            </article>

            <article className="stack-card">
              <div className="stack-card__icon">
                <HardDrive size={18} />
              </div>
              <div className="stack-card__metric">O(1) · &lt; 3.3 GB RAM</div>
              <h3 className="stack-card__title">Caché sobre archivo de 30.8 GB</h3>
              <p className="stack-card__desc">
                <code>ImageCache</code> mantiene el índice persistente <code>ZipFile.getinfo()</code> sin extraer el
                archivo completo, con caché LRU acotada de 256 MiB y protección contra symlinks.
              </p>
            </article>

            <article className="stack-card">
              <div className="stack-card__icon">
                <Lock size={18} />
              </div>
              <div className="stack-card__metric">scrypt + HMAC-SHA256</div>
              <h3 className="stack-card__title">Seguridad perimetral</h3>
              <p className="stack-card__desc">
                Contraseñas hasheadas con <code>hashlib.scrypt</code> salado, cookies <code>HttpOnly/Secure</code>{' '}
                firmadas con HMAC, rate limiting por IP en memoria y contenedores <code>read_only</code>.
              </p>
            </article>

            <article className="stack-card">
              <div className="stack-card__icon">
                <Database size={18} />
              </div>
              <div className="stack-card__metric">uv.lock + Docker</div>
              <h3 className="stack-card__title">Reproducibilidad determinista</h3>
              <p className="stack-card__desc">
                Dependencias fijadas en <code>uv.lock</code>, imágenes base con digest SHA-256 inmutable, semillas
                deterministas en LightGBM/SVD y corte temporal estricto <code>&lt; cutoff</code>.
              </p>
            </article>
          </div>
        </div>
      </section>

      {/* Temporal Discipline & Academic Honesty */}
      <section className="home-section home-section--alt">
        <div className="container">
          <p className="eyebrow">Con honestidad académica</p>
          <h2 className="section-title">Garantías temporales y límites conocidos.</h2>

          <div className="honesty-table">
            <div className="honesty-row">
              <strong>Corte temporal estricto (&lt; cutoff)</strong>
              <p style={{ color: 'var(--ink-soft)' }}>
                Ningún vector SVD, vocabulario TF-IDF, matriz de co-ocurrencia ni estadística de usuario/prenda
                observa transacciones en o después de la fecha de corte (<code>2020-09-23</code> en producción;{' '}
                <code>2020-09-16</code> en prueba ciega).
              </p>
            </div>

            <div className="honesty-row">
              <strong>Las explicaciones reflejan señales, no causalidad</strong>
              <p style={{ color: 'var(--ink-soft)' }}>
                Etiquetas como <em>Combina con tu armario</em> o <em>Estilo latente · SVD</em> indican qué
                generador de Etapa 1 aportó mayor evidencia para esa prenda; no prueban intención psicológica de
                compra.
              </p>
            </div>

            <div className="honesty-row">
              <strong>Categorías del catálogo ≠ género del cliente</strong>
              <p style={{ color: 'var(--ink-soft)' }}>
                <em>Mujer</em>, <em>Hombre</em>, <em>Divided</em> y <em>Niños</em> son divisiones comerciales del
                catálogo de H&amp;M elegidas a partir de compras observadas, nunca atributos demográficos inferidos.
              </p>
            </div>

            <div className="honesty-row">
              <strong>Ventana histórica del dataset Kaggle</strong>
              <p style={{ color: 'var(--ink-soft)' }}>
                El corpus oficial de H&amp;M cubre transacciones reales hasta septiembre de 2020. Las interacciones
                en vivo se registran como simulación aislada por sesión sin cobros ni pedidos reales.
              </p>
            </div>
          </div>

          <div style={{ marginTop: 40, display: 'flex', gap: 14, flexWrap: 'wrap' }}>
            <Link to="/para-ti" className="btn btn--primary">
              Probar el recomendador ahora
            </Link>
            <Link to="/mapa" className="btn btn--secondary">
              Explorar el Mapa SVD
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}
