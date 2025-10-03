import pytest
from pydantic import BaseModel
from graphql import graphql_sync

from graphql_api import GraphQLAPI, field


class Statistics(BaseModel):
    conversations_count: int
    messages_count: int


class ExampleAPI:
    @field
    def get_stats(self) -> Statistics:
        return Statistics(
            conversations_count=1,
            messages_count=2
        )


def test_pydantic_model_mapping():
    api = GraphQLAPI(root_type=ExampleAPI)
    schema, _ = api.build_schema()
    result = graphql_sync(schema, '{ getStats { conversationsCount, messagesCount } }')
    assert result.data == {
        'getStats': {
            'conversationsCount': 1,
            'messagesCount': 2
        }
    }
    assert result.errors is None