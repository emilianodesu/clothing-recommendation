/** Dual-mode API layer: Live FastAPI server (/api/*) + Static GitHub Pages engine. */

export const IS_STATIC_DEMO = import.meta.env.VITE_STATIC_DEMO === 'true';
const BASE = import.meta.env.BASE_URL || '/';

export interface ArticleMeta {
  article_id: string;
  node_idx?: number;
  prod_name?: string;
  product_type_name?: string | null;
  product_group_name?: string | null;
  colour_group_name?: string | null;
  graphical_appearance_name?: string | null;
  index_group_name?: string | null;
  garment_group_name?: string | null;
  detail_desc?: string | null;
  product_code?: string | null;
  first_seen?: string | null;
  item_price?: number | null;
  item_count7?: number;
  item_count28?: number;
  item_repurchase_rate?: number;
  x?: number;
  y?: number;
  vec?: number[];
}

export interface RecommendedItem {
  article_id: string;
  score?: number;
  reason?: string;
}

export interface TraceGeneratorCount {
  key: string;
  label: string;
  count: number;
  limit: number;
}

export interface TraceTopItem {
  rank: number;
  article_id: string;
  reason: string;
  score: number;
  generators: string[];
  gen_scores: Record<string, number>;
}

export interface RecommendationTrace {
  timings_ms: {
    stage1_ms: number;
    stage2_ms: number;
    total_ms: number;
  };
  pipeline: {
    catalog_size: number;
    pool_unique_candidates: number;
    filtered_candidates: number;
    returned_k: number;
    mode: string;
    cold_start_routed: boolean;
    segment_key: string;
    base_history_count: number;
    live_events_count: number;
  };
  stage1_generators: TraceGeneratorCount[];
  stage2_ranker: {
    n_trees: number;
    n_features: number;
    cold_start_routed: boolean;
    top_items: TraceTopItem[];
  };
}

export interface DemoProfile {
  customer_id: string;
  key: string;
  label: string;
  description: string;
  history_count: number;
  matched_count: number;
  examples: ArticleMeta[];
  history_ids?: string[];
}

export interface StreamInfo {
  stream_id: string;
  release_id: string;
  mode: string;
  data_as_of: string;
  revision: number;
}

export interface CustomerHistoryResponse {
  release_id: string;
  history_total: number;
  history: ArticleMeta[];
  live_events: Array<{
    article_id: string;
    kind: 'view' | 'click' | 'purchase';
    event_time: string;
    article: ArticleMeta;
  }>;
}

export interface GalaxySection {
  code: number;
  key: string;
  label: string;
  count: number;
}

export interface GalaxyRegion {
  section: string;
  section_code: number;
  label: string;
  count: number;
  x: number;
  y: number;
}

export interface GalaxyData {
  release_id: string;
  total_catalog?: number;
  count: number;
  aid_packed_u32: boolean;
  fallback_aids: string[];
  pos: Float32Array;
  sec: Uint8Array;
  pop: Uint8Array;
  aids: Uint32Array;
  aidIndex: Map<string, number>;
  sections: GalaxySection[];
  regions: GalaxyRegion[];
}

export interface ModelOverview {
  release_id: string;
  strategy: string;
  data_as_of: string;
  catalog_size: number;
  customers_size: number;
  latent_dim: number;
  vocab_size: number;
  history_days: number;
  n_features: number;
  best_iteration?: number | null;
  event_weights: Record<string, number>;
  retrieval_config: Record<string, number>;
  ranker_config: Record<string, unknown>;
  test_evaluation: {
    cutoff?: string;
    v2_metrics?: Record<string, number>;
    v2_targets?: {
      discovery?: { metrics: Record<string, number>; relevant_items: number; users: number };
      repeat?: { metrics: Record<string, number>; relevant_items: number; users: number };
    };
  };
  gates: {
    all_required_gates_passed?: boolean;
    checks?: Record<string, boolean>;
    segment_checks?: Array<{
      fold_id: string;
      segment: string;
      users: number;
      h_map_at_12: number;
      v2_map_at_12: number;
      relative_diff: number;
      passed: boolean;
    }>;
  };
  feature_importances: Array<{
    name: string;
    label: string;
    family: string;
    gain: number;
    gain_share: number;
    splits: number;
  }>;
  all_features_count: number;
}

