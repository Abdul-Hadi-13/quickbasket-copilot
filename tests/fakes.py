"""Offline fake chat model for unit tests (never calls the network)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_core.vectorstores import InMemoryVectorStore
from pydantic import BaseModel, Field


class FakeChatModel(BaseChatModel):
    """Scripted chat model compatible with LangChain's create_agent and structured output."""

    responses: list[Any] = Field(default_factory=list)
    received_messages: list[list[BaseMessage]] = Field(default_factory=list)
    model_name: str = "fake-model"
    _cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-chat-model"

    @property
    def call_count(self) -> int:
        """Return how many times the model was invoked."""
        return len(self.received_messages)

    def _next_reply(self) -> Any:
        if self._cursor < len(self.responses):
            reply = self.responses[self._cursor]
            self._cursor += 1
            return reply
        return AIMessage(content="Default fake reply.")

    def _to_ai_message(self, reply: Any) -> AIMessage:
        if isinstance(reply, AIMessage):
            return reply
        if isinstance(reply, str):
            return AIMessage(content=reply)
        if isinstance(reply, dict) and "tool_calls" in reply:
            return AIMessage(
                content=reply.get("content", ""),
                tool_calls=reply["tool_calls"],
            )
        return AIMessage(content=str(reply))

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.received_messages.append(list(messages))
        ai_msg = self._to_ai_message(self._next_reply())
        return ChatResult(generations=[ChatGeneration(message=ai_msg)])

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> FakeChatModel:
        """Return self so create_agent can bind tools while sharing call history."""
        return self

    def with_structured_output(
        self,
        schema: type[BaseModel] | dict[str, Any],
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        """Return a Runnable that records inputs and returns the next scripted object."""

        def _invoke(input_val: Any) -> Any:
            if isinstance(input_val, list):
                self.received_messages.append(list(input_val))
            elif isinstance(input_val, str):
                self.received_messages.append([HumanMessage(content=input_val)])
            else:
                self.received_messages.append([HumanMessage(content=str(input_val))])

            reply = self._next_reply()
            if isinstance(schema, type) and issubclass(schema, BaseModel):
                if isinstance(reply, schema):
                    return reply
                if isinstance(reply, dict):
                    return schema.model_validate(reply)
            return reply

        return RunnableLambda(_invoke)


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic 64-dimensional embeddings for offline tests."""
    return DeterministicFakeEmbedding(size=64)


def memory_vector_store() -> InMemoryVectorStore:
    """Return an in-memory vector store for offline tests."""
    return InMemoryVectorStore(fake_embeddings())
