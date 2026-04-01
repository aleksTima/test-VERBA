import os
import re
from datetime import datetime

import xlsxwriter
from loguru import logger

from models import Item, Size

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE_DIR, "results")
os.makedirs(RESULTS_DIR, exist_ok=True)


class SaveWbData:
    def __init__(self, filename: str = "wb"):
        """Конфигурирует базовое имя выходных файлов."""
        self.filename = filename

    @staticmethod
    def now_for_title() -> str:
        """Возвращает timestamp для имени файла."""
        return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    def generate_filepath(self, filename: str, timestamp: str) -> tuple[str, str]:
        """Формирует путь и имя XLSX для полного каталога."""
        filename_with_timestamp = f"{filename}-{timestamp}.xlsx"
        full_path = os.path.join(RESULTS_DIR, filename_with_timestamp)
        return full_path, filename_with_timestamp

    def generate_filtered_filepath(self, filename: str, timestamp: str) -> tuple[str, str]:
        """Формирует путь и имя XLSX для отфильтрованного каталога."""
        filename_with_timestamp = (
            f"{filename}-filtered-rating4.5-price10000-russia-{timestamp}.xlsx"
        )
        full_path = os.path.join(RESULTS_DIR, filename_with_timestamp)
        return full_path, filename_with_timestamp

    @staticmethod
    def _seller_link(supplier_id: int | None) -> str | None:
        """Строит ссылку на страницу продавца."""
        if not supplier_id:
            return None
        return f"https://www.wildberries.ru/seller/{supplier_id}"

    @staticmethod
    def _product_link(product_id: int) -> str:
        """Строит ссылку на карточку товара."""
        return f"https://www.wildberries.ru/catalog/{product_id}/detail.aspx"

    @staticmethod
    def _pick_price(product: Item) -> float | None:
        """Выбирает актуальную цену (salePriceU приоритетнее)."""
        if product.salePriceU is not None:
            return product.salePriceU
        return product.priceU

    @staticmethod
    def _pick_rating(product: Item) -> float | None:
        """Выбирает рейтинг товара для выгрузки."""
        if product.nmReviewRating is not None:
            return float(product.nmReviewRating)
        if product.rating is not None:
            return float(product.rating)
        return None

    @staticmethod
    def _format_sizes(sizes: list[Size] | None) -> str | None:
        """Собирает размеры в строку через запятую без дублей."""
        if not sizes:
            return None

        names: list[str] = []
        for size in sizes:
            size_name = size.name or size.origName
            if size_name and size_name not in names:
                names.append(size_name)

        if not names:
            return None
        return ",".join(names)

    @staticmethod
    def _is_russia_country(characteristics: str | None) -> bool:
        """Проверяет, что страна производства в характеристиках — Россия."""
        if not characteristics:
            return False

        normalized = characteristics.lower().replace("ё", "е")
        match = re.search(
            r"страна\s+производства\s*-\s*([^|;\n\r]+)",
            normalized,
        )
        if match:
            return "росси" in match.group(1)

        return "страна производства" in normalized and "росси" in normalized

    @staticmethod
    def _is_filtered(product: Item, price: float | None, rating: float | None) -> bool:
        """Фильтр для второго файла: рейтинг/цена/страна производства."""
        if price is None or rating is None:
            return False

        if rating < 4.5:
            return False
        if price > 10000:
            return False

        return SaveWbData._is_russia_country(product.characteristics)

    @staticmethod
    def _headers() -> list[str]:
        """Возвращает список колонок таблицы."""
        return [
            "Ссылка на товар",
            "Артикул",
            "Название",
            "Цена",
            "Описание",
            "Ссылки на изображения через запятую",
            "Все характеристики с сохранением их структуры",
            "Название селлера",
            "Ссылка на селлера",
            "Размеры товара через запятую",
            "Остатки по товару (число)",
            "Рейтинг",
            "Количество отзывов",
        ]

    @staticmethod
    def _build_row(product: Item, price: float | None, rating: float | None) -> list:
        """Формирует одну строку данных для XLSX."""
        return [
            SaveWbData._product_link(product.id),
            product.id,
            product.name,
            price,
            product.description,
            product.image_links,
            product.characteristics,
            product.supplier,
            SaveWbData._seller_link(product.supplierId),
            SaveWbData._format_sizes(product.sizes),
            product.totalQuantity,
            rating,
            product.nmFeedbacks,
        ]

    @staticmethod
    def _write_rows_to_xlsx(file_path: str, rows: list[list]):
        """Сохраняет набор строк в XLSX с базовым форматированием."""
        workbook = xlsxwriter.Workbook(file_path, {"strings_to_urls": False})
        worksheet = workbook.add_worksheet("Sheet_1")

        header_format = workbook.add_format({"bold": True, "text_wrap": True})
        wrap_format = workbook.add_format({"text_wrap": True, "valign": "top"})
        regular_format = workbook.add_format({"valign": "top"})

        headers = rows[0]
        for col, header in enumerate(headers):
            worksheet.write(0, col, header, header_format)

        for row_index, row_values in enumerate(rows[1:], start=1):
            for col, value in enumerate(row_values):
                if col in (4, 5, 6):
                    worksheet.write(row_index, col, value, wrap_format)
                else:
                    worksheet.write(row_index, col, value, regular_format)

        worksheet.set_column(0, 0, 44)
        worksheet.set_column(1, 1, 12)
        worksheet.set_column(2, 2, 38)
        worksheet.set_column(3, 3, 10)
        worksheet.set_column(4, 4, 70)
        worksheet.set_column(5, 5, 80)
        worksheet.set_column(6, 6, 90)
        worksheet.set_column(7, 7, 28)
        worksheet.set_column(8, 8, 40)
        worksheet.set_column(9, 9, 28)
        worksheet.set_column(10, 12, 20)
        worksheet.freeze_panes(1, 0)
        workbook.close()

    def wb_save(self, products: list[Item]) -> tuple[str, str]:
        """Сохраняет полный каталог и отфильтрованный каталог в два XLSX."""
        timestamp = self.now_for_title()
        full_path, full_filename = self.generate_filepath(
            filename=self.filename,
            timestamp=timestamp,
        )
        filtered_path, filtered_filename = self.generate_filtered_filepath(
            filename=self.filename,
            timestamp=timestamp,
        )

        headers = self._headers()
        original_rows = [headers]
        filtered_rows = [headers]

        all_saved_sku: set[int] = set()
        for product in products:
            if not product:
                continue
            if product.id in all_saved_sku:
                continue
            all_saved_sku.add(product.id)

            price = self._pick_price(product)
            rating = self._pick_rating(product)
            row = self._build_row(product=product, price=price, rating=rating)
            original_rows.append(row)

            if self._is_filtered(product=product, price=price, rating=rating):
                filtered_rows.append(row)

        logger.debug(full_path)
        self._write_rows_to_xlsx(file_path=full_path, rows=original_rows)
        logger.debug(filtered_path)
        self._write_rows_to_xlsx(file_path=filtered_path, rows=filtered_rows)

        logger.debug(full_filename)
        logger.debug(filtered_filename)
        return full_filename, filtered_filename
