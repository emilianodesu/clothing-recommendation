"""Tier 5 white-box adversarial & mutant-killing E2E tests.

IMPORTANT: Zero top-level ``import hm_recommender.v2...`` or
``import hm_recommender.api.recommend_v2`` statements are allowed here.
"""

from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
import importlib
import json
import os
from pathlib import Path
import shutil
import threading
import time as time_mod
from typing import Any
from unittest.mock import patch
from uuid import uuid4
import warnings
import zipfile

from fastapi.testclient import TestClient
import httpx
import numpy as np
import polars as pl
import pytest
import scipy.sparse as sp

from hm_recommender.api import auth
from hm_recommender.api.app import create_app
from hm_recommender.api.schemas import RecommendationRequest
from hm_recommender.contracts import DatasetManifest
from hm_recommender.data.ingest import write_partition
from hm_recommender.data.io import atomic_json, sha256
from hm_recommender.releases.transfer import export_release, import_release
from hm_recommender.ui.images import PLACEHOLDER, ImageCache
from tests.e2e.harness import (
    REPO_ROOT,
    FakeEventRegistry,
    InMemoryApiAdapter,
    build_synthetic_image_zip,
    resolve_artifacts_dir,
    ui_apptest_session,
    visible_text,
)


def _prepare_and_activate(
    fake_registry: FakeEventRegistry,
    release_dir: Path,
    tmp_path: Path,
    *,
    admin_token: str = "local-test-token",
    enable_events: bool = False,
    tag: str = "rel",
) -> tuple[TestClient, str, str | None]:
    stream_id = fake_registry.enable_in_memory_events() if enable_events else None
    input_root = tmp_path / f"input_{tag}_{uuid4().hex[:8]}"
    input_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(release_dir, input_root / tag)
    app = create_app(fake_registry, admin_token=admin_token, input_root=str(input_root))
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {admin_token}"}
    prep = client.post("/admin/releases/prepare", headers=headers, json={"directory": tag})
    assert prep.status_code == 200, prep.text
    rid = prep.json()["release_id"]
    act = client.post("/admin/releases/activate", headers=headers, json={"release_id": rid})
    assert act.status_code == 200, act.text
    return client, rid, stream_id


def _resign_v2_manifest(release_dir: Path, mutate_fn: Any) -> str:
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    expected_files = dict(v2_pkg.EXPECTED_FILENAMES)
    manifest_data = json.loads((release_dir / "manifest.json").read_text(encoding="utf-8"))
    mutate_fn(release_dir, manifest_data)
    for key, fname in expected_files.items():
        fpath = release_dir / fname
        manifest_data["files"][key]["sha256"] = sha256(fpath)
        manifest_data["files"][key]["size_bytes"] = fpath.stat().st_size
        if fname.endswith(".parquet"):
            manifest_data["files"][key]["rows"] = pl.read_parquet(fpath).height
    new_rid = v2_pkg.v2_release_identity(manifest_data)
    manifest_data["release_id"] = new_rid
    atomic_json(release_dir / "manifest.json", manifest_data)
    return new_rid


def _build_16pcode_80art_v2_release(
    tmp_path: Path,
    *,
    global_pop_limit: int = 15,
    segment_pop_limit: int = 15,
) -> tuple[Path, str, dict[str, str], date]:
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    v2_ret = importlib.import_module("hm_recommender.v2.retrieval")
    v2_rank = importlib.import_module("hm_recommender.v2.ranker")

    # 16 product_codes x 5 colorways = 80 articles
    articles_rows: list[dict[str, str]] = []
    pcode_by_aid: dict[str, str] = {}
    for p_idx in range(16):
        for c_idx in range(5):
            idx = p_idx * 5 + c_idx
            aid = f"{idx:010d}"
            pcode = f"pc_{p_idx:04d}"
            pcode_by_aid[aid] = pcode
            colour = "Black" if c_idx == 0 else ("White" if c_idx == 1 else f"Shade{c_idx}")
            articles_rows.append({
                "article_id": aid,
                "product_code": pcode,
                "prod_name": f"Atelier Piece {p_idx:02d}",
                "product_type_name": "T-shirt" if p_idx % 2 == 0 else "Trousers",
                "product_group_name": "Garment Upper body" if p_idx % 2 == 0 else "Garment Lower body",
                "colour_group_name": colour,
                "graphical_appearance_name": "Solid",
                "index_group_name": "Ladieswear" if p_idx < 8 else "Menswear",
                "department_no": "101",
                "garment_group_name": "Jersey Fancy",
                "detail_desc": f"Tailored garment {p_idx} color {colour}",
            })
    articles_df = pl.DataFrame(articles_rows)
    customers_df = pl.DataFrame({
        "customer_id": ["u0", "u1", "u2", "u_all_black"],
        "age": ["24", "32", "44", "28"],
        "club_member_status": ["ACTIVE"] * 4,
        "fashion_news_frequency": ["Regularly", "Monthly", "NONE", "NONE"],
        "FN": ["1.0", None, None, None],
        "Active": ["1.0", "1.0", None, "1.0"],
    })

    tx_rows: list[tuple[str, str, str, float, int]] = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, "u0", "0000000000", 0.04, 2))
        tx_rows.append((d, "u1", "0000000000", 0.04, 2))
        tx_rows.append((d, "u1", "0000000005", 0.04, 2))
        tx_rows.append((d, "u2", "0000000010", 0.05, 1))
    # Top 15 items in 7d span ONLY 3 product_codes (0000000000..0000000014) with 6 buys each;
    # remaining 65 items (pc_0003..pc_0015) have 1 buy each.
    for aid_i in range(15):
        for rep in range(6):
            tx_rows.append(("2020-09-14", f"u{rep % 2}", f"{aid_i:010d}", 0.04, 2))
    for aid_i in range(15, 80):
        tx_rows.append(("2020-09-13", "u2", f"{aid_i:010d}", 0.04, 2))
    # u_all_black bought every Black item (idx % 5 == 0)
    for p_idx in range(16):
        tx_rows.append(("2020-09-12", "u_all_black", f"{p_idx * 5:010d}", 0.04, 2))

    tx_df = pl.DataFrame(
        tx_rows,
        schema=["t_dat", "customer_id", "article_id", "price", "sales_channel_id"],
        orient="row",
    ).with_columns(
        pl.col("t_dat").str.to_date(),
        pl.col("price").cast(pl.Float64),
        pl.col("sales_channel_id").cast(pl.Int8),
    )

    ds_root = tmp_path / f"ds16_{uuid4().hex[:6]}"
    ds_root.mkdir(parents=True, exist_ok=True)
    partitions = [
        write_partition(tx_df.to_arrow(), ds_root, "transactions/part.parquet"),
        write_partition(articles_df.to_arrow(), ds_root, "articles/part.parquet"),
        write_partition(customers_df.to_arrow(), ds_root, "customers/part.parquet"),
    ]
    ds_manifest = DatasetManifest(
        dataset_id="synthetic-t5-16p",
        source_sha256="d" * 64,
        counts={"transactions": tx_df.height, "articles": articles_df.height, "customers": customers_df.height},
        min_date=date(2020, 7, 25),
        max_date=date(2020, 9, 14),
        partitions=partitions,
    )
    atomic_json(ds_root / "manifest.json", ds_manifest.model_dump(mode="json"))
    ds = DatasetManifest.model_validate_json((ds_root / "manifest.json").read_text())
    ds._root = ds_root.resolve()

    cutoff = date(2020, 9, 15)
    r_cfg = v2_ret.RetrievalConfig(
        history_limit=15,
        variant_limit=10,
        cooc_limit=10,
        latent_dim=2,
        latent_limit=10,
        content_limit=10,
        segment_pop_limit=segment_pop_limit,
        global_pop_limit=global_pop_limit,
    )
    rk_cfg = v2_rank.RankerConfig(
        weeks=4,
        val_weeks=1,
        negatives_per_group=8,
        hard_negatives_per_group=0,
        num_boost_round=4,
        early_stopping_rounds=2,
        num_leaves=4,
        min_data_in_leaf=1,
        num_threads=1,
    )
    trained = v2_rank.train_sliding_ranker(
        ds,
        cutoff=cutoff,
        config=rk_cfg,
        retrieval_config=r_cfg,
        work_dir=tmp_path / f"work_{uuid4().hex[:6]}",
    )
    manifest = v2_pkg.build_v2_release(
        ds,
        cutoff,
        tmp_path / f"rel16_{uuid4().hex[:6]}",
        commit="a" * 40,
        retrieval_config=r_cfg,
        ranker_config=rk_cfg,
        trained_ranker=trained,
    )
    return Path(manifest._root), manifest.release_id, pcode_by_aid, cutoff


# ---------------------------------------------------------------------------
# Challenger 1 Specs (1-6)
# ---------------------------------------------------------------------------


@pytest.mark.tier5
def test_t5_discovery_never_underfills_when_unique_pcodes_suffice(tmp_path: Path) -> None:
    rec_v2 = importlib.import_module("hm_recommender.api.recommend_v2")
    rel15_dir, _, pcode_by_aid, _ = _build_16pcode_80art_v2_release(
        tmp_path, global_pop_limit=15, segment_pop_limit=15
    )
    state15 = rec_v2.load_state(rel15_dir)

    # (a) Cold-start user where initial 15 pop candidates span only 3 product_codes
    cold_res = state15.recommend(
        RecommendationRequest(customer_id="cold_t5_underfill", k=12, mode="discovery")
    )
    assert len(cold_res.items) == 12
    cold_pcodes = [pcode_by_aid[it.article_id] for it in cold_res.items]
    assert len(set(cold_pcodes)) == 12

    # (b) Cold-start user when global_pop_limit=5 enters top-up
    rel5_dir, _, pcode_by_aid5, _ = _build_16pcode_80art_v2_release(
        tmp_path, global_pop_limit=5, segment_pop_limit=5
    )
    state5 = rec_v2.load_state(rel5_dir)
    topup_res = state5.recommend(
        RecommendationRequest(customer_id="cold_t5_topup", k=12, mode="discovery")
    )
    assert len(topup_res.items) == 12
    assert len({pcode_by_aid5[it.article_id] for it in topup_res.items}) == 12

    # (c) Returning user u1 (purchased items in pc_0000 and pc_0001)
    u1_res = state15.recommend(RecommendationRequest(customer_id="u1", k=12, mode="discovery"))
    u1_ids = [it.article_id for it in u1_res.items]
    assert len(u1_ids) == 12
    assert {"0000000000", "0000000005"}.isdisjoint(u1_ids)
    assert len({pcode_by_aid[aid] for aid in u1_ids}) == 12

    # (d) Filtered discovery with >= 12 matching unique product_codes (16 Black articles)
    filt_res = state15.recommend(
        RecommendationRequest(
            customer_id="cold_t5_filter",
            k=12,
            mode="discovery",
            filters={"colour_group_name": "Black"},
        )
    )
    filt_ids = [it.article_id for it in filt_res.items]
    assert len(filt_ids) == 12
    assert len({pcode_by_aid[aid] for aid in filt_ids}) == 12

    # (e) Filtered discovery when ALL matching items are purchased returns items=[] & fallback=True
    empty_res = state15.recommend(
        RecommendationRequest(
            customer_id="u_all_black",
            k=12,
            mode="discovery",
            filters={"colour_group_name": "Black"},
        )
    )
    assert empty_res.items == []
    assert empty_res.fallback is True


