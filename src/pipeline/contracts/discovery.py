"""Discovery contracts: the unit of work exchanged with an agent.

The pipeline never trusts a model's identity, price or URL. These models only describe what an
agent claims to see; the submit command validates them and the pipeline verifies URLs itself.
"""

from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, model_validator

from .base import Contract

RegionRole = Literal[
    "primary", "background", "pack_member", "unreadable", "shelf", "label", "price"
]


class RegionRecord(Contract):
    """A rectangle in the source image. Evidence is always a region, never a whole caption."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    role: RegionRole = "primary"
    label: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    note: str = ""


class PriceRecord(Contract):
    """A price that is visible in the image and tied to one variant.

    `amount_minor` is integer poisha (BDT x 100). A price is only accepted when the image shows
    BDT explicitly, or when the profile says to assume the currency (then basis is
    `profile_assumed` and the row is flagged for review).
    """

    raw_text: str = Field(min_length=1)
    amount_minor: int = Field(gt=0)
    currency: Literal["BDT"] = "BDT"
    basis: Literal["explicit", "profile_assumed"] = "explicit"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    region_index: int | None = Field(default=None, ge=0)
    note: str = ""


class UrlCandidateRecord(Contract):
    """A candidate product detail URL. It is not evidence until the pipeline fetches it."""

    url: str = Field(min_length=1, max_length=2000)
    source: str = "agent"
    note: str = ""

    @model_validator(mode="after")
    def _http(self) -> Self:
        parts = urlsplit(self.url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("url must be an absolute http(s) URL")
        if parts.username or parts.password:
            raise ValueError("url must not contain credentials")
        return self


class VariantRecord(Contract):
    """A sellable unit: size, scent, shade, pack or GTIN."""

    label: str = ""
    size: str = ""
    pack: str = ""
    shade: str = ""
    gtin: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    region_index: int = Field(ge=0)
    prices: tuple[PriceRecord, ...] = ()
    urls: tuple[UrlCandidateRecord, ...] = ()


class ProductRecord(Contract):
    brand: str = ""
    name: str = Field(min_length=1)
    category: str = ""
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    region_index: int | None = Field(default=None, ge=0)
    variants: tuple[VariantRecord, ...] = Field(min_length=1)


class DiscoveryOutput(Contract):
    """One asset's discovery result. Regions are local indices for product and price evidence."""

    regions: tuple[RegionRecord, ...] = ()
    products: tuple[ProductRecord, ...] = ()
    notes: str = ""

    @model_validator(mode="after")
    def _indices(self) -> Self:
        count = len(self.regions)
        for product in self.products:
            if product.region_index is not None and product.region_index >= count:
                raise ValueError("product region_index is outside regions")
            for variant in product.variants:
                if variant.region_index >= count:
                    raise ValueError("variant region_index is outside regions")
                for price in variant.prices:
                    if price.region_index is not None and price.region_index >= count:
                        raise ValueError("price region_index is outside regions")
        if self.products and not self.regions:
            raise ValueError("products need at least one evidence region")
        return self
