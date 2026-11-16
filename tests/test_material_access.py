# Settings are instantiated while importing the search service.
# ruff: noqa: E402
import os
import unittest
from contextlib import asynccontextmanager
from hashlib import sha256
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

for name in ("DATABASE_NAME", "DATABASE_USER", "DATABASE_PASSWORD"):
    os.environ.setdefault(name, "test")

from hackathon_alpha.config import settings
from hackathon_alpha.const import APP_SCHEMA_NAME
from hackathon_alpha.contracts import Label, Material, SearchRequest, SourceRef
from hackathon_alpha.repository import material_crud
from hackathon_alpha.repository.models import Base, MaterialFragmentModel, MaterialModel
from hackathon_alpha.service import query
from hackathon_alpha.service.entity_processors import create_fragments, create_materials
from hackathon_alpha.utils.rrf import calculate_rrf

QUERY_VECTOR = [1.0] + [0.0] * 1023


def material(number, title, embedding=None):
    source_id = UUID(int=number)
    return Material(
        material_id=f"articles:{source_id}",
        source_type="articles",
        source_id=source_id,
        title=title,
        embedding_text=title,
        embedding=embedding,
        preparation_version="test",
        text_hash="test",
    )


class SearchAccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_id_list_does_not_query_database(self):
        session = AsyncMock()
        self.assertEqual(await material_crud.get_materials_by_ids(session, []), {})
        session.execute.assert_not_awaited()

    async def test_material_removed_before_card_load_is_skipped_without_losing_other_scores(self):
        removed, kept = material(1, "removed"), material(2, "kept")
        hits = [(removed.material_id, 0.1), (kept.material_id, 0.2)]
        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=session)
        session.__aexit__ = AsyncMock(return_value=False)
        with (
            patch.object(query, "sessionLocal", return_value=session),
            patch.object(
                query.main_system_client,
                "create_embedding_query",
                AsyncMock(return_value=QUERY_VECTOR),
            ),
            patch.object(query, "material_vector_cosine_search", AsyncMock(return_value=hits)),
            patch.object(
                query, "material_fragment_vector_cosine_search", AsyncMock(return_value=hits)
            ),
            patch.object(
                query, "get_materials_by_ids", AsyncMock(return_value={kept.material_id: kept})
            ),
        ):
            ranked = await query.reciprocal_rank_fusion(SearchRequest(query="search"))
        expected_score = dict(calculate_rrf(hits, hits))[kept.material_id]
        self.assertEqual(ranked, [(kept, expected_score)])


