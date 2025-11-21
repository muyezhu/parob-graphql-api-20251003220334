import pytest

pydantic = pytest.importorskip("pydantic")
BaseModel = pydantic.BaseModel

from graphql_api import GraphQLAPI, field


class TestPydanticModels:
    def test_pydantic_model_field_mapping(self):
        api = GraphQLAPI()

        class Statistics(BaseModel):
            conversations_count: int
            messages_count: int

        @api.type(is_root_type=True)
        class Query:
            @field
            def get_stats(self) -> Statistics:
                return Statistics(conversations_count=1, messages_count=2)

        executor = api.executor(Query())

        query = """
            query {
                getStats {
                    conversationsCount
                    messagesCount
                }
            }
        """

        result = executor.execute(query)

        assert not result.errors
        assert result.data == {
            "getStats": {
                "conversationsCount": 1,
                "messagesCount": 2,
            }
        }

    def test_pydantic_model_input_mapping(self):
        api = GraphQLAPI()

        class StatisticsPayload(BaseModel):
            conversations_count: int
            messages_count: int

        @api.type(is_root_type=True)
        class Query:
            @field
            def total_messages(self, stats: StatisticsPayload) -> int:
                return stats.conversations_count + stats.messages_count

        executor = api.executor(Query())

        query = """
            query($stats: StatisticsPayloadInput!) {
                totalMessages(stats: $stats)
            }
        """

        result = executor.execute(
            query,
            variables={"stats": {"conversationsCount": 3, "messagesCount": 4}},
        )

        assert not result.errors
        assert result.data == {"totalMessages": 7}
