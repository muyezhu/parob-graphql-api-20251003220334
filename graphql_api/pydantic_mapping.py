from typing import Type, get_type_hints

import typing_inspect
from docstring_parser import parse_from_object
from graphql.type.definition import (GraphQLField, GraphQLInputField,
                                     GraphQLNonNull, GraphQLObjectType,
                                     GraphQLType, get_named_type,
                                     is_nullable_type, GraphQLInputObjectType,
                                     is_input_type, is_output_type)

from graphql_api.utils import to_camel_case, to_camel_case_text, to_snake_case


def type_is_pydantic(cls: Type) -> bool:
    """
    Return True if the given class is a Pydantic model; otherwise False.
    """
    try:
        from pydantic import BaseModel
    except ImportError:
        return False
    
    # Check if cls is a class and a subclass of BaseModel
    if not isinstance(cls, type):
        return False
    
    return issubclass(cls, BaseModel)


def create_pydantic_input_type(cls: Type, mapper) -> GraphQLInputObjectType:
    """
    Create a GraphQL input type from a Pydantic model.
    """
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo
    
    if not issubclass(cls, BaseModel):
        raise TypeError(f"Type {cls} is not a Pydantic BaseModel")
    
    name = f"{cls.__name__}{mapper.suffix}Input"
    
    # Get Pydantic model fields and their types
    pydantic_fields = cls.model_fields if hasattr(cls, 'model_fields') else cls.__fields__
    model_types = get_type_hints(cls)
    
    # Get docstrings for descriptions
    docstrings = parse_from_object(cls)
    description = to_camel_case_text(docstrings.long_description or docstrings.short_description or "")
    
    # Build param descriptions
    param_descriptions = {}
    for doc_param in docstrings.params:
        param_descriptions[doc_param.arg_name] = (
            to_camel_case_text(doc_param.description)
            if doc_param.description is not None
            else None
        )
    
    def fields_factory():
        def generate_fields():
            fields = {}
            
            for field_name, field_info in pydantic_fields.items():
                if field_name.startswith("_"):
                    continue
                    
                field_type = model_types.get(field_name)
                if not field_type:
                    continue
                
                # Determine if field is nullable/optional
                nullable = False
                
                # Check if field is optional in Pydantic
                if hasattr(field_info, 'is_required'):
                    # Pydantic v2
                    nullable = not field_info.is_required()
                elif hasattr(field_info, 'required'):
                    # Pydantic v1
                    nullable = not field_info.required
                
                # Also check if the type itself includes None
                if typing_inspect.is_union_type(field_type):
                    union_args = typing_inspect.get_args(field_type, evaluate=True)
                    if type(None) in union_args:
                        nullable = True
                
                # Map the field type to GraphQL
                graphql_type = mapper.map(field_type)
                
                if graphql_type is None:
                    raise TypeError(f"Unable to map field {field_name} of type {field_type}")
                
                # Wrap in GraphQLNonNull if not nullable
                if not nullable:
                    if is_nullable_type(graphql_type):
                        graphql_type = GraphQLNonNull(graphql_type)
                
                # Get field description
                field_description = param_descriptions.get(field_name)
                if not field_description and hasattr(field_info, 'description'):
                    field_description = to_camel_case_text(field_info.description)
                
                # Get default value if any
                default_value = None
                if hasattr(field_info, 'default') and field_info.default is not None:
                    try:
                        from graphql_api.utils import to_input_value
                        default_value = to_input_value(field_info.default)
                    except:
                        default_value = None
                
                fields[to_camel_case(field_name)] = GraphQLInputField(
                    type_=graphql_type,
                    default_value=default_value,
                    description=field_description
                )
            
            return fields
        
        return generate_fields
    
    # Create a function to convert input data to Pydantic model
    def out_type(data):
        # Convert camelCase keys back to snake_case
        snake_data = {to_snake_case(key): value for key, value in data.items()}
        return cls(**snake_data)
    
    input_type = GraphQLInputObjectType(
        name,
        fields=fields_factory(),
        out_type=out_type,
        description=description
    )
    
    # Add applied directives if any
    mapper.add_applied_directives(input_type, name, cls)
    
    return input_type


