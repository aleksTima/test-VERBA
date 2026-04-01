import asyncio

from loguru import logger

from add_card_details import add_card_details
from add_images import add_images
from get_price_range import WbSearchPhraseParserRange
from get_token import get_token
from models import Items
from saver import SaveWbData
from wb_catalog_parser import WbCatalogAsyncFetcher


def parse(search_phrase: str):
    """Полный пайплайн: сбор каталога, обогащение карточек и сохранение 2 XLSX-файлов."""
    wb_token = get_token()
    cookies = {"x_wbaas_token": wb_token}

    # Собираем ценовые промежутки.
    price_ranges = WbSearchPhraseParserRange(
        search_phrase=search_phrase,
        cookies=cookies,
    ).parse()

    # Парсинг товаров.
    fetcher = WbCatalogAsyncFetcher(
        search_phrase=search_phrase,
        pages=price_ranges,
        cookies=cookies,
    )
    results = asyncio.run(fetcher.fetch_all())
    logger.info("Сырые json получены, перехожу к валидации")

    product_models = []
    for raw_data in results:
        items_info = Items.model_validate(raw_data)
        if items_info.products:
            product_models.extend(items_info.products)

    product_models = add_card_details(product_models)
    product_models = add_images(product_models)

    logger.info("Данные добавлены, перехожу к сохранению")
    original_file, filtered_file = SaveWbData().wb_save(products=product_models)
    logger.success(f"Сохранен полный каталог: {original_file}")
    logger.success(f"Сохранен отфильтрованный каталог: {filtered_file}")


if __name__ == "__main__":
    parse(search_phrase="пальто из натуральной шерсти")
