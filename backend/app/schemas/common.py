"""Schemas shared by several resources (contract: PageMetadata)."""

from pydantic import BaseModel


class PageMetadata(BaseModel):
    page_number: int
    page_size: int
    total_item_count: int
