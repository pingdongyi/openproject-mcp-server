"""Exercise work package creation through FastMCP with a mocked OpenProject API."""

import os
import unittest
from unittest.mock import AsyncMock, patch

from fastmcp import Client

from src.client import OpenProjectAPIError, OpenProjectClient

with patch.dict(os.environ, {
    "OPENPROJECT_URL": "http://127.0.0.1:1",
    "OPENPROJECT_API_KEY": "isolated-test-key",
    "OPENPROJECT_PROXY": "",
    "LOG_LEVEL": "ERROR",
}), patch("dotenv.load_dotenv", return_value=False):
    from src.server import mcp


class WorkPackageCreationTests(unittest.IsolatedAsyncioTestCase):
    async def create(self, response, **options):
        upstream = OpenProjectClient("http://127.0.0.1:1", "isolated-test-key")
        form = {"payload": {"_links": {
            "status": {"href": "/api/v3/statuses/1"},
            "project": {"href": "/api/v3/projects/8"},
        }}}
        self.request = AsyncMock(side_effect=[form, response])
        fields = {"project_id": 8, "type_id": 1, "subject": "Test task", **options}
        with patch.object(upstream, "_request", self.request), patch(
            "src.tools.work_packages.get_client", return_value=upstream
        ):
            async with Client(mcp) as client:
                result = await client.call_tool("create_work_package", {"input": fields})
        self.assertEqual(
            [call.args[:2] for call in self.request.await_args_list],
            [("POST", "/work_packages/form"), ("POST", "/work_packages")],
        )
        return result.content[0].text

    async def test_requested_status_overrides_form_default_and_preserves_other_links(self):
        text = await self.create(
            {"id": 42, "subject": "Test task", "_links": {
                "status": {"title": "In Development", "href": "/api/v3/statuses/15"}
            }},
            status_id=15, priority_id=8, assignee_id=20,
        )
        for request in self.request.await_args_list:
            self.assertEqual(request.args[2]["_links"]["status"], {"href": "/api/v3/statuses/15"})
        links = self.request.await_args.args[2]["_links"]
        self.assertEqual(links["project"]["href"], "/api/v3/projects/8")
        self.assertEqual(links["priority"]["href"], "/api/v3/priorities/8")
        self.assertEqual(links["assignee"]["href"], "/api/v3/users/20")
        self.assertIn("**Status**: In Development", text)

    async def test_omitted_status_preserves_form_default(self):
        text = await self.create(
            {"id": 42, "subject": "Test task", "_embedded": {"status": {"name": "New"}}}
        )
        form, create = self.request.await_args_list
        self.assertNotIn("status", form.args[2]["_links"])
        self.assertEqual(create.args[2]["_links"]["status"]["href"], "/api/v3/statuses/1")
        self.assertIn("**Status**: New", text)

    async def test_rejected_status_does_not_retry_creation(self):
        text = await self.create(
            OpenProjectAPIError(422, "{}", "Status is not allowed"), status_id=15
        )
        self.assertIn("Status is not allowed", text)
