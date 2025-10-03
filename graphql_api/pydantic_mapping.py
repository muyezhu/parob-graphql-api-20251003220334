from typing import Type, get_type_hints

import typing_inspect
from docstring_parser import parse_from_object
from graphql.type.definition import (GraphQLField, GraphQLInputField,
                                     GraphQLNonNull, GraphQLObjectType,
                                     GraphQLType, get_named_type,
                                     is_nullable_type,
                                     is_input_type, is_output_type)

from graphql_api.utils import to_camel_case, to_camel_case_text


def type_is_pydantic(cls: Type) -> bool:
    """
    Return True if the given class is a pydantic model; otherwise False.
    """
    try:
        from pydantic import BaseModel
        return issubclass(cls, BaseModel)
    except ImportError:
        return False


# noinspection PyUnresolvedReferences
def type_from_pydantic(cls: Type, mapper) -> GraphQLType:
    """
    Map a Python pydantic model to a GraphQL type using the given `mapper`.

    - Reads docstrings from the pydantic model to set field descriptions.
    - Handles optional fields by wrapping them in GraphQLNonNull if not nullable.
    - Converts Python names to camelCase for the resulting GraphQL fields.
    - Merges any fields that already exist on the base (e.g., from inherited classes).
    """
    pydantic_fields = cls.__fields__
    pydantic_types = get_type_hints(cls)
    initial_mapped_type: GraphQLType = mapper.map(cls, use_graphql_type=False)

    if mapper.as_input:
        _unwrapped_input_type = get_named_type(initial_mapped_type)
        if not is_input_type(_unwrapped_input_type):
            raise TypeError(
                f"Internal Error: Pydantic model {cls.__name__} when mapped as input "
                f"should result in a GraphQLInputType, but got {type(_unwrapped_input_type)}."
            )
        return initial_mapped_type

    docstrings = parse_from_object(cls)
    _unwrapped_object_type = get_named_type(initial_mapped_type)
    if not isinstance(_unwrapped_object_type, GraphQLObjectType):
        raise TypeError(
            f"The GraphQL type for pydantic model {cls.__name__} (as an output type) must be an GraphQLObjectType, "
            f"but got {type(_unwrapped_object_type)} after unwrapping."
        )
    base_type: GraphQLObjectType = _unwrapped_object_type

    exclude_fields = []
    if hasattr(cls, "graphql_exclude_fields"):
        exclude_fields = cls.graphql_exclude_fields()

    valid_properties = {
        name: (field, pydantic_types.get(name))
        for name, field in pydantic_fields.items()
        if not name.startswith("_") and name not in exclude_fields
    }

    param_descriptions = {}
    for doc_param in docstrings.params:
        param_descriptions[doc_param.arg_name] = (
            to_camel_case_text(doc_param.description)
            if doc_param.description is not None
            else None
        )

    def create_graphql_field(property_name: str, field_type, doc_description: str):
        nullable = False
        if typing_inspect.is_union_type(field_type):
            union_args = typing_inspect.get_args(field_type, evaluate=True)
            if type(None) in union_args:
                nullable = True

        graph_type: GraphQLType = mapper.map(type_=field_type)

        if not nullable:
            if is_nullable_type(graph_type):
                graph_type = GraphQLNonNull(graph_type)

        if mapper.as_input:
            if not is_input_type(graph_type):
                raise TypeError(
                    f"Type '{graph_type}' mapped for property '{property_name}' of pydantic model '{cls.__name__}' "
                    f"is not a valid GraphQLInputType."
                )
            return GraphQLInputField(type_=graph_type, description=doc_description)
        else:
            if not is_output_type(graph_type):
                raise TypeError(
                    f"Type '{graph_type}' mapped for property '{property_name}' of pydantic model '{cls.__name__}' "
                    f"is not a valid GraphQLOutputType."
                )

            def resolver(instance, info=None, context=None, *args, **kwargs):
                return getattr(instance, property_name)

            return GraphQLField(
                type_=graph_type, resolve=resolver, description=doc_description
            )

    def fields_factory():
        existing_fields_source = base_type._fields

        def generate_fields():
            new_fields = {}

            for name, (field, field_type) in valid_properties.items():
                doc_description = param_descriptions.get(name, None)
                graph_field = create_graphql_field(name, field_type, doc_description)
                camel_case_name = to_camel_case(name)
                new_fields[camel_case_name] = graph_field

            if existing_fields_source:
                try:
                    if callable(existing_fields_source):
                        existing_fields = existing_fields_source()
                    else:
                        existing_fields = existing_fields_source
                    for existing_name, existing_field in existing_fields.items():
                        if existing_name not in new_fields:
                            new_fields[existing_name] = existing_field
                except AssertionError:
                    pass

            return new_fields

        return generate_fields

    base_type._fields = fields_factory()
    return base_type