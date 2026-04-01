import asyncio
import time

import httpx
from loguru import logger

from calc_basket import calc_numb_basket
from common_data import HEADERS
from models import Item


def _build_card_url(product_id: int) -> str:
    """Собирает URL карточки товара WB в формате card.json."""
    short_id = product_id // 100000
    part = product_id // 1000
    basket = calc_numb_basket(short_id=short_id)
    return (
        f"https://basket-{basket}.wbbasket.ru/"
        f"vol{short_id}/part{part}/{product_id}/info/ru/card.json"
    )


async def _fetch_one_card(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    product_id: int,
    max_retries: int,
) -> dict | None:
    """Запрашивает card.json для одного товара с ретраями."""
    url = _build_card_url(product_id=product_id)

    for attempt in range(1, max_retries + 1):
        try:
            async with semaphore:
                response = await client.get(url)
            if response.status_code == 200:
                return response.json()
        except httpx.RequestError:
            pass

        await asyncio.sleep(0.35 * attempt)

    return None


async def _fetch_one_card_with_index(
    client: httpx.AsyncClient,
    semaphore: asyncio.Semaphore,
    index: int,
    product_id: int,
    max_retries: int,
) -> tuple[int, dict | None]:
    """Обертка над загрузкой карточки, сохраняет исходный индекс товара."""
    card_data = await _fetch_one_card(
        client=client,
        semaphore=semaphore,
        product_id=product_id,
        max_retries=max_retries,
    )
    return index, card_data


def _option_value(option: dict) -> str | None:
    """Возвращает значение характеристики (value или variable_values)."""
    value = option.get("value")
    if value is not None and str(value).strip():
        return str(value)

    variable_values = option.get("variable_values")
    if isinstance(variable_values, list) and variable_values:
        return "; ".join(str(v) for v in variable_values if v is not None)

    return None


def _characteristics_human_readable(card_data: dict) -> str | None:
    """Преобразует grouped_options/options в читабельную строку."""
    grouped_options = card_data.get("grouped_options") or []
    if grouped_options:
        groups_text: list[str] = []
        for group in grouped_options:
            group_name = group.get("group_name")
            pairs: list[str] = []

            for option in group.get("options") or []:
                name = option.get("name")
                if not name:
                    continue
                value = _option_value(option)
                if value:
                    pairs.append(f"{name} - {value}")
                else:
                    pairs.append(str(name))

            if not pairs:
                continue

            if group_name:
                groups_text.append(f"{group_name}: " + "; ".join(pairs))
            else:
                groups_text.append("; ".join(pairs))

        formatted = " | ".join(groups_text).strip()
        return formatted or None

    options = card_data.get("options") or []
    if options:
        pairs: list[str] = []
        for option in options:
            name = option.get("name")
            if not name:
                continue
            value = _option_value(option)
            if value:
                pairs.append(f"{name} - {value}")
            else:
                pairs.append(str(name))

        formatted = "; ".join(pairs).strip()
        return formatted or None

    return None


async def _enrich_products(
    item_models: list[Item],
    max_concurrent: int,
    timeout: int,
    max_retries: int,
    progress_every: int,
) -> list[Item]:
    """Параллельно обогащает товары описанием и характеристиками из card.json."""
    total = len(item_models)
    if total == 0:
        return item_models

    semaphore = asyncio.Semaphore(max_concurrent)
    timeout_config = httpx.Timeout(timeout, connect=min(timeout, 5.0))
    client_headers = {"user-agent": HEADERS["user-agent"]}
    started_at = time.perf_counter()

    async with httpx.AsyncClient(headers=client_headers, timeout=timeout_config) as client:
        tasks = [
            asyncio.create_task(
                _fetch_one_card_with_index(
                    client=client,
                    semaphore=semaphore,
                    index=index,
                    product_id=product.id,
                    max_retries=max_retries,
                )
            )
            for index, product in enumerate(item_models)
        ]

        enriched_count = 0
        completed_count = 0
        for task in asyncio.as_completed(tasks):
            index, card_data = await task
            completed_count += 1

            if completed_count % progress_every == 0 or completed_count == total:
                elapsed = time.perf_counter() - started_at
                logger.info(
                    f"Карточки: {completed_count}/{total} "
                    f"({completed_count / total:.0%}), прошло {elapsed:.1f} сек"
                )

            if not card_data:
                continue

            product = item_models[index]
            product.description = card_data.get("description")
            product.characteristics = _characteristics_human_readable(card_data=card_data)

            media = card_data.get("media") or {}
            photo_count = media.get("photo_count")
            if isinstance(photo_count, int) and photo_count > product.pics:
                product.pics = photo_count

            enriched_count += 1

    elapsed_total = time.perf_counter() - started_at
    logger.info(
        f"Карточки товаров обогащены: {enriched_count} из {total}. "
        f"Время: {elapsed_total:.1f} сек"
    )
    return item_models


def add_card_details(
    item_models: list[Item],
    max_concurrent: int = 40,
    timeout: int = 10,
    max_retries: int = 2,
    progress_every: int = 200,
) -> list[Item]:
    """Синхронная точка входа для обогащения карточек товаров."""
    if not item_models:
        return item_models

    logger.info("Добавляем описание и характеристики из card.json (человекочитаемый формат)")
    return asyncio.run(
        _enrich_products(
            item_models=item_models,
            max_concurrent=max_concurrent,
            timeout=timeout,
            max_retries=max_retries,
            progress_every=progress_every,
        )
    )
