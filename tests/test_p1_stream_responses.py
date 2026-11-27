"""Offline regression for the Responses SSE transport. No external API."""
import json
from unittest.mock import patch

import pytest
import requests

from demo_server.responses_adapter import post_responses


PROVIDER = {'model': 'mock', 'key': 'test-secret', 'endpoint': 'https://example.com/v1/responses'}


class FakeStream:
    status_code = 200
    headers = {'Content-Type': 'text/event-stream; charset=utf-8'}

    def __init__(self, events, *, json_body=None):
        self.events = events
        self.json_body = json_body
        self.closed = False

    def raise_for_status(self):
        pass

    def iter_lines(self, **kw):
        yield b': keepalive'
        yield b''
        for event in self.events:
            if isinstance(event, Exception):
                raise event
            if isinstance(event, str):
                yield ('data: ' + event).encode()
            else:
                yield ('event: ' + event['type']).encode()
                yield ('data: ' + json.dumps(event)).encode()
            yield b''

    def json(self):
        return self.json_body

    def close(self):
        self.closed = True


def delta(text):
    return {'type': 'response.output_text.delta', 'output_index': 0, 'content_index': 0, 'delta': text}


def done(text):
    return {'type': 'response.output_text.done', 'output_index': 0, 'content_index': 0, 'text': text}


def completed(body=None):
    return {'type': 'response.completed', 'response': body or {'status': 'completed', 'output': []}}


def test_stream_complete_explicit_stage_and_no_duplicate_post():
    response = FakeStream([delta('{"ok":'), delta('true}'), done('{"ok":true}'), completed()])
    with patch('demo_server.responses_adapter.requests.post', return_value=response) as post:
        assert post_responses(PROVIDER, 'test', [], stage='guided', language='en') == {'ok': True}
        assert post.call_count == 1
        assert post.call_args.kwargs['stream'] is True
        assert post.call_args.kwargs['json']['stream'] is True
        assert post.call_args.kwargs['json']['max_output_tokens'] == 8192
        assert post.call_args.kwargs['json']['reasoning']['effort'] == 'max'
    assert response.closed


def test_complete_body_without_text_delta():
    response = FakeStream([completed({'status': 'completed', 'output_text': '{"ok":true}'})])
    with patch('demo_server.responses_adapter.requests.post', return_value=response):
        assert post_responses(PROVIDER, 'test', []) == {'ok': True}
    assert response.closed


@pytest.mark.parametrize('events', [
    [delta('{"ok":true}'), '[DONE]'],
    [delta('{"ok":true}'), done('{"ok":true}')],
    [delta('{"ok":true}'), requests.exceptions.ChunkedEncodingError('disconnect')],
    [delta('{"ok":true}'), {'type': 'response.incomplete'}],
    [delta('{"ok":true}'), done('{"ok":false}'), completed()],
    [completed({'status': 'incomplete', 'output_text': '{"ok":true}'})],
])
def test_unfinished_or_inconsistent_stream_never_replayed_or_accepted(events):
    response = FakeStream(events)
    with patch('demo_server.responses_adapter.requests.post', return_value=response) as post:
        with pytest.raises((ValueError, requests.RequestException)):
            post_responses(PROVIDER, 'test', [])
        assert post.call_count == 1
    assert response.closed


def test_json_body_from_gateway_without_additional_call():
    response = FakeStream([], json_body={'status': 'completed', 'output_text': '{"ok":true}'})
    response.headers = {'Content-Type': 'application/json'}
    with patch('demo_server.responses_adapter.requests.post', return_value=response) as post:
        assert post_responses(PROVIDER, 'test', []) == {'ok': True}
        assert post.call_count == 1
    assert response.closed


def test_operator_can_disable_streaming_explicitly():
    response = FakeStream([], json_body={'status': 'completed', 'output_text': '{"ok":true}'})
    with patch('demo_server.responses_adapter.requests.post', return_value=response) as post:
        assert post_responses(dict(PROVIDER, stream_responses=False), 'test', []) == {'ok': True}
        assert post.call_args.kwargs['stream'] is False
        assert 'stream' not in post.call_args.kwargs['json']
    assert response.closed
