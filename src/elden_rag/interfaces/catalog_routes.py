"""Dataset-scoped catalogue, image and icon HTTP adapters."""
from __future__ import annotations

import base64
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.application.visual_search_service import InvalidIconReference, VisualEncoderPool
from elden_rag.domain.scope import resolve_scope_request
from elden_rag.storage.visual_store import MountedIconFiles
from .visual_setup import install_visual_services


class CatalogBody(CatalogQuery):
    strict_scope: bool = False


class IconReference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    dataset_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")
    build_id: str = Field(min_length=1, max_length=256)
    entity_id: str = Field(min_length=1, max_length=256)
    detail_url: str = Field(
        pattern=r"^(?:/datasets/[a-z][a-z0-9-]{0,47})?/media/entry-images/ei-[0-9a-f]{16}/detail/[0-9]{5}\.webp$",
    )


class IconBody(CatalogBody):
    entity_id: str | None = Field(default=None, min_length=1, max_length=256)
    rgb: str | None = Field(default=None, min_length=200704, max_length=200704)
    reference: IconReference | None = None

    @model_validator(mode="after")
    def one_source(self) -> IconBody:
        if sum(value is not None for value in (self.entity_id, self.rgb, self.reference)) != 1:
            raise ValueError("provide exactly one icon source")
        return self


def equipment_hint(hint: dict[str, Any] | None) -> dict[str, Any] | None:
    """The wire format uses numeric category IDs. Some adapters supply only a label."""
    if not hint or hint.get("weapon_type") is None or type(hint["weapon_type"]) is int:
        return hint
    category = hint["weapon_type"]
    numeric = isinstance(category, str) and category.isascii() and category.isdigit() and len(category) <= 10
    return {**hint, "weapon_type": int(category) if numeric else None}


def resolve_regions(service: CatalogService, regions: list[str]) -> list[str]:
    try:
        return service.resolve_regions(regions)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _normalize_catalog_query(body: CatalogQuery, service: CatalogService, *, dataset_id: str) -> CatalogQuery:
    if body.regions:
        body = body.model_copy(update={"regions": resolve_regions(service, body.regions)})
    if dataset_id == "eldenring" and body.mod_diff != "all":
        return body.model_copy(update={"mod_diff": "all"})
    return body


