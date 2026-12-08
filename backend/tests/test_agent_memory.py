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


class TestAgentLearningFocusTools:
    def test_focus_tools_registered_and_read_before_write_instructed(self, tmp_path):
        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "OK"
        mock_client.models.generate_content.return_value = mock_resp

        run_autonomous_curator_agent(user_message="Halo", client=mock_client)

        config = mock_client.models.generate_content.call_args.kwargs["config"]
        tool_names = [fn.__name__ for fn in config.tools]
        assert "get_learning_focus" in tool_names
        assert "update_learning_focus" in tool_names
        assert len(tool_names) == 7
        assert "get_learning_focus()" in config.system_instruction
        assert "update_learning_focus(" in config.system_instruction

    def test_get_and_update_learning_focus_preserves_anti_goals_and_validates_depth(self, tmp_path):
        import json
        from app.features.video_curator.tools.obsidian_tool import get_focus_targets, save_focus_targets

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        save_focus_targets(
            settings.curator_vault_path,
            {
                "topics": ["FastAPI"],
                "depth_preset": "cheatsheet",
                "anti_goals": ["No beginner setup"],
            },
        )

        mock_client = MagicMock()
        captured_focus = {}

        def fake_generate_content(**kwargs):
            config = kwargs.get("config")
            # Call 1: agent invocation with tools
            if config and getattr(config, "tools", None):
                tools_by_name = {fn.__name__: fn for fn in config.tools}
                captured_focus["before"] = tools_by_name["get_learning_focus"]()
                captured_focus["update_msg"] = tools_by_name["update_learning_focus"](
                    topics=["FastAPI", "#System Design"],
                    depth_preset="invalid_preset",
                    anti_goals=None,
                )
                resp = MagicMock()
                resp.text = "Fokus belajar diperbarui."
                return resp

            # Call 2: generate_topic_query_variations JSON response
            var_resp = MagicMock()
            var_resp.text = json.dumps(
                {
                    "variations": {
                        "FastAPI": ["FastAPI async patterns"],
                        "System Design": ["System Design scalability"],
                    }
                }
            )
            return var_resp

        mock_client.models.generate_content.side_effect = fake_generate_content

        res = run_autonomous_curator_agent(
            user_message="Tambahkan System Design ke fokus belajar saya",
            client=mock_client,
        )

        assert res.success is True
        assert captured_focus["before"]["topics"] == ["FastAPI"]
        assert captured_focus["before"]["depth_preset"] == "cheatsheet"
        assert captured_focus["before"]["anti_goals"] == ["No beginner setup"]
        assert "Sukses!" in captured_focus["update_msg"]
        assert res.tool_trace[0] == "get_learning_focus()"
        assert res.tool_trace[1].startswith("update_learning_focus(")
        assert "my_focus.md" not in res.cited_files

        persisted = get_focus_targets(settings.curator_vault_path)
        assert persisted["topics"] == ["FastAPI", "System Design"]
        assert persisted["depth_preset"] == "deepdive"
        assert persisted["anti_goals"] == ["No beginner setup"]
        assert "System Design" in persisted["query_variations"]


