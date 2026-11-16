# Settings must receive test defaults before importing modules that create the engine.
# ruff: noqa: E402
import importlib
import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import httpx

# Tests replace the database and embedder calls; no external services are needed.
for name in ("DATABASE_NAME", "DATABASE_USER", "DATABASE_PASSWORD"):
    os.environ.setdefault(name, "test")

from hackathon_alpha.contracts import Label, Material, SearchRequest, UserRequest
from hackathon_alpha.repository import user_expertise_crud
from hackathon_alpha.repository.models import UserExpertise
from hackathon_alpha.service import onboarding, query

api = importlib.import_module("hackathon_alpha.api.app")
USER_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_USER_ID = UUID("22222222-2222-4222-8222-222222222222")
TOPIC_ID = UUID("33333333-3333-4333-8333-333333333333")


def material(number=1, complexity=0.5):
    source_id = UUID(int=number)
    return Material(
        material_id=f"articles:{source_id}",
        source_type="articles",
        source_id=source_id,
        title=f"Материал {number}",
        embedding_text="Текст",
        preparation_version="test",
        text_hash="test",
        complexity_score=complexity,
        topics=[Label(id=TOPIC_ID, title="Продажи")],
    )


def session_context():
    session = MagicMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.__aexit__ = AsyncMock(return_value=False)
    return session


class FrontendApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app, raise_app_exceptions=False),
            base_url="http://test",
        )
        self.pipeline = AsyncMock(return_value=[(material(), 0.125)])
        self.patch = patch.object(api, "pipeline", self.pipeline)
        self.patch.start()

    async def asyncTearDown(self):
        self.patch.stop()
        await self.client.aclose()

    async def test_invalid_search_returns_actionable_422_before_pipeline(self):
        cases = [
            ({"query": "Продажи"}, "user_id"),
            ({"query": "Продажи", "user_id": "invalid"}, "user_id"),
            ({"user_id": str(USER_ID)}, "query"),
            ({"query": "", "user_id": str(USER_ID)}, "query"),
            ({"query": " \t\n ", "user_id": str(USER_ID)}, "query"),
            ({"query": "я" * 301, "user_id": str(USER_ID)}, "query"),
        ]
        for params, field in cases:
            with self.subTest(params=params):
                response = await self.client.get("/api/search", params=params)
                self.assertEqual(response.status_code, 422)
                error = response.json()["error"]
                self.assertEqual(error["code"], "validation_error")
                self.assertEqual(error["fields"][0]["field"], field)
                self.assertTrue(error["fields"][0]["message"])
        self.pipeline.assert_not_awaited()

    async def test_selected_user_and_trimmed_query_reach_pipeline(self):
        response = await self.client.get(
            "/api/search", params={"query": "  Продажи  ", "user_id": str(USER_ID)}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user_id"], str(USER_ID))
        item = response.json()["items"][0]
        self.assertEqual(item["score"], 0.125)
        self.assertEqual(item["title"], "Материал 1")
        self.assertIn("Продажи", item["explanation"])
        self.pipeline.assert_awaited_once_with(
            UserRequest(request=SearchRequest(query="Продажи"), user_id=USER_ID)
        )

    async def test_both_selected_users_are_forwarded(self):
        for user_id in (USER_ID, OTHER_USER_ID):
            response = await self.client.get(
                "/api/search", params={"query": "Продажи", "user_id": str(user_id)}
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.pipeline.await_args.args[0].user_id, user_id)

    async def test_legacy_search_keeps_material_list(self):
        response = await self.client.get(
            "/search", params={"query": "Продажи", "uuid": str(USER_ID)}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["material_id"], material().material_id)

    async def test_users_endpoint_reads_profiles(self):
        users = [{"user_id": str(USER_ID), "profile_count": 3}]
        session = session_context()
        with (
            patch.object(api, "sessionLocal", return_value=session),
            patch.object(api, "get_demo_users", AsyncMock(return_value=users)) as fetch,
        ):
            response = await self.client.get("/api/users", params={"limit": 10})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"items": users})
        fetch.assert_awaited_once_with(session, limit=10)

    async def test_upstream_failures_have_distinct_statuses(self):
        request = httpx.Request("POST", "http://embedder/embeddings")
        cases = [
            (httpx.ReadTimeout("timeout", request=request), 504, "embedder_timeout"),
            (httpx.ConnectError("refused", request=request), 503, "embedder_unavailable"),
        ]
        for upstream_status, status, code in (
            (429, 503, "embedder_busy"),
            (500, 502, "embedder_error"),
        ):
            response = httpx.Response(upstream_status, request=request)
            cases.append(
                (
                    httpx.HTTPStatusError("upstream", request=request, response=response),
                    status,
                    code,
                )
            )
        for error, status, code in cases:
            with self.subTest(code=code), self.assertLogs(api.logger, level="WARNING"):
                self.pipeline.side_effect = error
                response = await self.client.get(
                    "/api/search", params={"query": "Продажи", "user_id": str(USER_ID)}
                )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["error"]["code"], code)

    async def test_internal_error_does_not_expose_traceback(self):
        self.pipeline.side_effect = ValueError("private database details")
        with self.assertLogs(api.logger, level="ERROR"):
            response = await self.client.get(
                "/api/search", params={"query": "Продажи", "user_id": str(USER_ID)}
            )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"]["code"], "internal_error")
        self.assertNotIn("private database details", response.text)


class PersonalizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_uuid_keys_match_material_labels(self):
        row = UserExpertise(
            user_id=USER_ID,
            taxonomy_type="topic",
            taxonomy_id=TOPIC_ID,
            completed_course_count=1,
            expertise_flag=1,
        )
        result = MagicMock()
        result.scalars.return_value.all.return_value = [row]
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        hierarchy = await user_expertise_crud.get_user_expertise_with_hierarchy(session, USER_ID)
        self.assertIs(hierarchy["topic"][str(TOPIC_ID)], row)

    async def test_pipeline_personalizes_order_and_preserves_scores(self):
        easy, hard = material(1, 0.1), material(2, 0.9)

        async def expertise(_session, user_id):
            flag = -1 if user_id == USER_ID else 1
            return {"tag": {}, "topic": {str(TOPIC_ID): UserExpertise(expertise_flag=flag)}}

        with (
            patch.object(
                query,
                "reciprocal_rank_fusion",
                AsyncMock(return_value=[(easy, 0.02), (hard, 0.02)]),
            ),
            patch.object(query, "sessionLocal", return_value=session_context()),
            patch.object(query, "get_user_expertise_with_hierarchy", side_effect=expertise),
        ):
            beginner = await query.pipeline(
                UserRequest(request=SearchRequest(query="Продажи"), user_id=USER_ID)
            )
            expert = await query.pipeline(
                UserRequest(request=SearchRequest(query="Продажи"), user_id=OTHER_USER_ID)
            )
        self.assertEqual(beginner[0][0].material_id, easy.material_id)
        self.assertEqual(expert[0][0].material_id, hard.material_id)
        self.assertGreater(beginner[0][1], beginner[1][1])

    async def test_unknown_user_has_neutral_ranking_and_limit_is_kept(self):
        candidates = [(material(i), 1 / i) for i in range(1, 13)]
        with (
            patch.object(query, "reciprocal_rank_fusion", AsyncMock(return_value=candidates)),
            patch.object(query, "sessionLocal", return_value=session_context()),
            patch.object(
                query,
                "get_user_expertise_with_hierarchy",
                AsyncMock(return_value={"tag": {}, "topic": {}}),
            ),
        ):
            ranked = await query.pipeline(
                UserRequest(request=SearchRequest(query="Продажи"), user_id=USER_ID)
            )
        self.assertEqual(ranked, candidates[:10])


class OnboardingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app, raise_app_exceptions=False),
            base_url="http://test",
        )
        self.session = session_context()
        self.factory = MagicMock(return_value=self.session)
        self.factory.begin.return_value = self.session
        self.patch = patch.object(api, "sessionLocal", self.factory)
        self.patch.start()

    async def asyncTearDown(self):
        self.patch.stop()
        await self.client.aclose()

    async def test_topics_come_from_catalog_with_real_ids(self):
        topics = [{"id": str(TOPIC_ID), "title": "Продажи"}]
        with patch.object(api, "get_onboarding_topics", AsyncMock(return_value=topics)):
            response = await self.client.get("/api/onboarding/topics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"items": topics})

    async def test_levels_save_without_courses_and_duplicate_topics_are_deduplicated(self):
        topics = [{"id": str(TOPIC_ID), "title": "Продажи"}]
        for level, flag in (("beginner", -1), ("intermediate", 0), ("advanced", 1)):
            with (
                self.subTest(level=level),
                patch.object(onboarding, "get_onboarding_topics", AsyncMock(return_value=topics)),
                patch.object(onboarding, "save_onboarding_expertise", AsyncMock()) as save,
            ):
                response = await self.client.put(
                    f"/api/users/{USER_ID}/expertise",
                    json={"topic_ids": [str(TOPIC_ID), str(TOPIC_ID)], "level": level},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["user_id"], str(USER_ID))
                self.assertEqual(response.json()["topic_ids"], [str(TOPIC_ID)])
                self.assertEqual(response.json()["expertise_flag"], flag)
                save.assert_awaited_once_with(self.session, USER_ID, [TOPIC_ID], flag)
                self.factory.begin.assert_called()

    async def test_invalid_answers_do_not_write(self):
        cases = [
            {"topic_ids": [], "level": "beginner"},
            {"topic_ids": ["invalid"], "level": "beginner"},
            {"topic_ids": [str(TOPIC_ID)], "level": "unknown"},
            {"topic_ids": [str(TOPIC_ID)]},
        ]
        with patch.object(api, "save_user_onboarding", AsyncMock()) as save:
            for answers in cases:
                with self.subTest(answers=answers):
                    response = await self.client.put(
                        f"/api/users/{USER_ID}/expertise", json=answers
                    )
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(response.json()["error"]["code"], "validation_error")
            save.assert_not_awaited()

    async def test_unknown_catalog_topic_is_rejected_before_write(self):
        with (
            patch.object(onboarding, "get_onboarding_topics", AsyncMock(return_value=[])),
            patch.object(onboarding, "save_onboarding_expertise", AsyncMock()) as save,
        ):
            response = await self.client.put(
                f"/api/users/{USER_ID}/expertise",
                json={"topic_ids": [str(TOPIC_ID)], "level": "advanced"},
            )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["fields"][0]["field"], "topic_ids")
        save.assert_not_awaited()
