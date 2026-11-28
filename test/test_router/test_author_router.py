import uuid

import pytest

from src.schemas.author import CreateAuthorSagaResult, SAuthorCreate


async def _seed_author(author_repository, db_session, name: str = "Router Author"):
    author, _ = await author_repository.created(
        author_data=SAuthorCreate(name=name, books=[{"title": "Test Book"}]),
    )
    await db_session.flush()
    return author


@pytest.mark.asyncio
async def test_create_author_returns_201_and_payload(
    async_client, author_repository, db_session, mock_saga_starter,
):
    author = await _seed_author(author_repository, db_session, name="New Author")
    mock_saga_starter.create_author.return_value = CreateAuthorSagaResult(
        author_id=str(author.id),
        biography_created=False,
    )

    response = await async_client.post(
        "/api/v1/authors_books/",
        json={"name": "New Author", "books": [{"title": "Book 1"}]},
    )

    assert response.status_code == 201
    assert response.json()["id"] == str(author.id)
    assert response.json()["name"] == "New Author"


@pytest.mark.asyncio
async def test_find_all_returns_200_and_list(async_client, author_repository, db_session):
    author = await _seed_author(author_repository, db_session, name=f"List {uuid.uuid4().hex[:8]}")

    response = await async_client.get("/api/v1/authors_books/")

    assert response.status_code == 200
    names = [item["name"] for item in response.json()]
    assert author.name in names


@pytest.mark.asyncio
async def test_find_by_id_returns_200(async_client, author_repository, db_session):
    author = await _seed_author(author_repository, db_session)

    response = await async_client.get(f"/api/v1/authors_books/{author.id}")

    assert response.status_code == 200
    assert response.json()["id"] == str(author.id)
    assert response.json()["name"] == "Router Author"


@pytest.mark.asyncio
async def test_update_returns_200(async_client, author_repository, db_session):
    author = await _seed_author(author_repository, db_session)

    response = await async_client.put(
        f"/api/v1/authors_books/{author.id}",
        json={"name": "Updated Author", "books": [{"title": "Book 2"}]},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Author"


@pytest.mark.asyncio
async def test_delete_returns_204(async_client, author_repository, db_session):
    author = await _seed_author(author_repository, db_session)

    response = await async_client.delete(f"/api/v1/authors_books/{author.id}")

    assert response.status_code == 204
    assert response.text == ""

    missing = await async_client.get(f"/api/v1/authors_books/{author.id}")
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_find_by_id_not_found_maps_to_404(async_client):
    response = await async_client.get(f"/api/v1/authors_books/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["error_code"] == "Router_not_found"
