import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.requests import Request

from src.api.main import require_admin_access


class SecurityAccessTests(unittest.TestCase):
    def _make_request(self, host, headers=None):
        header_list = []
        if headers:
            header_list = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
        scope = {
            "type": "http",
            "method": "GET",
            "path": "/api/config",
            "headers": header_list,
            "client": (host, 1234),
            "server": ("testserver", 80),
            "scheme": "http",
        }
        return Request(scope)

    def test_localhost_request_is_allowed(self):
        request = self._make_request("127.0.0.1")
        self.assertIsNone(require_admin_access(request))

    def test_remote_request_without_token_is_rejected(self):
        request = self._make_request("example.com")
        with self.assertRaises(HTTPException):
            require_admin_access(request)

    def test_remote_request_with_valid_token_is_allowed(self):
        with patch.dict(os.environ, {"ADMIN_API_TOKEN": "super-secret"}, clear=False):
            request = self._make_request(
                "example.com",
                headers={"x-admin-token": "super-secret"},
            )
            self.assertIsNone(require_admin_access(request))


if __name__ == "__main__":
    unittest.main()