def type_from_pydantic(cls: Type, mapper) -> GraphQLType:
    """
    Map a Python Pydantic model to a GraphQL type using the given `mapper`.

    - Reads docstrings from the Pydantic model to set field descriptions.
    - Handles optional fields by wrapping them in GraphQLNonNull if not nullable.
    - Converts Python names to camelCase for the resulting GraphQL fields.
    - Merges any fields that already exist on the base (e.g., from inherited classes).
    """
    # Import pydantic here to avoid circular imports
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo
    
    if not issubclass(cls, BaseModel):
        raise TypeError(f"Type {cls} is not a Pydantic BaseModel")
    
    # Get Pydantic model fields and their types
    pydantic_fields = cls.model_fields if hasattr(cls, 'model_fields') else cls.__fields__  # Pydantic v2 vs v1 compatibility
    model_types = get_type_hints(cls)

    if mapper.as_input:
        # For input types, we need to handle Pydantic models specially
        # We'll create the input type from scratch rather than using the base mapper
        return create_pydantic_input_type(cls, mapper)
    
    # For output types, we need to map as a regular object but disable Pydantic handling to avoid recursion
    # We'll temporarily mark this to avoid recursion
    if hasattr(cls, '_pydantic_mapping_in_progress'):
        # If we're already mapping this class, just map it as a regular object
        return mapper.map_to_object(cls)
    
    try:
        cls._pydantic_mapping_in_progress = True
        initial_mapped_type: GraphQLType = mapper.map(cls, use_graphql_type=False)
    finally:
        if hasattr(cls, '_pydantic_mapping_in_progress'):
            delattr(cls, '_pydantic_mapping_in_progress')

    # If not mapper.as_input, proceed to map as a GraphQLObjectType (output type).
    docstrings = parse_from_object(cls)

    # Unwrap to the named type and ensure it's an GraphQLObjectType for output processing
    _unwrapped_object_type = get_named_type(initial_mapped_type)
    if not isinstance(_unwrapped_object_type, GraphQLObjectType):
        raise TypeError(
            f"The GraphQL type for Pydantic model {cls.__name__} (as an output type) must be an GraphQLObjectType, "
            f"but got {type(_unwrapped_object_type)} after unwrapping."
        )
    base_type: GraphQLObjectType = _unwrapped_object_type

    # Fields to exclude if the Pydantic model provides a `graphql_exclude_fields` method
    exclude_fields = []
    if hasattr(cls, "graphql_exclude_fields"):
        exclude_fields = cls.graphql_exclude_fields()

    # Create a dictionary of valid Pydantic properties
    # Filter out private (leading underscore) or explicitly excluded fields
    valid_properties = {}
    for name, field_info in pydantic_fields.items():
        if not name.startswith("_") and name not in exclude_fields:
            field_type = model_types.get(name)
            if field_type:
                valid_properties[name] = (field_info, field_type)

    # Build a lookup for docstring param descriptions
    param_descriptions = {}
    for doc_param in docstrings.params:
        param_descriptions[doc_param.arg_name] = (
            to_camel_case_text(doc_param.description)
            if doc_param.description is not None
            else None
        )

    # Define a function to create a single GraphQL field
    def create_graphql_field(property_name: str, field_info: FieldInfo, field_type, doc_description: str):
        """
        Create a GraphQLField or GraphQLInputField based on the mapper configuration
        and the given property type (field_type).
        """
        # Determine nullability by checking if field is required and if field_type is a Union containing `None`.
        nullable = False
        
        # Check if field is optional in Pydantic
        if hasattr(field_info, 'is_required'):
            # Pydantic v2
            nullable = not field_info.is_required()
        elif hasattr(field_info, 'required'):
            # Pydantic v1
            nullable = not field_info.required
        
        # Also check if the type itself includes None
        if typing_inspect.is_union_type(field_type):
            union_args = typing_inspect.get_args(field_type, evaluate=True)
            if type(None) in union_args:
                nullable = True

        # Map the Python type to a GraphQL type
        graph_type: GraphQLType = mapper.map(type_=field_type)

        # Wrap in GraphQLNonNull if it is not nullable
        if not nullable:
            if is_nullable_type(graph_type):
                graph_type = GraphQLNonNull(graph_type)

        # Get field description from Pydantic field or docstring
        if hasattr(field_info, 'description') and field_info.description:
            final_description = to_camel_case_text(field_info.description)
        else:
            final_description = doc_description

        # Create the appropriate GraphQL field
        if mapper.as_input:
            if not is_input_type(graph_type):
                raise TypeError(
                    f"Type '{graph_type}' mapped for property '{property_name}' of Pydantic model '{cls.__name__}' "
                    f"is not a valid GraphQLInputType."
                )
            return GraphQLInputField(type_=graph_type, description=final_description)
        else:
            if not is_output_type(graph_type):
                raise TypeError(
                    f"Type '{graph_type}' mapped for property '{property_name}' of Pydantic model '{cls.__name__}' "
                    f"is not a valid GraphQLOutputType."
                )

            # For output fields, a resolver that returns the property from the instance
            def make_resolver(prop_name):
                def resolver(instance, info=None, context=None, *args, **kwargs):
                    return getattr(instance, prop_name)
                return resolver

            return GraphQLField(
                type_=graph_type, 
                resolve=make_resolver(property_name), 
                description=final_description
            )

    # Define a factory function that returns a callable to generate all fields
    def fields_factory():
        """
        Returns a callable that creates the final dictionary of fields for this type.
        """
        existing_fields_source = base_type._fields

        def generate_fields():
            """
            Build the final dictionary of fields by merging new fields derived from
            the Pydantic model properties with any existing fields on the base type.
            """
            new_fields = {}

            # Create a GraphQLField or GraphQLInputField for each valid property
            for name, (field_info, field_type) in valid_properties.items():
                # Use the docstring description if available
                doc_description = param_descriptions.get(name, None)

                # Generate the actual GraphQL field
                graph_field = create_graphql_field(name, field_info, field_type, doc_description)

                # Use camelCase for the GraphQL field name
                camel_case_name = to_camel_case(name)
                new_fields[camel_case_name] = graph_field

            # Merge any existing fields on the base type (e.g., from inherited classes)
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

    # Override the _fields attribute on the base type with our custom factory
    base_type._fields = fields_factory()
    return base_type