export function imageUrl(articleId: string): string {
  if (IS_STATIC_DEMO) {
    return `${BASE}static-demo/images/${articleId}.jpg`;
  }
  return `/api/articles/${articleId}/image`;
}

function decodeBase64Bytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function unpackGalaxy(raw: Record<string, unknown>): GalaxyData {
  const count = Number(raw.count || 0);
  const posBytes = decodeBase64Bytes(String(raw.pos_i16_b64 || ''));
  const i16 = new Int16Array(posBytes.buffer, posBytes.byteOffset, count * 2);
  const pos = new Float32Array(count * 2);
  for (let i = 0; i < count * 2; i++) pos[i] = i16[i] / 32000;

  const sec = decodeBase64Bytes(String(raw.sec_u8_b64 || ''));
  const pop = decodeBase64Bytes(String(raw.pop_u8_b64 || ''));
  const aidBytes = decodeBase64Bytes(String(raw.aid_u32_b64 || ''));
  const aids = new Uint32Array(aidBytes.buffer, aidBytes.byteOffset, count);

  const aidPacked = Boolean(raw.aid_packed_u32);
  const fallbackAids = (raw.fallback_aids as string[]) || [];
  const aidIndex = new Map<string, number>();
  for (let i = 0; i < count; i++) {
    const id = aidPacked ? String(aids[i]).padStart(10, '0') : fallbackAids[i] || '';
    if (id) aidIndex.set(id, i);
  }

  return {
    release_id: String(raw.release_id || ''),
    total_catalog: Number(raw.total_catalog || count),
    count,
    aid_packed_u32: aidPacked,
    fallback_aids: fallbackAids,
    pos,
    sec,
    pop,
    aids,
    aidIndex,
    sections: (raw.sections as GalaxySection[]) || [],
    regions: (raw.regions as GalaxyRegion[]) || [],
  };
}

// ---------------- Static Demo In-Browser Hybrid Engine ----------------
interface StaticBundle {
  release_id: string;
  data_as_of: string;
  catalog_total: number;
  customers_total: number;
  profiles: Array<{
    id: string;
    key: string;
    label: string;
    description: string;
    history_count: number;
    matched_count: number;
    history_ids: string[];
    rec_balanced: RecommendedItem[];
    rec_discovery: RecommendedItem[];
  }>;
  items: ArticleMeta[];
}

let staticBundlePromise: Promise<StaticBundle> | null = null;
let galaxyCachePromise: Promise<GalaxyData> | null = null;
let modelCachePromise: Promise<ModelOverview> | null = null;
const staticLiveEvents = new Map<string, Array<{ article_id: string; kind: 'view' | 'click' | 'purchase'; ts: string }>>();
const detailMemCache = new Map<string, ArticleMeta>();

async function getStaticBundle(): Promise<StaticBundle> {
  if (!staticBundlePromise) {
    staticBundlePromise = fetch(`${BASE}static-demo/demo-data.json`).then(async (r) => {
      if (!r.ok) throw new Error('No se pudo cargar la demo estática');
      const data = (await r.json()) as StaticBundle;
      for (const it of data.items) detailMemCache.set(it.article_id, it);
      return data;
    });
  }
  return staticBundlePromise;
}

