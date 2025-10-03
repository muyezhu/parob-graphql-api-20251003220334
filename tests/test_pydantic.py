"""
Tests for Pydantic model integration with GraphQL API
"""
import pytest
from pydantic import BaseModel
from typing import Optional, List

from graphql_api.api import GraphQLAPI
from graphql_api.decorators import field


class TestPydanticIntegration:
    """Test suite for Pydantic BaseModel support in GraphQL API"""

    def test_basic_pydantic_model(self):
        """Test that a simple Pydantic model can be mapped to GraphQL"""
        api = GraphQLAPI()

        class Statistics(BaseModel):
            """User statistics model"""
            conversations_count: int
            messages_count: int

        @api.type(is_root_type=True)
        class ExampleAPI:
            @api.field
            def get_stats(self) -> Statistics:
                """Get user statistics"""
                return Statistics(
                    conversations_count=1,
                    messages_count=2
                )

        # Execute GraphQL query
        result = api.execute(
            """
            query {
                getStats {
                    conversationsCount
                    messagesCount
                }
            }
            """
        )

        expected = {
            "getStats": {
                "conversationsCount": 1,
                "messagesCount": 2
            }
        }

        assert not result.errors
        assert result.data == expected

    def test_pydantic_model_with_optional_fields(self):
        """Test Pydantic model with optional fields"""
        api = GraphQLAPI()

        class UserProfile(BaseModel):
            """User profile model with optional fields"""
            name: str
            email: str
            age: Optional[int] = None
            bio: Optional[str] = None

        @api.type(is_root_type=True)
        class UserAPI:
            @api.field
            def get_user(self, user_id: int) -> UserProfile:
                """Get user profile by ID"""
                if user_id == 1:
                    return UserProfile(
                        name="John Doe",
                        email="john@example.com",
                        age=30,
                        bio="Software developer"
                    )
                else:
                    return UserProfile(
                        name="Jane Smith",
                        email="jane@example.com"
                    )

        # Test with all fields populated
        result = api.execute(
            """
            query {
                getUser(userId: 1) {
                    name
                    email
                    age
                    bio
                }
            }
            """
        )

        expected = {
            "getUser": {
                "name": "John Doe",
                "email": "john@example.com",
                "age": 30,
                "bio": "Software developer"
            }
        }

        assert not result.errors
        assert result.data == expected

        # Test with optional fields as None
        result2 = api.execute(
            """
            query {
                getUser(userId: 2) {
                    name
                    email
                    age
                    bio
                }
            }
            """
        )

        expected2 = {
            "getUser": {
                "name": "Jane Smith",
                "email": "jane@example.com",
                "age": None,
                "bio": None
            }
        }

        assert not result2.errors
        assert result2.data == expected2

    def test_nested_pydantic_models(self):
        """Test nested Pydantic models"""
        api = GraphQLAPI()

        class Address(BaseModel):
            """Address model"""
            street: str
            city: str
            country: str
            postal_code: Optional[str] = None

        class Person(BaseModel):
            """Person model with nested address"""
            name: str
            age: int
            address: Address

        @api.type(is_root_type=True)
        class PersonAPI:
            @api.field
            def get_person(self) -> Person:
                """Get a person with address"""
                return Person(
                    name="Bob Wilson",
                    age=25,
                    address=Address(
                        street="123 Main St",
                        city="New York",
                        country="USA",
                        postal_code="10001"
                    )
                )

        result = api.execute(
            """
            query {
                getPerson {
                    name
                    age
                    address {
                        street
                        city
                        country
                        postalCode
                    }
                }
            }
            """
        )

        expected = {
            "getPerson": {
                "name": "Bob Wilson",
                "age": 25,
                "address": {
                    "street": "123 Main St",
                    "city": "New York",
                    "country": "USA",
                    "postalCode": "10001"
                }
            }
        }

        assert not result.errors
        assert result.data == expected

    def test_list_of_pydantic_models(self):
        """Test returning a list of Pydantic models"""
        api = GraphQLAPI()

        class Task(BaseModel):
            """Task model"""
            id: int
            title: str
            completed: bool

        @api.type(is_root_type=True)
        class TaskAPI:
            @api.field
            def get_tasks(self) -> List[Task]:
                """Get list of tasks"""
                return [
                    Task(id=1, title="Task 1", completed=True),
                    Task(id=2, title="Task 2", completed=False),
                    Task(id=3, title="Task 3", completed=True)
                ]

        result = api.execute(
            """
            query {
                getTasks {
                    id
                    title
                    completed
                }
            }
            """
        )

        expected = {
            "getTasks": [
                {"id": 1, "title": "Task 1", "completed": True},
                {"id": 2, "title": "Task 2", "completed": False},
                {"id": 3, "title": "Task 3", "completed": True}
            ]
        }

        assert not result.errors
        assert result.data == expected

    def test_pydantic_with_field_descriptions(self):
        """Test Pydantic models with field descriptions"""
        api = GraphQLAPI()

        class Product(BaseModel):
            """Product model with descriptions"""
            id: int
            name: str
            price: float
            in_stock: bool

            class Config:
                fields = {
                    'id': {'description': 'Unique product identifier'},
                    'name': {'description': 'Product name'},
                    'price': {'description': 'Product price in USD'},
                    'in_stock': {'description': 'Whether the product is in stock'}
                }

        @api.type(is_root_type=True)
        class ProductAPI:
            @api.field
            def get_product(self, product_id: int) -> Product:
                """Get product by ID"""
                return Product(
                    id=product_id,
                    name="Laptop",
                    price=999.99,
                    in_stock=True
                )

        result = api.execute(
            """
            query {
                getProduct(productId: 1) {
                    id
                    name
                    price
                    inStock
                }
            }
            """
        )

        expected = {
            "getProduct": {
                "id": 1,
                "name": "Laptop",
                "price": 999.99,
                "inStock": True
            }
        }

        assert not result.errors
        assert result.data == expected

    def test_pydantic_model_as_input(self):
        """Test using Pydantic model as input argument"""
        api = GraphQLAPI()

        class CreateUserInput(BaseModel):
            """Input model for creating a user"""
            name: str
            email: str
            age: Optional[int] = None

        class User(BaseModel):
            """User model"""
            id: int
            name: str
            email: str
            age: Optional[int] = None

        @api.type(is_root_type=True)
        class UserMutationAPI:
            @api.field(mutable=True)
            def create_user(self, input_data: CreateUserInput) -> User:
                """Create a new user"""
                # In a real app, this would save to database
                return User(
                    id=1,
                    name=input_data.name,
                    email=input_data.email,
                    age=input_data.age
                )

        result = api.execute(
            """
            mutation {
                createUser(inputData: {
                    name: "Alice Johnson",
                    email: "alice@example.com",
                    age: 28
                }) {
                    id
                    name
                    email
                    age
                }
            }
            """
        )

        expected = {
            "createUser": {
                "id": 1,
                "name": "Alice Johnson",
                "email": "alice@example.com",
                "age": 28
            }
        }

        assert not result.errors
        assert result.data == expected

    def test_example_from_requirements(self):
        """Test the exact example provided in requirements"""
        api = GraphQLAPI()

        class Statistics(BaseModel):
            conversations_count: int
            messages_count: int

        @api.type(is_root_type=True)
        class ExampleAPI:
            @api.field
            def get_stats(self) -> Statistics:
                return Statistics(
                    conversations_count=1,
                    messages_count=2
                )

        # Test that the API works as expected
        result = api.execute(
            """
            query {
                getStats {
                    conversationsCount
                    messagesCount
                }
            }
            """
        )

        expected = {
            "getStats": {
                "conversationsCount": 1,
                "messagesCount": 2
            }
        }

        assert not result.errors, f"Errors occurred: {result.errors}"
        assert result.data == expected, f"Expected {expected}, got {result.data}"