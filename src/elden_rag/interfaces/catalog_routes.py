"""Dataset-scoped catalogue, image and icon HTTP adapters."""
from __future__ import annotations

import base64
import logging
from typing import Any
from weakref import ref

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from elden_rag.application.catalog import CatalogQuery, CatalogService
from elden_rag.application.entry_chapters import displayable_record
from elden_rag.application.icon_text_search import IconTextIndex, visible_icon_source
from elden_rag.application.mod_source_version import mod_source_version
from elden_rag.application.visual_search_service import IconSearchService, InvalidIconReference, VisualEncoderPool
from elden_rag.domain.scope import resolve_scope_request
from elden_rag.storage.entry_images import EntryImageStore
from elden_rag.storage.visual_store import MountedIconFiles
from .catalog_titles import browse_game_titles, browse_titles, public_game_members
from .entry_access import entry_capabilities
from .public_read import GAME_DATASETS, ReadAccess, current_entry_images, is_public_release, public_read, show_media
from .seo_urls import listed_article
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
    batch_build: str | None = Field(default=None, min_length=1, max_length=256)

    @model_validator(mode="after")
    def one_source(self) -> IconBody:
        if sum(value is not None for value in (self.entity_id, self.rgb, self.reference)) != 1:
            raise ValueError("provide exactly one icon source")
        if self.batch_build is not None and self.rgb is None:
            raise ValueError("batch confirmation requires a crop")
        return self


def _media_members(request: Request, catalog: CatalogService, filters: CatalogQuery) -> frozenset[str]:
    state = request.app.state
    if not public_read(request) or state.dataset_id not in GAME_DATASETS or is_public_release(request):
        return catalog.eligible_entity_ids(filters)
    if filters.weapon_types or filters.armor_slots or filters.effects or filters.numeric_conditions:
        raise HTTPException(status_code=422, detail="当前公开图库无法核对这些装备条件")
    try:
        return public_game_members(catalog, filters)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="当前图库无法确认所选范围") from exc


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


def _current_icons(app: FastAPI, icons: IconSearchService) -> bool:
    state = app.state
    catalog = state.catalog_service
    repo = getattr(catalog, "repository", None)
    build = icons.manifest.build
    return (
        state.icon_search is icons and catalog is not None and not getattr(catalog, "_closed", False)
        and not getattr(repo, "_closed", False) and getattr(repo, "build_id", catalog.build_id) == catalog.build_id
        and build.dataset_id == state.dataset_id and build.detail_build_id == catalog.build_id
        and icons.visual.images is state.entry_images and icons.visual.store.manifest.build == build
        and show_media(build.dataset_id, public=getattr(repo, "public_only", False))
    )


def _invalid_reference() -> HTTPException:
    return HTTPException(422, "图标引用已失效或不可用", headers={"Cache-Control": "private, no-store"})


def _reference_source(app: FastAPI, reference: IconReference, *, public: bool) -> IconSearchService:
    """The receiving catalogue grants access to a particular mounted source and entry."""
    sources = getattr(app.state, "indexed_icon_sources", None)
    grant = sources.get(reference.dataset_id) if sources else None
    if grant is None or reference.entity_id not in grant[1] or not show_media(reference.dataset_id, public=public):
        raise _invalid_reference()
    build = grant[0].manifest.build
    if build.dataset_id != reference.dataset_id or build.detail_build_id != reference.build_id:
        raise _invalid_reference()
    return grant[0]


def batch_icon_build(app: FastAPI, dataset_id: str, capabilities: dict[str, Any]) -> str | None:
    """Only the live local gallery that supplied this edition can accept a group of crops."""
    permission = "guide_mentions" if dataset_id.endswith("-guide") else "entry_links"
    if capabilities.get(permission) is not True:
        return None
    try:
        state = app.state
        icons = state.icon_search
        if (state.dataset_id == dataset_id and isinstance(icons, IconSearchService) and icons.matcher is not None
                and state.indexed_icon_sources[dataset_id][0] is icons and _current_icons(app, icons)
                and state.catalog_service.repository is state.detail_projection_service.repository):
            return icons.manifest.build.detail_build_id
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError):
        return None
    return None