@pytest.mark.tier5
def test_t5_live_signal_strict_rank_order_and_exact_cutoff_boundary(
    synthetic_v2_release: tuple[Path, str],
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    rec_v2 = importlib.import_module("hm_recommender.api.recommend_v2")
    v2_dir, v2_id = synthetic_v2_release
    client, _, sid = _prepare_and_activate(fake_registry, v2_dir, tmp_path, enable_events=True)
    assert sid is not None

    cutoff = date(2020, 9, 9)
    before_cutoff = datetime.combine(cutoff - timedelta(days=1), time(12), tzinfo=timezone.utc).isoformat()
    at_cutoff = datetime.combine(cutoff, time(0, 0), tzinfo=timezone.utc)

    with client:
        for aid, kind in (("0000000018", "view"), ("0000000024", "click"), ("0000000028", "purchase")):
            ev = client.post(
                "/events",
                json={
                    "event_id": str(uuid4()),
                    "stream_id": sid,
                    "release_id": v2_id,
                    "customer_id": "t5-rank-buyer",
                    "article_id": aid,
                    "kind": kind,
                    "origin": "synthetic",
                    "event_time": before_cutoff,
                },
            )
            assert ev.status_code == 201
        fake_registry.refresh_in_memory_stream(sid, cutoff)

        bal = client.post(
            f"/streams/{sid}/recommend",
            json={"customer_id": "t5-rank-buyer", "k": 12, "mode": "balanced"},
        )
        assert bal.status_code == 200
        bal_ids = [it["article_id"] for it in bal.json()["items"]]
        assert bal_ids.index("0000000028") < bal_ids.index("0000000024") < bal_ids.index("0000000018")

        disc = client.post(
            f"/streams/{sid}/recommend",
            json={"customer_id": "t5-rank-buyer", "k": 12, "mode": "discovery"},
        )
        assert disc.status_code == 200
        disc_ids = [it["article_id"] for it in disc.json()["items"]]
        assert "0000000028" not in disc_ids
        assert disc_ids.index("0000000024") < disc_ids.index("0000000018")

        # Send purchase at exact cutoff (00:00:00Z) via HTTP /events + refresh
        ev_cut = client.post(
            "/events",
            json={
                "event_id": str(uuid4()),
                "stream_id": sid,
                "release_id": v2_id,
                "customer_id": "t5-cutoff-buyer",
                "article_id": "0000000035",
                "kind": "purchase",
                "origin": "synthetic",
                "event_time": at_cutoff.isoformat(),
            },
        )
        assert ev_cut.status_code == 201
        fake_registry.refresh_in_memory_stream(sid, cutoff)
        cut_bal = client.post(
            f"/streams/{sid}/recommend",
            json={"customer_id": "t5-cutoff-buyer", "k": 12, "mode": "balanced"},
        )
        assert cut_bal.status_code == 200
        assert cut_bal.json()["fallback"] is True

    # Direct TwoStageState.recommend_stream check at exact cutoff boundary (datetime, date, ISO string)
    state = rec_v2.load_state(v2_dir)
    top_pop_aid = state.popularity[0]
    for ev_t in (at_cutoff, cutoff, f"{cutoff.isoformat()}T00:00:00+00:00"):
        direct_bal = state.recommend_stream(
            RecommendationRequest(customer_id="t5-direct-cutoff", k=12, mode="balanced"),
            cutoff=cutoff,
            history=(),
            live_events=[{"article_id": top_pop_aid, "kind": "purchase", "event_time": ev_t}],
        )
        assert direct_bal.fallback is True
        direct_disc = state.recommend_stream(
            RecommendationRequest(customer_id="t5-direct-cutoff", k=12, mode="discovery"),
            cutoff=cutoff,
            history=(),
            live_events=[{"article_id": top_pop_aid, "kind": "purchase", "event_time": ev_t}],
        )
        assert direct_disc.fallback is True
        assert top_pop_aid in [it.article_id for it in direct_disc.items]


@pytest.mark.tier5
def test_t5_adverse_live_events_and_missing_segment_fallback(
    synthetic_v2_release: tuple[Path, str],
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    rec_v2 = importlib.import_module("hm_recommender.api.recommend_v2")
    v2_dir, _ = synthetic_v2_release

    # Inject ('unknown', '__all__') row into segment_popularity to mirror real H&M v2-* artifact behavior
    mod_dir = tmp_path / "v2_with_unknown_seg"
    shutil.copytree(v2_dir, mod_dir)

    def _add_unknown_seg(root: Path, _manifest: dict[str, Any]) -> None:
        seg_df = pl.read_parquet(root / "segment_popularity.parquet")
        extra = (
            seg_df.filter((pl.col("age_bin") == "__all__") & (pl.col("index_group_name") == "__all__"))
            .with_columns(pl.lit("unknown").alias("age_bin"))
        )
        pl.concat([seg_df, extra]).write_parquet(root / "segment_popularity.parquet", compression="zstd")

    _resign_v2_manifest(mod_dir, _add_unknown_seg)

    client, _, _ = _prepare_and_activate(fake_registry, mod_dir, tmp_path, tag="rel_unk")
    with client:
        # (a) Missing/invalid both age_bin & index_group_name must fall back to popular_7d
        res_miss = client.post(
            "/recommend",
            json={
                "customer_id": "t5-miss-both",
                "k": 6,
                "preferences": {"age_bin": "invalid_bin", "index_group_name": "NonExistentSection"},
            },
        )
        assert res_miss.status_code == 200
        body_miss = res_miss.json()
        assert body_miss["fallback"] is True
        assert len(body_miss["items"]) == 6
        assert all(it["reason"] == "popular_7d" for it in body_miss["items"])

        # (b) Partial missing segment (valid age_bin='55+', unknown index_group_name)
        res_part = client.post(
            "/recommend",
            json={
                "customer_id": "t5-miss-ig",
                "k": 6,
                "preferences": {"age_bin": "55+", "index_group_name": "NonExistentSection"},
            },
        )
        assert res_part.status_code == 200
        assert res_part.json()["fallback"] is True
        assert len(res_part.json()["items"]) == 6

    # (c) Adverse live_events in recommend_stream (Mapping, list[dict], list[tuple])
    state = rec_v2.load_state(mod_dir)
    cutoff = state.data_as_of
    for bad_live in (
        {"9999999999": 1.0, "0000000001": float("nan"), "0000000002": float("inf"), "0000000003": -0.5},
        [
            {"article_id": "9999999999", "kind": "purchase"},
            {"article_id": "0000000001", "kind": "click", "weight": float("nan")},
            {"article_id": "0000000002", "kind": "view", "weight": 0.0},
        ],
        [("9999999999", "view")],
    ):
        r = state.recommend_stream(
            RecommendationRequest(customer_id="t5-bad-live", k=6),
            cutoff=cutoff,
            live_events=bad_live,
        )
        assert r.fallback is True
        assert len(r.items) == 6

    with pytest.raises(ValueError, match="Unknown live event kind"):
        state.recommend_stream(
            RecommendationRequest(customer_id="t5-bad-kind", k=6),
            cutoff=cutoff,
            live_events=[{"article_id": "0000000001", "kind": "share"}],
        )

    # (d) Unsupported mode & unknown filter
    with pytest.raises(ValueError, match="Unsupported mode"):
        state.recommend(
            RecommendationRequest.model_construct(customer_id="t5-bad-mode", k=6, filters={}, mode="bogus")
        )
    with pytest.raises(ValueError, match="Unknown filter"):
        state.eligible({"department_no": "101"})


@pytest.mark.tier5
def test_t5_concurrent_twostagestate_and_image_catalog_determinism(
    synthetic_v2_release: tuple[Path, str],
    synthetic_image_zip: Path,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HMREC_IMAGE_ARCHIVE", str(synthetic_image_zip))
    v2_dir, _ = synthetic_v2_release
    client, _, _ = _prepare_and_activate(fake_registry, v2_dir, tmp_path, tag="rel_conc")

    with client:
        baseline_rec = client.post("/recommend", json={"customer_id": "cust_0000", "k": 12}).json()["items"]
        baseline_cat = client.get("/catalog", params={"q": "Dress", "limit": 12}).json()["items"]
        baseline_img = client.get("/articles/0000000000/image").content

        def _worker(_i: int) -> tuple[Any, Any, bytes]:
            r = client.post("/recommend", json={"customer_id": "cust_0000", "k": 12})
            c = client.get("/catalog", params={"q": "Dress", "limit": 12})
            im = client.get("/articles/0000000000/image")
            assert r.status_code == 200 and c.status_code == 200 and im.status_code == 200
            return r.json()["items"], c.json()["items"], im.content

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_worker, range(32)))

        for rec_items, cat_items, img_bytes in results:
            assert rec_items == baseline_rec
            assert cat_items == baseline_cat
            assert img_bytes == baseline_img


@pytest.mark.tier5
@pytest.mark.requires_postgres
def test_t5_postgres_returning_buyer_stream_and_tamper_precheck(
    postgres_serving_env: tuple[Any, Any, Any, str, Path],
    synthetic_v2_release: tuple[Path, str],
    synthetic_h_release: Path,
) -> None:
    from hm_recommender.events.aggregate import initialize_stream

    client, _registry, connection, _schema, tmp_path = postgres_serving_env
    v2_dir, v2_id = synthetic_v2_release
    dataset_v2_dir = v2_dir.parent / "_dataset_v2"
    admin_headers = {"Authorization": "Bearer local-test-token"}

    # 1. Tampered v2-* passed to initialize_stream must fail BEFORE touching Postgres tables
    tampered_dir = tmp_path / "tampered_v2_init"
    shutil.copytree(v2_dir, tampered_dir)
    arr = np.load(tampered_dir / "svd_v.npy")
    arr[0, 0] += 1.0
    np.save(tampered_dir / "svd_v.npy", arr)
    with pytest.raises(ValueError, match="integrity mismatch"):
        initialize_stream(dataset_v2_dir, tampered_dir, str(uuid4()), mode="synthetic", connection=connection)
    with connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM event_streams").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM stream_catalog").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM stream_daily_seed").fetchone()[0] == 0

    # 2. Prepare & activate valid v2-* release and initialize stream
    input_root = tmp_path / "input"
    shutil.copytree(v2_dir, input_root / "v2_pg")
    prep = client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "v2_pg"})
    assert prep.status_code == 200
    act = client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": v2_id})
    assert act.status_code == 200

    sid = str(uuid4())
    initialize_stream(dataset_v2_dir, v2_dir, sid, mode="synthetic", connection=connection)

    cat_df = pl.read_parquet(v2_dir / "catalog.parquet")
    pcode_by_id = dict(zip(cat_df["article_id"].to_list(), cat_df["product_code"].to_list()))
    hist_df = pl.read_parquet(v2_dir / "histories.parquet")
    pre_purchased = set(hist_df.filter(pl.col("customer_id") == "cust_0000")["article_id"].to_list())
    assert pre_purchased

    cutoff = date(2020, 9, 9)
    before_cutoff = datetime.combine(cutoff - timedelta(days=1), time(12), tzinfo=timezone.utc).isoformat()
    at_cutoff = datetime.combine(cutoff, time(0, 0), tzinfo=timezone.utc).isoformat()

    for aid, kind, ts in (
        ("0000000018", "view", before_cutoff),
        ("0000000026", "click", before_cutoff),
        ("0000000029", "purchase", before_cutoff),
        ("0000000035", "purchase", at_cutoff),
    ):
        r = client.post(
            "/events",
            json={
                "event_id": str(uuid4()),
                "stream_id": sid,
                "release_id": v2_id,
                "customer_id": "cust_0000",
                "article_id": aid,
                "kind": kind,
                "origin": "synthetic",
                "event_time": ts,
            },
        )
        assert r.status_code == 201

    ref = client.post(
        f"/admin/streams/{sid}/refresh",
        headers=admin_headers,
        json={"data_as_of": cutoff.isoformat()},
    )
    assert ref.status_code == 200

    # Returning buyer balanced & discovery
    bal = client.post(
        f"/streams/{sid}/recommend",
        json={"customer_id": "cust_0000", "k": 12, "mode": "balanced"},
    )
    assert bal.status_code == 200
    bal_body = bal.json()
    assert bal_body["fallback"] is False
    bal_ids = [it["article_id"] for it in bal_body["items"]]
    assert bal_ids.index("0000000029") < bal_ids.index("0000000026") < bal_ids.index("0000000018")
    assert "0000000035" not in bal_ids

    disc = client.post(
        f"/streams/{sid}/recommend",
        json={"customer_id": "cust_0000", "k": 12, "mode": "discovery"},
    )
    assert disc.status_code == 200
    disc_ids = [it["article_id"] for it in disc.json()["items"]]
    assert pre_purchased.isdisjoint(disc_ids)
    assert "0000000029" not in disc_ids
    assert {"0000000026", "0000000018"}.issubset(set(disc_ids))
    disc_pcodes = [pcode_by_id[a] for a in disc_ids]
    assert len(disc_pcodes) == len(set(disc_pcodes))

    # 3. Verify h-* <-> v2-* release conflict on /events & rollback parity
    shutil.copytree(synthetic_h_release, input_root / "h_pg")
    h_prep = client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "h_pg"})
    assert h_prep.status_code == 200
    h_id = h_prep.json()["release_id"]
    h_act = client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": h_id})
    assert h_act.status_code == 200

    conflict_ev = client.post(
        "/events",
        json={
            "event_id": str(uuid4()),
            "stream_id": sid,
            "release_id": v2_id,
            "customer_id": "cust_0000",
            "article_id": "0000000018",
            "kind": "view",
            "origin": "synthetic",
            "event_time": before_cutoff,
        },
    )
    assert conflict_ev.status_code == 409

    rb = client.post("/admin/releases/rollback", headers=admin_headers)
    assert rb.status_code == 200
    assert rb.json()["release_id"] == v2_id