def install_catalog_routes(app: FastAPI, *, visual_encoders: VisualEncoderPool | None = None,
                           icon_files: MountedIconFiles | None = None) -> None:
    dataset_id = app.state.dataset_id
    install_visual_services(app, visual_encoders, icon_files=icon_files)

    @app.get("/v1/catalog/merchant-stock")
    def merchant_stock(request: Request) -> dict[str, Any]:
        """Return the bound merchant facts together to avoid fetching one detail per shop."""
        stock = getattr(request.app.state, "merchant_stock", None)
        if dataset_id != "reforged-guide" or not stock or stock.get("dataset_id") != dataset_id:
            raise HTTPException(status_code=404, detail="本库没有可查的商店清单")
        return stock

    @app.post("/v1/visual-search")
    def visual_search(request: Request, body: CatalogBody) -> dict[str, Any]:
        catalog_service = request.app.state.catalog_service
        visual = request.app.state.visual_search
        if visual is None or catalog_service is None:
            raise HTTPException(status_code=503, detail="外观检索暂不可用")
        query = body.query.strip()
        if not query or body.offset or body.require_all_terms or body.name_only:
            raise HTTPException(status_code=422, detail="请输入外观描述，外观检索不支持分页或全部词命中")
        scope = resolve_scope_request(body.scope, request.app.state.scope_capability, strict=body.strict_scope)
        filters = CatalogQuery.model_validate({
            **body.model_dump(exclude={"strict_scope"}), "query": "", "scope": scope.effective_scope,
        })
        allowed = catalog_service.eligible_entity_ids(_normalize_catalog_query(filters, catalog_service, dataset_id=dataset_id))
        try:
            cards = visual.search(query, allowed, min(30, body.limit))
        except Exception as exc:
            logging.getLogger(__name__).warning("Visual encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="外观检索暂不可用") from exc
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/icon-search")
    def icon_search(request: Request, body: IconBody) -> dict[str, Any]:
        catalog_service = request.app.state.catalog_service
        service = request.app.state.icon_search
        if service is None or catalog_service is None or (body.rgb is not None and service.matcher is None):
            raise HTTPException(status_code=503, detail="图标检索暂不可用")
        if body.query or body.offset or body.require_all_terms or body.name_only:
            raise HTTPException(status_code=422, detail="请提供一个词条或一张图标")
        pixels = None
        if body.rgb is not None:
            try:
                pixels = base64.b64decode(body.rgb, validate=True)
                if len(pixels) != 224 * 224 * 3:
                    raise ValueError("incorrect pixel count")
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="图标像素格式无效") from exc
        scope = resolve_scope_request(body.scope, request.app.state.scope_capability, strict=body.strict_scope)
        filters = CatalogQuery.model_validate({
            **body.model_dump(exclude={"strict_scope", "entity_id", "rgb", "reference"}), "scope": scope.effective_scope,
        })
        allowed = catalog_service.eligible_entity_ids(_normalize_catalog_query(filters, catalog_service, dataset_id=dataset_id))
        try:
            limit = min(12, body.limit)
            if body.reference is not None:
                sources = getattr(request.app.state, "indexed_icon_sources", {})
                source = sources.get(body.reference.dataset_id)
                if source is None or body.reference.entity_id not in source[1]:
                    raise InvalidIconReference
                cards = service.search_reference(
                    source=source[0], **body.reference.model_dump(), allowed=allowed, limit=limit,
                )
            else:
                cards = service.search(entity_id=body.entity_id, pixels=pixels, allowed=allowed, limit=limit)
        except InvalidIconReference as exc:
            raise HTTPException(status_code=422, detail="图标引用已失效或不可用") from exc
        except Exception as exc:
            logging.getLogger(__name__).warning("Icon encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="图标检索暂不可用") from exc
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/catalog")
    def catalog(request: Request, body: CatalogBody) -> dict[str, Any]:
        catalog_service = request.app.state.catalog_service
        image_store = request.app.state.entry_images
        if catalog_service is None:
            raise HTTPException(status_code=503, detail="词条目录暂不可用")
        scope_res = resolve_scope_request(body.scope, request.app.state.scope_capability, strict=body.strict_scope)
        base_query = CatalogQuery.model_validate(
            {**body.model_dump(exclude={"strict_scope"}), "scope": scope_res.effective_scope}
        )
        normalized_body = _normalize_catalog_query(base_query, catalog_service, dataset_id=dataset_id)
        response = catalog_service.browse(normalized_body)
        if dataset_id == "eldenring":
            facets = dict(response.get("facets") or {})
            facets.pop("mod_diff", None)
            response = {
                **response,
                "facets": facets,
                "items": [{k: v for k, v in item.items() if k != "mod_diff"} for item in response["items"]],
            }
        else:
            for item in response["items"]:
                if item["id"] in catalog_service.equipment_hints:
                    item["equipment_hint"] = equipment_hint(catalog_service.equipment_hints[item["id"]])
        if image_store is not None:
            for item in response["items"]:
                image = image_store.get(item["id"], build_id=catalog_service.build_id)
                if image is not None:
                    item["image"] = image.model_dump(mode="json")
        mod_items = getattr(request.app.state, "mod_items", None)
        if mod_items:
            for item in response["items"]:
                if card := mod_items.get(item["id"]):
                    item["mod_item"] = card.preview(
                        normalized_body.query, source_version=mod_source_version(dataset_id, card)
                    ).model_dump(mode="json")
        response["requested_scope"] = scope_res.requested_scope
        response["effective_scope"] = scope_res.effective_scope
        response["scope_adjusted"] = scope_res.adjusted
        response["scope_adjusted_reason"] = scope_res.reason
        response["scope_capability"] = request.app.state.scope_capability.to_dict()
        return response

    @app.get("/media/entry-images/{version}/{kind}/{filename}", include_in_schema=False)
    def entry_image_file(request: Request, version: str, kind: str, filename: str) -> FileResponse:
        image_store = request.app.state.entry_images
        path = image_store.file(version, kind, filename) if image_store is not None else None
        if path is None:
            raise HTTPException(status_code=404, detail="图片不可用")
        return FileResponse(path, media_type="image/webp", headers={
            "Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
        })