class TestRagasEvalLogger:
    def test_append_custom_eval_log_schema_truncation_no_tool_and_upsert(self, tmp_path):
        import json
        from app.features.video_curator.services.eval_logger import append_custom_eval_log

        log_file = tmp_path / "log_youtube.json"

        # 1. Empty tool_traces -> NO_TOOL_CALLED
        append_custom_eval_log(
            file_path=log_file,
            scenario_id="EDG-01",
            category="EdgeCase",
            user_input="Topik di luar konteks",
            tool_traces=[],
            final_response="Tidak ditemukan.",
        )

        # 2. Oversized output -> truncated to 30000 chars + suffix
        long_text = "A" * 35000
        append_custom_eval_log(
            file_path=log_file,
            scenario_id="STD-01",
            category="Standar",
            user_input="Cari video FastAPI",
            tool_traces=[
                {"name": "search_youtube_videos", "args": {"query": "FastAPI"}, "output": long_text}
            ],
            final_response="Ini videonya.",
        )

        # 3. Re-run EDG-01 -> upserts in place instead of duplicating
        append_custom_eval_log(
            file_path=log_file,
            scenario_id="EDG-01",
            category="EdgeCase",
            user_input="Topik di luar konteks (revisi)",
            tool_traces=[],
            final_response="Diperbarui.",
        )

        data = json.loads(log_file.read_text(encoding="utf-8"))
        assert len(data) == 2
        assert data[0]["scenario_id"] == "EDG-01"
        assert data[0]["retrieved_contexts"] == ["NO_TOOL_CALLED"]
        assert data[0]["response"] == "Diperbarui."
        assert data[0]["human_eval"] == {
            "correctness": 5,
            "helpfulness": 5,
            "grounding": 5,
            "completeness": 5,
        }

        assert data[1]["scenario_id"] == "STD-01"
        assert data[1]["retrieved_contexts"][0] == 'TOOL_CALL: search_youtube_videos({"query": "FastAPI"})'
        assert data[1]["retrieved_contexts"][1].startswith("API_RESPONSE: ")
        assert data[1]["retrieved_contexts"][1].endswith("... [TRUNCATED]")
        assert len(data[1]["retrieved_contexts"][1]) < 30050

    def test_agent_writes_eval_log_when_eval_params_provided(self, tmp_path):
        import json

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        log_file = tmp_path / "log_youtube.json"
        mock_client = MagicMock()

        def fake_generate_content(**kwargs):
            tools_by_name = {fn.__name__: fn for fn in kwargs["config"].tools}
            tools_by_name["get_learning_focus"]()
            resp = MagicMock()
            resp.text = "Fokus belajar Anda saat ini adalah FastAPI."
            return resp

        mock_client.models.generate_content.side_effect = fake_generate_content

        res = run_autonomous_curator_agent(
            user_message="Apa fokus belajar saya?",
            client=mock_client,
            eval_scenario_id="STD-02",
            eval_category="Standar",
            eval_log_path=log_file,
        )

        assert res.success is True
        data = json.loads(log_file.read_text(encoding="utf-8"))
        assert len(data) == 1
        assert data[0]["scenario_id"] == "STD-02"
        assert data[0]["category"] == "Standar"
        assert data[0]["retrieved_contexts"][0] == "TOOL_CALL: get_learning_focus({})"
        assert data[0]["retrieved_contexts"][1].startswith("API_RESPONSE: ")

    @patch("app.features.video_curator.router.run_autonomous_curator_agent")
    def test_vault_chat_endpoint_forwards_eval_params(self, mock_agent):
        from app.features.video_curator.schemas import VaultChatResponse

        mock_agent.return_value = VaultChatResponse(success=True, answer="OK")

        resp = client.post(
            "/api/v1/vault/chat",
            json={
                "question": "Cek vault",
                "eval_scenario_id": "FLT-01",
                "eval_category": "Filter",
            },
        )
        assert resp.status_code == 200
        call_kwargs = mock_agent.call_args.kwargs
        assert call_kwargs["eval_scenario_id"] == "FLT-01"
        assert call_kwargs["eval_category"] == "Filter"

    @pytest.mark.parametrize(
        "raw_msg,expected_id,expected_cat,expected_prompt",
        [
            ("(YT-STD-01) Tampilkan daftar catatan", "YT-STD-01", "Standar", "Tampilkan daftar catatan"),
            ("[yt-fil-03] Cari video FastAPI", "YT-FIL-03", "Filter", "Cari video FastAPI"),
            ("(YT-ERR-02) Video tidak ada", "YT-ERR-02", "EdgeCase", "Video tidak ada"),
        ],
    )
    def test_chat_prefix_auto_triggers_eval_log(
        self, tmp_path, raw_msg, expected_id, expected_cat, expected_prompt
    ):
        import json

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        log_file = tmp_path / "log_youtube.json"
        mock_client = MagicMock()
        mock_resp = MagicMock()
        mock_resp.text = "Hasil eksekusi."
        mock_client.models.generate_content.return_value = mock_resp

        res = run_autonomous_curator_agent(
            user_message=raw_msg,
            client=mock_client,
            eval_log_path=log_file,
        )

        assert res.success is True
        sent_contents = mock_client.models.generate_content.call_args.kwargs["contents"]
        assert sent_contents[-1].parts[0].text == expected_prompt

        data = json.loads(log_file.read_text(encoding="utf-8"))
        assert len(data) == 1
        assert data[0]["scenario_id"] == expected_id
        assert data[0]["category"] == expected_cat
        assert data[0]["user_input"] == expected_prompt
        assert data[0]["retrieved_contexts"] == ["NO_TOOL_CALLED"]

    @patch(
        "app.features.video_curator.services.agent_sevice.fetch_youtube_transcript",
        side_effect=RuntimeError("Gagal mengambil transkrip. Layanan mungkin dibatasi."),
    )
    def test_get_video_transcript_emits_rate_limit_stop_signal(self, _mock_fetch, tmp_path):
        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        mock_client = MagicMock()
        captured = {}

        def fake_generate_content(**kwargs):
            tools_by_name = {fn.__name__: fn for fn in kwargs["config"].tools}
            captured["tool_out"] = tools_by_name["get_video_transcript"]("t779DVjCKCs")
            captured["sys"] = kwargs["config"].system_instruction
            resp = MagicMock()
            resp.text = "Akses transkrip YouTube sedang dibatasi."
            return resp

        mock_client.models.generate_content.side_effect = fake_generate_content

        res = run_autonomous_curator_agent(
            user_message="Ringkas video t779DVjCKCs",
            client=mock_client,
        )

        assert res.success is True
        assert "[RATE_LIMITED:" in captured["tool_out"]
        assert "DILARANG" in captured["sys"]
        assert "save_note_to_obsidian" in captured["sys"]


