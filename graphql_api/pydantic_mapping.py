"""Utilities for mapping Pydantic models to GraphQL types."""
from __future__ import annotations

import inspect
from typing import Any, Dict, Type, get_type_hints

import typing_inspect
from docstring_parser import parse_from_object
from graphql.type.definition import (
    GraphQLField,
    GraphQLInputField,
    GraphQLInputObjectType,
    GraphQLNonNull,
    GraphQLObjectType,
    GraphQLType,
    get_named_type,
    is_input_type,
    is_nullable_type,
    is_output_type,
)

from graphql_api.utils import to_camel_case, to_camel_case_text


def type_is_pydantic_model(cls: Type[Any]) -> bool:
    """Return ``True`` if ``cls`` is a subclass of :class:`pydantic.BaseModel`."""

    try:  # pragma: no cover - optional dependency
        from pydantic import BaseModel
    except ImportError:  # pragma: no cover - optional dependency
        return False

    return inspect.isclass(cls) and issubclass(cls, BaseModel)


def _get_pydantic_fields(cls: Type[Any]) -> Dict[str, Any]:
    """Return the mapping of declared fields for the given model class."""

    if hasattr(cls, "model_fields"):
        fields = getattr(cls, "model_fields")
        if callable(fields):  # pragma: no cover - defensive (older betas)
            fields = fields()
        return dict(fields)

    # Pydantic v1
    return dict(getattr(cls, "__fields__", {}))


def type_from_pydantic_model(cls: Type[Any], mapper) -> GraphQLType:
    """Map a Pydantic model class to a GraphQL type using ``mapper``."""

    model_fields = _get_pydantic_fields(cls)
    type_hints = get_type_hints(cls)
    initial_mapped_type: GraphQLType = mapper.map(cls, use_graphql_type=False)

    docstrings = parse_from_object(cls)
    named_type = get_named_type(initial_mapped_type)

    if mapper.as_input:
        if not isinstance(named_type, GraphQLInputObjectType):
            if not is_input_type(named_type):
                raise TypeError(
                    "The GraphQL type for Pydantic model "
                    f"{cls.__name__} when mapped as input must be a GraphQLInputObjectType, "
                    f"but got {type(named_type)}."
                )
        base_type: GraphQLInputObjectType | GraphQLObjectType = named_type  # type: ignore[assignment]
    else:
        if not isinstance(named_type, GraphQLObjectType):
            raise TypeError(
                f"The GraphQL type for Pydantic model {cls.__name__} must be a GraphQLObjectType, "
                f"but got {type(named_type)}."
            )
        base_type = named_type

    param_descriptions: Dict[str, str | None] = {}
    for param in docstrings.params:
        description = (
            to_camel_case_text(param.description)
            if param.description is not None
            else None
        )
        param_descriptions[param.arg_name] = description

    def _is_field_required(field_definition: Any) -> bool:
        required = getattr(field_definition, "required", None)
        if required is None:
            is_required = getattr(field_definition, "is_required", None)
            if callable(is_required):
                required = is_required()
            elif is_required is not None:
                required = is_required

        if required is None:
            required = True

        return bool(required)

    def create_graphql_field(property_name: str, field_definition: Any) -> GraphQLField | GraphQLInputField:
        field_type = type_hints.get(property_name)
        if field_type is None:
            field_type = getattr(field_definition, "outer_type_", None)
        if field_type is None:
            field_type = getattr(field_definition, "annotation", None)
        if field_type is None:
            raise TypeError(
                f"Unable to determine type for Pydantic field '{property_name}' on '{cls.__name__}'."
            )

        nullable = False
        if typing_inspect.is_union_type(field_type):
            union_args = typing_inspect.get_args(field_type, evaluate=True)
            if type(None) in union_args:
                nullable = True

        allow_none = getattr(field_definition, "allow_none", None)
        if allow_none is None:
            field_info = getattr(field_definition, "field_info", None)
            if field_info is not None:
                allow_none = getattr(field_info, "allow_none", None)
        if allow_none:
            nullable = True

        graph_type: GraphQLType = mapper.map(type_=field_type)

        required = _is_field_required(field_definition)
        if mapper.as_input and not required:
            nullable = True

        if not nullable and is_nullable_type(graph_type):
            graph_type = GraphQLNonNull(graph_type)  # type: ignore[arg-type]

        description = param_descriptions.get(property_name)
        if description is None:
            field_info = getattr(field_definition, "field_info", None)
            if field_info is not None:
                info_description = getattr(field_info, "description", None)
            else:
                info_description = getattr(field_definition, "description", None)
            if info_description is not None:
                description = to_camel_case_text(info_description)

        if mapper.as_input:
            if not is_input_type(graph_type):
                raise TypeError(
                    f"Type '{graph_type}' mapped for property '{property_name}' of Pydantic model '{cls.__name__}' "
                    f"is not a valid GraphQLInputType."
                )
            return GraphQLInputField(type_=graph_type, description=description)  # type: ignore[arg-type]

        if not is_output_type(graph_type):
            raise TypeError(
                f"Type '{graph_type}' mapped for property '{property_name}' of Pydantic model '{cls.__name__}' "
                f"is not a valid GraphQLOutputType."
            )

        def resolver(instance, info=None, context=None, *args, **kwargs):
            return getattr(instance, property_name)

        return GraphQLField(type_=graph_type, resolve=resolver, description=description)  # type: ignore[arg-type]

    def fields_factory():
        existing_fields_source = base_type._fields

        def generate_fields():
            new_fields: Dict[str, GraphQLField | GraphQLInputField] = {}
            for name, definition in model_fields.items():
                if name.startswith("_"):
                    continue
                graph_field = create_graphql_field(name, definition)
                new_fields[to_camel_case(name)] = graph_field

            if existing_fields_source and not mapper.as_input:
                try:
                    if callable(existing_fields_source):
                        existing_fields = existing_fields_source()
                    else:
                        existing_fields = existing_fields_source

                    for existing_name, existing_field in existing_fields.items():
                        if existing_name not in new_fields:
                            new_fields[existing_name] = existing_field
                except AssertionError:  # pragma: no cover - defensive
                    pass

            return new_fields

        return generate_fields

    base_type._fields = fields_factory()
    return base_type