function dotVec(a?: number[], b?: number[]): number {
  if (!a || !b || a.length !== b.length) return 0;
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

async function staticRecommend(params: {
  customerId: string;
  mode: 'balanced' | 'discovery';
  filters: Record<string, string>;
  preferences: Record<string, string>;
  k: number;
}): Promise<{ items: RecommendedItem[]; fallback: boolean }> {
  const bundle = await getStaticBundle();
  const byId = new Map(bundle.items.map((x) => [x.article_id, x]));
  const profile = bundle.profiles.find((p) => p.id === params.customerId);
  const events = staticLiveEvents.get(params.customerId) || [];

  const matchesFilter = (it: ArticleMeta) => {
    if (params.filters.product_type_name && it.product_type_name !== params.filters.product_type_name) return false;
    if (params.filters.colour_group_name && it.colour_group_name !== params.filters.colour_group_name) return false;
    return true;
  };

  // Start from precomputed LightGBM v2 ranking when untouched profile has no live events or filters
  if (profile && events.length === 0 && Object.keys(params.filters).length === 0) {
    const src = params.mode === 'discovery' ? profile.rec_discovery : profile.rec_balanced;
    return { items: src.slice(0, params.k), fallback: false };
  }

  // Fold-in base history + live events in real 16-D SVD space!
  const userVec = new Array(16).fill(0);
  const purchased = new Set<string>(profile?.history_ids || []);
  const seedCodes = new Set<string>();
  let totalWeight = 0;

  for (const hid of profile?.history_ids || []) {
    const m = byId.get(hid);
    if (m?.vec) {
      for (let d = 0; d < 16; d++) userVec[d] += m.vec[d] * 0.7;
      totalWeight += 0.7;
    }
    if (m?.product_code) seedCodes.add(m.product_code);
  }
  for (const ev of events) {
    const w = ev.kind === 'purchase' ? 1.4 : ev.kind === 'click' ? 0.85 : 0.4;
    if (ev.kind === 'purchase') purchased.add(ev.article_id);
    const m = byId.get(ev.article_id);
    if (m?.vec) {
      for (let d = 0; d < 16; d++) userVec[d] += m.vec[d] * w;
      totalWeight += w;
    }
    if (m?.product_code) seedCodes.add(m.product_code);
  }

  const norm = Math.hypot(...userVec);
  const normVec = norm > 1e-6 ? userVec.map((v) => v / norm) : null;
  const baseRankMap = new Map<string, { idx: number; reason?: string }>();
  if (profile) {
    const baseList = params.mode === 'discovery' ? profile.rec_discovery : profile.rec_balanced;
    baseList.forEach((r, idx) => baseRankMap.set(r.article_id, { idx, reason: r.reason }));
  }

  const prefSection = params.preferences.index_group_name;
  const scored: Array<{ article_id: string; score: number; reason: string }> = [];
  const usedCodes = new Set<string>();

  for (const it of bundle.items) {
    if (!matchesFilter(it)) continue;
    if (params.mode === 'discovery' && purchased.has(it.article_id)) continue;

    let score = Math.log1p(it.item_count7 || 0) * 0.08;
    let reason = prefSection && it.index_group_name === prefSection ? 'popular_for_segment' : 'popular_7d';

    if (prefSection && it.index_group_name === prefSection) {
      score += 0.45;
    }
    const baseEntry = baseRankMap.get(it.article_id);
    if (baseEntry) {
      score += 1.25 - baseEntry.idx * 0.05;
      reason = baseEntry.reason || reason;
    }
    if (normVec && it.vec) {
      const sim = dotVec(normVec, it.vec);
      score += sim * 1.65;
      if (sim > 0.42 && !baseEntry) {
        reason = totalWeight > 0 ? 'latent_style_match' : reason;
      }
    }
    if (it.product_code && seedCodes.has(it.product_code) && !purchased.has(it.article_id)) {
      score += 0.55;
      reason = 'same_product_variant';
    }
    if (params.mode === 'balanced' && purchased.has(it.article_id)) {
      score += 0.65;
      reason = 'recent_purchase';
    }

    scored.push({ article_id: it.article_id, score, reason });
  }

  scored.sort((a, b) => b.score - a.score);
  const finalItems: RecommendedItem[] = [];
  for (const cand of scored) {
    const meta = byId.get(cand.article_id);
    if (params.mode === 'discovery' && meta?.product_code) {
      if (usedCodes.has(meta.product_code)) continue;
      usedCodes.add(meta.product_code);
    }
    finalItems.push(cand);
    if (finalItems.length >= params.k) break;
  }

  return {
    items: finalItems,
    fallback: !profile && events.length === 0,
  };
}

// ---------------- Unified Public API ----------------
export const api = {
  async bootstrap(): Promise<{ stream: StreamInfo; profiles: DemoProfile[]; filterOptions: Record<string, string[]> }> {
    if (IS_STATIC_DEMO) {
      const b = await getStaticBundle();
      const byId = new Map(b.items.map((x) => [x.article_id, x]));
      const types = Array.from(new Set(b.items.map((x) => x.product_type_name).filter(Boolean) as string[])).sort();
      const colours = Array.from(new Set(b.items.map((x) => x.colour_group_name).filter(Boolean) as string[])).sort();
      return {
        stream: {
          stream_id: 'static-stream-v2',
          release_id: b.release_id,
          mode: 'simulation',
          data_as_of: b.data_as_of,
          revision: 1,
        },
        profiles: b.profiles.map((p) => ({
          customer_id: p.id,
          key: p.key,
          label: p.label,
          description: p.description,
          history_count: p.history_count,
          matched_count: p.matched_count,
          history_ids: p.history_ids,
          examples: p.history_ids.map((id) => byId.get(id)).filter(Boolean) as ArticleMeta[],
        })),
        filterOptions: { product_type_name: types, colour_group_name: colours },
      };
    }

    const streamsRes = await fetch('/api/streams');
    if (!streamsRes.ok) throw new Error('Servicio de streams no disponible');
    const streamsData = await streamsRes.json();
    const simStreams = (streamsData.items as StreamInfo[]).filter(
      (s) => s.mode === 'simulation' || s.mode === 'synthetic',
    );
    if (!simStreams.length) throw new Error('No hay streams activos preparados');
    const stream = simStreams[0];

    const [profRes, catRes] = await Promise.all([
      fetch(`/api/streams/${stream.stream_id}/demo-profiles`),
      fetch('/api/catalog?offset=0&limit=12'),
    ]);

    let profiles: DemoProfile[] = [];
    if (profRes.ok) {
      const pd = await profRes.json();
      profiles = (pd.items || []) as DemoProfile[];
    }
    let filterOptions: Record<string, string[]> = {};
    if (catRes.ok) {
      const cd = await catRes.json();
      for (const item of (cd.items || []) as ArticleMeta[]) {
        detailMemCache.set(item.article_id, item);
      }
      filterOptions = cd.filters || {};
    }
    return { stream, profiles, filterOptions };
  },

  async lookupArticles(articleIds: string[]): Promise<Record<string, ArticleMeta>> {
    const unique = Array.from(new Set(articleIds.filter(Boolean)));
    const result: Record<string, ArticleMeta> = {};
    const missing: string[] = [];

    for (const id of unique) {
      const hit = detailMemCache.get(id);
      if (hit && hit.prod_name) {
        result[id] = hit;
      } else {
        missing.push(id);
      }
    }
    if (!missing.length) return result;

    if (IS_STATIC_DEMO) {
      await getStaticBundle();
      for (const id of missing) {
        const hit = detailMemCache.get(id);
        if (hit) result[id] = hit;
      }
      return result;
    }

    for (let i = 0; i < missing.length; i += 96) {
      const chunk = missing.slice(i, i + 96);
      const res = await fetch('/api/catalog/lookup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ article_ids: chunk }),
      });
      if (res.ok) {
        const data = await res.json();
        for (const item of (data.items || []) as ArticleMeta[]) {
          detailMemCache.set(item.article_id, item);
          result[item.article_id] = item;
        }
      }
    }
    return result;
  },

  async recommend(params: {
    streamId: string;
    customerId: string;
    mode: 'balanced' | 'discovery';
    filters: Record<string, string>;
    preferences: Record<string, string>;
    k?: number;
  }): Promise<{ items: RecommendedItem[]; fallback: boolean; trace?: RecommendationTrace }> {
    const k = params.k ?? 12;
    if (IS_STATIC_DEMO) {
      return staticRecommend({ ...params, k });
    }
    const body: Record<string, unknown> = {
      customer_id: params.customerId,
      k,
      mode: params.mode,
      filters: params.filters,
      include_trace: true,
    };
    if (Object.keys(params.preferences).length > 0) {
      body.preferences = params.preferences;
    }
    const res = await fetch(`/api/streams/${params.streamId}/recommend`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error('No se pudieron calcular las recomendaciones');
    const data = await res.json();
    return {
      items: data.items || [],
      fallback: Boolean(data.fallback),
      trace: data.trace as RecommendationTrace | undefined,
    };
  },

  async customerHistory(streamId: string, customerId: string): Promise<CustomerHistoryResponse> {
    if (IS_STATIC_DEMO) {
      const b = await getStaticBundle();
      const byId = new Map(b.items.map((x) => [x.article_id, x]));
      const prof = b.profiles.find((p) => p.id === customerId);
      const histIds = prof?.history_ids || [];
      const evs = staticLiveEvents.get(customerId) || [];
      return {
        release_id: b.release_id,
        history_total: prof?.history_count ?? histIds.length,
        history: histIds.map((id) => byId.get(id)).filter(Boolean) as ArticleMeta[],
        live_events: evs
          .slice()
          .reverse()
          .map((e) => ({
            article_id: e.article_id,
            kind: e.kind,
            event_time: e.ts,
            article: byId.get(e.article_id) || { article_id: e.article_id, prod_name: e.article_id },
          })),
      };
    }

    const res = await fetch(
      `/api/streams/${streamId}/customer-history?customer_id=${encodeURIComponent(customerId)}`,
    );
    if (!res.ok) {
      return { release_id: '', history_total: 0, history: [], live_events: [] };
    }
    const data = (await res.json()) as CustomerHistoryResponse;
    for (const h of data.history) detailMemCache.set(h.article_id, h);
    return data;
  },

  async recordAction(params: {
    stream: StreamInfo;
    customerId: string;
    articleId: string;
    kind: 'view' | 'click' | 'purchase';
  }): Promise<void> {
    if (IS_STATIC_DEMO) {
      const list = staticLiveEvents.get(params.customerId) || [];
      list.push({ article_id: params.articleId, kind: params.kind, ts: new Date().toISOString() });
      staticLiveEvents.set(params.customerId, list);
      return;
    }

    const cutoffDate = new Date(`${params.stream.data_as_of}T12:00:00Z`);
    cutoffDate.setUTCDate(cutoffDate.getUTCDate() - 1);

    const eventPayload = {
      event_id: crypto.randomUUID(),
      stream_id: params.stream.stream_id,
      release_id: params.stream.release_id,
      customer_id: params.customerId,
      article_id: params.articleId,
      kind: params.kind,
      origin: params.stream.mode,
      event_time: cutoffDate.toISOString(),
    };

    const evRes = await fetch('/api/events', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(eventPayload),
    });
    if (!evRes.ok) throw new Error('No se pudo registrar la interacción');

    await fetch(`/api/streams/${params.stream.stream_id}/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data_as_of: params.stream.data_as_of }),
    });
  },

  async catalog(params: {
    offset: number;
    limit: number;
    q?: string;
    indexGroup?: string;
  }): Promise<{ total: number; items: ArticleMeta[] }> {
    if (IS_STATIC_DEMO) {
      const b = await getStaticBundle();
      const q = (params.q || '').trim().toLowerCase();
      const ig = (params.indexGroup || '').trim();
      const filtered = b.items.filter((it) => {
        if (ig && it.index_group_name !== ig) return false;
        if (q) {
          const hay = [
            it.article_id,
            it.prod_name,
            it.product_type_name,
            it.colour_group_name,
            it.index_group_name,
            it.detail_desc,
          ]
            .filter(Boolean)
            .join(' ')
            .toLowerCase();
          return hay.includes(q);
        }
        return true;
      });
      return {
        total: filtered.length,
        items: filtered.slice(params.offset, params.offset + params.limit),
      };
    }

    const sp = new URLSearchParams({
      offset: String(params.offset),
      limit: String(params.limit),
    });
    if (params.q?.trim()) sp.set('q', params.q.trim());
    if (params.indexGroup?.trim()) sp.set('index_group_name', params.indexGroup.trim());

    const res = await fetch(`/api/catalog?${sp.toString()}`);
    if (!res.ok) throw new Error('Catálogo no disponible');
    const data = await res.json();
    for (const it of (data.items || []) as ArticleMeta[]) {
      detailMemCache.set(it.article_id, it);
    }
    return { total: Number(data.total || 0), items: data.items || [] };
  },

  async galaxyMap(): Promise<GalaxyData> {
    if (!galaxyCachePromise) {
      const url = IS_STATIC_DEMO ? `${BASE}static-demo/galaxy-map.json` : '/api/catalog-map';
      galaxyCachePromise = fetch(url).then(async (r) => {
        if (!r.ok) throw new Error('Mapa SVD no disponible');
        return unpackGalaxy(await r.json());
      });
    }
    return galaxyCachePromise;
  },

  async modelOverview(): Promise<ModelOverview> {
    if (!modelCachePromise) {
      const url = IS_STATIC_DEMO ? `${BASE}static-demo/model-overview.json` : '/api/model-overview';
      modelCachePromise = fetch(url).then(async (r) => {
        if (!r.ok) throw new Error(' Resumen del modelo no disponible');
        return (await r.json()) as ModelOverview;
      });
    }
    return modelCachePromise;
  },
};
