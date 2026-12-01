"""Adversarial white-box unit tests for v2 latent, retrieval, features, and recommend_v2."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType
import warnings

import numpy as np
import polars as pl
import pytest

from hm_recommender.api.recommend_v2 import (
    TwoStageState,
    _build_variant_matrix_from_catalog,
    _event_utc_date,
    load_state,
)
from hm_recommender.api.schemas import ColdStartPreferences, RecommendationRequest
from hm_recommender.contracts import DatasetManifest
from hm_recommender.data.ingest import write_partition
from hm_recommender.data.io import atomic_json
from hm_recommender.v2.features import V2_FEATURE_NAMES, V2FeatureContext
from hm_recommender.v2.latent import LatentContentIndex
from hm_recommender.v2.package import build_v2_release
from hm_recommender.v2.ranker import RankerConfig, train_sliding_ranker
from hm_recommender.v2.retrieval import (
    MultiCandidateRetriever,
    RetrievalConfig,
    _bin_age_scalar,
    age_bin_expr,
)


def _mini_frames() -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    articles = pl.DataFrame([
        {
            'article_id': f'{i:010d}',
            'product_code': f'{100 + (i // 2):07d}',
            'prod_name': f'Item {i}',
            'product_type_name': 'Trousers' if i % 2 else 'Sweater',
            'product_group_name': 'Garment Lower body' if i % 2 else 'Garment Upper body',
            'colour_group_name': 'Black' if i % 2 else 'White',
            'graphical_appearance_name': 'Solid',
            'index_group_name': 'Ladieswear' if i < 4 else 'Menswear',
            'department_no': '101',
            'garment_group_name': 'Jersey Fancy',
            'detail_desc': f'Tailored wool piece {i}' if i < 5 else '',
        }
        for i in range(6)
    ])
    customers = pl.DataFrame({
        'customer_id': ['u0', 'u1', 'u2'],
        'age': ['25', '35', '45'],
        'club_member_status': ['ACTIVE'] * 3,
        'fashion_news_frequency': ['Regularly', 'NONE', 'Monthly'],
        'FN': ['1.0', None, None],
        'Active': ['1.0', '1.0', None],
    })
    tx = pl.DataFrame(
        [
            ('2020-09-01', 'u0', '0000000000', 0.03, 2),
            ('2020-09-02', 'u0', '0000000001', 0.03, 2),
            ('2020-09-03', 'u1', '0000000002', 0.04, 1),
            ('2020-09-04', 'u1', '0000000003', 0.04, 1),
            ('2020-09-05', 'u2', '0000000004', 0.05, 2),
        ],
        schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
        orient='row',
    ).with_columns(
        pl.col('t_dat').str.to_date(),
        pl.col('price').cast(pl.Float64),
        pl.col('sales_channel_id').cast(pl.Int8),
    )
    return tx, articles, customers


def test_latent_adversarial_vectors_and_degenerate_cutoffs():
    tx, articles, customers = _mini_frames()
    cutoff = date(2020, 9, 10)
    lat = LatentContentIndex.fit(tx, articles, cutoff, k=2, max_vocab=64)

    # Empty, cancelling, OOB, and NaN/Inf weights in fold_in_user
    assert np.allclose(lat.fold_in_user([], []), np.zeros((lat.k,), dtype=np.float32))
    assert np.allclose(lat.fold_in_user([0, 0], [1.0, -1.0]), np.zeros((lat.k,), dtype=np.float32))
    assert np.allclose(
        lat.fold_in_user([-1, 9999, 0, 1], [1.0, 1.0, np.nan, np.inf]),
        np.zeros((lat.k,), dtype=np.float32),
    )

    # query_latent with zero, NaN, Inf vectors returns empty arrays with zero RuntimeWarning
    for bad_vec in (
        np.zeros((lat.k,), dtype=np.float32),
        np.full((lat.k,), np.nan, dtype=np.float32),
        np.full((lat.k,), np.inf, dtype=np.float32),
        np.array([np.inf] + [0.0] * (lat.k - 1), dtype=np.float32),
    ):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            idx, sc = lat.query_latent(bad_vec, top_k=5)
        assert idx.size == 0 and sc.size == 0
        runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert runtime_warns == []

    # query_content with zero-norm article (empty detail_desc/all filtered or zero vector), NaN/Inf/negative weights
    c_idx_nan, c_sc_nan = lat.query_content([0, 1], [np.nan, np.inf], top_k=5)
    assert c_idx_nan.size == 0 and c_sc_nan.size == 0
    c_idx_cancel, c_sc_cancel = lat.query_content([0, 0], [1.0, -1.0], top_k=5)
    assert c_idx_cancel.size == 0 and c_sc_cancel.size == 0
    c_idx_neg, c_sc_neg = lat.query_content([0], [-0.5], top_k=5)
    assert np.all(np.isfinite(c_sc_neg))

    # Cutoff before all transactions raises ValueError
    with pytest.raises(ValueError, match='No eligible catalog before cutoff'):
        MultiCandidateRetriever.fit_frames(
            tx, articles, customers, cutoff=date(2020, 8, 1), config=RetrievalConfig(latent_dim=2)
        )

    # Cutoff >180d after all transactions produces degenerate k=0 and finite features
    far_cutoff = date(2021, 6, 1)
    ret_far = MultiCandidateRetriever.fit_frames(
        tx, articles, customers, cutoff=far_cutoff, config=RetrievalConfig(latent_dim=2)
    )
    assert ret_far.latent_index.k == 0
    ctx_far = V2FeatureContext.from_frames(tx, articles, customers, cutoff=far_cutoff)
    cands_far = ret_far.retrieve(['u0', 'u_cold'])
    feat_df = ctx_far.transform(cands_far)
    mat = feat_df.drop('customer_id', 'article_id').to_numpy()
    assert np.all(np.isfinite(mat))

    # Blank-token catalog yields vocab_size == 0 and empty query_content
    blank_articles = articles.with_columns([
        pl.lit('').alias(c)
        for c in (
            'prod_name',
            'product_type_name',
            'product_group_name',
            'colour_group_name',
            'graphical_appearance_name',
            'index_group_name',
            'department_no',
            'garment_group_name',
            'detail_desc',
        )
    ])
    lat_blank = LatentContentIndex.fit(tx, blank_articles, cutoff, k=2, max_vocab=64)
    assert lat_blank.vocab_size == 0
    bc_idx, bc_sc = lat_blank.query_content([0], [1.0], top_k=5)
    assert bc_idx.size == 0 and bc_sc.size == 0


def test_age_edge_cases_and_online_cutoff_guard():
    edge_ages = [
        '',
        'NA',
        'None',
        '-5',
        '0',
        '9.9',
        '10',
        '24.9',
        '25',
        ' 35.5 ',
        '110',
        '110.1',
        '150',
        'nan',
        'inf',
        '-inf',
    ]
    df = pl.DataFrame({'age': edge_ages})
    expr_bins = df.select(age_bin_expr('age'))['age_bin'].to_list()
    scalar_bins = [_bin_age_scalar(v) for v in edge_ages]
    assert expr_bins == scalar_bins

    tx, articles, customers = _mini_frames()
    cutoff = date(2020, 9, 10)
    cfg = RetrievalConfig(
        history_limit=4,
        variant_limit=4,
        cooc_limit=4,
        latent_dim=2,
        latent_limit=4,
        content_limit=4,
        segment_pop_limit=4,
        global_pop_limit=4,
    )
    ret = MultiCandidateRetriever.fit_frames(tx, articles, customers, cutoff=cutoff, config=cfg)
    ctx = V2FeatureContext.from_frames(tx, articles, customers, cutoff=cutoff)

    at_cutoff_dt = datetime(2020, 9, 10, 0, 0, 0, tzinfo=timezone.utc)
    post_cutoff_dt = datetime(2020, 9, 11, 12, 0, 0, tzinfo=timezone.utc)
    future_events = [
        {'article_id': '0000000000', 'kind': 'purchase', 'event_time': at_cutoff_dt},
        {'article_id': '0000000004', 'kind': 'click', 'event_time': post_cutoff_dt},
        {'article_id': '0000000003', 'kind': 'view', 'event_time': '2020-09-10T01:00:00+00:00'},
    ]
    cands = ret.retrieve_online('u_cold', live_events=future_events)
    assert cands.filter(pl.col('article_id') == '0000000000')['rank_history_decay'].to_list() == [
        cfg.missing_rank_sentinel
    ]
    assert cands.filter(pl.col('article_id') == '0000000000')['score_history_decay'].to_list() == [0.0]

    X, is_cold = ctx.transform_online(cands, customer_id='u_cold', live_events=future_events)
    assert is_cold is True
    assert np.all(np.isfinite(X))


def test_recommend_stream_no_live_purchase_double_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv('HMREC_SOURCE_COMMIT', 'b' * 40)
    articles_rows = []
    for i in range(1, 21):
        articles_rows.append({
            'article_id': f'{i:010d}',
            'product_code': f'{2000 + (i // 2):07d}',
            'prod_name': f'Garment {i}',
            'product_type_name': 'Trousers' if i % 2 else 'Sweater',
            'product_group_name': 'Garment Lower body' if i % 2 else 'Garment Upper body',
            'colour_group_name': 'Black' if i % 2 else 'White',
            'graphical_appearance_name': 'Solid',
            'index_group_name': 'Menswear' if i <= 10 else 'Ladieswear',
            'department_no': '101',
            'garment_group_name': 'Jersey Fancy',
            'detail_desc': f'Minimal piece {i}',
        })
    articles_df = pl.DataFrame(articles_rows)
    customers_df = pl.DataFrame({
        'customer_id': ['u0', 'u1', 'u2'],
        'age': ['28', '36', None],
        'club_member_status': ['ACTIVE'] * 3,
        'fashion_news_frequency': ['Regularly', 'NONE', 'NONE'],
        'FN': ['1.0', None, None],
        'Active': ['1.0', '1.0', None],
    })
    tx_rows = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, 'u0', '0000000001', 0.03, 2))
        tx_rows.append((d, 'u1', '0000000003', 0.04, 1))
    for i in range(1, 21):
        tx_rows.append(('2020-09-14', 'u0', f'{i:010d}', 0.04, 2))
    tx_df = pl.DataFrame(
        tx_rows,
        schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
        orient='row',
    ).with_columns(
        pl.col('t_dat').str.to_date(),
        pl.col('price').cast(pl.Float64),
        pl.col('sales_channel_id').cast(pl.Int8),
    )

    ds_root = tmp_path / 'ds'
    ds_root.mkdir()
    partitions = [
        write_partition(tx_df.to_arrow(), ds_root, 'transactions/part.parquet'),
        write_partition(articles_df.to_arrow(), ds_root, 'articles/part.parquet'),
        write_partition(customers_df.to_arrow(), ds_root, 'customers/part.parquet'),
    ]
    ds_manifest = DatasetManifest(
        dataset_id='unit-adv',
        source_sha256='c' * 64,
        counts={'transactions': tx_df.height, 'articles': articles_df.height, 'customers': customers_df.height},
        min_date=date(2020, 7, 25),
        max_date=date(2020, 9, 14),
        partitions=partitions,
    )
    atomic_json(ds_root / 'manifest.json', ds_manifest.model_dump(mode='json'))
    ds = DatasetManifest.model_validate_json((ds_root / 'manifest.json').read_text())
    ds._root = ds_root.resolve()

    cutoff = date(2020, 9, 15)
    r_cfg = RetrievalConfig(
        history_limit=8, variant_limit=6, cooc_limit=6, latent_dim=2,
        latent_limit=6, content_limit=6, segment_pop_limit=8, global_pop_limit=8,
    )
    rk_cfg = RankerConfig(
        weeks=4, val_weeks=1, negatives_per_group=6, hard_negatives_per_group=0,
        num_boost_round=4, early_stopping_rounds=2, num_leaves=4, min_data_in_leaf=1, num_threads=1,
    )
    trained = train_sliding_ranker(
        ds, cutoff=cutoff, config=rk_cfg, retrieval_config=r_cfg, work_dir=tmp_path / 'ranker_work'
    )
    rel_dir = tmp_path / 'releases'
    manifest = build_v2_release(
        ds, cutoff, rel_dir, retrieval_config=r_cfg, ranker_config=rk_cfg, trained_ranker=trained
    )
    state = load_state(manifest._root)

    # Spy transform_online and fold_in_user to verify no double counting of live purchases in history + live_events
    captured_scores: list[float] = []
    captured_weights: list[list[float]] = []
    orig_transform = state._feat_ctx.transform_online
    orig_fold_in = state._latent_index.fold_in_user

    def spy_transform(candidates_df, **kwargs):
        row = candidates_df.filter(pl.col('article_id') == '0000000018')
        if not row.is_empty():
            captured_scores.append(float(row['score_history_decay'][0]))
        return orig_transform(candidates_df, **kwargs)

    def spy_fold_in(article_indices, weights):
        captured_weights.append([float(x) for x in weights])
        return orig_fold_in(article_indices, weights)

    monkeypatch.setattr(state._feat_ctx, 'transform_online', spy_transform)
    monkeypatch.setattr(state._latent_index, 'fold_in_user', spy_fold_in)

    ev_time = datetime(2020, 9, 14, 12, 0, tzinfo=timezone.utc)
    state.recommend_stream(
        RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
        cutoff=cutoff,
        history=('0000000018',),
        live_events=[{'article_id': '0000000018', 'kind': 'purchase', 'event_time': ev_time}],
    )
    assert captured_scores == [1.0]
    assert captured_weights[-1] == [1.0]

    # tuple live_events + _event_utc_date branches + _build_variant_matrix_from_catalog empty/no-variant
    assert _event_utc_date(None) is None
    assert _event_utc_date(date(2020, 9, 14)) == date(2020, 9, 14)
    assert _event_utc_date('2020-09-14T08:00:00+00:00') == date(2020, 9, 14)
    assert _event_utc_date(12345) is None
    assert _build_variant_matrix_from_catalog([], np.empty(0, dtype=np.float32), 10).shape == (0, 0)
    assert _build_variant_matrix_from_catalog(['p1', 'p2'], np.ones(2, dtype=np.float32), 10).nnz == 0

    tuple_res = state.recommend_stream(
        RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
        cutoff=cutoff,
        history=(),
        live_events=[('0000000019', 'click')],
    )
    assert tuple_res.fallback is False
    assert '0000000019' in [it.article_id for it in tuple_res.items]

    # _select_reason fallback paths
    sentinel = state._retrieval_config.missing_rank_sentinel
    assert TwoStageState._select_reason(
        0, [sentinel] * 7, sentinel=sentinel, purchased_nodes={0}, direct_live_weights={}, has_real_segment=False
    ) == 'recent_purchase'
    assert TwoStageState._select_reason(
        0, [sentinel] * 7, sentinel=sentinel, purchased_nodes=set(), direct_live_weights={0: 0.25}, has_real_segment=False
    ) == 'content_similar'
    assert TwoStageState._select_reason(
        0, [sentinel, sentinel, sentinel, sentinel, sentinel, 1, sentinel],
        sentinel=sentinel, purchased_nodes=set(), direct_live_weights={}, has_real_segment=False,
    ) == 'popular_7d'


def _build_state_from_frames(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    articles_df: pl.DataFrame,
    customers_df: pl.DataFrame,
    tx_df: pl.DataFrame,
    cutoff: date,
    r_cfg: RetrievalConfig | None = None,
) -> tuple[TwoStageState, date]:
    monkeypatch.setenv('HMREC_SOURCE_COMMIT', 'b' * 40)
    ds_root = tmp_path / 'ds'
    ds_root.mkdir(parents=True, exist_ok=True)
    partitions = [
        write_partition(tx_df.to_arrow(), ds_root, 'transactions/part.parquet'),
        write_partition(articles_df.to_arrow(), ds_root, 'articles/part.parquet'),
        write_partition(customers_df.to_arrow(), ds_root, 'customers/part.parquet'),
    ]
    ds_manifest = DatasetManifest(
        dataset_id='unit-adv-r3',
        source_sha256='c' * 64,
        counts={'transactions': tx_df.height, 'articles': articles_df.height, 'customers': customers_df.height},
        min_date=tx_df['t_dat'].min(),
        max_date=tx_df['t_dat'].max(),
        partitions=partitions,
    )
    atomic_json(ds_root / 'manifest.json', ds_manifest.model_dump(mode='json'))
    ds = DatasetManifest.model_validate_json((ds_root / 'manifest.json').read_text())
    ds._root = ds_root.resolve()

    if r_cfg is None:
        r_cfg = RetrievalConfig(
            history_limit=8,
            variant_limit=6,
            cooc_limit=6,
            latent_dim=2,
            latent_limit=6,
            content_limit=6,
            segment_pop_limit=8,
            global_pop_limit=8,
        )
    rk_cfg = RankerConfig(
        weeks=4,
        val_weeks=1,
        negatives_per_group=6,
        hard_negatives_per_group=0,
        num_boost_round=4,
        early_stopping_rounds=2,
        num_leaves=4,
        min_data_in_leaf=1,
        num_threads=1,
    )
    trained = train_sliding_ranker(
        ds, cutoff=cutoff, config=rk_cfg, retrieval_config=r_cfg, work_dir=tmp_path / 'ranker_work'
    )
    rel_dir = tmp_path / 'releases'
    manifest = build_v2_release(
        ds, cutoff, rel_dir, retrieval_config=r_cfg, ranker_config=rk_cfg, trained_ranker=trained
    )
    return load_state(manifest._root), cutoff


def test_recommend_stream_weighted_live_events_propagate_to_stage2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    articles_df = pl.DataFrame([
        {
            'article_id': f'{i:010d}',
            'product_code': f'{2000 + (i // 2):07d}',
            'prod_name': f'Garment {i}',
            'product_type_name': 'Trousers' if i % 2 else 'Sweater',
            'product_group_name': 'Garment Lower body' if i % 2 else 'Garment Upper body',
            'colour_group_name': 'Black' if i % 2 else 'White',
            'graphical_appearance_name': 'Solid',
            'index_group_name': 'Menswear' if i <= 10 else 'Ladieswear',
            'department_no': '101',
            'garment_group_name': 'Jersey Fancy',
            'detail_desc': f'Minimal piece {i}',
        }
        for i in range(1, 21)
    ])
    customers_df = pl.DataFrame({
        'customer_id': ['u0', 'u1', 'u2'],
        'age': ['28', '36', None],
        'club_member_status': ['ACTIVE'] * 3,
        'fashion_news_frequency': ['Regularly', 'NONE', 'NONE'],
        'FN': ['1.0', None, None],
        'Active': ['1.0', '1.0', None],
    })
    tx_rows = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, 'u0', '0000000001', 0.03, 2))
        tx_rows.append((d, 'u1', '0000000003', 0.04, 1))
    for i in range(1, 21):
        tx_rows.append(('2020-09-14', 'u0', f'{i:010d}', 0.04, 2))
    tx_df = pl.DataFrame(
        tx_rows,
        schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
        orient='row',
    ).with_columns(
        pl.col('t_dat').str.to_date(),
        pl.col('price').cast(pl.Float64),
        pl.col('sales_channel_id').cast(pl.Int8),
    )

    state, cutoff = _build_state_from_frames(
        tmp_path,
        monkeypatch,
        articles_df=articles_df,
        customers_df=customers_df,
        tx_df=tx_df,
        cutoff=date(2020, 9, 15),
    )

    aid = '0000000018'
    pds_idx = V2_FEATURE_NAMES.index('pair_decay_score')
    captured_pds: list[float] = []
    orig_transform = state._feat_ctx.transform_online

    def spy_transform(candidates_df, **kwargs):
        X, is_cold = orig_transform(candidates_df, **kwargs)
        aids = candidates_df['article_id'].to_list()
        if aid in aids:
            captured_pds.append(float(X[aids.index(aid), pds_idx]))
        return X, is_cold

    monkeypatch.setattr(state._feat_ctx, 'transform_online', spy_transform)

    # GAP-R3-1: weight=1.0 -> 0.55; weight=5.0 -> 2.75; Mapping {aid: 0.8} -> 0.8
    state.recommend_stream(
        RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
        cutoff=cutoff,
        history=(),
        live_events=[{'article_id': aid, 'kind': 'click', 'weight': 1.0}],
    )
    state.recommend_stream(
        RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
        cutoff=cutoff,
        history=(),
        live_events=[{'article_id': aid, 'kind': 'click', 'weight': 5.0}],
    )
    state.recommend_stream(
        RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
        cutoff=cutoff,
        history=(),
        live_events={aid: 0.8},
    )
    assert len(captured_pds) == 3
    assert captured_pds[0] == pytest.approx(0.55, rel=1e-5)
    assert captured_pds[1] == pytest.approx(2.75, rel=1e-5)
    assert captured_pds[2] == pytest.approx(0.8, rel=1e-5)

    # Direct transform_online 3-tuple and invalid/None multiplier checks
    cands = pl.DataFrame({
        'customer_id': ['u_fresh'],
        'article_id': [aid],
        **{c: pl.Series(c, [0.0], dtype=pl.Float32) for c in (
            'score_history_decay', 'score_variant', 'score_cooc', 'score_latent',
            'score_content', 'score_seg_pop', 'score_pop7d',
        )},
        **{c: pl.Series(c, [9999], dtype=pl.Int16) for c in (
            'rank_history_decay', 'rank_variant', 'rank_cooc', 'rank_latent',
            'rank_content', 'rank_seg_pop', 'rank_pop7d',
        )},
    })
    x_5, cold_5 = orig_transform(cands, customer_id='u_fresh', live_events=[(aid, 'click', 5.0)])
    x_none, cold_none = orig_transform(cands, customer_id='u_fresh', live_events=[(aid, 'click', None)])  # type: ignore[list-item]
    x_bad, cold_bad = orig_transform(
        cands,
        customer_id='u_fresh',
        live_events=[(aid, 'click', float('nan')), (aid, 'click', float('inf')), (aid, 'click', -2.0)],
    )
    assert cold_5 is False and x_5[0, pds_idx] == pytest.approx(2.75, rel=1e-5)
    assert cold_none is False and x_none[0, pds_idx] == pytest.approx(0.55, rel=1e-5)
    assert cold_bad is True and x_bad[0, pds_idx] == pytest.approx(0.0)


def test_extreme_live_weights_zero_warnings_and_finite_outputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tx, articles, customers = _mini_frames()
    cutoff = date(2020, 9, 10)
    cfg = RetrievalConfig(
        history_limit=4,
        variant_limit=4,
        cooc_limit=4,
        latent_dim=2,
        latent_limit=4,
        content_limit=4,
        segment_pop_limit=4,
        global_pop_limit=4,
    )
    ret = MultiCandidateRetriever.fit_frames(tx, articles, customers, cutoff=cutoff, config=cfg)
    ctx = V2FeatureContext.from_frames(tx, articles, customers, cutoff=cutoff)
    lat = ret.latent_index
    cands = ret.retrieve_online('u0')

    # GAP-R3-2: fold_in_user, query_content, transform_online across extreme finite weights
    for w_case in ([1e38], [1e25, 1e25], [1e300], [1e-35]):
        idx = [0] if len(w_case) == 1 else [0, 1]
        evs = (
            [('0000000000', 'purchase', w_case[0])]
            if len(w_case) == 1
            else [('0000000000', 'purchase', w_case[0]), ('0000000001', 'purchase', w_case[1])]
        )
        with warnings.catch_warnings():
            warnings.simplefilter('error', RuntimeWarning)
            u = lat.fold_in_user(idx, w_case)
            c_idx, c_sc = lat.query_content(idx, w_case, top_k=5)
            X, is_cold = ctx.transform_online(cands, customer_id='u0', live_events=evs)
            X_same, _ = ctx.transform_online(
                cands,
                customer_id='u_cold',
                live_events=[
                    {'article_id': '0000000000', 'kind': 'purchase', 'weight': w_case[0]},
                    {'article_id': '0000000000', 'kind': 'purchase', 'weight': w_case[-1]},
                ],
            )
        assert np.all(np.isfinite(u))
        assert np.isclose(np.linalg.norm(u.astype(np.float64)), 1.0, atol=1e-5)
        assert c_idx.size > 0 and np.all(np.isfinite(c_sc))
        assert is_cold is False
        assert X.shape[0] == cands.height and np.all(np.isfinite(X))
        assert np.all(np.isfinite(X_same))

    # Also test double 2e38 overflow path in transform_online directly (4e38 > float32.max)
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)
        X_4e38, _ = ctx.transform_online(
            cands,
            customer_id='u0',
            live_events=[
                {'article_id': '0000000000', 'kind': 'purchase', 'weight': 2e38},
                {'article_id': '0000000000', 'kind': 'purchase', 'weight': 2e38},
            ],
        )
    assert np.all(np.isfinite(X_4e38))

    # End-to-end recommend_stream with float32-representable extreme weights
    articles_20 = pl.DataFrame([
        {
            'article_id': f'{i:010d}',
            'product_code': f'{2000 + (i // 2):07d}',
            'prod_name': f'Garment {i}',
            'product_type_name': 'Trousers' if i % 2 else 'Sweater',
            'product_group_name': 'Garment Lower body' if i % 2 else 'Garment Upper body',
            'colour_group_name': 'Black' if i % 2 else 'White',
            'graphical_appearance_name': 'Solid',
            'index_group_name': 'Menswear' if i <= 10 else 'Ladieswear',
            'department_no': '101',
            'garment_group_name': 'Jersey Fancy',
            'detail_desc': f'Minimal piece {i}',
        }
        for i in range(1, 21)
    ])
    customers_3 = pl.DataFrame({
        'customer_id': ['u0', 'u1', 'u2'],
        'age': ['28', '36', None],
        'club_member_status': ['ACTIVE'] * 3,
        'fashion_news_frequency': ['Regularly', 'NONE', 'NONE'],
        'FN': ['1.0', None, None],
        'Active': ['1.0', '1.0', None],
    })
    tx_rows = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, 'u0', '0000000001', 0.03, 2))
        tx_rows.append((d, 'u1', '0000000003', 0.04, 1))
    for i in range(1, 21):
        tx_rows.append(('2020-09-14', 'u0', f'{i:010d}', 0.04, 2))
    tx_20 = pl.DataFrame(
        tx_rows,
        schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
        orient='row',
    ).with_columns(
        pl.col('t_dat').str.to_date(),
        pl.col('price').cast(pl.Float64),
        pl.col('sales_channel_id').cast(pl.Int8),
    )
    state, st_cutoff = _build_state_from_frames(
        tmp_path / 'stream_ext',
        monkeypatch,
        articles_df=articles_20,
        customers_df=customers_3,
        tx_df=tx_20,
        cutoff=date(2020, 9, 15),
    )
    for w_stream in ([1e38], [1e25, 1e25], [1e-35]):
        live_ev = (
            [{'article_id': '0000000001', 'kind': 'purchase', 'weight': w_stream[0]}]
            if len(w_stream) == 1
            else [
                {'article_id': '0000000001', 'kind': 'purchase', 'weight': w_stream[0]},
                {'article_id': '0000000002', 'kind': 'purchase', 'weight': w_stream[1]},
            ]
        )
        with warnings.catch_warnings():
            warnings.simplefilter('error', RuntimeWarning)
            res = state.recommend_stream(
                RecommendationRequest(customer_id='u_fresh', k=6, mode='balanced'),
                cutoff=st_cutoff,
                live_events=live_ev,
            )
        assert res.fallback is False
        assert len(res.items) == 6


def test_discovery_preserves_multiple_empty_product_codes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 4 None product_code + 4 '' product_code + 2x2 non-empty product_codes ('pc_A', 'pc_B') = 12 articles
    pcodes: list[str | None] = [None] * 4 + [''] * 4 + ['pc_A', 'pc_A', 'pc_B', 'pc_B']
    articles_df = pl.DataFrame([
        {
            'article_id': f'{i:010d}',
            'product_code': pcodes[i],
            'prod_name': f'EmptyPcode Piece {i}',
            'product_type_name': 'Trousers' if i % 2 else 'Sweater',
            'product_group_name': 'Garment Lower body' if i % 2 else 'Garment Upper body',
            'colour_group_name': 'Black' if i % 2 else 'White',
            'graphical_appearance_name': 'Solid',
            'index_group_name': 'Ladieswear' if i < 8 else 'Menswear',
            'department_no': '101',
            'garment_group_name': 'Jersey Fancy',
            'detail_desc': f'Piece {i}',
        }
        for i in range(12)
    ])
    customers_df = pl.DataFrame({
        'customer_id': ['u0', 'u1', 'u_hist'],
        'age': ['26', '34', '30'],
        'club_member_status': ['ACTIVE'] * 3,
        'fashion_news_frequency': ['Regularly', 'NONE', 'NONE'],
        'FN': ['1.0', None, None],
        'Active': ['1.0', '1.0', '1.0'],
    })
    tx_rows = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, 'u0', '0000000008', 0.03, 2))
        tx_rows.append((d, 'u1', '0000000010', 0.04, 1))
    # u_hist bought 1 empty-pcode item (0000000000) and 1 pc_A item (0000000008)
    tx_rows.append(('2020-09-12', 'u_hist', '0000000000', 0.04, 2))
    tx_rows.append(('2020-09-12', 'u_hist', '0000000008', 0.04, 2))
    for i in range(12):
        tx_rows.append(('2020-09-14', 'u0', f'{i:010d}', 0.04, 2))
    tx_df = pl.DataFrame(
        tx_rows,
        schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
        orient='row',
    ).with_columns(
        pl.col('t_dat').str.to_date(),
        pl.col('price').cast(pl.Float64),
        pl.col('sales_channel_id').cast(pl.Int8),
    )

    # Use small global_pop_limit=4 to exercise BOTH initial discovery filter and top-up path
    r_cfg = RetrievalConfig(
        history_limit=4,
        variant_limit=4,
        cooc_limit=4,
        latent_dim=2,
        latent_limit=4,
        content_limit=4,
        segment_pop_limit=4,
        global_pop_limit=4,
    )
    state, _ = _build_state_from_frames(
        tmp_path,
        monkeypatch,
        articles_df=articles_df,
        customers_df=customers_df,
        tx_df=tx_df,
        cutoff=date(2020, 9, 15),
        r_cfg=r_cfg,
    )

    empty_aids = {f'{i:010d}' for i in range(8)}
    pc_a_aids = {'0000000008', '0000000009'}
    pc_b_aids = {'0000000010', '0000000011'}

    cold_res = state.recommend(
        RecommendationRequest(
            customer_id='cold_empty_pc',
            k=10,
            mode='discovery',
            preferences=ColdStartPreferences(index_group_name='Ladieswear'),
        )
    )
    cold_ids = [it.article_id for it in cold_res.items]
    assert len(cold_ids) == 10
    assert empty_aids.issubset(cold_ids)
    assert len(pc_a_aids & set(cold_ids)) == 1
    assert len(pc_b_aids & set(cold_ids)) == 1
    # Must preserve >=4 segment-matched empty-pcode articles in primary selection (kills M1_empty_pcode_collapsed)
    seg_empty_reasons = [
        it for it in cold_res.items if it.article_id in empty_aids and it.reason == 'popular_for_segment'
    ]
    assert len(seg_empty_reasons) >= 4

    hist_res = state.recommend(RecommendationRequest(customer_id='u_hist', k=9, mode='discovery'))
    hist_ids = [it.article_id for it in hist_res.items]
    assert len(hist_ids) == 9
    assert {'0000000000', '0000000008'}.isdisjoint(hist_ids)
    assert (empty_aids - {'0000000000'}).issubset(hist_ids)
    assert len(pc_a_aids & set(hist_ids)) == 1
    assert len(pc_b_aids & set(hist_ids)) == 1
