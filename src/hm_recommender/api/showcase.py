"""Read-only showcase endpoints for editorial catalog metadata, 2D SVD map, and model v2 telemetry."""
from __future__ import annotations

import base64
from collections import OrderedDict
from datetime import date, datetime
import json
import math
import threading
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import polars as pl
from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from hm_recommender.events.aggregate import stream_identity
from hm_recommender.events.store import Conflict
from hm_recommender.ui.i18n import label, section_label

SECTION_ORDER: tuple[str, ...] = (
    'Ladieswear',
    'Baby/Children',
    'Divided',
    'Menswear',
    'Sport',
    'Other',
)
SECTION_TO_CODE: dict[str, int] = {name: idx for idx, name in enumerate(SECTION_ORDER)}

FEATURE_DESCRIPTIONS: dict[str, tuple[str, str]] = {
    'score_history_decay': ('Puntaje decaimiento de historial (14d/60d)', 'Generadores Etapa 1'),
    'rank_history_decay': ('Posición en generador de historial', 'Generadores Etapa 1'),
    'score_cooc': ('Puntaje co-ocurrencia BM25 (90d)', 'Generadores Etapa 1'),
    'rank_cooc': ('Posición en co-ocurrencia de canasta', 'Generadores Etapa 1'),
    'score_variant': ('Puntaje variante de color del mismo modelo', 'Generadores Etapa 1'),
    'rank_variant': ('Posición en variantes de producto', 'Generadores Etapa 1'),
    'score_latent': ('Similitud coseno en espacio SVD 64-D', 'Generadores Etapa 1'),
    'rank_latent': ('Posición en espacio latente SVD', 'Generadores Etapa 1'),
    'score_content': ('Similitud TF-IDF de atributos y descripción', 'Generadores Etapa 1'),
    'rank_content': ('Posición por similitud de contenido', 'Generadores Etapa 1'),
    'score_seg_pop': ('Tendencia en el segmento de edad y sección', 'Generadores Etapa 1'),
    'rank_seg_pop': ('Posición en tendencia de segmento', 'Generadores Etapa 1'),
    'score_pop7d': ('Demanda global de últimos 7 días', 'Generadores Etapa 1'),
    'rank_pop7d': ('Posición en popularidad 7 días', 'Generadores Etapa 1'),
    'n_generators_hit': ('Consenso entre generadores (fuentes activas)', 'Consenso Híbrido'),
    'min_gen_rank': ('Mejor posición alcanzada en Etapa 1', 'Consenso Híbrido'),
    'latent_x_cooc': ('Interacción multiplicativa SVD × Co-ocurrencia', 'Consenso Híbrido'),
    'pair_decay_score': ('Afinidad histórica exacta usuario×prenda con decaimiento', 'Par Usuario×Prenda'),
    'pair_recency': ('Días desde la última compra de esta prenda', 'Par Usuario×Prenda'),
    'pair_count7': ('Compras del par usuario×prenda (7 días)', 'Par Usuario×Prenda'),
    'pair_count28': ('Compras del par usuario×prenda (28 días)', 'Par Usuario×Prenda'),
    'pair_count90': ('Compras del par usuario×prenda (90 días)', 'Par Usuario×Prenda'),
    'pair_count180': ('Compras del par usuario×prenda (180 días)', 'Par Usuario×Prenda'),
    'prodcode_count90': ('Compras del mismo modelo base (90 días)', 'Par Usuario×Prenda'),
    'prodcode_recency': ('Días desde última compra del mismo modelo base', 'Par Usuario×Prenda'),
    'aff_index_group': ('Afinidad del cliente por la sección (Mujer/Hombre/Divided…)', 'Afinidad de Estilo'),
    'aff_department': ('Afinidad del cliente por el departamento', 'Afinidad de Estilo'),
    'aff_product_type': ('Afinidad del cliente por el tipo de prenda', 'Afinidad de Estilo'),
    'aff_product_group': ('Afinidad del cliente por la familia de prenda', 'Afinidad de Estilo'),
    'aff_colour_group': ('Afinidad cromática del cliente', 'Afinidad de Estilo'),
    'aff_graphical_appearance': ('Afinidad por estampado o textura', 'Afinidad de Estilo'),
    'item_count7': ('Volumen de compras de la prenda (7 días)', 'Dinámica de Prenda'),
    'item_count14': ('Volumen de compras de la prenda (14 días)', 'Dinámica de Prenda'),
    'item_count28': ('Volumen de compras de la prenda (28 días)', 'Dinámica de Prenda'),
    'item_count90': ('Volumen de compras de la prenda (90 días)', 'Dinámica de Prenda'),
    'item_trend_7_28': ('Aceleración de demanda corto plazo (7d vs 28d)', 'Dinámica de Prenda'),
    'item_trend_14_90': ('Tendencia estacional (14d vs 90d)', 'Dinámica de Prenda'),
    'item_repurchase_rate': ('Tasa intrínseca de recompra de la prenda', 'Dinámica de Prenda'),
    'item_days_since_first_seen': ('Antigüedad de la prenda en catálogo (días)', 'Dinámica de Prenda'),
    'item_price': ('Nivel de precio relativo de la prenda', 'Dinámica de Prenda'),
    'item_online_ratio': ('Proporción de venta online de la prenda', 'Dinámica de Prenda'),
    'item_mean_age': ('Edad media observada de compradores de la prenda', 'Dinámica de Prenda'),
    'item_std_age': ('Dispersión de edad en la prenda', 'Dinámica de Prenda'),
    'user_recency': ('Días desde la última actividad del cliente', 'Perfil de Actividad'),
    'user_count7': ('Actividad del cliente en últimos 7 días', 'Perfil de Actividad'),
    'user_count28': ('Actividad del cliente en últimos 28 días', 'Perfil de Actividad'),
    'user_count90': ('Actividad del cliente en últimos 90 días', 'Perfil de Actividad'),
    'user_count180': ('Volumen semestral de compras del cliente', 'Perfil de Actividad'),
    'user_avg_price': ('Ticket promedio histórico del cliente', 'Perfil de Actividad'),
    'user_std_price': ('Variabilidad de gasto del cliente', 'Perfil de Actividad'),
    'user_n_unique_prodcodes': ('Amplitud de modelos distintos comprados', 'Perfil de Actividad'),
    'user_online_ratio': ('Preferencia de canal online del cliente', 'Perfil de Actividad'),
    'abs_age_diff': ('Distancia entre edad del cliente y edad típica de la prenda', 'Ajuste Contextual'),
    'price_ratio': ('Relación entre precio de la prenda y ticket del cliente', 'Ajuste Contextual'),
    'channel_affinity': ('Compatibilidad de canal online/tienda', 'Ajuste Contextual'),
}


class CatalogLookupInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    article_ids: list[Annotated[str, Field(min_length=1, max_length=32, pattern=r'^\d+$')]] = Field(
        min_length=1, max_length=96
    )


def _release_dir(registry: Any, release_id: str) -> Path | None:
    getter = getattr(registry, '_directory', None)
    if callable(getter):
        try:
            d = Path(getter(release_id))
            if d.is_dir():
                return d
        except Exception:
            return None
    return None


def _compute_svd_galaxy_coords(
    rel_dir: Path | None,
    article_ids: list[str],
    sections: list[str],
    product_types: list[str],
    pop28: np.ndarray,
) -> np.ndarray:
    """Project all catalog items into [-0.96, 0.96]^2 using real 64-D SVD factors + cluster centroids."""
    n = len(article_ids)
    if n == 0:
        return np.zeros((0, 2), dtype=np.float32)

    svd_v_path = rel_dir / 'svd_v.npy' if rel_dir is not None else None
    svd_s_path = rel_dir / 'svd_sigma.npy' if rel_dir is not None else None

    # Deterministic section anchor angles so sparse/unseen items still land meaningfully
    sec_angles = {
        'Ladieswear': 0.35,
        'Divided': 1.55,
        'Menswear': 2.85,
        'Sport': 3.95,
        'Baby/Children': 5.15,
        'Other': 4.5,
    }

    if svd_v_path is not None and svd_v_path.is_file():
        v = np.load(svd_v_path).astype(np.float32, copy=False)
        if v.shape[0] == n and v.shape[1] >= 4:
            if svd_s_path is not None and svd_s_path.is_file():
                sigma = np.load(svd_s_path).astype(np.float32, copy=False)
                if sigma.shape[0] == v.shape[1]:
                    v = v * np.sqrt(np.maximum(sigma, 1e-6))[None, :]

            norms = np.linalg.norm(v, axis=1, keepdims=True)
            active_mask = norms[:, 0] > 1e-6
            z = np.zeros_like(v)
            z[active_mask] = v[active_mask] / norms[active_mask]

            # Between-cluster discriminant projection across (section, product_type) centroids
            cluster_map: dict[tuple[str, str], list[int]] = {}
            for idx in np.flatnonzero(active_mask):
                key = (sections[int(idx)], product_types[int(idx)])
                cluster_map.setdefault(key, []).append(int(idx))

            centroids = []
            weights = []
            for idxs in cluster_map.values():
                if len(idxs) >= 15:
                    arr = np.asarray(idxs, dtype=np.int32)
                    centroids.append(z[arr].mean(axis=0))
                    weights.append(math.sqrt(len(idxs)))

            if len(centroids) >= 4:
                c_mat = np.vstack(centroids)
                w_vec = np.asarray(weights, dtype=np.float32)
                mean_c = np.average(c_mat, axis=0, weights=w_vec)
                centered = (c_mat - mean_c) * np.sqrt(w_vec)[:, None]
                _, _, vt = np.linalg.svd(centered, full_matrices=False)
                axes = vt[:2].T  # (D, 2)
                raw_xy = (z - mean_c) @ axes
                # Add subtle orthogonal spread from 3rd/4th components to avoid collinear ribbons
                if vt.shape[0] >= 4:
                    ortho = (z - mean_c) @ vt[2:4].T
                    raw_xy = raw_xy + 0.28 * ortho
            else:
                raw_xy = z[:, :2].copy()

            # Place zero-norm (cold) items softly near their (section, product_type) centroid
            type_centroids: dict[tuple[str, str], np.ndarray] = {}
            sec_centroids: dict[str, np.ndarray] = {}
            for (sec, pt), idxs in cluster_map.items():
                arr = np.asarray(idxs, dtype=np.int32)
                type_centroids[(sec, pt)] = raw_xy[arr].mean(axis=0)
            for sec in SECTION_ORDER:
                sec_idxs = [i for i in range(n) if active_mask[i] and sections[i] == sec]
                if sec_idxs:
                    sec_centroids[sec] = raw_xy[np.asarray(sec_idxs, dtype=np.int32)].mean(axis=0)

            rng = np.random.default_rng(42)
            inactive_idxs = np.flatnonzero(~active_mask)
            if inactive_idxs.size > 0:
                jitter = rng.normal(0.0, 0.045, size=(inactive_idxs.size, 2)).astype(np.float32)
                for k, idx in enumerate(inactive_idxs):
                    i = int(idx)
                    sec = sections[i]
                    pt = product_types[i]
                    anchor = type_centroids.get((sec, pt))
                    if anchor is None:
                        anchor = sec_centroids.get(sec)
                    if anchor is None:
                        ang = sec_angles.get(sec, 0.0)
                        anchor = np.array([0.45 * math.cos(ang), 0.45 * math.sin(ang)], dtype=np.float32)
                    raw_xy[i] = anchor + jitter[k]

            # Robust standardization + smooth radial compression so outliers stay inside [-0.95, 0.95]
            med = np.median(raw_xy, axis=0)
            centered_xy = raw_xy - med
            scale = np.percentile(np.abs(centered_xy), 94, axis=0)
            scale = np.where(scale < 1e-5, 1.0, scale)
            normed = centered_xy / (scale * 1.15)
            radii = np.linalg.norm(normed, axis=1, keepdims=True)
            safe_r = np.where(radii < 1e-6, 1.0, radii)
            compressed = normed * (np.tanh(radii * 0.88) / safe_r) * 0.94
            return compressed.astype(np.float32)

    # Fallback deterministic spiral/cluster layout for synthetic test releases without svd_v.npy
    rng = np.random.default_rng(7)
    coords = np.zeros((n, 2), dtype=np.float32)
    jitter = rng.normal(0.0, 0.14, size=(n, 2)).astype(np.float32)
    for i, sec in enumerate(sections):
        ang = sec_angles.get(sec, 0.0)
        r = 0.52
        coords[i, 0] = max(-0.95, min(0.95, r * math.cos(ang) + float(jitter[i, 0])))
        coords[i, 1] = max(-0.95, min(0.95, r * math.sin(ang) + float(jitter[i, 1])))
    return coords