class TestVaultChatStreaming:
    def test_stream_autonomous_curator_agent_executes_tool_and_streams_tokens(self, tmp_path):
        import json
        from google.genai import types
        from app.features.video_curator.services.agent_sevice import stream_autonomous_curator_agent

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        log_file = tmp_path / "log_youtube.json"

        fc = types.FunctionCall(name="get_learning_focus", args={})

        turn1_chunk = MagicMock()
        turn1_chunk.function_calls = [fc]
        turn1_chunk.text = None

        turn2_chunk1 = MagicMock()
        turn2_chunk1.function_calls = None
        turn2_chunk1.text = "Fokus belajar "

        turn2_chunk2 = MagicMock()
        turn2_chunk2.function_calls = None
        turn2_chunk2.text = "Anda aktif."

        mock_client = MagicMock()
        mock_client.models.generate_content_stream.side_effect = [
            iter([turn1_chunk]),
            iter([turn2_chunk1, turn2_chunk2]),
        ]

        events = []
        for raw_sse in stream_autonomous_curator_agent(
            user_message="(YT-STD-03) Cek fokus belajar saya",
            client=mock_client,
            eval_log_path=log_file,
        ):
            assert raw_sse.startswith("data: ")
            events.append(json.loads(raw_sse[6:].strip()))

        assert [e["type"] for e in events] == ["tool", "token", "token", "done"]
        assert events[0]["name"] == "get_learning_focus"
        assert events[-1]["answer"] == "Fokus belajar Anda aktif."
        assert events[-1]["tool_trace"] == ["get_learning_focus()"]

        eval_data = json.loads(log_file.read_text(encoding="utf-8"))
        assert eval_data[0]["scenario_id"] == "YT-STD-03"
        assert eval_data[0]["response"] == "Fokus belajar Anda aktif."

    def test_stream_preserves_thought_signature_in_model_parts(self, tmp_path):
        from google.genai import types
        from app.features.video_curator.services.agent_sevice import stream_autonomous_curator_agent

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        sig_bytes = b"test_thought_sig"
        fc_part = types.Part(
            function_call=types.FunctionCall(name="get_learning_focus", args={}),
            thought_signature=sig_bytes,
        )
        turn1_chunk = types.GenerateContentResponse(
            candidates=[
                types.Candidate(
                    content=types.Content(role="model", parts=[fc_part])
                )
            ]
        )
        turn2_chunk = types.GenerateContentResponse(
            candidates=[
                types.Candidate(
                    content=types.Content(
                        role="model",
                        parts=[types.Part.from_text(text="Selesai.")],
                    )
                )
            ]
        )

        mock_client = MagicMock()
        mock_client.models.generate_content_stream.side_effect = [
            iter([turn1_chunk]),
            iter([turn2_chunk]),
        ]

        list(stream_autonomous_curator_agent(user_message="Cek fokus", client=mock_client))

        second_call_contents = mock_client.models.generate_content_stream.call_args_list[1].kwargs["contents"]
        model_turn = next(c for c in second_call_contents if c.role == "model")
        assert model_turn.parts[0].thought_signature == sig_bytes

    @patch("app.features.video_curator.services.agent_sevice.search_candidate_videos")
    def test_search_youtube_videos_empty_emits_no_search_results_signal(self, mock_search, tmp_path):
        from app.features.video_curator.tools.radar_tool import RadarSearchResult

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        mock_search.return_value = RadarSearchResult(candidates=[], continuation_token=None)
        mock_client = MagicMock()
        captured = {}

        def fake_generate_content(**kwargs):
            tools_by_name = {fn.__name__: fn for fn in kwargs["config"].tools}
            captured["tool_out"] = tools_by_name["search_youtube_videos"]("xzqwkj12345")
            captured["sys"] = kwargs["config"].system_instruction
            resp = MagicMock()
            resp.text = "Video tidak ditemukan."
            return resp

        mock_client.models.generate_content.side_effect = fake_generate_content

        res = run_autonomous_curator_agent(
            user_message="(YT-ERR-05) Carikan video tentang xzqwkj12345",
            client=mock_client,
        )

        assert res.success is True
        assert captured["tool_out"][0]["status"] == "NO_RESULTS"
        assert "[NO_SEARCH_RESULTS]" in captured["tool_out"][0]["info"]
        assert "[NO_SEARCH_RESULTS]" in captured["sys"]

    def test_stream_stops_at_max_tool_rounds_and_persists_eval_log(self, tmp_path):
        import json
        from google.genai import types
        from app.features.video_curator.services.agent_sevice import (
            MAX_TOOL_ROUNDS,
            stream_autonomous_curator_agent,
        )

        settings.OBSIDIAN_VAULT_PATH = tmp_path / "Vault"
        log_file = tmp_path / "log_youtube.json"

        def make_tool_chunk():
            fc_part = types.Part(
                function_call=types.FunctionCall(name="get_learning_focus", args={})
            )
            return types.GenerateContentResponse(
                candidates=[types.Candidate(content=types.Content(role="model", parts=[fc_part]))]
            )

        mock_client = MagicMock()
        mock_client.models.generate_content_stream.side_effect = [
            iter([make_tool_chunk()]) for _ in range(MAX_TOOL_ROUNDS + 1)
        ]

        events = [
            json.loads(raw[6:].strip())
            for raw in stream_autonomous_curator_agent(
                user_message="(YT-ERR-05) Loop test",
                client=mock_client,
                eval_log_path=log_file,
            )
        ]

        assert events[-1]["type"] == "done"
        assert "Batas maksimum iterasi tool tercapai" in events[-1]["answer"]
        assert len(events[-1]["tool_trace"]) == MAX_TOOL_ROUNDS
        eval_data = json.loads(log_file.read_text(encoding="utf-8"))
        assert eval_data[0]["scenario_id"] == "YT-ERR-05"

    @patch("app.features.video_curator.router.stream_autonomous_curator_agent")
    def test_vault_chat_stream_endpoint_returns_event_stream(self, mock_stream):
        mock_stream.return_value = iter(
            [
                'data: {"type": "token", "text": "Halo"}\n\n',
                'data: {"type": "done", "answer": "Halo", "cited_files": [], "routed_count": 0, "tool_trace": []}\n\n',
            ]
        )

        resp = client.post("/api/v1/vault/chat/stream", json={"question": "Halo"})
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        assert '"type": "done"' in resp.text
