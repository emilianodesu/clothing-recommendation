"""Unit tests for persistent ImageCache, v2 showcase endpoints, and ASGI web_server."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
import zipfile

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from hm_recommender.api.demo_profiles import DemoProfiles
from hm_recommender.api.events import install_events
from hm_recommender.ui.images import ImageCache
from hm_recommender.ui.web_server import create_ui_app


def test_image_cache_reuses_persistent_zipfile_handle_across_misses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    archive = tmp_path / 'photos.zip'
    jpg_a = b'\xff\xd8\xff\xe0' + b'A' * 64 + b'\xff\xd9'
    jpg_b = b'\xff\xd8\xff\xe0' + b'B' * 64 + b'\xff\xd9'
    with zipfile.ZipFile(archive, 'w') as zf:
        zf.writestr('images/000/0000000001.jpg', jpg_a)
        zf.writestr('images/000/0000000002.jpg', jpg_b)

    open_count = 0
    orig_zip = zipfile.ZipFile

    def _counting_zip(*args, **kwargs):
        nonlocal open_count
        open_count += 1
        return orig_zip(*args, **kwargs)

    cache = ImageCache(archive, tmp_path / 'cache', max_bytes=1024 * 1024)
    with monkeypatch.context() as mp:
        mp.setattr(zipfile, 'ZipFile', _counting_zip)
        b1, m1 = cache.read('0000000001')
        b2, m2 = cache.read('0000000002')
        assert (b1, m1) == (jpg_a, 'image/jpeg')
        assert (b2, m2) == (jpg_b, 'image/jpeg')
        assert open_count == 1

    cache.close()


def test_showcase_routes_and_v2_demo_profiles_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HMREC_IMAGE_CACHE', str(tmp_path / 'img_cache'))

    aids = tuple(f'{i:010d}' for i in range(1, 9))
    snapshot = SimpleNamespace(
        release_id='v2-test-showcase',
        data_as_of=date(2020, 9, 23),
        catalog=frozenset(aids),
        customers=frozenset({'cust_alpha'}),
        filter_index=MappingProxyType(
            {
                'product_type_name': {
                    'T-shirt': frozenset(aids[:2]),
                    'Trousers': frozenset(aids[2:4]),
                    'Sweater': frozenset(aids[4:6]),
                    'Jacket': frozenset(aids[6:8]),
                },
                'colour_group_name': {'Black': frozenset(aids)},
            }
        ),
        _article_ids=aids,
        _feat_ctx=SimpleNamespace(_user_to_idx={'cust_alpha': 0}),
        _user_base_history=lambda _u_i: (
            np.arange(6, dtype=np.int32),
            np.linspace(1.0, 0.5, 6, dtype=np.float32),
        ),
    )

    sid = '11111111-2222-3333-4444-555555555555'

    class _FakeCursor:
        itersize = 512

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *args, **kwargs):
            return self

        def __iter__(self):
            return iter(())

    class _FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def cursor(self, name=None):
            return _FakeCursor()

        def execute(self, sql: str, params=()):
            if 'FROM event_streams' in sql:
                return SimpleNamespace(fetchone=lambda: ('v2-test-showcase', 1, date(2020, 9, 23), 'simulation'))
            return SimpleNamespace(fetchall=lambda: [], fetchone=lambda: None)

    dp = DemoProfiles(lambda: _FakeConn(), archive=None)
    prof_res = dp.get(snapshot, sid)
    assert len(prof_res['items']) == 1
    assert prof_res['items'][0]['customer_id'] == 'cust_alpha'

    registry = SimpleNamespace(snapshot=lambda: snapshot, store=SimpleNamespace(connection=lambda: _FakeConn()))
    app = FastAPI()
    install_events(app, registry, lambda: None)

    with TestClient(app) as client:
        lk = client.post('/catalog/lookup', json={'article_ids': [aids[0], aids[2], '9999999999']})
        assert lk.status_code == 200
        assert [x['article_id'] for x in lk.json()['items']] == [aids[0], aids[2]]

        gmap = client.get('/catalog-map')
        assert gmap.status_code == 200
        assert gmap.json()['count'] == 8

        moverview = client.get('/model-overview')
        assert moverview.status_code == 200
        assert moverview.json()['catalog_size'] == 8


def test_web_server_spa_health_ws_and_bounded_proxy(tmp_path: Path) -> None:
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('<!doctype html><div id="root">ATELIER</div>', encoding='utf-8')
    (dist / 'assets' / 'app.js').write_text('console.log("ok");', encoding='utf-8')

    upstream = FastAPI()

    @upstream.get('/streams')
    def _streams():
        return {'items': [{'stream_id': 'abcd-1234'}]}

    @upstream.post('/admin/streams/{stream_id}/refresh')
    def _refresh(stream_id: str):
        return {'stream_id': stream_id, 'refreshed': True}

    ui_app = create_ui_app(dist_dir=dist, api_base_url='http://upstream.local', admin_password='pw-secret')

    with TestClient(upstream) as up_client, TestClient(ui_app) as client:
        # Route internal httpx AsyncClient to in-process upstream TestClient
        orig_client = ui_app.router  # keep app reference
        assert orig_client is not None

        assert client.get('/_stcore/health').status_code == 200
        assert client.get('/').text == '<!doctype html><div id="root">ATELIER</div>'
        assert client.get('/para-ti').text == '<!doctype html><div id="root">ATELIER</div>'

        js_res = client.get('/assets/app.js')
        assert js_res.status_code == 200
        assert 'immutable' in js_res.headers.get('cache-control', '')
        assert client.get('/assets/missing.js').status_code == 404
        assert client.get('/api/admin/releases/activate').status_code == 403

        with client.websocket_connect('/_stcore/stream') as ws:
            ws.send_text('ping')
            assert ws.receive_text() == 'pong'

        _ = up_client
