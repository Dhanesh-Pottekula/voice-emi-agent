import asyncio
import json
import logging
import time
from typing import Any

from livekit.agents.llm import ChatContext, ChatMessage

from app.services.llm_client import BaseTextLLMClient, parse_json_safely
from app.voice.state import CallState

logger = logging.getLogger(__name__)

_COMPACTOR_PROMPT = """Summarize the following voice call transcript chunk into a compact JSON object.
Preserve all factual commitments, dates, verification status, language preferences, tool results, disputes, or callback times.
Return ONLY valid JSON with keys:
- "verified": boolean
- "key_facts": list of short strings
- "commitments": list of short strings
- "open_questions": list of short strings
"""


class ContextCompactor:
    """Asynchronous, cache-safe conversation compactor for long voice calls."""

    def __init__(
        self,
        llm_client: BaseTextLLMClient,
        trigger_items: int = 20,
        hot_tail_items: int = 4,
    ) -> None:
        self._client = llm_client
        self._trigger_items = trigger_items
        self._hot_tail_items = hot_tail_items
        self._is_compacting: bool = False
        self._pending_result: tuple[str, str] | None = None
        self._active_task: asyncio.Task[None] | None = None

    @staticmethod
    def _is_system_item(item: Any) -> bool:
        return getattr(item, "type", None) == "message" and getattr(item, "role", None) == "system"

    @staticmethod
    def _item_id(item: Any) -> str:
        return str(getattr(item, "id", id(item)))

    @staticmethod
    def _find_safe_cut_index(non_system_items: list[Any], target_cut: int) -> int:
        """Adjust cut index so a FunctionCall and its FunctionCallOutput are never split."""
        cut = min(target_cut, len(non_system_items) - 1)
        while cut >= 0:
            item_type = getattr(non_system_items[cut], "type", "")
            next_type = (
                getattr(non_system_items[cut + 1], "type", "")
                if cut + 1 < len(non_system_items)
                else ""
            )
            if item_type == "function_call" or next_type == "function_call_output":
                cut -= 1
                continue
            break
        return cut

    @staticmethod
    def _serialize_chunk(items: list[Any]) -> str:
        lines: list[str] = []
        for item in items:
            item_type = getattr(item, "type", "unknown")
            if item_type == "message":
                role = getattr(item, "role", "user")
                text = getattr(item, "text_content", None)
                if callable(text):
                    text = text()
                if text is None:
                    content = getattr(item, "content", "")
                    text = " ".join(str(c) for c in content) if isinstance(content, list) else str(content)
                lines.append(f"{role}: {text}")
            elif item_type == "function_call":
                lines.append(
                    f"tool_call({getattr(item, 'name', '')}): {getattr(item, 'arguments', '')}"
                )
            elif item_type == "function_call_output":
                lines.append(
                    f"tool_output({getattr(item, 'name', '')}): {getattr(item, 'output', '')}"
                )
        return "\n".join(lines)

    def apply_ready_compaction(self, turn_ctx: ChatContext, state: CallState) -> bool:
        """Apply a finished background compaction without mutating system instructions."""
        if self._pending_result is None:
            return False

        snapshot_end_id, compacted_json = self._pending_result
        self._pending_result = None

        system_items = [it for it in turn_ctx.items if self._is_system_item(it)]
        non_system = [it for it in turn_ctx.items if not self._is_system_item(it)]

        cut_idx = -1
        for idx, item in enumerate(non_system):
            if self._item_id(item) == snapshot_end_id:
                cut_idx = idx
                break

        if cut_idx < 0:
            return False

        remaining_tail = non_system[cut_idx + 1 :]
        if remaining_tail:
            first_ts = getattr(remaining_tail[0], "created_at", time.time())
            summary_ts = float(first_ts) - 0.001
        else:
            summary_ts = time.time() - 0.001

        summary_msg = ChatMessage(
            role="user",
            content=[f"[COMPACTED CALL PROGRESS]\n{compacted_json}"],
            created_at=summary_ts,
        )

        turn_ctx.items[:] = system_items + [summary_msg] + remaining_tail
        state.runtime.compacted_call_progress = compacted_json
        logger.info("Applied background context compaction (kept %d tail items).", len(remaining_tail))
        return True

    def maybe_schedule(self, turn_ctx: ChatContext, state: CallState) -> None:
        """Schedule background compaction if non-system history exceeds trigger_items."""
        if self._is_compacting or self._pending_result is not None:
            return

        non_system = [it for it in turn_ctx.items if not self._is_system_item(it)]
        if len(non_system) < self._trigger_items:
            return

        target_cut = len(non_system) - self._hot_tail_items - 1
        cut_idx = self._find_safe_cut_index(non_system, target_cut)
        if cut_idx < 2:
            return

        chunk = non_system[: cut_idx + 1]
        snapshot_end_id = self._item_id(chunk[-1])
        serialized = self._serialize_chunk(chunk)
        prior_summary = state.runtime.compacted_call_progress or ""

        self._is_compacting = True
        self._active_task = asyncio.create_task(
            self._run_compaction(snapshot_end_id, prior_summary, serialized)
        )

    async def _run_compaction(
        self, snapshot_end_id: str, prior_summary: str, serialized_chunk: str
    ) -> None:
        try:
            prompt_parts = []
            if prior_summary:
                prompt_parts.append(f"Previous summary:\n{prior_summary}")
            prompt_parts.append(f"New transcript chunk:\n{serialized_chunk}")

            response = await self._client.generate_text(
                system_prompt=_COMPACTOR_PROMPT,
                messages=[{"role": "user", "content": "\n\n".join(prompt_parts)}],
                json_mode=True,
            )
            parsed = parse_json_safely(response.text)
            self._pending_result = (snapshot_end_id, json.dumps(parsed, ensure_ascii=False))
        except asyncio.CancelledError:
            logger.debug("Background compaction cancelled on call teardown.")
            raise
        except Exception as exc:
            logger.warning("Background context compaction failed: %s", exc)
        finally:
            self._is_compacting = False

    def cancel(self) -> None:
        """Cancel any in-flight background compaction task."""
        if self._active_task is not None and not self._active_task.done():
            self._active_task.cancel()
        self._active_task = None
        self._is_compacting = False