def install_showcase(app: Any, registry: Any, store: Any) -> None:
    """Attach read-only editorial lookup, customer history, galaxy map, and model telemetry routes."""
    cache_lock = threading.Lock()
    lookup_cache: OrderedDict[str, dict[str, dict[str, Any]]] = OrderedDict()
    map_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
    model_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def _get_rich_lookup(base: Any) -> dict[str, dict[str, Any]]:
        rel_id = base.release_id
        with cache_lock:
            cached = lookup_cache.get(rel_id)
            if cached is not None:
                lookup_cache.move_to_end(rel_id)
                return cached

        rel_dir = _release_dir(registry, rel_id)
        catalog_path = rel_dir / 'catalog.parquet' if rel_dir else None
        stats_path = rel_dir / 'item_stats.parquet' if rel_dir else None

        by_id: dict[str, dict[str, Any]] = {}
        if catalog_path is not None and catalog_path.is_file():
            cat_df = pl.read_parquet(catalog_path)
            stats_map: dict[str, dict[str, Any]] = {}
            if stats_path is not None and stats_path.is_file():
                st_df = pl.read_parquet(
                    stats_path,
                    columns=[
                        c
                        for c in (
                            'article_id',
                            'item_price',
                            'item_count7',
                            'item_count28',
                            'item_repurchase_rate',
                        )
                        if c in pl.read_parquet_schema(stats_path)
                    ],
                )
                for row in st_df.to_dicts():
                    aid = str(row['article_id'])
                    stats_map[aid] = row

            for idx, raw in enumerate(cat_df.to_dicts()):
                aid = str(raw['article_id'])
                st_row = stats_map.get(aid, {})
                pt_raw = raw.get('product_type_name')
                col_raw = raw.get('colour_group_name')
                ig_raw = raw.get('index_group_name')
                pat_raw = raw.get('graphical_appearance_name')
                entry: dict[str, Any] = {
                    'article_id': aid,
                    'node_idx': idx,
                    'prod_name': raw.get('prod_name') or label(pt_raw),
                    'product_type_name': pt_raw,
                    'product_type_es': label(pt_raw),
                    'product_group_name': raw.get('product_group_name'),
                    'colour_group_name': col_raw,
                    'colour_es': label(col_raw, 'Tono neutro'),
                    'graphical_appearance_name': pat_raw,
                    'pattern_es': label(pat_raw, 'Liso'),
                    'index_group_name': ig_raw,
                    'section_es': section_label(ig_raw, 'Colección general'),
                    'garment_group_name': raw.get('garment_group_name'),
                    'detail_desc': raw.get('detail_desc') or '',
                    'product_code': raw.get('product_code') or aid[:7],
                    'first_seen': (
                        raw['first_seen'].isoformat()
                        if isinstance(raw.get('first_seen'), (date, datetime))
                        else raw.get('first_seen')
                    ),
                    'item_price': (
                        round(float(st_row['item_price']), 5)
                        if isinstance(st_row.get('item_price'), (int, float))
                        and math.isfinite(float(st_row['item_price']))
                        else None
                    ),
                    'item_count7': int(st_row.get('item_count7') or 0),
                    'item_count28': int(st_row.get('item_count28') or 0),
                    'item_repurchase_rate': (
                        round(float(st_row['item_repurchase_rate']), 4)
                        if isinstance(st_row.get('item_repurchase_rate'), (int, float))
                        and math.isfinite(float(st_row['item_repurchase_rate']))
                        else 0.0
                    ),
                }
                by_id[aid] = entry
        else:
            for idx, aid in enumerate(sorted(base.catalog)):
                by_id[aid] = {'article_id': aid, 'node_idx': idx}
            for field, groups in getattr(base, 'filter_index', {}).items():
                for val, members in groups.items():
                    for aid in members:
                        if aid in by_id:
                            by_id[aid][field] = val
            for entry in by_id.values():
                pt_raw = entry.get('product_type_name')
                col_raw = entry.get('colour_group_name')
                ig_raw = entry.get('index_group_name')
                entry.setdefault('prod_name', label(pt_raw))
                entry['product_type_es'] = label(pt_raw)
                entry['colour_es'] = label(col_raw, 'Tono neutro')
                entry['section_es'] = section_label(ig_raw, 'Colección general')

        with cache_lock:
            lookup_cache[rel_id] = by_id
            lookup_cache.move_to_end(rel_id)
            while len(lookup_cache) > 2:
                lookup_cache.popitem(last=False)
        return by_id

    def _get_galaxy_payload(base: Any) -> dict[str, Any]:
        rel_id = base.release_id
        with cache_lock:
            cached = map_cache.get(rel_id)
            if cached is not None:
                map_cache.move_to_end(rel_id)
                return cached

        by_id = _get_rich_lookup(base)
        ordered = sorted(by_id.values(), key=lambda x: int(x.get('node_idx', 0)))
        n = len(ordered)
        aids = [item['article_id'] for item in ordered]
        secs = [
            item.get('index_group_name')
            if item.get('index_group_name') in SECTION_TO_CODE
            else 'Other'
            for item in ordered
        ]
        ptypes = [str(item.get('product_type_name') or 'Unknown') for item in ordered]
        pop28 = np.asarray([int(item.get('item_count28') or 0) for item in ordered], dtype=np.float32)

        rel_dir = _release_dir(registry, rel_id)
        coords = _compute_svd_galaxy_coords(rel_dir, aids, secs, ptypes, pop28)

        # Quantize to compact binary arrays for fast single-fetch transfer
        pos_i16 = np.clip(np.round(coords * 32000.0), -32000, 32000).astype('<i2').reshape(-1)
        sec_u8 = np.asarray([SECTION_TO_CODE.get(s, 5) for s in secs], dtype=np.uint8)

        log_pop = np.log1p(np.maximum(pop28, 0.0))
        max_lp = float(np.percentile(log_pop, 99.5)) if n > 0 else 1.0
        max_lp = max(max_lp, 1.0)
        pop_u8 = np.clip(np.round((log_pop / max_lp) * 255.0), 0, 255).astype(np.uint8)

        can_pack_u32 = all(len(a) == 10 and a.isdigit() and int(a) <= 4_294_967_295 for a in aids)
        aid_u32 = (
            np.asarray([int(a) for a in aids], dtype='<u4')
            if can_pack_u32
            else np.arange(n, dtype='<u4')
        )

        # Compute clean region labels for prominent garment clusters
        cluster_groups: dict[tuple[str, str], list[int]] = {}
        for i in range(n):
            cluster_groups.setdefault((secs[i], ptypes[i]), []).append(i)

        raw_regions: list[dict[str, Any]] = []
        for (sec, pt), idxs in sorted(cluster_groups.items(), key=lambda kv: -len(kv[1])):
            if len(idxs) < max(40, n // 400) or pt == 'Unknown':
                continue
            arr = np.asarray(idxs, dtype=np.int32)
            pts = coords[arr]
            med = np.median(pts, axis=0)
            spread = float(np.mean(np.linalg.norm(pts - med, axis=1)))
            if spread > 0.36:
                continue
            raw_regions.append(
                {
                    'section': sec,
                    'section_code': SECTION_TO_CODE.get(sec, 5),
                    'label': label(pt),
                    'count': len(idxs),
                    'x': round(float(med[0]), 4),
                    'y': round(float(med[1]), 4),
                }
            )

        # Deduplicate overlapping labels so the canvas stays editorial and legible
        placed: list[dict[str, Any]] = []
        for reg in raw_regions:
            if any(
                math.hypot(reg['x'] - p['x'], reg['y'] - p['y']) < 0.14
                for p in placed
            ):
                continue
            placed.append(reg)
            if len(placed) >= 22:
                break

        sec_counts = [0] * len(SECTION_ORDER)
        for code in sec_u8.tolist():
            sec_counts[code] += 1

        sections_meta = [
            {
                'code': idx,
                'key': name,
                'label': section_label(name, 'Otras categorías') if name != 'Other' else 'Otras',
                'count': sec_counts[idx],
            }
            for idx, name in enumerate(SECTION_ORDER)
            if sec_counts[idx] > 0
        ]

        payload: dict[str, Any] = {
            'release_id': rel_id,
            'count': n,
            'aid_packed_u32': can_pack_u32,
            'fallback_aids': [] if can_pack_u32 else aids,
            'pos_i16_b64': base64.b64encode(pos_i16.tobytes()).decode('ascii'),
            'sec_u8_b64': base64.b64encode(sec_u8.tobytes()).decode('ascii'),
            'pop_u8_b64': base64.b64encode(pop_u8.tobytes()).decode('ascii'),
            'aid_u32_b64': base64.b64encode(aid_u32.tobytes()).decode('ascii'),
            'sections': sections_meta,
            'regions': placed,
        }

        with cache_lock:
            map_cache[rel_id] = payload
            map_cache.move_to_end(rel_id)
            while len(map_cache) > 2:
                map_cache.popitem(last=False)
        return payload

    def _get_model_overview(base: Any) -> dict[str, Any]:
        rel_id = base.release_id
        with cache_lock:
            cached = model_cache.get(rel_id)
            if cached is not None:
                model_cache.move_to_end(rel_id)
                return cached

        rel_dir = _release_dir(registry, rel_id)
        manifest: dict[str, Any] = {}
        val_ref: dict[str, Any] = {}
        if rel_dir is not None:
            m_path = rel_dir / 'manifest.json'
            v_path = rel_dir / 'validation-reference.json'
            if m_path.is_file():
                try:
                    manifest = json.loads(m_path.read_text(encoding='utf-8'))
                except Exception:
                    manifest = {}
            if v_path.is_file():
                try:
                    val_ref = json.loads(v_path.read_text(encoding='utf-8'))
                except Exception:
                    val_ref = {}

        booster = getattr(base, '_booster', None)
        features_out: list[dict[str, Any]] = []
        if booster is not None and hasattr(booster, 'feature_name') and hasattr(booster, 'feature_importance'):
            try:
                f_names = list(booster.feature_name())
                gains = [float(x) for x in booster.feature_importance(importance_type='gain')]
                splits = [int(x) for x in booster.feature_importance(importance_type='split')]
                total_gain = sum(gains) or 1.0
                for fname, gain, split in zip(f_names, gains, splits):
                    desc, family = FEATURE_DESCRIPTIONS.get(fname, (fname, 'Señal del Modelo'))
                    features_out.append(
                        {
                            'name': fname,
                            'label': desc,
                            'family': family,
                            'gain': round(gain, 2),
                            'gain_share': round(gain / total_gain, 5),
                            'splits': split,
                        }
                    )
                features_out.sort(key=lambda x: -x['gain'])
            except Exception:
                features_out = []

        rules = manifest.get('rules') or {}
        ret_cfg = rules.get('retrieval_config') or {}
        rank_cfg = rules.get('ranker_config') or {}
        q_report = val_ref.get('quality_v2_report') or {}
        desc_test = q_report.get('descriptive_test_2020_09_16') or {}
        gates = q_report.get('gates') or {}

        payload: dict[str, Any] = {
            'release_id': rel_id,
            'strategy': manifest.get('strategy', 'two_stage_lgbm_v2'),
            'data_as_of': base.data_as_of.isoformat(),
            'catalog_size': len(base.catalog),
            'customers_size': len(base.customers),
            'latent_dim': int(rules.get('latent_dim') or 64),
            'vocab_size': int(rules.get('content_max_vocab') or 16384),
            'history_days': int(rules.get('history_days') or 180),
            'n_features': len(rules.get('feature_names') or features_out or []),
            'best_iteration': val_ref.get('best_iteration'),
            'event_weights': rules.get('event_weights') or {'purchase': 1.0, 'click': 0.55, 'view': 0.25},
            'retrieval_config': ret_cfg,
            'ranker_config': rank_cfg,
            'test_evaluation': desc_test,
            'gates': gates,
            'feature_importances': features_out[:24],
            'all_features_count': len(features_out),
        }

        with cache_lock:
            model_cache[rel_id] = payload
            model_cache.move_to_end(rel_id)
            while len(model_cache) > 2:
                model_cache.popitem(last=False)
        return payload

    @app.post('/catalog/lookup')
    def catalog_lookup(request: CatalogLookupInput):
        try:
            base = registry.snapshot()
            by_id = _get_rich_lookup(base)
            seen: set[str] = set()
            items: list[dict[str, Any]] = []
            for aid in request.article_ids:
                if aid not in seen and aid in by_id:
                    seen.add(aid)
                    items.append(by_id[aid])
            return {'release_id': base.release_id, 'items': items}
        except Exception:
            raise HTTPException(503, 'Catalog lookup unavailable') from None

    @app.get('/streams/{stream_id}/customer-history')
    def customer_history(
        stream_id: str,
        customer_id: str = Query(..., min_length=1, max_length=128),
    ):
        try:
            stream_identity(stream_id)
            base = registry.snapshot()
            release, cutoff, revision, received, _published, _popular, history, mode = store.profile(
                stream_id, customer_id
            )
            if release != base.release_id:
                raise Conflict('Stream belongs to another active release')
            by_id = _get_rich_lookup(base)

            unique_hist = list(dict.fromkeys(str(a) for a in history))
            if (
                hasattr(base, '_feat_ctx')
                and hasattr(base, '_user_base_history')
                and hasattr(base, '_article_ids')
            ):
                u_i = getattr(base._feat_ctx, '_user_to_idx', {}).get(customer_id)
                if u_i is not None:
                    nodes, decays = base._user_base_history(u_i)
                    if nodes.size > 0:
                        order = sorted(
                            range(int(nodes.size)),
                            key=lambda idx: (-float(decays[idx]), int(nodes[idx])),
                        )
                        base_aids = [base._article_ids[int(nodes[idx])] for idx in order]
                        unique_hist = list(dict.fromkeys([*unique_hist, *base_aids]))
            hist_items = [by_id[aid] for aid in unique_hist[:16] if aid in by_id]

            live_rows = []
            with store.connection() as conn:
                rows = conn.execute(
                    """SELECT article_id, kind, event_time, received_at
                       FROM interaction_events
                       WHERE stream_id = %s AND customer_id = %s
                       ORDER BY received_at DESC
                       LIMIT 24""",
                    (stream_id, customer_id),
                ).fetchall()
                for aid, kind, ev_time, rec_at in rows:
                    s_aid = str(aid)
                    meta = by_id.get(s_aid, {'article_id': s_aid, 'prod_name': s_aid})
                    live_rows.append(
                        {
                            'article_id': s_aid,
                            'kind': str(kind),
                            'event_time': ev_time.isoformat() if hasattr(ev_time, 'isoformat') else str(ev_time),
                            'received_at': rec_at.isoformat() if hasattr(rec_at, 'isoformat') else str(rec_at),
                            'article': meta,
                        }
                    )

            return {
                'release_id': base.release_id,
                'stream_id': stream_id,
                'revision': revision,
                'cutoff': cutoff.isoformat(),
                'mode': mode,
                'history_total': len(unique_hist),
                'history': hist_items,
                'live_events': live_rows,
            }
        except Conflict:
            raise HTTPException(409, 'Stream belongs to another active release') from None
        except ValueError:
            raise HTTPException(404, 'Stream unavailable') from None
        except Exception:
            raise HTTPException(503, 'Customer history unavailable') from None

    @app.get('/catalog-map')
    def catalog_map():
        try:
            base = registry.snapshot()
            return _get_galaxy_payload(base)
        except Exception:
            raise HTTPException(503, 'Catalog map unavailable') from None

    @app.get('/model-overview')
    def model_overview():
        try:
            base = registry.snapshot()
            return _get_model_overview(base)
        except Exception:
            raise HTTPException(503, 'Model overview unavailable') from None
