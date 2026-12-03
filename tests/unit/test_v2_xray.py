"""Unit tests for optional live X-Ray recommendation tracing (`include_trace`)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from pathlib import Path
import shutil
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import polars as pl
import pytest

from hm_recommender.api.app import create_app
from hm_recommender.api.recommend_v2 import load_v2_state
from hm_recommender.api.schemas import RecommendationRequest
from hm_recommender.contracts import DatasetManifest
from hm_recommender.data.ingest import write_partition
from hm_recommender.data.io import atomic_json
from hm_recommender.releases.registry import ReleaseRegistry
from hm_recommender.v2.package import build_v2_release
from hm_recommender.v2.ranker import RankerConfig
from hm_recommender.v2.retrieval import RetrievalConfig


def _build_xray_release(tmp_path: Path) -> tuple[Path, str]:
    ds_root = tmp_path / 'ds'
    ds_root.mkdir(parents=True, exist_ok=True)

    articles_rows = []
    for idx in range(1, 25):
        pc_idx = (idx - 1) // 2
        ig = 'Menswear' if idx <= 12 else 'Ladieswear'
        ptype = 'Trousers' if idx % 2 else 'Sweater'
        pgroup = 'Garment Lower body' if idx % 2 else 'Garment Upper body'
        colour = 'Black' if idx % 2 == 0 else 'White'
        articles_rows.append(
            {
                'article_id': f'{idx:010d}',
                'product_code': f'{1000 + pc_idx:07d}',
                'prod_name': f'Atelier Piece {idx:02d}',
                'product_type_name': ptype,
                'product_group_name': pgroup,
                'colour_group_name': colour,
                'graphical_appearance_name': 'Solid',
                'index_group_name': ig,
                'department_no': '101' if ig == 'Menswear' else '202',
                'garment_group_name': 'Jersey Fancy',
                'detail_desc': f'Tailored {ig.lower()} {colour.lower()} piece {idx:02d}',
            }
        )
    articles_df = pl.DataFrame(articles_rows)
    customers_df = pl.DataFrame(
        {
            'customer_id': ['cust_0000', 'cust_0001', 'cust_0002'],
            'age': ['28', '36', '48'],
            'club_member_status': ['ACTIVE'] * 3,
            'fashion_news_frequency': ['Regularly', 'Monthly', 'NONE'],
            'FN': ['1.0', None, None],
            'Active': ['1.0', '1.0', None],
        }
    )

    tx_rows: list[tuple[str, str, str, float, int]] = []
    base = date(2020, 7, 25)
    for w in range(7):
        d1 = (base + timedelta(days=7 * w)).isoformat()
        d2 = (base + timedelta(days=7 * w + 2)).isoformat()
        tx_rows.extend(
            [
                (d1, 'cust_0000', '0000000001', 0.03, 2),
                (d2, 'cust_0000', '0000000003', 0.03, 2),
                (d1, 'cust_0000', '0000000013', 0.04, 1),
                (d1, 'cust_0001', '0000000005', 0.05, 2),
                (d2, 'cust_0001', '0000000006', 0.05, 2),
                (d1, 'cust_0002', '0000000015', 0.04, 1),
            ]
        )
    tx_rows.extend([
        ('2020-09-15', 'cust_0001', '0000000007', 0.04, 2),
        ('2020-09-15', 'cust_0002', '0000000009', 0.04, 2),
        ('2020-09-15', 'cust_0002', '0000000010', 0.04, 2),
    ])
    tx_df = (
        pl.DataFrame(
            tx_rows,
            schema=['t_dat', 'customer_id', 'article_id', 'price', 'sales_channel_id'],
            orient='row',
        )
        .with_columns(
            pl.col('t_dat').str.to_date(),
            pl.col('price').cast(pl.Float64),
            pl.col('sales_channel_id').cast(pl.Int8),
        )
    )

    parts = [
        write_partition(tx_df.to_arrow(), ds_root, 'transactions/part.parquet'),
        write_partition(articles_df.to_arrow(), ds_root, 'articles/part.parquet'),
        write_partition(customers_df.to_arrow(), ds_root, 'customers/part.parquet'),
    ]
    manifest = DatasetManifest(
        dataset_id='synthetic-xray',
        source_sha256='a' * 64,
        min_date=date(2020, 7, 25),
        max_date=date(2020, 9, 15),
        counts={'transactions': tx_df.height, 'articles': articles_df.height, 'customers': customers_df.height},
        partitions=parts,
    )
    manifest._root = ds_root
    atomic_json(ds_root / 'manifest.json', manifest.model_dump(mode='json'))

    r_cfg = RetrievalConfig(
        history_limit=12,
        variant_limit=12,
        cooc_limit=12,
        latent_dim=4,
        latent_limit=12,
        content_max_vocab=64,
        content_limit=12,
        segment_pop_limit=12,
        global_pop_limit=12,
    )
    rk_cfg = RankerConfig(
        weeks=4,
        val_weeks=1,
        negatives_per_group=4,
        hard_negatives_per_group=0,
        num_boost_round=8,
        early_stopping_rounds=4,
        num_leaves=7,
        min_data_in_leaf=1,
        learning_rate=0.1,
    )
    pkg_dir = tmp_path / 'v2_pkg'
    res = build_v2_release(
        manifest,
        date(2020, 9, 16),
        pkg_dir,
        retrieval_config=r_cfg,
        ranker_config=rk_cfg,
        commit='1' * 40,
    )
    return pkg_dir, res.release_id


def test_xray_trace_omitted_by_default_and_populated_on_request(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HMREC_IMAGE_CACHE', str(tmp_path / 'img_cache'))
    pkg_dir, rel_id = _build_xray_release(tmp_path)
    state = load_v2_state(pkg_dir)

    # Direct TwoStageState contract
    res_default = state.recommend(RecommendationRequest(customer_id='cust_0000', k=6))
    assert res_default.trace is None
    assert 'trace' not in res_default.model_dump(mode='json', exclude_none=True)

    res_traced = state.recommend(RecommendationRequest(customer_id='cust_0000', k=6, include_trace=True))
    assert res_traced.trace is not None
    tr = res_traced.trace
    assert set(tr.keys()) == {'timings_ms', 'pipeline', 'stage1_generators', 'stage2_ranker'}
    assert tr['timings_ms']['total_ms'] >= 0.0
    assert tr['timings_ms']['stage1_ms'] >= 0.0
    assert tr['timings_ms']['stage2_ms'] >= 0.0
    assert tr['pipeline']['catalog_size'] == len(state.catalog)
    assert tr['pipeline']['catalog_size'] >= 7
    assert tr['pipeline']['returned_k'] == len(res_traced.items)
    assert tr['pipeline']['base_history_count'] >= 2
    assert tr['pipeline']['live_events_count'] == 0
    assert len(tr['stage1_generators']) == 7
    assert tr['stage2_ranker']['n_trees'] >= 1
    assert tr['stage2_ranker']['n_features'] >= 50

    top_items = tr['stage2_ranker']['top_items']
    assert len(top_items) == len(res_traced.items)
    for item_obj, trace_item in zip(res_traced.items, top_items):
        assert trace_item['article_id'] == item_obj.article_id
        assert trace_item['rank'] == item_obj.rank
        assert trace_item['reason'] == item_obj.reason
        assert math.isfinite(trace_item['score'])
        assert isinstance(trace_item['generators'], list) and len(trace_item['generators']) >= 1

    # Live session event updates live_events_count and attaches 'live_session' vote
    live_res = state.recommend_stream(
        RecommendationRequest(customer_id='cust_0000', k=6, include_trace=True),
        cutoff=date(2020, 9, 16),
        live_events=[{'article_id': '0000000010', 'kind': 'purchase', 'event_time': '2020-09-15T12:00:00+00:00'}],
    )
    assert live_res.trace is not None
    assert live_res.trace['pipeline']['live_events_count'] == 1
    assert any(
        it['article_id'] == '0000000010' and 'live_session' in it['generators']
        for it in live_res.trace['stage2_ranker']['top_items']
    )

    # Empty filter result with include_trace=True returns valid empty trace
    empty_res = state.recommend(
        RecommendationRequest(
            customer_id='cust_0000',
            k=6,
            filters={'colour_group_name': 'NonExistentHue'},
            include_trace=True,
        )
    )
    assert empty_res.items == []
    assert empty_res.trace is not None
    assert empty_res.trace['pipeline']['returned_k'] == 0

    # FastAPI HTTP /recommend & /streams/{id}/recommend exclude_none contract
    sid = str(uuid4())
    now_utc = datetime.now(timezone.utc)

    class _FakeConn:
        autocommit = False
        closed = False

        def close(self):
            self.closed = True

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql: str, params=()):
            q = ' '.join(sql.split()).lower()
            if 'from event_streams' in q:
                return SimpleNamespace(
                    fetchone=lambda: (
                        rel_id,
                        date(2020, 9, 16),
                        1,
                        now_utc,
                        now_utc,
                        ['0000000001'],
                        ['0000000001'],
                        'simulation',
                    )
                )
            if 'from operational_profiles' in q:
                return SimpleNamespace(fetchone=lambda: (['0000000001'],))
            if 'from interaction_events' in q:
                return SimpleNamespace(
                    fetchall=lambda: [('0000000009', 'click', datetime(2020, 9, 15, 10, 0, tzinfo=timezone.utc))]
                )
            return SimpleNamespace(fetchall=lambda: [], fetchone=lambda: None)

    registry = SimpleNamespace(
        open=lambda: None,
        close=lambda: None,
        snapshot=lambda: state,
        store=SimpleNamespace(connection=lambda: _FakeConn()),
    )
    api_app = create_app(registry, admin_token='tok-xray', input_root=str(tmp_path))

    with TestClient(api_app) as client:
        r_no_trace = client.post('/recommend', json={'customer_id': 'cust_0000', 'k': 4})
        assert r_no_trace.status_code == 200
        assert 'trace' not in r_no_trace.json()

        r_with_trace = client.post('/recommend', json={'customer_id': 'cust_0000', 'k': 4, 'include_trace': True})
        assert r_with_trace.status_code == 200
        assert 'trace' in r_with_trace.json()
        assert len(r_with_trace.json()['trace']['stage2_ranker']['top_items']) == 4

        s_no_trace = client.post(f'/streams/{sid}/recommend', json={'customer_id': 'cust_0000', 'k': 4})
        assert s_no_trace.status_code == 200
        assert 'trace' not in s_no_trace.json()

        s_with_trace = client.post(
            f'/streams/{sid}/recommend',
            json={'customer_id': 'cust_0000', 'k': 4, 'include_trace': True},
        )
        assert s_with_trace.status_code == 200
        assert s_with_trace.json()['trace']['pipeline']['live_events_count'] == 1
