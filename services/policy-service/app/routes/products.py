"""Product catalogue endpoints (FR-POL-01/02)."""

from __future__ import annotations

from flask import url_for
from flask_smorest import Blueprint

from insureflow_common.auth import public, require_roles

from ..schemas import (
    ProductCreateSchema,
    ProductPageSchema,
    ProductPatchSchema,
    ProductQuerySchema,
    ProductReplaceSchema,
    ProductSchema,
)
from ..services import products_service

blp = Blueprint("products", __name__, url_prefix="/api/products", description="Product catalogue")


@blp.route("", methods=["GET"])
@public
@blp.arguments(ProductQuerySchema, location="query")
@blp.response(200, ProductPageSchema)
def list_products(query):
    return products_service.list_products(query["page"], query["per_page"], query.get("line"), query.get("active"))


@blp.route("", methods=["POST"])
@require_roles("ADMIN")
@blp.arguments(ProductCreateSchema)
@blp.response(201, ProductSchema)
def create_product(data):
    product = products_service.create_product(data)
    return product, 201, {"Location": url_for("products.get_product", product_ref=str(product.id))}


@blp.route("/<string:product_ref>", methods=["GET"])
@public
@blp.response(200, ProductSchema)
def get_product(product_ref):
    """Get a product by id (UUID) or by code."""
    return products_service.get_product(product_ref)


@blp.route("/<string:product_ref>", methods=["PUT"])
@require_roles("ADMIN")
@blp.arguments(ProductReplaceSchema)
@blp.response(200, ProductSchema)
def replace_product(data, product_ref):
    return products_service.update_product(product_ref, data)


@blp.route("/<string:product_ref>", methods=["PATCH"])
@require_roles("ADMIN")
@blp.arguments(ProductPatchSchema(partial=True))
@blp.response(200, ProductSchema)
def patch_product(data, product_ref):
    return products_service.update_product(product_ref, data)