@pytest.mark.tier5
def test_t5_quality_gates_advisory_target_and_tamper_matrix(
    synthetic_v2_release: tuple[Path, str],
    tmp_path: Path,
) -> None:
    v2_eval = importlib.import_module("hm_recommender.v2.evaluate")
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    cfg = v2_eval.load_quality_v2_config(REPO_ROOT / "configs" / "quality" / "quality-v2.json")

    def _make_fold(v2_map: float, v2_disc: float, seg_map: float, users: int = 2000) -> dict[str, Any]:
        return {
            "v2": {
                "metrics": {"map_at_12": v2_map, "ndcg_at_12": 0.04, "recall_at_200": 0.25},
                "targets": {
                    "discovery": {"metrics": {"map_at_12": v2_disc}},
                    "repeat": {"metrics": {"map_at_12": 0.35}},
                },
                "segments": {"recent28d": {"users": users, "metrics": {"map_at_12": seg_map}}},
            },
            "baselines": {
                "H": {
                    "metrics": {"map_at_12": 0.022},
                    "targets": {"discovery": {"metrics": {"map_at_12": 0.0045}}},
                    "segments": {"recent28d": {"users": users, "metrics": {"map_at_12": 0.025}}},
                },
                "P": {"targets": {"discovery": {"metrics": {"map_at_12": 0.0064}}}},
            },
        }

    test_fid = cfg.descriptive_test_window.fold_id
    # Advisory target_map < 0.031 but > RG (0.025444) -> reached_target_map=False, all_required_gates_passed=True
    adv_reports = {
        "V1": _make_fold(0.028, 0.009, 0.025),
        "V2": _make_fold(0.028, 0.009, 0.025),
        "V3": _make_fold(0.028, 0.009, 0.025),
        test_fid: _make_fold(0.030, 0.009, 0.025),
    }
    adv_res = v2_eval.evaluate_quality_gates(adv_reports, cfg)
    assert adv_res["checks"]["reached_target_map"] is False
    assert adv_res["all_required_gates_passed"] is True

    # Each required gate boundary fails all_required_gates_passed
    fail_cases = [
        ("beat_rg_map", 0.0250, 0.009, 0.030, 0.025, 2000),
        ("beat_h_discovery", 0.0320, 0.0040, 0.030, 0.025, 2000),
        ("beat_p_discovery", 0.0320, 0.0060, 0.030, 0.025, 2000),
        ("test_beat_h_map", 0.0320, 0.009, 0.0260, 0.025, 2000),
        ("zero_segment_regressions", 0.0320, 0.009, 0.030, 0.025 * (1.0 - 0.0201), 2000),
    ]
    for check_key, avg_m, disc_m, test_m, seg_m, n_users in fail_cases:
        bad_reports = {
            "V1": _make_fold(avg_m, disc_m, seg_m, n_users),
            "V2": _make_fold(avg_m, disc_m, seg_m, n_users),
            "V3": _make_fold(avg_m, disc_m, seg_m, n_users),
            test_fid: _make_fold(test_m, disc_m, seg_m, n_users),
        }
        r = v2_eval.evaluate_quality_gates(bad_reports, cfg)
        assert r["checks"][check_key] is False
        assert r["all_required_gates_passed"] is False

    # Verify artifacts/releases-v2/v2-*/validation-reference.json matches quality-v2-report.json if mounted
    art_dir = resolve_artifacts_dir()
    if art_dir is not None and (art_dir / "quality-v2" / "quality-v2-report.json").is_file():
        q_rep = json.loads((art_dir / "quality-v2" / "quality-v2-report.json").read_text(encoding="utf-8"))
        v2_rels = list((art_dir / "releases-v2").glob("v2-*"))
        if v2_rels:
            val_ref = json.loads((v2_rels[0] / "validation-reference.json").read_text(encoding="utf-8"))
            vr_rep = val_ref["quality_v2_report"]
            assert vr_rep["config_sha256"] == q_rep["config_sha256"]
            assert vr_rep["gates"] == q_rep["gates"]
            assert vr_rep["summary_v1_v3"] == q_rep["summary_v1_v3"]
            assert (
                vr_rep["descriptive_test_2020_09_16"]["v2_metrics"]
                == q_rep["descriptive_test_2020_09_16"]["v2"]["metrics"]
            )

    # Tamper matrix on verify_v2_release + import_release
    v2_dir, _ = synthetic_v2_release

    def _copy_and_resign(name: str, mutator: Any) -> Path:
        dest = tmp_path / f"tamp_{name}"
        shutil.copytree(v2_dir, dest)
        _resign_v2_manifest(dest, mutator)
        return dest

    def _m_cooc_diag(root: Path, _m: dict) -> None:
        c = sp.load_npz(root / "cooc.npz").tolil()
        c[0, 0] = 0.5
        sp.save_npz(root / "cooc.npz", c.tocsr().astype(np.float32))

    def _m_svdv_nan(root: Path, _m: dict) -> None:
        a = np.load(root / "svd_v.npy")
        a[0, 0] = np.nan
        np.save(root / "svd_v.npy", a)

    def _m_sigma_unsorted(root: Path, _m: dict) -> None:
        s = np.load(root / "svd_sigma.npy")
        if s.size >= 2:
            s[0], s[-1] = s[-1], s[0]
            np.save(root / "svd_sigma.npy", s)

    def _m_seg_no_all(root: Path, _m: dict) -> None:
        df = pl.read_parquet(root / "segment_popularity.parquet")
        df.filter(~((pl.col("age_bin") == "__all__") & (pl.col("index_group_name") == "__all__"))).write_parquet(
            root / "segment_popularity.parquet", compression="zstd"
        )

    def _m_ua_oob(root: Path, _m: dict) -> None:
        df = pl.read_parquet(root / "user_affinities.parquet")
        first_cid = df["customer_id"][0]
        pl.DataFrame(
            {"customer_id": [first_cid], "attr_code": [[65000]], "share": [[1.0]]},
            schema=df.schema,
        ).write_parquet(root / "user_affinities.parquet", compression="zstd")

    def _m_bad_rcfg(root: Path, m: dict) -> None:
        r = json.loads((root / "rules.json").read_text(encoding="utf-8"))
        r["retrieval_config"]["global_pop_limit"] = -1
        atomic_json(root / "rules.json", r)
        m["rules"]["retrieval_config"]["global_pop_limit"] = -1

    for name, fn in (
        ("cooc_diag", _m_cooc_diag),
        ("svdv_nan", _m_svdv_nan),
        ("sigma_unsorted", _m_sigma_unsorted),
        ("seg_no_all", _m_seg_no_all),
        ("ua_oob", _m_ua_oob),
        ("bad_rcfg", _m_bad_rcfg),
    ):
        tdir = _copy_and_resign(name, fn)
        with pytest.raises(ValueError):
            v2_pkg.verify_v2_release(tdir)

    archive_ok = export_release(v2_dir, tmp_path / "ok.tar.gz")
    assert archive_ok.is_file()
    evil_zip = tmp_path / "evil_traversal.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../evil.txt", b"pwned")
    with pytest.raises(ValueError):
        import_release(evil_zip, tmp_path / "imp_trav")

    sym_zip = tmp_path / "evil_symlink.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("manifest.json")
        zi.create_system = 3
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    with pytest.raises(ValueError):
        import_release(sym_zip, tmp_path / "imp_sym")


# ---------------------------------------------------------------------------
# Challenger 2 Specs (1-7)
# ---------------------------------------------------------------------------


@pytest.mark.tier5
def test_t5_sec_null_byte_rejection_across_endpoints(
    synthetic_v2_release: tuple[Path, str],
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    v2_dir, v2_id = synthetic_v2_release
    client, _, sid = _prepare_and_activate(fake_registry, v2_dir, tmp_path, enable_events=True, tag="rel_nul")
    admin_headers = {"Authorization": "Bearer local-test-token"}

    with client:
        prep_nul = client.post(
            "/admin/releases/prepare",
            headers=admin_headers,
            json={"directory": "rel\x00bad"},
        )
        assert prep_nul.status_code in (400, 422)

        for payload in (
            {"customer_id": "cust\x00bad", "k": 6},
            {"customer_id": "cust_ok", "k": 6, "filters": {"product_type_name": "a\x00b"}},
            {"customer_id": "cust_ok", "k": 6, "preferences": {"age_bin": "a\x00b"}},
        ):
            rec = client.post("/recommend", json=payload)
            assert rec.status_code == 422

        ev_nul = client.post(
            "/events",
            json={
                "event_id": str(uuid4()),
                "stream_id": sid,
                "release_id": v2_id,
                "customer_id": "cust\x00evil",
                "article_id": "0000000000",
                "kind": "view",
                "origin": "synthetic",
                "event_time": "2020-09-08T12:00:00Z",
            },
        )
        assert ev_nul.status_code == 422

        cat_nul = client.get("/catalog", params={"q": "Dress\x00"})
        assert cat_nul.status_code in (200, 400, 422)
        img_nul = client.get("/articles/0000000000%00/image")
        assert img_nul.status_code in (400, 404, 422)
        det_nul = client.post("/articles/details", json={"article_ids": ["0000000000\x00"]})
        assert det_nul.status_code == 422


@pytest.mark.tier5
@pytest.mark.requires_postgres
def test_t5_sec_postgres_null_byte_event_rejection(
    postgres_serving_env: tuple[Any, Any, Any, str, Path],
    synthetic_v2_release: tuple[Path, str],
) -> None:
    from hm_recommender.events.aggregate import initialize_stream

    client, _, connection, _schema, tmp_path = postgres_serving_env
    v2_dir, v2_id = synthetic_v2_release
    admin_headers = {"Authorization": "Bearer local-test-token"}
    shutil.copytree(v2_dir, tmp_path / "input" / "v2_nul")
    assert client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "v2_nul"}).status_code == 200
    assert client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": v2_id}).status_code == 200
    sid = str(uuid4())
    initialize_stream(v2_dir.parent / "_dataset_v2", v2_dir, sid, mode="synthetic", connection=connection)

    res = client.post(
        "/events",
        json={
            "event_id": str(uuid4()),
            "stream_id": sid,
            "release_id": v2_id,
            "customer_id": "cust\x00evil",
            "article_id": "0000000000",
            "kind": "view",
            "origin": "synthetic",
            "event_time": "2020-09-08T12:00:00Z",
        },
    )
    assert res.status_code == 422