@unittest.skipUnless(
    os.environ.get("RUN_DB_TESTS") == "1", "set RUN_DB_TESTS=1 for PostgreSQL tests"
)
class MaterialAccessDatabaseTests(unittest.IsolatedAsyncioTestCase):
    """Execute real pgvector queries in a separate schema, rolled back after each test."""

    async def asyncSetUp(self):
        self.engine = create_async_engine(settings.database_url, hide_parameters=True)
        self.addAsyncCleanup(self.engine.dispose)
        self.connection = await self.engine.connect()
        self.addAsyncCleanup(self.connection.close)
        await self.connection.begin()
        self.addAsyncCleanup(self.connection.rollback)
        self.schema = "test_material_access_" + uuid4().hex
        await self.connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
        await self.connection.execution_options(schema_translate_map={APP_SCHEMA_NAME: self.schema})
        await self.connection.run_sync(
            lambda connection: Base.metadata.create_all(
                connection,
                tables=[MaterialModel.__table__, MaterialFragmentModel.__table__],
            )
        )
        # Simulates the read interface of the existing VIEW, including catalog/open distinction.
        await self.connection.execute(
            text(f'''CREATE TABLE "{self.schema}".material_access (
                material_id text PRIMARY KEY,
                is_catalog_candidate boolean,
                is_open_access_candidate boolean
            )''')
        )
        self.session = AsyncSession(bind=self.connection, expire_on_commit=False)
        self.addAsyncCleanup(self.session.close)
        self.ids = {}
        fragments = []
        cases = [
            ("deleted", False),
            ("unpublished", False),
            ("closed", False),
            ("missing_access", False),
            ("unknown_access", None),
            ("paid", True),
            ("open", True),
            ("subscription", True),
            ("fragment_only", True),
        ]
        for index, (title, allowed) in enumerate(cases):
            vector = [1.0, index * 0.1] + [0.0] * 1022
            card = material(index + 1, title, None if title == "fragment_only" else vector)
            self.ids[title] = card.material_id
            self.session.add(MaterialModel(**card.model_dump(mode="json")))
            fragments.append(
                MaterialFragmentModel(
                    material_id=card.material_id,
                    fragment_order=0,
                    text=title,
                    embedding=vector,
                    preparation_version="test",
                    text_hash="test",
                    source_refs=[],
                )
            )
            if title != "missing_access":
                await self.connection.execute(
                    text(f'''INSERT INTO "{self.schema}".material_access
                        (material_id, is_catalog_candidate, is_open_access_candidate)
                        VALUES (:id, :allowed, :open)'''),
                    {"id": card.material_id, "allowed": allowed, "open": title == "open"},
                )
        await self.session.flush()
        self.session.add_all(fragments)
        self.session.add(
            MaterialFragmentModel(
                material_id=self.ids["open"],
                fragment_order=1,
                text="no embedding",
                embedding=None,
                preparation_version="test",
                text_hash="test",
                source_refs=[],
            )
        )
        await self.session.flush()

    async def test_material_hashes_are_independent_of_fragment_hashes(self):
        await self.session.execute(update(MaterialFragmentModel).values(text_hash="fragment-hash"))
        hashes = await material_crud.get_text_hashes_by_ids(self.session, list(self.ids.values()))
        self.assertEqual(hashes, {material_id: "test" for material_id in self.ids.values()})
        await self.session.execute(
            update(MaterialModel)
            .where(MaterialModel.material_id == self.ids["open"])
            .values(text_hash="material-without-fragments")
        )
        await self.session.execute(
            MaterialFragmentModel.__table__.delete().where(
                MaterialFragmentModel.material_id == self.ids["open"]
            )
        )
        hashes = await material_crud.get_text_hashes_by_ids(self.session, [self.ids["open"]])
        self.assertEqual(hashes[self.ids["open"]], "material-without-fragments")

    async def test_unchanged_material_updates_metadata_and_preserves_embedding_and_complexity(self):
        material_id = self.ids["paid"]
        digest = sha256(b"paid").hexdigest()
        await self.session.execute(
            update(MaterialModel)
            .where(MaterialModel.material_id == material_id)
            .values(text_hash=digest, embedding_model="original-model", complexity_score=0.6)
        )
        hashes = await material_crud.get_text_hashes_by_ids(self.session, [material_id])
        drafts = [
            dict(
                material_id=material_id,
                source_type="articles",
                source_id=material_id.split(":")[1],
                title="New title",
                description=None,
                topics=[Label(id=UUID(int=99), title="New topic")],
            )
        ]
        embedded, updates = create_materials(drafts, [("paid", False)], hashes)
        self.assertEqual(embedded, [])
        table = MaterialModel.__table__
        before = (
            (await self.session.execute(select(table).where(table.c.material_id == material_id)))
            .mappings()
            .one()
        )
        # A second row with a recalculated score exercises heterogeneous UPDATE batches.
        updates.append({"material_id": self.ids["open"], "complexity_score": 0.8})
        await material_crud.update_material_metadata(self.session, updates)
        after = (
            (await self.session.execute(select(table).where(table.c.material_id == material_id)))
            .mappings()
            .one()
        )
        self.assertEqual(after["title"], "New title")
        self.assertEqual(after["topics"][0]["id"], str(UUID(int=99)))
        self.assertEqual(list(after["embedding"]), list(before["embedding"]))
        self.assertEqual(after["embedding_model"], "original-model")
        self.assertEqual(after["complexity_score"], 0.6)
        score = await self.session.scalar(
            select(MaterialModel.complexity_score).where(
                MaterialModel.material_id == self.ids["open"]
            )
        )
        self.assertEqual(score, 0.8)

    async def test_unchanged_fragment_updates_references_without_insert_or_losing_text(self):
        material_id = self.ids["paid"]
        digest = sha256(b"paid").hexdigest()
        await self.session.execute(
            update(MaterialFragmentModel)
            .where(MaterialFragmentModel.material_id == material_id)
            .values(text_hash=digest, embedding_model="original-model")
        )
        # This helper uses a raw SQL schema name rather than schema_translate_map.
        with patch.object(material_crud, "APP_SCHEMA_NAME", self.schema):
            hashes = await material_crud.get_fragment_text_hashes_by_ids(
                self.session, [material_id]
            )
        ref = SourceRef(table="ArticleEmbedItems", id=UUID(int=99), fields=["HtmlContent"])
        embedded, updates, deleted = create_fragments(
            {material_id: [dict(text="paid", fragment_order=0, source_refs=[ref])]}, hashes
        )
        self.assertEqual(embedded, [])
        self.assertEqual(deleted, [])
        table = MaterialFragmentModel.__table__
        stmt = select(table).where(table.c.material_id == material_id)
        before = (await self.session.execute(stmt)).mappings().one()
        await material_crud.update_fragment_metadata(self.session, updates)
        after = (await self.session.execute(stmt)).mappings().one()
        self.assertEqual(after["source_refs"], [ref.model_dump(mode="json")])
        self.assertEqual(after["text"], before["text"])
        self.assertEqual(after["text_hash"], digest)
        self.assertEqual(after["embedding_model"], "original-model")
        self.assertEqual(list(after["embedding"]), list(before["embedding"]))

    async def test_material_search_filters_before_limit_and_keeps_paid_materials(self):
        hits = await material_crud.material_vector_cosine_search(
            self.session, QUERY_VECTOR, limit=2
        )
        self.assertEqual([item[0] for item in hits], [self.ids["paid"], self.ids["open"]])
        self.assertLess(hits[0][1], hits[1][1])
        all_hits = await material_crud.material_vector_cosine_search(self.session, QUERY_VECTOR)
        self.assertEqual(
            {item[0] for item in all_hits},
            {self.ids[title] for title in ("paid", "open", "subscription")},
        )

    async def test_fragment_search_uses_parent_access_and_is_independent_of_material_embedding(
        self,
    ):
        hits = await material_crud.material_fragment_vector_cosine_search(
            self.session, QUERY_VECTOR, limit=2
        )
        self.assertEqual([item[0] for item in hits], [self.ids["paid"], self.ids["open"]])
        all_hits = await material_crud.material_fragment_vector_cosine_search(
            self.session, QUERY_VECTOR
        )
        self.assertEqual(
            {item[0] for item in all_hits},
            {self.ids[title] for title in ("paid", "open", "subscription", "fragment_only")},
        )
        self.assertEqual(len(all_hits), 4)  # NULL fragment embeddings are excluded.

    async def test_card_load_rechecks_current_access(self):
        cards = await material_crud.get_materials_by_ids(self.session, list(self.ids.values()))
        self.assertEqual(
            set(cards),
            {self.ids[title] for title in ("paid", "open", "subscription", "fragment_only")},
        )
        await self.connection.execute(
            text(f'''UPDATE "{self.schema}".material_access
                SET is_catalog_candidate = false WHERE material_id = :id'''),
            {"id": self.ids["paid"]},
        )
        cards = await material_crud.get_materials_by_ids(self.session, list(cards))
        self.assertNotIn(self.ids["paid"], cards)

    async def test_rrf_returns_only_catalog_materials_from_both_searches(self):
        @asynccontextmanager
        async def session_factory():
            yield self.session

        with (
            patch.object(query, "sessionLocal", session_factory),
            patch.object(
                query.main_system_client,
                "create_embedding_query",
                AsyncMock(return_value=QUERY_VECTOR),
            ),
        ):
            ranked = await query.reciprocal_rank_fusion(SearchRequest(query="search"))
        self.assertEqual(
            {card.material_id for card, _score in ranked},
            {self.ids[title] for title in ("paid", "open", "subscription", "fragment_only")},
        )