def install_catalog_routes(app: FastAPI, *, visual_encoders: VisualEncoderPool | None = None,
                           icon_files: MountedIconFiles | None = None) -> None:
    dataset_id = app.state.dataset_id
    install_visual_services(app, visual_encoders, icon_files=icon_files)
    app.state.icon_text_index = IconTextIndex()
    if isinstance(icons := app.state.icon_search, IconSearchService):
        mounted = ref(app)
        index = ref(icons)

        def reference_visible(entity_id: str) -> bool:
            source = mounted()
            current = index()
            return (source is not None and current is not None and _current_icons(source, current)
                    and visible_icon_source(source.state.catalog_service, entity_id))

        icons.reference_visible = reference_visible
    mounted_images = getattr(app.state, "entry_images", None)
    owners: dict[str, list[str]] = {}
    if (show_media(dataset_id, public=True) and isinstance(mounted_images, EntryImageStore)
            and mounted_images.dataset_id == dataset_id):
        for eid, image in mounted_images.images.items():
            for variant in (image, *image.alternatives):
                for resource in (variant.thumbnail, variant.detail):
                    path = resource.url.rsplit("/", 2)
                    owners.setdefault(f"{path[-2]}/{path[-1]}", []).append(eid)

    @app.get("/v1/catalog/merchant-stock")
    def merchant_stock(request: Request, response: Response) -> dict[str, Any]:
        """Return the bound merchant facts together to avoid fetching one detail per shop."""
        stock = getattr(request.app.state, "merchant_stock", None)
        if (public_read(request) or dataset_id != "reforged-guide" or not stock
                or stock.get("dataset_id") != dataset_id):
            raise HTTPException(status_code=404, detail="本库没有可查的商店清单")
        response.headers["Cache-Control"] = "private, no-store"
        return stock

    @app.post("/v1/visual-search")
    def visual_search(request: Request, body: CatalogBody, response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        catalog_service = request.app.state.catalog_service
        visual = request.app.state.visual_search
        if (visual is None or catalog_service is None or access.titles_only
                or not show_media(dataset_id, public=access.public)):
            raise HTTPException(status_code=503, detail="外观检索暂不可用")
        query = body.query.strip()
        if not query or body.offset or body.require_all_terms or body.name_only:
            raise HTTPException(status_code=422, detail="请输入外观描述，外观检索不支持分页或全部词命中")
        scope = resolve_scope_request(body.scope, request.app.state.scope_capability, strict=body.strict_scope)
        filters = CatalogQuery.model_validate({
            **body.model_dump(exclude={"strict_scope"}), "query": "", "scope": scope.effective_scope,
        })
        allowed = _media_members(request, catalog_service, _normalize_catalog_query(filters, catalog_service, dataset_id=dataset_id))
        try:
            cards = visual.search(query, allowed, min(30, body.limit))
        except Exception as exc:
            logging.getLogger(__name__).warning("Visual encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="外观检索暂不可用") from exc
        access.require_current(request)
        if request.app.state.visual_search is not visual:
            raise HTTPException(503, "外观检索暂不可用", headers={"Cache-Control": "private, no-store"})
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/icon-search")
    def icon_search(request: Request, body: IconBody, response: Response) -> dict[str, Any]:
        response.headers["Cache-Control"] = "private, no-store"
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        catalog_service = request.app.state.catalog_service
        service = request.app.state.icon_search
        public = access.public
        query = body.query.strip()
        if (service is None or catalog_service is None or (access.titles_only and not query)
                or (body.rgb is not None and service.matcher is None)
                or (isinstance(service, IconSearchService) and not _current_icons(request.app, service))
                or not show_media(dataset_id, public=public)):
            raise HTTPException(status_code=503, detail="图标检索暂不可用")

        def batch_allowed() -> bool:
            return (not public_read(request) and request.app.state.icon_search is service
                    and request.app.state.catalog_service is catalog_service
                    and batch_icon_build(request.app, dataset_id, entry_capabilities(
                        request.app, request, dataset_id=dataset_id,
                    )) == body.batch_build)

        if body.batch_build is not None and not batch_allowed():
            raise HTTPException(status_code=403, detail="请重新确认本机图库和版次")
        if body.offset or body.require_all_terms or body.name_only:
            raise HTTPException(status_code=422, detail="图标检索不支持分页或切换文字匹配方式")
        if access.titles_only:
            # A valid title query has no eligible image matches in this mode.
            # Never use the result to confirm a private alias, filter or reference.
            access.require_current(request)
            return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": []}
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
            **body.model_dump(exclude={"strict_scope", "entity_id", "rgb", "reference", "query", "batch_build"}),
            "scope": scope.effective_scope,
            # Use the catalogue's member-level scope/filter join with no raw
            # text. Only the visibility-checked fields below see the hint.
            "require_all_terms": bool(query),
        })
        filters = _normalize_catalog_query(filters, catalog_service, dataset_id=dataset_id)
        reference = body.reference
        source = _reference_source(request.app, reference, public=public) if reference is not None else None
        try:
            limit = min(12, body.limit)
            allowed = _media_members(request, catalog_service, filters)
            if query:
                allowed = request.app.state.icon_text_index.match(
                    catalog_service, frozenset(service.visual.entries), allowed, query=query,
                    public=public, guide=dataset_id.endswith("-guide"), cards=getattr(request.app.state, "mod_items", None),
                )
            if reference is not None and source is not None:
                cards = service.search_reference(
                    source=source, **reference.model_dump(), allowed=allowed, limit=limit,
                    require_similarity=bool(query),
                )
            elif body.entity_id is not None and not visible_icon_source(catalog_service, body.entity_id):
                cards = []
            else:
                cards = service.search(
                    entity_id=body.entity_id, pixels=pixels, allowed=allowed, limit=limit, require_similarity=bool(query),
                )
        except InvalidIconReference as exc:
            raise _invalid_reference() from exc
        except Exception as exc:
            logging.getLogger(__name__).warning("Icon encoder unavailable for %s", dataset_id)
            raise HTTPException(status_code=503, detail="图标检索暂不可用") from exc
        if body.batch_build is not None and not batch_allowed():
            raise HTTPException(status_code=403, detail="本机图库或版次有变")
        access.require_current(request)
        if request.app.state.icon_search is not service or (
            isinstance(service, IconSearchService) and not _current_icons(request.app, service)
        ):
            raise HTTPException(503, "图标检索暂不可用", headers={"Cache-Control": "private, no-store"})
        if reference is not None and _reference_source(request.app, reference, public=public) is not source:
            raise _invalid_reference()
        return {"dataset_id": dataset_id, "build_id": catalog_service.build_id, "cards": cards}

    @app.post("/v1/catalog")
    def catalog(request: Request, body: CatalogBody, http_response: Response) -> dict[str, Any]:
        http_response.headers["Cache-Control"] = "private, no-store"
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        public = access.public
        catalog_service = request.app.state.catalog_service
        if catalog_service is None:
            raise HTTPException(status_code=503, detail="词条目录暂不可用")
        scope_res = resolve_scope_request(body.scope, request.app.state.scope_capability, strict=body.strict_scope)
        base_query = CatalogQuery.model_validate(
            {**body.model_dump(exclude={"strict_scope"}), "scope": scope_res.effective_scope}
        )
        titles = access.titles_only
        shared_game = public and dataset_id in GAME_DATASETS and not access.released
        normalized_body = base_query if titles else _normalize_catalog_query(base_query, catalog_service, dataset_id=dataset_id)
        if titles:
            data = browse_titles(catalog_service, normalized_body)
        elif shared_game:
            data = browse_game_titles(catalog_service, normalized_body)
        elif public and dataset_id in GAME_DATASETS:
            data = catalog_service.browse(normalized_body, public_places=True)
        else:
            data = catalog_service.browse(normalized_body)
        # Keep request-specific previews out of shared catalogue rows.
        items = [dict(row) for row in data["items"]
                 if not public or (displayable_record(row) and listed_article(catalog_service, row["id"]) == row["id"])]
        response = {**data, "items": items}
        image_store = current_entry_images(request.app.state, dataset_id, public=public, titles_only=titles)
        if image_store is None:
            response["illustrated"] = 0
        if public:
            response["items"] = [{key: value for key, value in item.items() if key in (
                "id", "name", "name_en", "type", "types", "dlc", "matched_name",
                "disambiguation_hint", "disambiguation_hint_en", "mod_diff",
            )} for item in items]
            if len(items) != len(data["items"]):
                response.update(total=len(items), facets={}, category_counts={}, type_counts={},
                                type_unfiltered_total=None, illustrated=0)
        if dataset_id == "eldenring":
            facets = dict(response.get("facets") or {})
            facets.pop("mod_diff", None)
            response = {
                **response,
                "facets": facets,
                "items": [{k: v for k, v in item.items() if k != "mod_diff"} for item in response["items"]],
            }
        elif not titles and not shared_game:
            for item in response["items"]:
                if item["id"] in catalog_service.equipment_hints:
                    item["equipment_hint"] = equipment_hint(catalog_service.equipment_hints[item["id"]])
        if image_store is not None:
            for item in response["items"]:
                image = image_store.get(item["id"], build_id=catalog_service.build_id)
                if image is not None:
                    item["image"] = image.model_dump(mode="json")
        mod_items = None if public else getattr(request.app.state, "mod_items", None)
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
        access.require_current(request)
        return response

    @app.get("/media/entry-images/{version}/{kind}/{filename}", include_in_schema=False)
    def entry_image_file(request: Request, version: str, kind: str, filename: str) -> FileResponse:
        access = ReadAccess.capture(request, dataset_id=dataset_id)
        public = access.public
        # EntryImageStore.file validates its own manifests and the individual resource.
        image_store = request.app.state.entry_images if (
            not access.titles_only and show_media(dataset_id, public=public)
        ) else None
        path = image_store.file(version, kind, filename) if image_store is not None else None
        if public and path is not None:
            catalog = request.app.state.catalog_service
            if image_store is not mounted_images or not any(
                listed_article(catalog, eid) for eid in owners.get(f"{kind}/{filename}", ())
            ):
                path = None
        if path is None:
            raise HTTPException(status_code=404, detail="图片不可用")
        access.require_current(request)
        return FileResponse(path, media_type="image/webp", headers={
            "Cache-Control": "public, no-cache, must-revalidate" if public else "private, no-store",
            "X-Content-Type-Options": "nosniff",
        })
