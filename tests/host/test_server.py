"""Server admission and public gateway boundaries without a Docker dependency."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import server_support as s
import server_gateway as g


class Admission(unittest.TestCase):
    def snapshot(self):
        return dict(system='Linux', architecture='x86_64', local_engine=True,
                    docker=dict(memory_bytes=16*2**30, cpus=4, architecture='x86_64'),
                    free_disk_bytes=100*2**30, docker_free_disk_bytes=100*2**30,
                    compose=True, buildx=True, running=[])

    def test_build_requires_dedicated_engine(self):
        snap=self.snapshot();snap['running']=[dict(memory_bytes=2**30)]
        with self.assertRaisesRegex(ValueError, 'dedicado'):s.admit(snap,'build')

    def test_shared_engine_admits_unrelated_containers_when_available_memory_suffices(self):
        snap=self.snapshot();snap['host_available_memory_bytes']=6*2**30
        snap['running']=[dict(project='other',service='web',memory_bytes=0)]
        s.admit(snap,'build',shared=True)
        snap['running'].append(dict(project='hmrec_existing',service='api',memory_bytes=4*2**30))
        with self.assertRaisesRegex(ValueError, 'activos'):s.admit(snap,'build',shared=True)
        s.admit(snap,'gateway',shared=True)

    def test_backup_accounts_for_services_and_job(self):
        snap=self.snapshot();snap['docker']['memory_bytes']=8*2**30
        snap['running']=[dict(memory_bytes=int(5.25*2**30))]
        with self.assertRaisesRegex(ValueError, 'RAM'):s.admit(snap,'backup')
        snap['docker']['memory_bytes']=16*2**30
        s.admit(snap,'backup')

    def test_unknown_limits_or_remote_engine_do_not_pass(self):
        for change in (dict(local_engine=False),dict(running=[dict(memory_bytes=0)]),dict(docker=None)):
            snap=self.snapshot();snap.update(change)
            with self.assertRaises(ValueError):s.admit(snap,'gateway')

    def test_restore_rejects_low_disk(self):
        snap=self.snapshot();snap['free_disk_bytes']=2**30
        with self.assertRaisesRegex(ValueError,'disco'):s.admit(snap,'restore')

    def test_build_checks_docker_storage_separately(self):
        snap=self.snapshot();snap['docker_free_disk_bytes']=2**30
        with self.assertRaisesRegex(ValueError,'Docker'):s.admit(snap,'build')
        snap['docker_free_disk_bytes']=None
        with self.assertRaisesRegex(ValueError,'Docker'):s.admit(snap,'build')

    def test_vpn_supernet_conflicts_but_default_route_does_not(self):
        s.check_routes([dict(dst='default',dev='eth0'),dict(dst='10.253.1.0/24',dev='br-ab')])
        with self.assertRaisesRegex(ValueError,'10.253'):s.check_routes([dict(dst='10.0.0.0/8',dev='tun0')])

    def test_doctor_handles_containers_without_labels(self):
        replies=['local','unix:///docker.sock',json.dumps(dict(MemTotal=16*2**30,NCPU=4,Architecture='arm64',ServerVersion='test')),
                 'v2.0','buildx','id',json.dumps([dict(Id='id',HostConfig=dict(Memory=0),Config=dict(Labels=None))])]
        with tempfile.TemporaryDirectory() as tmp,patch.object(s.platform,'system',return_value='Darwin'),patch.object(s,'run',side_effect=replies):
            report=s.inventory(Path(tmp))
        self.assertEqual(report['running'][0]['project'],'')
        self.assertEqual(report['running'][0]['memory_bytes'],0)


class Gateway(unittest.TestCase):
    def test_rejects_injection_and_nonpublic_names(self):
        for name in ('https://example.com','example.com {\nrespond x','localhost','127.0.0.1','*.example.com','-bad.example.com'):
            with self.subTest(name=name),self.assertRaises(ValueError):g.validate_domain(name)
        self.assertEqual(g.validate_domain('Rec.EXAMPLE.com'),'rec.example.com')

    def test_hash_goes_via_stdin_not_argv(self):
        with patch.object(g,'run',return_value='$2a$14$'+'A'*53) as call:
            digest=g.hash_password('correct horse battery staple')
        self.assertNotIn('correct horse', ' '.join(call.call_args.args[0]))
        self.assertEqual(call.call_args.kwargs['input'],'correct horse battery staple\n')
        self.assertTrue(digest.startswith('$2a$14$'))

    def test_all_paths_authenticated_via_forward_auth_and_auth_routes(self):
        config=g.caddyfile('team.example.com',{'ana':'$2a$14$'+'A'*53})
        self.assertNotIn('basic_auth',config)
        self.assertIn('@auth_routes path /login /logout',config)
        self.assertIn('reverse_proxy api:8000',config)
        self.assertIn('forward_auth api:8000',config)
        self.assertIn('uri /auth/verify',config)
        self.assertIn('reverse_proxy ui:8501',config)
        self.assertIn('header_up -Authorization',config)
        self.assertEqual(config.count('reverse_proxy'),2)
        self.assertLess(config.index('@auth_routes'),config.index('reverse_proxy api:8000'))
        self.assertLess(config.index('forward_auth api:8000'),config.index('reverse_proxy ui:8501'))
        tunnel_cfg=g.caddyfile('hm.alanmagno.com',{'ana':'$2a$14$'+'A'*53},tunnel=True)
        self.assertIn('http://hm.alanmagno.com {',tunnel_cfg)
        with self.assertRaises(ValueError):g.caddyfile('team.example.com',{})

    def test_configure_writes_salted_scrypt_password_hashes_and_validates_username(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            with patch.object(g,'run',return_value='$2a$14$'+'A'*53):
                with self.assertRaises(ValueError):
                    g.configure(root,'team.example.com','bad name',password='correct horse battery staple')
                g.configure(root,'team.example.com','ana',password='correct horse battery staple')
                state2=g.configure(root,'team.example.com','bob',password='correct horse battery staple')
            h_ana=state2['password_hashes']['ana']
            h_bob=state2['password_hashes']['bob']
            self.assertNotEqual(h_ana,h_bob)
            self.assertRegex(h_ana,r'^scrypt\$n=16384\$r=8\$p=1\$[0-9a-f]{32}\$[0-9a-f]{64}$')
            _,n_s,r_s,p_s,salt_hex,digest_hex=h_ana.split('$')
            derived=hashlib.scrypt(
                b'correct horse battery staple',
                salt=bytes.fromhex(salt_hex),
                n=int(n_s.split('=')[1]),
                r=int(r_s.split('=')[1]),
                p=int(p_s.split('=')[1]),
                maxmem=32*1024*1024,
                dklen=32,
            ).hex()
            self.assertEqual(derived,digest_hex)
            saved=json.loads((root/'.runtime/server/gateway.json').read_text())
            self.assertEqual(saved['password_hashes']['ana'],h_ana)
            self.assertEqual((root/'.runtime/server/gateway.json').stat().st_mode & 0o777,0o600)
            with patch.object(g,'run',return_value='$2a$14$'+'A'*53):
                removed=g.configure(root,'team.example.com','ana',remove=True)
            self.assertNotIn('ana',removed['users'])
            self.assertNotIn('ana',removed['password_hashes'])

    def test_private_atomic_files_and_spaces(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'with spaces'/'state.json'
            s.write_private(path,{'hash':'example'})
            self.assertEqual(json.loads(path.read_text()),{'hash':'example'})
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertFalse(list(path.parent.glob('*.partial*')))

    def test_gateway_corrupt_symlink_and_tunnel_override(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            server_dir = root / '.runtime' / 'server'
            server_dir.mkdir(parents=True, exist_ok=True)
            gw_path = server_dir / 'gateway.json'

            # 1. Symlinked gateway.json must be rejected in both configure() and compose() before reading/hashing
            target = root / 'outside.json'
            target.write_text(json.dumps({'domain': 'hm.example.com', 'users': {}}), encoding='utf-8')
            gw_path.symlink_to(target)
            with patch.object(g, 'run') as mock_run:
                with self.assertRaisesRegex(ValueError, 'enlace simbólico'):
                    g.configure(root, 'hm.example.com', 'ana', password='correct horse battery staple')
                mock_run.assert_not_called()
            with patch('subprocess.run') as mock_sub:
                with self.assertRaisesRegex(ValueError, 'enlace simbólico'):
                    g.compose(root, {'COMPOSE_PROJECT_NAME': 'hmrec_test'}, 'ps')
                mock_sub.assert_not_called()
            gw_path.unlink()

            # 2. Corrupt or malformed gateway.json must raise clean ValueError in configure() and compose()
            gw_path.write_text('{corrupt', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'corrupta'):
                g.configure(root, 'hm.example.com', 'ana', password='correct horse battery staple')
            with patch('subprocess.run') as mock_sub:
                with self.assertRaisesRegex(ValueError, 'corrupta'):
                    g.compose(root, {'COMPOSE_PROJECT_NAME': 'hmrec_test'}, 'ps')
                mock_sub.assert_not_called()
            gw_path.unlink()

            override_path = server_dir / 'gateway.override.json'
            malformed_states = [
                {'users': {}},
                {'domain': 'hm.example.com'},
                {'domain': 'hm.example.com', 'users': {'ana': '$2a$14$' + 'A' * 53}, 'password_hashes': None},
                {'domain': 'hm.example.com', 'users': {'ana': '$2a$14$' + 'A' * 53}, 'tunnel_network': 'bad\nnetwork'},
                {'domain': 'hm.example.com', 'users': {'ana': '$2a$14$' + 'A' * 53}, 'tunnel_network': 123},
            ]
            for idx, bad_state in enumerate(malformed_states):
                with self.subTest(case=idx, bad_state=bad_state):
                    gw_path.write_text(json.dumps(bad_state), encoding='utf-8')
                    with patch.object(g, 'run') as mock_run:
                        with self.assertRaises(ValueError):
                            g.configure(root, 'hm.example.com', 'ana', remove=True)
                        mock_run.assert_not_called()
                    with patch('subprocess.run') as mock_sub:
                        with self.assertRaises(ValueError):
                            g.compose(root, {'COMPOSE_PROJECT_NAME': 'hmrec_test'}, 'ps')
                        mock_sub.assert_not_called()
                    self.assertFalse(override_path.exists())
            gw_path.unlink()

            # 3. Valid tunnel_network configure() + compose() writes gateway.override.json with hm-gateway alias
            with patch.object(g, 'run', return_value='$2a$14$' + 'A' * 53):
                state = g.configure(
                    root,
                    'hm.alanmagno.com',
                    'ana',
                    password='correct horse battery staple',
                    tunnel_network='cf-tunnel-net',
                )
            self.assertEqual(state['tunnel_network'], 'cf-tunnel-net')
            with patch('subprocess.run') as mock_sub:
                g.compose(root, {'COMPOSE_PROJECT_NAME': 'hmrec_test'}, 'up', '-d')
            mock_sub.assert_called_once()
            cmd = mock_sub.call_args.args[0]
            env = mock_sub.call_args.kwargs['env']
            override_path = server_dir / 'gateway.override.json'
            self.assertTrue(override_path.is_file())
            self.assertIn(str(override_path), cmd)
            self.assertEqual(env['GATEWAY_BIND_IP'], '127.0.0.1')
            self.assertEqual(env['HMREC_APP_PROJECT'], 'hmrec_test')
            override_data = json.loads(override_path.read_text(encoding='utf-8'))
            self.assertEqual(
                override_data['services']['gateway']['networks']['tunnel']['aliases'],
                ['hm-gateway'],
            )
            self.assertEqual(
                override_data['networks']['tunnel'],
                {'external': True, 'name': 'cf-tunnel-net'},
            )


if __name__=='__main__':unittest.main()
