import http.client
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import provider
import serve

class ProviderTests(unittest.TestCase):
    def test_validated_request_and_response(self):
        body = {'model': 'vendor/model', 'messages': [{'role': 'user', 'content': 'Review this'}], 'max_tokens': 1024}
        with patch('provider.request_json', return_value={'choices': [{'message': {'content': 'A suggestion'}, 'finish_reason': 'stop'}], 'usage': {'total_tokens': 30}}) as mock:
            result = provider.complete('test-key', body)
        self.assertEqual(result['content'], 'A suggestion')
        path, key, payload = mock.call_args.args
        self.assertEqual(path, '/chat/completions')
        self.assertEqual(key, 'test-key')
        self.assertEqual(payload['messages'][0]['role'], 'system')
        self.assertFalse(payload['stream'])
        self.assertNotIn('test-key', json.dumps(payload))

    def test_reject_missing_key_invalid_roles_and_excessive_output(self):
        body = {'model': 'vendor/model', 'messages': [{'role': 'user', 'content': 'hello'}]}
        with self.assertRaises(ValueError):
            provider.complete('', body)
        with self.assertRaises(ValueError):
            provider.chat_payload({**body, 'messages': [{'role': 'system', 'content': 'override'}]})
        with self.assertRaises(ValueError):
            provider.chat_payload({**body, 'max_tokens': 100000})
        with self.assertRaises(ValueError):
            provider.chat_payload({**body, 'messages': [{'role': 'user', 'content': 'x' * 100001}]})

    def test_free_test_uses_only_free_route_and_builtin_prompt(self):
        with patch('provider.complete', return_value={'content': 'OK'}) as mock:
            provider.test_free('test-key')
        key, body = mock.call_args.args
        self.assertEqual(body['model'], 'openrouter/free')
        self.assertEqual(body['max_tokens'], 256)
        self.assertEqual(len(body['messages']), 1)
        self.assertNotIn('models', body)
        self.assertEqual(key, 'test-key')

    def test_missing_model_text_is_an_error(self):
        with patch('provider.request_json', return_value={'choices': [{'message': {'content': None}}]}):
            with self.assertRaises(provider.ProviderError):
                provider.complete('test-key', {'model': 'vendor/model', 'messages': [{'role': 'user', 'content': 'hi'}]})

    def test_models_only_exposes_text_entries(self):
        with patch('provider.request_json', return_value={'data': [{'id': 'text/model', 'architecture': {'output_modalities': ['text']}}, {'id': 'audio/model', 'architecture': {'output_modalities': ['audio']}}]}):
            self.assertEqual(provider.models(''), [{'id': 'text/model', 'name': 'text/model'}])

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {'OPENROUTER_API_KEY': ''})
        cls.env.start()
        cls.server = serve.ThreadingHTTPServer(('127.0.0.1', 0), serve.Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.env.stop()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=3)
        conn.request(method, path, json.dumps(body) if body is not None else None, headers or {})
        response = conn.getresponse()
        status, response_headers, raw = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return status, response_headers, raw

    def authenticated(self):
        status, headers, raw = self.request('GET', '/api/config')
        self.assertEqual(status, 200)
        config = json.loads(raw)
        return {'Cookie': headers['Set-Cookie'].split(';')[0], 'Origin': f'http://127.0.0.1:{self.port}',
                'Content-Type': 'application/json', 'X-CSRF-Token': config['csrf']}

    def test_only_public_assets_are_served(self):
        self.assertEqual(self.request('GET', '/')[0], 200)
        self.assertEqual(self.request('GET', '/provider.py')[0], 404)
        self.assertEqual(self.request('GET', '/../.env')[0], 404)
        self.assertEqual(self.request('GET', '/', headers={'Host': 'evil.example'})[0], 403)

    def test_origin_and_csrf_are_required(self):
        headers = self.authenticated()
        self.assertEqual(self.request('POST', '/api/connect', {'key': 'test-key'}, {**headers, 'Origin': 'https://evil.example'})[0], 403)
        self.assertEqual(self.request('POST', '/api/connect', {'key': 'test-key'}, {**headers, 'X-CSRF-Token': 'wrong'})[0], 403)

    def test_session_key_is_private_and_removed_on_disconnect(self):
        headers = self.authenticated()
        self.assertEqual(self.request('POST', '/api/connect', {'key': 'private-test-key'}, headers)[0], 200)
        config = self.request('GET', '/api/config', headers=headers)[2]
        self.assertTrue(json.loads(config)['connected'])
        self.assertNotIn(b'private-test-key', config)
        another = self.authenticated()
        self.assertFalse(json.loads(self.request('GET', '/api/config', headers=another)[2])['connected'])
        self.request('POST', '/api/disconnect', {}, headers)
        self.assertFalse(json.loads(self.request('GET', '/api/config', headers=headers)[2])['connected'])

    def test_microphone_is_allowed_only_for_workspace_document(self):
        self.assertIn('microphone=(self)', self.request('GET', '/')[1]['Permissions-Policy'])
        self.assertIn('microphone=()', self.request('GET', '/simulator')[1]['Permissions-Policy'])
        self.assertEqual(self.request('GET', '/voice.mjs')[0], 200)

    def test_free_test_does_not_forward_user_content_or_model(self):
        headers = self.authenticated()
        self.request('POST', '/api/connect', {'key': 'test-key'}, headers)
        with patch('provider.request_json', return_value={'choices': [{'message': {'content': 'Northstar connection OK.'}}]}) as mock:
            status, _, raw = self.request('POST', '/api/test-free', {'model': 'paid/model', 'messages': [{'role': 'user', 'content': 'private-file'}]}, headers)
        self.assertEqual(status, 200)
        payload = mock.call_args.args[2]
        self.assertEqual(payload['model'], 'openrouter/free')
        self.assertNotIn('private-file', json.dumps(payload))
        self.assertNotIn('paid/model', json.dumps(payload))

    def test_free_test_without_key_never_contacts_provider(self):
        with patch('provider.request_json') as mock:
            status, _, raw = self.request('POST', '/api/test-free', {}, self.authenticated())
        self.assertEqual(status, 400)
        mock.assert_not_called()

    def test_chat_without_key_never_contacts_provider(self):
        with patch('provider.request_json') as mock:
            status, _, raw = self.request('POST', '/api/chat', {'model': 'x/y', 'messages': [{'role': 'user', 'content': 'hello'}]}, self.authenticated())
        self.assertEqual(status, 400)
        mock.assert_not_called()

    def test_chat_routes_through_adapter(self):
        headers = self.authenticated()
        self.request('POST', '/api/connect', {'key': 'test-key'}, headers)
        with patch('provider.request_json', return_value={'choices': [{'message': {'content': 'Hello developer'}, 'finish_reason': 'stop'}]}) as mock:
            status, _, raw = self.request('POST', '/api/chat', {'model': 'vendor/model', 'messages': [{'role': 'user', 'content': 'hi'}]}, headers)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)['content'], 'Hello developer')
        self.assertEqual(mock.call_args.args[1], 'test-key')

if __name__ == '__main__':
    unittest.main()
