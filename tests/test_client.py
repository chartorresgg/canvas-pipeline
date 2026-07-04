"""Pruebas del CanvasClient: manejo de 2xx, paginación estricta,
reintentos ante rate-limit y API pública request()/get_by_sis_user_id."""

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("ACCESS_TOKEN", "token-de-prueba")

from canvas_toolkit import CanvasClient, CanvasAPIError  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None, links=None, text=None):
        self.status_code = status_code
        self._body = body
        self.headers = headers or {}
        self.links = links or {}
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self.url = "https://fake/api"

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


def make_client(responses):
    """CanvasClient cuyo session.request devuelve las respuestas dadas en orden."""
    client = CanvasClient(base_url="https://fake/api/v1/")
    iterator = iter(responses)
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return next(iterator)

    client.session.request = fake_request
    client._test_calls = calls
    return client


class TestHandleResponse(unittest.TestCase):
    def test_post_201_es_exito(self):
        """Un 201 Created debe devolver el JSON, no None (bug v2: solo aceptaba 200)."""
        client = make_client([FakeResponse(201, {"id": 99})])
        result = client.post("courses", data={"x": 1})
        self.assertEqual(result, {"id": 99})

    def test_204_sin_cuerpo_es_exito(self):
        client = make_client([FakeResponse(204, None)])
        result = client.put("courses/1", data={})
        self.assertEqual(result, {"success": True})

    def test_404_devuelve_none(self):
        client = make_client([FakeResponse(404, {"errors": "not found"})])
        self.assertIsNone(client.get("courses/999"))


class TestPaginate(unittest.TestCase):
    def test_sigue_el_link_next(self):
        pagina1 = FakeResponse(200, [{"id": 1}, {"id": 2}],
                               links={"next": {"url": "https://fake/api/v1/x?page=2"}})
        pagina2 = FakeResponse(200, [{"id": 3}])
        client = make_client([pagina1, pagina2])
        items = list(client.paginate("x"))
        self.assertEqual([i["id"] for i in items], [1, 2, 3])

    def test_pagina_intermedia_fallida_lanza_error(self):
        """strict=True (default): una página fallida nunca produce lista parcial silenciosa."""
        pagina1 = FakeResponse(200, [{"id": 1}],
                               links={"next": {"url": "https://fake/api/v1/x?page=2"}})
        pagina2 = FakeResponse(500, {"errors": "boom"})
        client = make_client([pagina1, pagina2])
        with self.assertRaises(CanvasAPIError) as ctx:
            list(client.paginate("x", operation="listar x"))
        self.assertEqual(ctx.exception.status_code, 500)
        self.assertIn("listar x", str(ctx.exception))

    def test_strict_false_conserva_comportamiento_anterior(self):
        pagina1 = FakeResponse(200, [{"id": 1}],
                               links={"next": {"url": "https://fake/api/v1/x?page=2"}})
        pagina2 = FakeResponse(500, {"errors": "boom"})
        client = make_client([pagina1, pagina2])
        items = list(client.paginate("x", strict=False))
        self.assertEqual(len(items), 1)


class TestRateLimit(unittest.TestCase):
    @patch("canvas_toolkit.client.time.sleep")
    def test_reintenta_tras_429(self, mock_sleep):
        client = make_client([
            FakeResponse(429, {"errors": "throttled"}, headers={"Retry-After": "0.1"}),
            FakeResponse(200, {"id": 5}),
        ])
        result = client.get("courses/5")
        self.assertEqual(result, {"id": 5})
        mock_sleep.assert_called_once()

    @patch("canvas_toolkit.client.time.sleep")
    def test_403_con_header_de_cuota_es_rate_limit(self, mock_sleep):
        client = make_client([
            FakeResponse(403, {"errors": "Rate Limit Exceeded"},
                         headers={"X-Rate-Limit-Remaining": "0"}),
            FakeResponse(200, {"ok": True}),
        ])
        result = client.get("courses/5")
        self.assertEqual(result, {"ok": True})

    def test_403_normal_no_se_reintenta(self):
        client = make_client([FakeResponse(403, {"errors": "unauthorized"})])
        self.assertIsNone(client.get("courses/5"))
        self.assertEqual(len(client._test_calls), 1)


class TestApiPublica(unittest.TestCase):
    def test_request_devuelve_response_cruda(self):
        client = make_client([FakeResponse(201, {"id": 7})])
        response = client.request("POST", "accounts/1/courses", json={"course": {}})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json(), {"id": 7})

    def test_get_by_sis_user_id_usa_lookup_exacto(self):
        client = make_client([FakeResponse(200, {"id": 42, "sis_user_id": "12345"})])
        result = client.get_by_sis_user_id("12345")
        self.assertEqual(result["id"], 42)
        _, url, _ = client._test_calls[0]
        self.assertIn("users/sis_user_id:12345", url)


if __name__ == "__main__":
    unittest.main()
