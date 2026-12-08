"""Unit tests for Ask Vault Session Working Memory (sliding window + multi-turn)."""

from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.core.config import settings
from app.features.video_curator.schemas import VaultChatMessage, VaultChatRequest
from app.features.video_curator.services.agent_sevice import (
    MAX_WORKING_MEMORY_MESSAGES,
    _build_conversation_contents,
    run_autonomous_curator_agent,
)

client = TestClient(app)


class TestVaultChatMemorySchemas:
    def test_valid_request_without_history_is_backward_compatible(self):
        req = VaultChatRequest(question="What is FastAPI?")
        assert req.question == "What is FastAPI?"
        assert req.history == []

    def test_valid_request_with_history(self):
        req = VaultChatRequest(
            question="Summarize the second one",
            history=[
                VaultChatMessage(role="user", content="Search FastAPI tutorials"),
                VaultChatMessage(role="model", content="1. Video A\n2. Video B"),
            ],
        )
        assert len(req.history) == 2
        assert req.history[1].role == "model"

    def test_empty_history_message_content_rejected(self):
        with pytest.raises(ValidationError):
            VaultChatMessage(role="user", content="   ")


class TestAgentWorkingMemory:
    def test_build_conversation_contents_maps_roles_and_appends_current_turn(self):
        history = [
            VaultChatMessage(role="user", content="Find FastAPI videos"),
            VaultChatMessage(role="assistant", content="Here are 2 videos: A and B."),
        ]
        contents = _build_conversation_contents("Summarize the second one", history=history)

        assert len(contents) == 3
        assert contents[0].role == "user"
        assert contents[0].parts[0].text == "Find FastAPI videos"
        assert contents[1].role == "model"
        assert contents[1].parts[0].text == "Here are 2 videos: A and B."
        assert contents[2].role == "user"
        assert contents[2].parts[0].text == "Summarize the second one"

    def test_build_conversation_contents_enforces_sliding_window(self):
        # 12 prior messages (6 turn pairs) -> should keep only last 8 + 1 current = 9
        history = [
            VaultChatMessage(
                role="user" if i % 2 == 0 else "model",
                content=f"msg-{i}",
            )
            for i in range(12)
        ]
        contents = _build_conversation_contents("latest-question", history=history)

        assert len(contents) == MAX_WORKING_MEMORY_MESSAGES + 1
        assert contents[0].parts[0].text == "msg-4"
        assert contents[-2].parts[0].text == "msg-11"
        assert contents[-1].parts[0].text == "latest-question"

    def test_run_autonomous_curator_agent_passes_multi_turn_contents(self, tmp_path):
        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Summarizing Video B as requested."
        mock_client.models.generate_content.return_value = mock_resp

        history = [
            VaultChatMessage(role="user", content="Find FastAPI tutorials"),
            VaultChatMessage(role="model", content="1. Video A\n2. Video B"),
        ]
        res = run_autonomous_curator_agent(
            user_message="Summarize the second one",
            history=history,
            client=mock_client,
        )

        assert res.success is True
        assert res.answer == "Summarizing Video B as requested."
        sent_contents = mock_client.models.generate_content.call_args.kwargs["contents"]
        assert len(sent_contents) == 3
        assert sent_contents[0].parts[0].text == "Find FastAPI tutorials"
        assert sent_contents[1].role == "model"
        assert sent_contents[2].parts[0].text == "Summarize the second one"

    @patch("app.features.video_curator.router.run_autonomous_curator_agent")
    def test_vault_chat_endpoint_forwards_history(self, mock_agent):
        from app.features.video_curator.schemas import VaultChatResponse

        mock_agent.return_value = VaultChatResponse(
            success=True,
            answer="Done!",
            cited_files=[],
            routed_count=0,
            tool_trace=[],
        )

        resp = client.post(
            "/api/v1/vault/chat",
            json={
                "question": "Compare them",
                "history": [
                    {"role": "user", "content": "Tell me about A"},
                    {"role": "model", "content": "A is async."},
                ],
            },
        )
        assert resp.status_code == 200
        assert resp.json()["answer"] == "Done!"
        call_kwargs = mock_agent.call_args.kwargs
        assert call_kwargs["user_message"] == "Compare them"
        assert len(call_kwargs["history"]) == 2