@pytest.mark.tier5
def test_t5_sec_login_remember_false_tokens_issue_12h_cookie(
    gateway_config_factory: Any,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    pwd = "RememberParityPass2026!"
    gateway_config_factory({"alice": pwd}, hash_mode="scrypt")
    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(tmp_path))
    client = TestClient(app)

    for false_val in ("", "0", "false", "FALSE", "no", "off"):
        now_before = int(time_mod.time())
        res = client.post(
            "/login",
            data={"username": "alice", "password": pwd, "remember": false_val},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert res.status_code == 303
        assert f"Max-Age={auth.SHORT_SESSION_DURATION}" in res.headers["set-cookie"]
        tok = res.cookies[auth.COOKIE_NAME]
        payload = json.loads(base64.urlsafe_b64decode(tok.split(".")[0].encode("ascii")).decode("utf-8"))
        assert (
            now_before + auth.SHORT_SESSION_DURATION - 10
            <= payload["exp"]
            <= int(time_mod.time()) + auth.SHORT_SESSION_DURATION + 10
        )

    for true_val in ("1", "true", "on", "yes"):
        res_t = client.post(
            "/login",
            data={"username": "alice", "password": pwd, "remember": true_val},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            follow_redirects=False,
        )
        assert res_t.status_code == 303
        assert f"Max-Age={auth.DEFAULT_SESSION_DURATION}" in res_t.headers["set-cookie"]

    # Omitted remember field also issues 12h cookie
    res_omitted = client.post(
        "/login",
        data={"username": "alice", "password": pwd},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        follow_redirects=False,
    )
    assert res_omitted.status_code == 303
    assert f"Max-Age={auth.SHORT_SESSION_DURATION}" in res_omitted.headers["set-cookie"]


@pytest.mark.tier5
def test_t5_sec_rate_limiter_overflow_scaling_ip_parsing_and_verify_headers(
    gateway_config_factory: Any,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    limiter = auth.LoginRateLimiter(max_attempts=8, window_seconds=300, max_tracked_ips=10_000)
    t0 = 1_000_000.0
    for i in range(10_000):
        limiter.record_failure(f"10.0.{i // 256}.{i % 256}", now=t0)
    t_start = time_mod.perf_counter()
    for j in range(1_000):
        limiter.record_failure(f"172.16.{j // 256}.{j % 256}", now=t0 + 0.01)
    elapsed = time_mod.perf_counter() - t_start
    assert len(limiter._failures) == 10_000
    assert elapsed < 0.25

    with pytest.raises(ValueError):
        auth.LoginRateLimiter(max_attempts=0)
    with pytest.raises(ValueError):
        auth.LoginRateLimiter(window_seconds=0)

    assert auth.extract_client_ip({"X-Forwarded-For": "1.2.3.4, unknown"}) == "unknown"
    assert auth.extract_client_ip({"X-Forwarded-For": "::ffff:198.51.100.1"}) == "198.51.100.1"
    assert auth.extract_client_ip({"X-Forwarded-For": "fe80::1%eth0"}) == "unknown"
    assert auth.extract_client_ip({"Forwarded": "for=203.0.113.5;proto=https"}) == "203.0.113.5"

    gateway_config_factory({"alice": "VerifyHeadersPass2026!"}, hash_mode="scrypt")
    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(tmp_path))
    client = TestClient(app)
    r_html = client.get("/auth/verify", headers={"Accept": "TEXT/HTML"}, follow_redirects=False)
    assert r_html.status_code == 307
    assert r_html.headers["location"] == "/login"
    r_ws = client.get("/auth/verify", headers={"Accept": "text/html", "X-Forwarded-Uri": "//_stcore/stream"})
    assert r_ws.status_code == 401

    empty_cfg = tmp_path / "empty_gw.json"
    empty_cfg.write_text(json.dumps({"password_hashes": {}}), encoding="utf-8")
    assert auth.load_user_hashes(empty_cfg) == {}


@pytest.mark.tier5
def test_t5_harness_inmemory_parity_catalog_and_live_weights(
    synthetic_v2_release: tuple[Path, str],
    synthetic_image_zip: Path,
    e2e_image_cache_dir: Path,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    v2_dir, v2_id = synthetic_v2_release
    adapter = InMemoryApiAdapter(
        v2_dir,
        image_zip=synthetic_image_zip,
        image_cache_dir=e2e_image_cache_dir,
    )
    client, _, _ = _prepare_and_activate(fake_registry, v2_dir, tmp_path, tag="rel_par")

    with client:
        mem_date = adapter.handle(httpx.Request("GET", "http://test/catalog", params={"q": "2020-09"})).json()
        real_date = client.get("/catalog", params={"q": "2020-09"}).json()
        assert mem_date["total"] == 0 and real_date["total"] == 0

        mem_multi = adapter.handle(
            httpx.Request("GET", "http://test/catalog", params={"q": "Atelier Style 000 T-shirt"})
        ).json()
        real_multi = client.get("/catalog", params={"q": "Atelier Style 000 T-shirt"}).json()
        assert mem_multi["total"] == real_multi["total"] == 1
        assert [i["article_id"] for i in mem_multi["items"]] == [i["article_id"] for i in real_multi["items"]]

    sid = adapter.store.default_stream_id
    cutoff = date(2020, 9, 9)
    ev_ts = datetime.combine(cutoff - timedelta(days=1), time(12), tzinfo=timezone.utc).isoformat()
    for aid, kind in (("0000000018", "view"), ("0000000024", "click")):
        status_ev, _ = adapter.store.insert_event({
            "event_id": str(uuid4()),
            "stream_id": sid,
            "release_id": v2_id,
            "customer_id": "parity-user",
            "article_id": aid,
            "kind": kind,
            "origin": "synthetic",
            "event_time": ev_ts,
        })
        assert status_ev == 201
    adapter.store.refresh(sid, cutoff)
    live_evs = adapter.store.streams[sid].live_events["parity-user"]
    assert all("weight" not in ev for ev in live_evs)


@pytest.mark.tier5
def test_t5_img_multithreaded_cache_eviction_swap_and_shared_dir_race(tmp_path: Path) -> None:
    aids = [f"{i:010d}" for i in range(12)]
    zip_a = build_synthetic_image_zip(tmp_path / "a.zip", aids)
    cache_dir = tmp_path / "img_cache"
    cache = ImageCache(zip_a, cache_dir, max_bytes=2000)

    def _read_op(idx: int) -> bytes:
        body, mime = cache.read(aids[idx % len(aids)])
        assert mime == "image/jpeg"
        assert body.startswith(b"\xff\xd8") and body.endswith(b"\xff\xd9")
        return body

    with ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(_read_op, range(200)))
    assert sum(p.stat().st_size for p in cache_dir.glob("*.jpg")) <= 2000

    zip_b = build_synthetic_image_zip(tmp_path / "b.zip", aids[1:])
    stop_flag = threading.Event()
    errors: list[BaseException] = []

    def _reader() -> None:
        try:
            while not stop_flag.is_set():
                body, mime = cache.read("0000000000")
                assert (mime == "image/jpeg" and body.startswith(b"\xff\xd8")) or (
                    mime == "image/svg+xml" and body == PLACEHOLDER
                )
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=_reader) for _ in range(4)]
    for t in threads:
        t.start()
    time_mod.sleep(0.05)
    shutil.copyfile(zip_b, zip_a)
    st = zip_a.stat()
    os.utime(zip_a, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000))
    time_mod.sleep(0.05)
    stop_flag.set()
    for t in threads:
        t.join()
    assert errors == []
    assert cache.read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    shared_aids = [f"{i:010d}" for i in range(100, 125)]
    shared_zip = build_synthetic_image_zip(tmp_path / "shared.zip", shared_aids)
    shared_dir = tmp_path / "shared_cache"
    c1 = ImageCache(shared_zip, shared_dir, max_bytes=5_000_000)
    c2 = ImageCache(shared_zip, shared_dir, max_bytes=5_000_000)
    failures = 0
    for aid in shared_aids:
        barrier = threading.Barrier(2)
        mimes: list[str] = []

        def _hit(inst: ImageCache, target_aid: str = aid, b: threading.Barrier = barrier) -> None:
            b.wait()
            _body, mime = inst.read(target_aid)
            mimes.append(mime)

        t1 = threading.Thread(target=_hit, args=(c1,))
        t2 = threading.Thread(target=_hit, args=(c2,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        if any(m != "image/jpeg" for m in mimes):
            failures += 1
    assert failures == 0

    shared_evict_dir = tmp_path / "shared_evict_cache"
    ce1 = ImageCache(shared_zip, shared_evict_dir, max_bytes=2000)
    ce2 = ImageCache(shared_zip, shared_evict_dir, max_bytes=2000)
    evict_placeholders: list[tuple[str, str]] = []
    evict_errors: list[BaseException] = []
    evict_lock = threading.Lock()

    def _evict_worker(inst: ImageCache, offset: int) -> None:
        try:
            for step in range(150):
                aid = shared_aids[(offset + step) % len(shared_aids)]
                body, mime = inst.read(aid)
                if mime != "image/jpeg" or not body.startswith(b"\xff\xd8") or not body.endswith(b"\xff\xd9"):
                    with evict_lock:
                        evict_placeholders.append((aid, mime))
        except BaseException as exc:
            with evict_lock:
                evict_errors.append(exc)

    evict_threads = [
        threading.Thread(target=_evict_worker, args=(ce1 if idx < 4 else ce2, idx * 3))
        for idx in range(8)
    ]
    for t in evict_threads:
        t.start()
    for t in evict_threads:
        t.join()
    assert evict_errors == []
    assert evict_placeholders == []

    bad_zip = tmp_path / "corrupt.zip"
    bad_zip.write_bytes(b"not-a-zip")
    assert ImageCache(bad_zip, tmp_path / "c_bad").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    non_jpeg_zip = build_synthetic_image_zip(tmp_path / "nonjpg.zip", ["0000000000"], corrupt_ids=["0000000000"])
    assert ImageCache(non_jpeg_zip, tmp_path / "c_nonjpg").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    sym_img_zip = tmp_path / "sym_img.zip"
    with zipfile.ZipFile(sym_img_zip, "w") as zf:
        zi = zipfile.ZipInfo("images/000/0000000000.jpg")
        zi.create_system = 3
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, "/etc/passwd")
    assert ImageCache(sym_img_zip, tmp_path / "c_sym").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    enc_zip = tmp_path / "enc_img.zip"
    with zipfile.ZipFile(enc_zip, "w") as zf:
        zf.writestr("images/000/0000000000.jpg", b"\xff\xd8\xff\xd9")
    raw_zip = bytearray(enc_zip.read_bytes())
    lfh_pos = raw_zip.index(b"PK\x03\x04")
    cd_pos = raw_zip.index(b"PK\x01\x02")
    raw_zip[lfh_pos + 6] |= 0x01
    raw_zip[cd_pos + 8] |= 0x01
    enc_zip.write_bytes(bytes(raw_zip))
    assert ImageCache(enc_zip, tmp_path / "c_enc").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    oversized_zip = build_synthetic_image_zip(tmp_path / "big.zip", ["0000000000"])
    assert ImageCache(oversized_zip, tmp_path / "c_big", max_bytes=10).read("0000000000") == (
        PLACEHOLDER,
        "image/svg+xml",
    )


@pytest.mark.tier5
def test_t5_cat_concurrent_catalog_cache_during_release_swap(
    synthetic_h_release: Path,
    synthetic_v2_release: tuple[Path, str],
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    v2_dir, v2_id = synthetic_v2_release
    input_root = tmp_path / "input_swap"
    input_root.mkdir()
    shutil.copytree(synthetic_h_release, input_root / "rel_h")
    shutil.copytree(v2_dir, input_root / "rel_v2")
    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(input_root))
    admin_headers = {"Authorization": "Bearer local-test-token"}

    with TestClient(app) as client:
        h_id = client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "rel_h"}).json()["release_id"]
        assert client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": h_id}).status_code == 200
        assert client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "rel_v2"}).status_code == 200

        assert client.get("/catalog", params={"q": "Dress"}).status_code == 200
        assert client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": v2_id}).status_code == 200
        assert client.get("/catalog", params={"q": "Dress"}).status_code == 200

        non_200: list[int] = []
        mismatches: list[tuple[str, bool]] = []
        lock = threading.Lock()

        def _reader(_i: int) -> None:
            r = client.get("/catalog", params={"q": "Dress", "index_group_name": "Ladieswear"})
            if r.status_code != 200:
                with lock:
                    non_200.append(r.status_code)
                return
            body = r.json()
            rid = body["release_id"]
            if body["items"]:
                has_v2_col = "detail_desc" in body["items"][0]
                if (rid.startswith("v2-") and not has_v2_col) or (rid.startswith("h-") and has_v2_col):
                    with lock:
                        mismatches.append((rid, has_v2_col))

        def _swapper() -> None:
            for step in range(6):
                if step % 2 == 0:
                    client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": h_id})
                else:
                    client.post("/admin/releases/rollback", headers=admin_headers)
                time_mod.sleep(0.01)

        with patch("polars.read_parquet", side_effect=AssertionError("Unexpected parquet read on warm cache")):
            swap_t = threading.Thread(target=_swapper)
            swap_t.start()
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(_reader, range(100)))
            swap_t.join()

        assert non_200 == []
        assert mismatches == []


@pytest.mark.tier5
def test_t5_ui_apptest_adversarial_resilience_and_xss_escaping(
    synthetic_v2_release: tuple[Path, str],
    synthetic_image_zip: Path,
    e2e_image_cache_dir: Path,
) -> None:
    v2_dir, v2_id = synthetic_v2_release

    xss_aid = '0000000000"><img src=x onerror=alert(1)>'
    adapter_xss = InMemoryApiAdapter(v2_dir, image_zip=synthetic_image_zip, image_cache_dir=e2e_image_cache_dir)

    def _xss_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog":
            raw_offset = int(request.url.params.get("offset", "0"))
            assert raw_offset <= 10_000_000, f"Unexpected unbounded catalog offset: {raw_offset}"
        resp = adapter_xss.handle(request)
        if request.url.path == "/catalog" and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            if data["items"]:
                data["items"][0]["article_id"] = xss_aid
            return httpx.Response(200, json=data)
        return resp

    with ui_apptest_session(_xss_transport, default_timeout=25) as app:
        assert not app.exception
        rendered_md = "\n".join(str(m.value) for m in app.markdown)
        assert "<img src=x" not in rendered_md
        assert "&lt;img src=x" in rendered_md

        for bad_page in ("abc", float("inf"), 10_000_000):
            app.session_state["catalog_page"] = bad_page
            app.run()
            assert not app.exception
            assert app.session_state["catalog_page"] == 1

    for missing_field in ("release_id", "data_as_of"):
        def _missing_stream_field_transport(request: httpx.Request, field: str = missing_field) -> httpx.Response:
            if request.url.path == "/streams":
                item = {
                    "stream_id": "s1",
                    "mode": "synthetic",
                    "release_id": v2_id,
                    "data_as_of": "2020-09-09",
                }
                item.pop(field)
                return httpx.Response(200, json={"items": [item]})
            return adapter_xss.handle(request)

        with ui_apptest_session(_missing_stream_field_transport, default_timeout=25) as app_ms:
            assert not app_ms.exception
            assert len(app_ms.error) >= 1

    def _non_json_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/streams":
            return httpx.Response(200, content=b"<html>502 Bad Gateway</html>", headers={"content-type": "text/html"})
        return adapter_xss.handle(request)

    with ui_apptest_session(_non_json_transport, default_timeout=25) as app_html:
        assert not app_html.exception
        assert len(app_html.error) >= 1

    def _timeout_transport(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/recommend"):
            raise httpx.ReadTimeout("simulated timeout", request=request)
        return adapter_xss.handle(request)

    with ui_apptest_session(_timeout_transport, default_timeout=25) as app_to:
        assert not app_to.exception
        assert len(app_to.error) >= 1

    def _empty_cat_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog":
            return httpx.Response(200, json={"release_id": v2_id, "total": 0, "items": [], "filters": {}})
        return adapter_xss.handle(request)

    with ui_apptest_session(_empty_cat_transport, default_timeout=25) as app_empty:
        assert not app_empty.exception
        assert "catálogo estará disponible" in visible_text(app_empty).lower()


# ---------------------------------------------------------------------------
# Additional Tier-5 Adversarial & Regression Tests (BUG-1..12 + Gaps)
# ---------------------------------------------------------------------------


@pytest.mark.tier5
def test_t5_pkg_expected_file_symlink_manifest_row_mismatch_and_rules(
    synthetic_v2_release: tuple[Path, str],
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    v2_lat = importlib.import_module("hm_recommender.v2.latent")
    v2_dir, _ = synthetic_v2_release

    # GAP-1: Replace an EXPECTED file (model.txt) with a symlink to an external valid copy
    ext_model = tmp_path / "external_model.txt"
    shutil.copyfile(v2_dir / "model.txt", ext_model)

    input_root = tmp_path / "input_gap1"
    input_root.mkdir()
    v2_sym = input_root / "v2_sym"
    shutil.copytree(v2_dir, v2_sym)
    (v2_sym / "model.txt").unlink()
    (v2_sym / "model.txt").symlink_to(ext_model)
    with pytest.raises(ValueError):
        v2_pkg.verify_v2_release(v2_sym)

    v2_missing = input_root / "v2_missing"
    shutil.copytree(v2_dir, v2_missing)
    (v2_missing / "model.txt").unlink()

    v2_extra = input_root / "v2_extra"
    shutil.copytree(v2_dir, v2_extra)
    (v2_extra / "stray.txt").write_text("stray", encoding="utf-8")

    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(input_root))
    headers = {"Authorization": "Bearer local-test-token"}
    with TestClient(app) as client:
        for dirname in ("v2_sym", "v2_missing", "v2_extra"):
            r = client.post("/admin/releases/prepare", headers=headers, json={"directory": dirname})
            assert r.status_code == 400, f"{dirname}: {r.status_code} {r.text}"

    # GAP-2: Keep catalog.parquet intact; mutate ONLY manifest["files"]["catalog"]["rows"] = 999999 and re-sign
    v2_rows = tmp_path / "v2_rows_only"
    shutil.copytree(v2_dir, v2_rows)
    man = json.loads((v2_rows / "manifest.json").read_text(encoding="utf-8"))
    man["files"]["catalog"]["rows"] = 999999
    man["release_id"] = v2_pkg.v2_release_identity(man)
    atomic_json(v2_rows / "manifest.json", man)
    with pytest.raises(ValueError, match=r"Parquet row count mismatch"):
        v2_pkg.verify_v2_release(v2_rows)

    # GAP-6: V2Rules invalid config rejection + verify_v2_release invalid RankerConfig + LatentContentIndex non-finite rejection
    with pytest.raises(ValueError):
        v2_pkg.V2Rules(feature_version=99)

    v2_bad_rk = tmp_path / "v2_bad_rk"
    shutil.copytree(v2_dir, v2_bad_rk)
    rk_man = json.loads((v2_bad_rk / "manifest.json").read_text(encoding="utf-8"))
    rk_rules = json.loads((v2_bad_rk / "rules.json").read_text(encoding="utf-8"))
    rk_rules["ranker_config"]["weeks"] = -1
    atomic_json(v2_bad_rk / "rules.json", rk_rules)
    rk_man["rules"]["ranker_config"]["weeks"] = -1
    rk_man["files"]["rules"]["sha256"] = sha256(v2_bad_rk / "rules.json")
    rk_man["files"]["rules"]["size_bytes"] = (v2_bad_rk / "rules.json").stat().st_size
    rk_man["release_id"] = v2_pkg.v2_release_identity(rk_man)
    atomic_json(v2_bad_rk / "manifest.json", rk_man)
    with pytest.raises(ValueError):
        v2_pkg.verify_v2_release(v2_bad_rk)

    art_ids = pl.read_parquet(v2_dir / "catalog.parquet")["article_id"].to_list()
    lat = v2_lat.LatentContentIndex.load(v2_dir, article_ids=art_ids)
    bad_vecs: list[np.ndarray] = [
        np.zeros((lat.k,), dtype=np.float32),
        np.full((lat.k,), np.nan, dtype=np.float32),
        np.full((lat.k,), np.inf, dtype=np.float32),
    ]
    if lat.k >= 1:
        bad_vecs.append(np.array([np.inf] + [0.0] * (lat.k - 1), dtype=np.float32))
    for bad_vec in bad_vecs:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            idx, sc = lat.query_latent(bad_vec, top_k=5)
        assert idx.size == 0 and sc.size == 0
        runtime_warns = [w for w in caught if issubclass(w.category, RuntimeWarning)]
        assert runtime_warns == []


@pytest.mark.tier5
def test_t5_v2_retrieval_segment_skew_cold_reason_dup_customers_and_empty_ids(tmp_path: Path) -> None:
    v2_ret = importlib.import_module("hm_recommender.v2.retrieval")
    v2_feat = importlib.import_module("hm_recommender.v2.features")
    v2_rank = importlib.import_module("hm_recommender.v2.ranker")
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    rec_v2 = importlib.import_module("hm_recommender.api.recommend_v2")

    # BUG-2 + BUG-3 + BUG-4 + BUG-5 + Iter-2 BUG-1/BUG-2
    base_articles = [
        {
            "article_id": f"{i:010d}",
            "product_code": f"pc_{i // 2:04d}",
            "prod_name": f"Piece {i}",
            "product_type_name": "T-shirt",
            "product_group_name": "Garment Upper body",
            "colour_group_name": "Black",
            "graphical_appearance_name": "Solid",
            "index_group_name": "Menswear" if i < 3 else "Ladieswear",
            "department_no": "101",
            "garment_group_name": "Jersey Fancy",
            "detail_desc": f"Clean garment {i}",
        }
        for i in range(6)
    ]
    dup_article_row = {
        "article_id": "0000000000",
        "product_code": "pc_0000_alt",
        "prod_name": "Piece 0 Alt",
        "product_type_name": "T-shirt",
        "product_group_name": "Garment Upper body",
        "colour_group_name": "White",
        "graphical_appearance_name": "Solid",
        "index_group_name": "Menswear",
        "department_no": "101",
        "garment_group_name": "Jersey Fancy",
        "detail_desc": "Clean garment 0 alt",
    }
    empty_article_row = {
        "article_id": "",
        "product_code": "pc_empty",
        "prod_name": "Empty",
        "product_type_name": "T-shirt",
        "product_group_name": "Garment Upper body",
        "colour_group_name": "Black",
        "graphical_appearance_name": "Solid",
        "index_group_name": "Ladieswear",
        "department_no": "101",
        "garment_group_name": "Jersey Fancy",
        "detail_desc": "Should be filtered",
    }
    articles_df = pl.DataFrame(base_articles + [dup_article_row, empty_article_row])
    articles_df_rev = pl.DataFrame([dup_article_row] + list(reversed(base_articles)) + [empty_article_row])

    # Duplicate customer_id in opposite orders (including conflicting valid ages 18 vs 26), unknown-age buyer, and empty ID
    dup_cust_1 = pl.DataFrame({
        "customer_id": ["u_dup", "u_dup", "u_age_conflict", "u_age_conflict", "u_unk", "", "u_m"],
        "age": [None, "25", "18", "26", None, "30", "35"],
    })
    dup_cust_2 = pl.DataFrame({
        "customer_id": ["u_m", "", "u_unk", "u_age_conflict", "u_age_conflict", "u_dup", "u_dup"],
        "age": ["35", "30", None, "26", "18", "25", None],
    })
    tx_df = pl.DataFrame(
        [
            ("2020-08-01", "u_dup", "0000000003", 0.04, 2),
            ("2020-08-01", "u_m", "0000000000", 0.04, 2),
            ("2020-08-15", "u_m", "0000000000", 0.04, 2),
            ("2020-08-19", "u_m", "0000000000", 0.04, 2),
            ("2020-08-26", "u_m", "0000000000", 0.04, 2),
            ("2020-08-26", "u_dup", "0000000004", 0.04, 2),
            ("2020-09-02", "u_m", "0000000000", 0.04, 2),
            ("2020-09-09", "u_m", "0000000000", 0.04, 2),
            ("2020-09-12", "u_dup", "0000000004", 0.04, 2),
            ("2020-09-14", "u_unk", "0000000001", 0.04, 2),
            ("2020-09-14", "", "0000000005", 0.04, 2),
            ("2020-09-14", "u_m", "", 0.04, 2),
        ],
        schema=["t_dat", "customer_id", "article_id", "price", "sales_channel_id"],
        orient="row",
    ).with_columns(pl.col("t_dat").str.to_date(), pl.col("price").cast(pl.Float64), pl.col("sales_channel_id").cast(pl.Int8))

    cutoff = date(2020, 9, 15)
    rcfg = v2_ret.RetrievalConfig(latent_dim=2, history_limit=5, variant_limit=5, cooc_limit=5, latent_limit=5, content_limit=5, segment_pop_limit=5, global_pop_limit=5)
    ret_1 = v2_ret.MultiCandidateRetriever.fit_frames(tx_df, articles_df, dup_cust_1, cutoff=cutoff, config=rcfg)
    ret_2 = v2_ret.MultiCandidateRetriever.fit_frames(tx_df, articles_df_rev, dup_cust_2, cutoff=cutoff, config=rcfg)

    # BUG-4 + Iter-2 BUG-1: order-independent duplicate customer_id resolution (including conflicting valid ages <25 vs 25-34)
    assert ret_1._user_packed["u_dup"] == ret_2._user_packed["u_dup"]
    assert ret_1._user_packed["u_age_conflict"] == ret_2._user_packed["u_age_conflict"]
    _, _, conflict_age_code = v2_ret._unpack_user(ret_1._user_packed["u_age_conflict"])
    assert conflict_age_code == v2_ret._AGE_BIN_TO_CODE["<25"]

    ctx_1 = v2_feat.V2FeatureContext.from_frames(tx_df, articles_df, dup_cust_1, cutoff=cutoff)
    ctx_2 = v2_feat.V2FeatureContext.from_frames(tx_df, articles_df_rev, dup_cust_2, cutoff=cutoff)
    assert ctx_1.user_stats.equals(ctx_2.user_stats)
    conflict_row = ctx_1.user_stats.filter(pl.col("customer_id") == "u_age_conflict")
    assert conflict_row["age"][0] == 18.0
    assert conflict_row["age_bin"][0] == "<25"

    # Iter-2 BUG-2: duplicate article_id deduplicated deterministically across retriever & feature context
    assert ret_1.catalog.height == ctx_1.catalog.height == 5
    assert ret_1.catalog.drop("node").equals(ret_2.catalog.drop("node"))
    assert ctx_1.catalog.equals(ctx_2.catalog)

    # BUG-5 + GAP-2 (M4a): empty-string IDs excluded cleanly in both FeatureContext and MultiCandidateRetriever
    assert "" not in ret_1._user_packed
    assert "" not in ret_1.article_to_idx
    assert "" not in ret_1.catalog["article_id"].to_list()
    assert "" not in ctx_1.catalog["article_id"].to_list()
    assert "" not in ctx_1.user_stats["customer_id"].to_list()
    assert "" not in ctx_1.histories["customer_id"].to_list()

    # BUG-3: bare cold-start user in retrieve_online never receives 'popular_for_segment'
    cold_df = ret_1.retrieve_online("completely_unknown_user", mode="balanced", top_k=5)
    assert set(cold_df["primary_reason"].to_list()) <= {"popular_7d"}

    # BUG-2 + GAP-1 (M1): ('unknown', 'Menswear') IS present in 7d segments, yet _resolve_seg_key skips it for ('__all__', 'Menswear')
    assert ("unknown", "Menswear") in ret_1._seg_key_to_id
    assert ret_1._resolve_seg_key("unknown", "Menswear") == ("__all__", "Menswear")

    # Also verify build_v2_release + verify_v2_release succeed even with empty IDs in input dataset
    ds_root = tmp_path / "ds_empty"
    ds_root.mkdir()
    partitions = [
        write_partition(tx_df.to_arrow(), ds_root, "transactions/part.parquet"),
        write_partition(articles_df.to_arrow(), ds_root, "articles/part.parquet"),
        write_partition(dup_cust_1.to_arrow(), ds_root, "customers/part.parquet"),
    ]
    ds_man = DatasetManifest(
        dataset_id="t5-empty-ids",
        source_sha256="e" * 64,
        counts={"transactions": tx_df.height, "articles": articles_df.height, "customers": dup_cust_1.height},
        min_date=date(2020, 8, 1),
        max_date=date(2020, 9, 14),
        partitions=partitions,
    )
    atomic_json(ds_root / "manifest.json", ds_man.model_dump(mode="json"))
    ds = DatasetManifest.model_validate_json((ds_root / "manifest.json").read_text())
    ds._root = ds_root.resolve()
    rk_cfg = v2_rank.RankerConfig(weeks=4, val_weeks=1, negatives_per_group=4, hard_negatives_per_group=0, num_boost_round=3, early_stopping_rounds=2, num_leaves=4, min_data_in_leaf=1, num_threads=1)
    trained = v2_rank.train_sliding_ranker(ds, cutoff=cutoff, config=rk_cfg, retrieval_config=rcfg, work_dir=tmp_path / "rk_work")
    manifest = v2_pkg.build_v2_release(ds, cutoff, tmp_path / "rel_empty", commit="a" * 40, retrieval_config=rcfg, ranker_config=rk_cfg, trained_ranker=trained)
    state = rec_v2.load_state(manifest._root)
    assert state._resolve_seg_key("unknown", "Menswear") == ret_1._resolve_seg_key("unknown", "Menswear")

    # Empty-string customer_id transactions must also be excluded from cooccurrence and BM25 CSR builders
    v2_lat = importlib.import_module("hm_recommender.v2.latent")
    tx_empty_only = pl.DataFrame(
        [
            ("2020-09-14", "", "0000000000", 0.04, 2),
            ("2020-09-14", "", "0000000001", 0.04, 2),
        ],
        schema=["t_dat", "customer_id", "article_id", "price", "sales_channel_id"],
        orient="row",
    ).with_columns(pl.col("t_dat").str.to_date(), pl.col("price").cast(pl.Float64), pl.col("sales_channel_id").cast(pl.Int8))
    cooc_empty = v2_ret._build_cooccurrence_matrix(ret_1.catalog, tx_empty_only.lazy(), cutoff, rcfg)
    assert cooc_empty.nnz == 0
    bm25_empty = v2_lat._build_bm25_interaction_csr(
        tx_empty_only.lazy(), ret_1.catalog, cutoff, window_days=180, half_life_days=30.0, k1=1.2, b=0.75
    )
    assert bm25_empty.shape[0] == 0 and bm25_empty.nnz == 0


@pytest.mark.tier5
@pytest.mark.requires_postgres
def test_t5_postgres_portability_v2_backup_and_restore(
    postgres_serving_env: tuple[Any, Any, Any, str, Path],
    synthetic_v2_release: tuple[Path, str],
) -> None:
    from hm_recommender import database
    from hm_recommender.portability import backup, restore
    from hm_recommender.releases.registry import _load_release_state
    from tests.e2e.harness import MIGRATIONS_DIR

    client, registry, connection, _schema, tmp_path = postgres_serving_env
    v2_dir, v2_id = synthetic_v2_release
    admin_headers = {"Authorization": "Bearer local-test-token"}

    with connection() as conn:
        for mig in ("001_bootstrap.sql", "004_pipeline.sql"):
            conn.execute((MIGRATIONS_DIR / mig).read_text(encoding="utf-8"))

    shutil.copytree(v2_dir, tmp_path / "input" / "v2_port")
    assert client.post("/admin/releases/prepare", headers=admin_headers, json={"directory": "v2_port"}).status_code == 200
    assert client.post("/admin/releases/activate", headers=admin_headers, json={"release_id": v2_id}).status_code == 200

    backup_zip = tmp_path / "v2_backup.zip"
    backup(backup_zip, tmp_path / "registry", connection=connection)
    assert backup_zip.is_file()

    schema2 = f"test_e2e_{uuid4().hex}"
    with database.connect() as conn:
        conn.execute(f"CREATE SCHEMA {schema2}")

    def connection2():
        conn = database.connect()
        conn.execute(f"SET search_path TO {schema2}")
        conn.commit()
        return conn

    try:
        with connection2() as conn:
            for mig in ("001_bootstrap.sql", "002_releases.sql", "003_events.sql", "004_pipeline.sql", "005_v2_releases.sql"):
                conn.execute((MIGRATIONS_DIR / mig).read_text(encoding="utf-8"))

        restored_reg = tmp_path / "restored_registry"
        res = restore(backup_zip, restored_reg, connection=connection2)
        assert res["status"] == "passed"
        assert res["releases"] == 1
        with connection2() as conn:
            active_id, _ = conn.execute("SELECT active_id, previous_id FROM serving_pointer WHERE singleton").fetchone()
        assert active_id == v2_id
        restored_state = _load_release_state(v2_id, restored_reg / v2_id)
        assert restored_state.release_id == v2_id
    finally:
        with database.connect() as conn:
            conn.execute(f"DROP SCHEMA IF EXISTS {schema2} CASCADE")


@pytest.mark.tier5
def test_t5_sec_prepare_adversarial_paths_and_symlinks(
    synthetic_h_release: Path,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "input_sec1"
    input_root.mkdir()
    outside = tmp_path / "outside_sec1"
    outside.mkdir()
    shutil.copytree(synthetic_h_release, outside / "inner")
    inside_real = input_root / "real_inside"
    inside_real.mkdir()
    shutil.copytree(synthetic_h_release, inside_real / "inner_h")
    (input_root / "sym_outside").symlink_to(outside)
    (input_root / "sym_inside").symlink_to(inside_real)

    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(input_root))
    headers = {"Authorization": "Bearer local-test-token"}
    with TestClient(app) as client:
        for bad_dir in ("bad\x00dir", "a/b\x00c", "bad\ndir", "   ", ".", "./", "sym_outside/inner"):
            r = client.post("/admin/releases/prepare", headers=headers, json={"directory": bad_dir})
            assert r.status_code in (400, 422), f"{bad_dir!r}: {r.status_code} {r.text}"
        r_ok = client.post("/admin/releases/prepare", headers=headers, json={"directory": "sym_inside/inner_h"})
        assert r_ok.status_code == 200, r_ok.text


@pytest.mark.tier5
def test_t5_sec_rate_limiter_sweep_throttling_multi_xff_and_gw_fallback(
    gateway_config_factory: Any,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from starlette.datastructures import Headers

    # T5-SEC-3: O(N) sweep throttling + bool / nan / inf rejection
    limiter = auth.LoginRateLimiter(max_attempts=8, window_seconds=300, max_tracked_ips=10_000)
    t0 = 1_000_000.0
    for i in range(10_000):
        limiter.record_failure(f"10.1.{i // 256}.{i % 256}", now=t0)

    prune_calls = 0
    orig_prune = limiter._prune

    def _spy_prune(key: str, now: float):
        nonlocal prune_calls
        prune_calls += 1
        return orig_prune(key, now)

    monkeypatch.setattr(limiter, "_prune", _spy_prune)
    for j in range(5):
        limiter.record_failure(f"172.17.0.{j}", now=t0 + 0.01)
    assert 10_000 <= prune_calls < 11_000, f"Expected throttled single sweep, got {prune_calls}"

    # Verify _sweep_expired removes expired IPs while preserving non-expired IPs at max_tracked_ips capacity
    sweep_lim = auth.LoginRateLimiter(max_attempts=2, window_seconds=60, max_tracked_ips=3)
    sweep_lim.record_failure("192.0.2.1", now=10.0)
    sweep_lim.record_failure("192.0.2.2", now=50.0)
    sweep_lim.record_failure("192.0.2.3", now=56.0)
    sweep_lim.record_failure("192.0.2.4", now=115.0)
    assert "192.0.2.3" in sweep_lim._failures
    assert "192.0.2.4" in sweep_lim._failures
    assert "192.0.2.1" not in sweep_lim._failures
    assert "192.0.2.2" not in sweep_lim._failures
    assert len(sweep_lim._failures) == 2

    for kwargs in (
        {"max_attempts": True},
        {"max_tracked_ips": True},
        {"window_seconds": True},
        {"window_seconds": float("nan")},
        {"window_seconds": float("inf")},
        {"window_seconds": float("-inf")},
    ):
        with pytest.raises(ValueError):
            auth.LoginRateLimiter(**kwargs)  # type: ignore[arg-type]

    # T5-SEC-4: Starlette multi-value Headers(raw=...) + ///_stcore/stream
    multi_xff = Headers(raw=[(b"x-forwarded-for", b"198.51.100.1"), (b"x-forwarded-for", b"203.0.113.99")])
    assert auth.extract_client_ip(multi_xff) == "203.0.113.99"
    multi_xri = Headers(raw=[(b"x-real-ip", b"198.51.100.2"), (b"x-real-ip", b"203.0.113.88")])
    assert auth.extract_client_ip(multi_xri) == "203.0.113.88"
    multi_fwd = Headers(raw=[(b"forwarded", b"for=198.51.100.3"), (b"forwarded", b"for=203.0.113.77;proto=https")])
    assert auth.extract_client_ip(multi_fwd) == "203.0.113.77"

    gateway_config_factory({"alice": "VerifyHeaders2026!"}, hash_mode="scrypt")
    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(tmp_path))
    with TestClient(app) as client:
        r_ws = client.get("/auth/verify", headers={"Accept": "text/html", "X-Forwarded-Uri": "///_stcore/stream"})
        assert r_ws.status_code == 401

    # T5-SEC-6: HMREC_GATEWAY_CONFIG is explicit and must NOT fall back to CWD .runtime/server/gateway.json
    cwd_dir = tmp_path / "cwd_fallback_test"
    (cwd_dir / ".runtime" / "server").mkdir(parents=True)
    (cwd_dir / ".runtime" / "server" / "gateway.json").write_text(
        json.dumps({"password_hashes": {"fallback_user": auth.hash_password("Secret123456!")}}),
        encoding="utf-8",
    )
    monkeypatch.chdir(cwd_dir)

    empty_env_cfg = tmp_path / "empty_env_gw.json"
    empty_env_cfg.write_text(json.dumps({"password_hashes": {}}), encoding="utf-8")
    monkeypatch.setenv("HMREC_GATEWAY_CONFIG", str(empty_env_cfg))
    assert auth.load_user_hashes() == {}

    corrupt_env_cfg = tmp_path / "corrupt_env_gw.json"
    corrupt_env_cfg.write_text("{broken json", encoding="utf-8")
    monkeypatch.setenv("HMREC_GATEWAY_CONFIG", str(corrupt_env_cfg))
    assert auth.load_user_hashes() == {}

    # Iter-2 GAP-1: Non-dict JSON in gateway.json ([], null, "abc") must not raise AttributeError or HTTP 500
    for idx, raw_payload in enumerate(("[]", "null", '"abc"')):
        non_dict_cfg = tmp_path / f"non_dict_gw_{idx}.json"
        non_dict_cfg.write_text(raw_payload, encoding="utf-8")
        monkeypatch.setenv("HMREC_GATEWAY_CONFIG", str(non_dict_cfg))
        assert auth.load_user_hashes() == {}
        app_nd = create_app(fake_registry, admin_token="local-test-token", input_root=str(tmp_path))
        with TestClient(app_nd) as client_nd:
            res_login = client_nd.post(
                "/login",
                data={"username": "alice", "password": "VerifyHeaders2026!"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                follow_redirects=False,
            )
            assert res_login.status_code == 200
            assert "Usuario o contraseña incorrectos" in res_login.text


@pytest.mark.tier5
def test_t5_sec_scrypt_constant_work_and_derived_secret_tamper(
    gateway_config_factory: Any,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib

    pwd = "ConstantWorkPass2026!"
    cfg_path = gateway_config_factory({"alice_scrypt": pwd}, hash_mode="scrypt")
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    data["password_hashes"]["bob_sha"] = hashlib.sha256(pwd.encode("utf-8")).hexdigest()
    data["password_hashes"]["carol_bad"] = "scrypt$n=1$r=1$p=1$00$00"
    cfg_path.write_text(json.dumps(data), encoding="utf-8")

    scrypt_calls: list[int] = []
    real_scrypt = hashlib.scrypt

    def _spy_scrypt(*args: Any, **kwargs: Any) -> bytes:
        scrypt_calls.append(1)
        return real_scrypt(*args, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", _spy_scrypt)
    app = create_app(fake_registry, admin_token="local-test-token", input_root=str(tmp_path))
    with TestClient(app) as client:
        for uname, upwd, expected_status in (
            ("alice_scrypt", pwd, 303),
            ("bob_sha", pwd, 303),
            ("unknown_user", pwd, 200),
            ("carol_bad", pwd, 200),
        ):
            scrypt_calls.clear()
            r = client.post(
                "/login",
                data={"username": uname, "password": upwd, "remember": "0"},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                follow_redirects=False,
            )
            assert r.status_code == expected_status
            assert len(scrypt_calls) == 1, f"{uname}: expected 1 scrypt call, got {len(scrypt_calls)}"
            if expected_status == 303:
                tok = r.cookies[auth.COOKIE_NAME]
                assert client.get("/auth/verify", cookies={auth.COOKIE_NAME: tok}).status_code == 200
                tampered = tok[:-1] + ("a" if tok[-1] != "a" else "b")
                assert client.get("/auth/verify", cookies={auth.COOKIE_NAME: tampered}).status_code == 401
            else:
                assert "Usuario o contraseña incorrectos" in r.text


@pytest.mark.tier5
def test_t5_img_mutant_isolation_and_http_404(
    synthetic_h_release: Path,
    synthetic_v2_release: tuple[Path, str],
    synthetic_image_zip: Path,
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # T5-IMG-1: bool max_bytes rejection
    for bad_mb in (True, False):
        with pytest.raises(ValueError):
            ImageCache(synthetic_image_zip, tmp_path / f"c_bool_{bad_mb}", max_bytes=bad_mb)

    # Truncated JPEG (SOI without EOI)
    trunc_zip = tmp_path / "trunc.zip"
    with zipfile.ZipFile(trunc_zip, "w") as zf:
        zf.writestr("images/000/0000000000.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF_NO_EOI")
    assert ImageCache(trunc_zip, tmp_path / "c_trunc").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    # Zip symlink 0o120000 with JPEG-bracketed payload
    sym_jpeg_zip = tmp_path / "sym_jpeg.zip"
    with zipfile.ZipFile(sym_jpeg_zip, "w") as zf:
        zi = zipfile.ZipInfo("images/000/0000000000.jpg")
        zi.create_system = 3
        zi.external_attr = 0o120777 << 16
        zf.writestr(zi, b"\xff\xd8/etc/passwd\xff\xd9")
    assert ImageCache(sym_jpeg_zip, tmp_path / "c_sym_j").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    # Zip directory entry
    dir_zip = tmp_path / "dir_entry.zip"
    with zipfile.ZipFile(dir_zip, "w") as zf:
        zi = zipfile.ZipInfo("images/000/0000000000.jpg")
        zi.create_system = 3
        zi.external_attr = 0o040755 << 16
        zf.writestr(zi, b"")
    assert ImageCache(dir_zip, tmp_path / "c_dir_e").read("0000000000") == (PLACEHOLDER, "image/svg+xml")

    # Spoofed file_size header smaller than actual decompressed payload (> max_bytes)
    spoof_zip = tmp_path / "spoof_size.zip"
    with zipfile.ZipFile(spoof_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("images/000/0000000000.jpg", b"\xff\xd8" + b"A" * 2000 + b"\xff\xd9")
    raw = bytearray(spoof_zip.read_bytes())
    cd_idx = raw.index(b"PK\x01\x02")
    raw[cd_idx + 24 : cd_idx + 28] = (10).to_bytes(4, "little")
    spoof_zip.write_bytes(bytes(raw))
    assert ImageCache(spoof_zip, tmp_path / "c_spoof", max_bytes=100).read("0000000000") == (
        PLACEHOLDER,
        "image/svg+xml",
    )

    # Pre-planted .partial symlink target remains untouched
    p_dir = tmp_path / "c_partial"
    p_dir.mkdir()
    canary = tmp_path / "canary_target.txt"
    canary.write_text("KEEP_ME", encoding="utf-8")
    (p_dir / "0000000000.jpg.partial").symlink_to(canary)
    body, mime = ImageCache(synthetic_image_zip, p_dir).read("0000000000")
    assert mime == "image/jpeg" and body.startswith(b"\xff\xd8")
    assert canary.read_text(encoding="utf-8") == "KEEP_ME"

    # Real activated create_app (h-* and v2-*) returns 404 for unknown article image
    monkeypatch.setenv("HMREC_IMAGE_ARCHIVE", str(synthetic_image_zip))
    monkeypatch.setenv("HMREC_IMAGE_CACHE", str(tmp_path / "api_img_cache"))
    v2_dir, _ = synthetic_v2_release
    for tag, rel_dir in (("h_404", synthetic_h_release), ("v2_404", v2_dir)):
        reg = FakeEventRegistry()
        client, _, _ = _prepare_and_activate(reg, rel_dir, tmp_path, tag=tag)
        with client:
            r404 = client.get("/articles/9999999999/image")
            assert r404.status_code == 404


@pytest.mark.tier5
def test_t5_ui_profile_switch_notices_non_dict_json_and_xss(
    synthetic_v2_release: tuple[Path, str],
    synthetic_image_zip: Path,
    e2e_image_cache_dir: Path,
) -> None:
    v2_dir, v2_id = synthetic_v2_release

    # T5-UI-1: Refresh + Ver detalle -> profile switch resets both detail and comparison;
    # and action notices (view/click/purchase) are preserved instead of overwritten by auto_refresh.
    adapter = InMemoryApiAdapter(v2_dir, image_zip=synthetic_image_zip, image_cache_dir=e2e_image_cache_dir)
    with ui_apptest_session(adapter, default_timeout=25) as app:
        assert not app.exception
        app.button(key="refresh").click().run()
        assert not app.exception
        assert "La selección se mantiene." in visible_text(app)

        view_btn = next(b for b in app.button if b.key and b.key.startswith("rec_view_"))
        view_btn.click().run()
        assert not app.exception
        txt_view = visible_text(app)
        assert "Detalle de la prenda:" in txt_view
        assert "Mostrando detalle de la prenda ART." in txt_view
        assert "Recomendaciones actualizadas con tu última selección." not in txt_view

        fav_btn = next(b for b in app.button if b.key and b.key.startswith("rec_click_"))
        fav_btn.click().run()
        assert not app.exception
        txt_fav = visible_text(app)
        assert "agregada a favoritos" in txt_fav
        assert "Recomendaciones actualizadas con tu última selección." not in txt_fav

        buy_btns = [b for b in app.button if b.key and b.key.startswith("rec_purchase_")]
        buy_btns[-1].click().run()
        assert not app.exception
        txt_buy = visible_text(app)
        assert "Compra simulada guardada." in txt_buy
        assert "cambiaron de posición" in txt_buy

        # Switch profile -> resets detail_article_id & comparison cleanly
        sel = next(s for s in app.selectbox if s.key == "profile")
        if len(sel.options) > 1:
            sel.select(sel.options[1]).run()
            assert not app.exception
            txt_sw = visible_text(app)
            assert "Detalle de la prenda:" not in txt_sw
            assert "cambiaron de posición" not in txt_sw
            assert "La selección se mantiene." not in txt_sw

    # T5-UI-2: 409, 503, valid non-dict JSON 200 ([], null), and malformed nested JSON across /catalog, /streams, /demo-profiles, /recommend, /events
    for bad_payload in (b"[]", b"null"):
        def _bad_cat(request: httpx.Request, payload: bytes = bad_payload) -> httpx.Response:
            if request.url.path == "/catalog":
                return httpx.Response(200, content=payload, headers={"content-type": "application/json"})
            return adapter.handle(request)

        with ui_apptest_session(_bad_cat, default_timeout=25) as app_c:
            assert not app_c.exception
            assert len(app_c.error) >= 1

        def _bad_rec(request: httpx.Request, payload: bytes = bad_payload) -> httpx.Response:
            if request.method == "POST" and request.url.path.endswith("/recommend"):
                return httpx.Response(200, content=payload, headers={"content-type": "application/json"})
            return adapter.handle(request)

        with ui_apptest_session(_bad_rec, default_timeout=25) as app_r:
            assert not app_r.exception
            assert len(app_r.error) >= 1

    # Malformed nested JSON: filters={"product_type_name": None} and recommend reason=["unhashable"]
    def _bad_nested_cat_and_reason(request: httpx.Request) -> httpx.Response:
        resp = adapter.handle(request)
        if request.url.path == "/catalog" and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            data["filters"] = {"product_type_name": None, "colour_group_name": ["Black"]}
            return httpx.Response(200, json=data)
        if request.method == "POST" and request.url.path.endswith("/recommend") and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            if data.get("items"):
                data["items"][0]["reason"] = ["unhashable"]
            return httpx.Response(200, json=data)
        return resp

    with ui_apptest_session(_bad_nested_cat_and_reason, default_timeout=25) as app_nested:
        assert not app_nested.exception
        assert not app_nested.error

    # Malformed nested JSON: /streams missing release_id or data_as_of
    for missing_field in ("release_id", "data_as_of"):
        def _missing_stream_key(request: httpx.Request, field: str = missing_field) -> httpx.Response:
            if request.url.path == "/streams":
                item = {
                    "stream_id": "s1",
                    "mode": "synthetic",
                    "release_id": v2_id,
                    "data_as_of": "2020-09-09",
                }
                item.pop(field)
                return httpx.Response(200, json={"items": [item]})
            return adapter.handle(request)

        with ui_apptest_session(_missing_stream_key, default_timeout=25) as app_stream_missing:
            assert not app_stream_missing.exception
            assert len(app_stream_missing.error) >= 1

    # Malformed nested JSON: /demo-profiles missing label
    def _missing_profile_label(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/demo-profiles"):
            return httpx.Response(200, json={"release_id": v2_id, "items": [{"customer_id": "u1"}]})
        return adapter.handle(request)

    with ui_apptest_session(_missing_profile_label, default_timeout=25) as app_prof_bad:
        assert not app_prof_bad.exception
        assert "perfiles de ejemplo no están disponibles" in visible_text(app_prof_bad).lower()

    # Iter-3 GAP-I3-1: Unhashable / int nested metadata across /catalog, /articles/details (with empty /catalog), and /demo-profiles examples
    def _bad_meta_catalog_transport(request: httpx.Request) -> httpx.Response:
        resp = adapter.handle(request)
        if request.url.path == "/catalog" and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            if data.get("items"):
                data["items"][0]["product_type_name"] = ["Dress"]
                data["items"][0]["colour_group_name"] = {"bad": 1}
                data["items"][0]["index_group_name"] = 123
            return httpx.Response(200, json=data)
        return resp

    with ui_apptest_session(_bad_meta_catalog_transport, default_timeout=25) as app_bad_cat_meta:
        assert not app_bad_cat_meta.exception
        assert not app_bad_cat_meta.error

    def _bad_meta_details_empty_cat_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/catalog":
            return httpx.Response(200, json={"release_id": v2_id, "total": 0, "items": [], "filters": {}})
        resp = adapter.handle(request)
        if request.url.path == "/articles/details" and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            for item in data.get("items", []):
                item["product_type_name"] = ["Dress"]
                item["colour_group_name"] = {"bad": 1}
                item["index_group_name"] = 123
                item["graphical_appearance_name"] = ["Solid"]
                item["prod_name"] = {"bad": 1}
                item["detail_desc"] = 123
            return httpx.Response(200, json=data)
        return resp

    with ui_apptest_session(_bad_meta_details_empty_cat_transport, default_timeout=25) as app_bad_det_meta:
        assert not app_bad_det_meta.exception
        assert not app_bad_det_meta.error
        det_btn = next(b for b in app_bad_det_meta.button if b.key and b.key.startswith("rec_view_0_"))
        det_btn.click().run()
        assert not app_bad_det_meta.exception
        assert not app_bad_det_meta.error
        assert "Detalle de la prenda:" in visible_text(app_bad_det_meta)

    def _bad_meta_demo_profiles_transport(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/demo-profiles"):
            return httpx.Response(
                200,
                json={
                    "release_id": v2_id,
                    "items": [
                        {
                            "customer_id": "u_bad_meta",
                            "label": "Perfil con metadatos corruptos",
                            "description": "Perfil de prueba resiliente.",
                            "examples": [
                                {"product_type_name": ["Dress"], "colour_group_name": "Black"},
                                {"product_type_name": 123, "colour_group_name": {"bad": 1}},
                            ],
                        }
                    ],
                },
            )
        return adapter.handle(request)

    with ui_apptest_session(_bad_meta_demo_profiles_transport, default_timeout=25) as app_bad_prof_meta:
        assert not app_bad_prof_meta.exception
        sel = next(s for s in app_bad_prof_meta.selectbox if s.key == "profile")
        assert len(sel.options) == 2
        sel.select(sel.options[1]).run()
        assert not app_bad_prof_meta.exception
        assert not app_bad_prof_meta.error
        assert "Compras de referencia:" in visible_text(app_bad_prof_meta)

    for err_status in (409, 503):
        def _err_events(request: httpx.Request, code: int = err_status) -> httpx.Response:
            if request.method == "POST" and request.url.path == "/events":
                return httpx.Response(code, json={"detail": "error"})
            return adapter.handle(request)

        with ui_apptest_session(_err_events, default_timeout=25) as app_ev:
            assert not app_ev.exception
            buy_btn = next(b for b in app_ev.button if b.key and b.key.startswith("rec_purchase_"))
            buy_btn.click().run()
            assert not app_ev.exception
            assert len(app_ev.error) >= 1

    # T5-UI-3: XSS escaping across prod_name, detail_desc, product_type_name, colour_group_name, article_id (including Ver detalle)
    xss_payload = "<script>alert(1)</script><img src=x onerror=alert(2)>"

    def _xss_fields_transport(request: httpx.Request) -> httpx.Response:
        resp = adapter.handle(request)
        if request.url.path in ("/catalog", "/articles/details") and resp.status_code == 200:
            data = json.loads(resp.content.decode("utf-8"))
            for item in data.get("items", []):
                item["prod_name"] = xss_payload
                item["detail_desc"] = xss_payload
                item["product_type_name"] = xss_payload
                item["colour_group_name"] = xss_payload
            return httpx.Response(200, json=data)
        return resp

    with ui_apptest_session(_xss_fields_transport, default_timeout=25) as app_xss:
        assert not app_xss.exception
        det_btn = next(b for b in app_xss.button if b.key and b.key.startswith("rec_view_0_"))
        det_btn.click().run()
        assert not app_xss.exception
        assert "Detalle de la prenda:" in visible_text(app_xss)
        # Ensure markdown blocks carrying XSS payload do NOT set allow_html=True, and raw HTML badges contain no raw <script>/<img
        found_xss_detail = False
        for md_block in app_xss.markdown:
            val = str(md_block.value)
            if xss_payload in val:
                found_xss_detail = True
                assert not md_block.proto.allow_html
            if "atelier-badge" in val:
                assert "<script>" not in val and "<img " not in val
        assert found_xss_detail


@pytest.mark.tier5
def test_t5_docs_link_checker_multibacktick_and_pipeline_runner_guards(tmp_path: Path) -> None:
    import sys

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import check_docs_links
    from hm_recommender.pipeline import runner

    # BUG-11: multi-backtick inline code spans must not yield false-positive broken links
    doc_root = tmp_path / "docs_repo"
    doc_root.mkdir()
    (doc_root / "README.md").write_text(
        "Example ``[fake](nope.md)`` and ```[fake2](nope2.md)``` and `single`.\n",
        encoding="utf-8",
    )
    rep_ok = check_docs_links.scan_docs(doc_root)
    assert rep_ok["broken_count"] == 0

    (doc_root / "README.md").write_text(
        "Example ``[fake](nope.md)`` and [real_broken](missing.md).\n",
        encoding="utf-8",
    )
    rep_bad = check_docs_links.scan_docs(doc_root)
    assert rep_bad["broken_count"] == 1
    assert rep_bad["broken_links"][0]["target"] == "missing.md"

    # Iter-2 GAP-3: line starting with triple-backtick inline span must NOT toggle code fence
    (doc_root / "README.md").write_text(
        "```inline``` and [broken](missing.md).\n",
        encoding="utf-8",
    )
    rep_inline_start = check_docs_links.scan_docs(doc_root)
    assert rep_inline_start["broken_count"] == 1
    assert rep_inline_start["broken_links"][0]["target"] == "missing.md"

    # Iter-3 GAP-I3-2: closing fence with trailing non-whitespace text must NOT close an open fenced block
    (doc_root / "README.md").write_text(
        "```markdown\n```inline``` text\n[example](not_a_real_file.md)\n```\n",
        encoding="utf-8",
    )
    rep_fence_trailing = check_docs_links.scan_docs(doc_root)
    assert rep_fence_trailing["broken_count"] == 0

    # BUG-12: pipeline runner rejects \x00 explicitly and guards output_dir under /artifacts when activate=True
    cfg_nul = tmp_path / "cfg_nul.json"
    cfg_nul.write_text(
        json.dumps({
            "dataset_dir": "/data/bad\x00dir",
            "output_dir": "/artifacts/out",
            "data_as_of": "2020-09-09",
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Pipeline path is invalid"):
        runner.build_configuration(cfg_nul, roots=(Path("/data"), Path("/artifacts")))

    cfg_bad_out = tmp_path / "cfg_bad_out.json"
    cfg_bad_out.write_text(
        json.dumps({
            "dataset_dir": "/data/ds",
            "output_dir": "/data/not_artifacts",
            "data_as_of": "2020-09-09",
            "activate": True,
        }),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="/artifacts"):
        runner.build_configuration(cfg_bad_out, roots=(Path("/data"), Path("/artifacts")))


@pytest.mark.tier5
def test_t5_discovery_empty_product_codes_and_weighted_live_click(
    fake_registry: FakeEventRegistry,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    v2_pkg = importlib.import_module("hm_recommender.v2.package")
    v2_ret = importlib.import_module("hm_recommender.v2.retrieval")
    v2_rank = importlib.import_module("hm_recommender.v2.ranker")
    v2_feat = importlib.import_module("hm_recommender.v2.features")
    rec_v2 = importlib.import_module("hm_recommender.api.recommend_v2")

    # 4 None product_code + 4 '' product_code + 4 duplicate non-empty product_codes ('pc_A' x2, 'pc_B' x2)
    pcodes: list[str | None] = [None] * 4 + [""] * 4 + ["pc_A", "pc_A", "pc_B", "pc_B"]
    articles_df = pl.DataFrame([
        {
            "article_id": f"{i:010d}",
            "product_code": pcodes[i],
            "prod_name": f"Piece {i}",
            "product_type_name": "T-shirt" if i % 2 == 0 else "Trousers",
            "product_group_name": "Garment Upper body" if i % 2 == 0 else "Garment Lower body",
            "colour_group_name": "Black" if i % 2 == 0 else "White",
            "graphical_appearance_name": "Solid",
            "index_group_name": "Ladieswear" if i < 8 else "Menswear",
            "department_no": "101",
            "garment_group_name": "Jersey Fancy",
            "detail_desc": f"Minimal garment {i}",
        }
        for i in range(12)
    ])
    customers_df = pl.DataFrame({
        "customer_id": ["u0", "u1", "u_hist"],
        "age": ["25", "35", "30"],
        "club_member_status": ["ACTIVE"] * 3,
        "fashion_news_frequency": ["Regularly", "NONE", "NONE"],
        "FN": ["1.0", None, None],
        "Active": ["1.0", "1.0", "1.0"],
    })
    tx_rows: list[tuple[str, str, str, float, int]] = []
    base = date(2020, 7, 25)
    for w in range(7):
        d = (base + timedelta(days=7 * w)).isoformat()
        tx_rows.append((d, "u0", "0000000008", 0.04, 2))
        tx_rows.append((d, "u1", "0000000010", 0.04, 1))
    tx_rows.append(("2020-09-12", "u_hist", "0000000000", 0.04, 2))
    tx_rows.append(("2020-09-12", "u_hist", "0000000008", 0.04, 2))
    for i in range(12):
        tx_rows.append(("2020-09-14", "u0", f"{i:010d}", 0.04, 2))

    tx_df = pl.DataFrame(
        tx_rows,
        schema=["t_dat", "customer_id", "article_id", "price", "sales_channel_id"],
        orient="row",
    ).with_columns(
        pl.col("t_dat").str.to_date(),
        pl.col("price").cast(pl.Float64),
        pl.col("sales_channel_id").cast(pl.Int8),
    )

    ds_root = tmp_path / "ds_empty_pc"
    ds_root.mkdir(parents=True, exist_ok=True)
    partitions = [
        write_partition(tx_df.to_arrow(), ds_root, "transactions/part.parquet"),
        write_partition(articles_df.to_arrow(), ds_root, "articles/part.parquet"),
        write_partition(customers_df.to_arrow(), ds_root, "customers/part.parquet"),
    ]
    ds_manifest = DatasetManifest(
        dataset_id="t5-empty-pcode",
        source_sha256="e" * 64,
        counts={"transactions": tx_df.height, "articles": articles_df.height, "customers": customers_df.height},
        min_date=date(2020, 7, 25),
        max_date=date(2020, 9, 14),
        partitions=partitions,
    )
    atomic_json(ds_root / "manifest.json", ds_manifest.model_dump(mode="json"))
    ds = DatasetManifest.model_validate_json((ds_root / "manifest.json").read_text())
    ds._root = ds_root.resolve()

    cutoff = date(2020, 9, 15)
    r_cfg = v2_ret.RetrievalConfig(
        history_limit=8,
        variant_limit=6,
        cooc_limit=6,
        latent_dim=2,
        latent_limit=6,
        content_limit=6,
        segment_pop_limit=8,
        global_pop_limit=12,
    )
    rk_cfg = v2_rank.RankerConfig(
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
    trained = v2_rank.train_sliding_ranker(
        ds, cutoff=cutoff, config=rk_cfg, retrieval_config=r_cfg, work_dir=tmp_path / "wk_epc"
    )
    manifest = v2_pkg.build_v2_release(
        ds,
        cutoff,
        tmp_path / "rel_epc_root",
        commit="a" * 40,
        retrieval_config=r_cfg,
        ranker_config=rk_cfg,
        trained_ranker=trained,
    )
    rel_dir = Path(manifest._root)

    empty_aids = {f"{i:010d}" for i in range(8)}
    pc_a_aids = {"0000000008", "0000000009"}
    pc_b_aids = {"0000000010", "0000000011"}

    # 1. HTTP /recommend mode='discovery' must preserve ALL empty/null product_code articles
    #    (killing M1_empty_pcode_collapsed: recommend_v2.py `if pcode:` -> `if True:`)
    client, _, _ = _prepare_and_activate(fake_registry, rel_dir, tmp_path, tag="rel_epc")
    with client:
        cold_resp = client.post(
            "/recommend",
            json={
                "customer_id": "cold_epc",
                "k": 10,
                "mode": "discovery",
                "preferences": {"index_group_name": "Ladieswear"},
            },
        )
        assert cold_resp.status_code == 200, cold_resp.text
        cold_items = cold_resp.json()["items"]
        cold_ids = [it["article_id"] for it in cold_items]
        assert len(cold_ids) == 10
        assert empty_aids.issubset(cold_ids)
        assert len(pc_a_aids & set(cold_ids)) == 1
        assert len(pc_b_aids & set(cold_ids)) == 1
        # All 8 Ladieswear empty-pcode articles must keep popular_for_segment in primary selection
        # (kills M1_empty_pcode_collapsed even with fallback top-up active)
        assert all(
            it["reason"] == "popular_for_segment"
            for it in cold_items
            if it["article_id"] in empty_aids
        )

        hist_resp = client.post("/recommend", json={"customer_id": "u_hist", "k": 9, "mode": "discovery"})
        assert hist_resp.status_code == 200, hist_resp.text
        hist_ids = [it["article_id"] for it in hist_resp.json()["items"]]
        assert len(hist_ids) == 9
        assert {"0000000000", "0000000008"}.isdisjoint(hist_ids)
        assert (empty_aids - {"0000000000"}).issubset(hist_ids)
        assert len(pc_a_aids & set(hist_ids)) == 1
        assert len(pc_b_aids & set(hist_ids)) == 1

    # 2. Weighted live click (weight=5.0 vs weight=1.0) ranking and Stage-2 pair_decay_score verification
    state = rec_v2.load_state(rel_dir)
    aid_click = "0000000005"
    aid_purch = "0000000009"
    pds_idx = v2_feat.V2_FEATURE_NAMES.index("pair_decay_score")
    captured_pds: list[float] = []
    orig_transform = state._feat_ctx.transform_online

    def _spy_transform(candidates_df, **kwargs):
        X, is_cold = orig_transform(candidates_df, **kwargs)
        aids = candidates_df["article_id"].to_list()
        if aid_click in aids:
            captured_pds.append(float(X[aids.index(aid_click), pds_idx]))
        return X, is_cold

    monkeypatch.setattr(state._feat_ctx, "transform_online", _spy_transform)

    res_w1 = state.recommend_stream(
        RecommendationRequest(customer_id="cold_w", k=10, mode="balanced"),
        cutoff=cutoff,
        live_events=[
            {"article_id": aid_click, "kind": "click", "weight": 1.0},
            {"article_id": aid_purch, "kind": "purchase", "weight": 1.0},
        ],
    )
    ids_w1 = [it.article_id for it in res_w1.items]
    assert ids_w1.index(aid_purch) < ids_w1.index(aid_click)

    res_w5 = state.recommend_stream(
        RecommendationRequest(customer_id="cold_w", k=10, mode="balanced"),
        cutoff=cutoff,
        live_events=[
            {"article_id": aid_click, "kind": "click", "weight": 5.0},
            {"article_id": aid_purch, "kind": "purchase", "weight": 1.0},
        ],
    )
    ids_w5 = [it.article_id for it in res_w5.items]
    assert ids_w5.index(aid_click) < ids_w5.index(aid_purch)

    assert len(captured_pds) == 2
    assert captured_pds[0] == pytest.approx(0.55, rel=1e-5)
    assert captured_pds[1] == pytest.approx(2.75, rel=1e-5)
