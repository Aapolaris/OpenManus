"""
Context Compressor - Intelligent context compression

Compresses conversation history when token usage reaches threshold,
generating summaries and archiving old messages.
"""

from typing import List, Optional, TYPE_CHECKING
from datetime import datetime

from app.logger import logger
from app.memory.archiver import ConversationArchiver
from app.schema import Message

if TYPE_CHECKING:
    from app.llm import LLM
    from app.memory.notes import NotesManager


# Prompt template for generating conversation summaries
SUMMARY_PROMPT = """Please generate a concise summary of the following conversation history.

Focus on:
1. User's core goals and requirements
2. Key steps completed and decisions made
3. Important findings or conclusions
4. Unresolved issues or blockers

Conversation History:
{conversation_text}

Please output the summary in concise bullet points (max 500 words):"""


class ContextCompressor:
    """
    Manages context compression when token threshold is reached.

    Features:
    - Token threshold monitoring
    - LLM-powered summary generation
    - Message archiving
    - Layered context window construction
    """

    def __init__(
        self,
        archiver: Optional[ConversationArchiver] = None,
        compression_threshold: float = 0.7,
        keep_recent_count: int = 10
    ):
        self.archiver = archiver or ConversationArchiver()
        self.compression_threshold = compression_threshold
        self.keep_recent_count = keep_recent_count

    def should_compress(
        self,
        current_tokens: int,
        max_tokens: int
    ) -> bool:
        """Check if compression threshold has been reached"""
        if max_tokens == 0:
            return False
        return (current_tokens / max_tokens) >= self.compression_threshold

    async def compress(
        self,
        messages: List[Message],
        llm: "LLM",
        session_id: str,
        system_prompt: Optional[str] = None,
        notes_manager: Optional["NotesManager"] = None,
        current_step: int = 0
    ) -> tuple[List[Message], str, int]:
        """
        Execute compression and return new messages.

        Args:
            messages: List of messages to compress
            llm: LLM instance for summary generation
            session_id: Session identifier for archiving
            system_prompt: System prompt to include in new context
            notes_manager: Notes manager for extracting notes before compression
            current_step: Current execution step

        Returns:
            Tuple of (new_messages, compressed_summary, new_token_count)
        """
        try:
            if len(messages) <= self.keep_recent_count:
                logger.debug("Not enough messages to compress")
                return messages, "", 0

            # Determine messages to archive vs keep
            to_archive = messages[:-self.keep_recent_count]
            to_keep = messages[-self.keep_recent_count:]

            if not to_archive:
                return messages, "", 0

            # 1. Extract notes BEFORE compression (avoid information loss)
            if notes_manager:
                await self._extract_notes_before_compression(to_archive, llm, notes_manager)

            # 2. Archive old messages to file system
            await self.archiver.archive_messages(to_archive, session_id)

            # 3. Generate compression summary
            summary = await self._generate_summary(to_archive, llm)

            # 4. Build new layered context
            new_messages = self._build_compressed_context(
                system_prompt=system_prompt,
                compressed_summary=summary,
                recent_messages=to_keep
            )

            # 5. Calculate token count using LLM's tokenizer
            new_tokens = self._calculate_tokens(new_messages, llm)

            logger.info(
                f"Compression complete: kept {len(to_keep)} messages, "
                f"archived {len(to_archive)}, summary: {len(summary)} chars, "
                f"new_tokens: {new_tokens}"
            )

            return new_messages, summary, new_tokens

        except Exception as e:
            logger.error(f"Compression failed: {e}")
            return messages, "", 0

    async def _extract_notes_before_compression(
        self,
        to_archive: List[Message],
        llm: "LLM",
        notes_manager: "NotesManager"
    ) -> None:
        """Extract notes from messages BEFORE compression to avoid information loss."""
        try:
            suggestions = await notes_manager.suggest_notes(to_archive, llm)

            if suggestions:
                suggestion_text = notes_manager.format_suggestions_for_display(suggestions)
                logger.info(f"Notes suggestions (before compression):\n{suggestion_text}")

                # Note: In full implementation, this would use AskHuman tool
                # to get user confirmation before writing

        except Exception as e:
            logger.warning(f"Notes extraction failed: {e}")

    def _build_compressed_context(
        self,
        system_prompt: Optional[str],
        compressed_summary: str,
        recent_messages: List[Message]
    ) -> List[Message]:
        """
        Build layered context after compression.

        Structure:
        1. System prompt
        2. Compressed summary (as system message)
        3. Recent messages
        """
        new_messages = []

        # Layer 1: System prompt
        if system_prompt:
            new_messages.append(Message.system_message(system_prompt))

        # Layer 2: Compressed summary
        if compressed_summary:
            summary_content = f"[Conversation History Summary]\n{compressed_summary}"
            new_messages.append(Message.system_message(summary_content))

        # Layer 3: Recent messages
        new_messages.extend(recent_messages)

        return new_messages

    async def _generate_summary(
        self,
        messages: List[Message],
        llm: "LLM"
    ) -> str:
        """Generate summary using LLM"""
        try:
            conversation_text = self._format_messages_for_summary(messages)

            if len(conversation_text) < 500:
                # Too short to summarize
                return conversation_text

            prompt = SUMMARY_PROMPT.format(conversation_text=conversation_text)

            # Use a separate call for summary (not affecting main conversation)
            summary = await llm.ask(
                messages=[{"role": "user", "content": prompt}],
                stream=False
            )

            return summary.strip()

        except Exception as e:
            logger.warning(f"Summary generation failed: {e}")
            # Fallback: create simple summary
            return self._create_fallback_summary(messages)

    def _format_messages_for_summary(self, messages: List[Message]) -> str:
        """Format messages for summary generation"""
        lines = []
        for msg in messages:
            role = getattr(msg, 'role', 'unknown')
            content = getattr(msg, 'content', '')

            if not content:
                continue

            # Truncate very long content
            if len(content) > 1000:
                content = content[:1000] + "..."

            # Handle tool calls
            tool_calls = getattr(msg, 'tool_calls', None)
            if tool_calls:
                tools = [tc.function.name for tc in tool_calls if hasattr(tc, 'function')]
                content = f"[Tool calls: {', '.join(tools)}] {content}"

            lines.append(f"{role.upper()}: {content}")

        return "\n\n".join(lines)

    def _create_fallback_summary(self, messages: List[Message]) -> str:
        """Create simple summary without LLM"""
        user_msgs = [m for m in messages if getattr(m, 'role', '') == 'user']
        assistant_msgs = [m for m in messages if getattr(m, 'role', '') == 'assistant']
        tool_msgs = [m for m in messages if getattr(m, 'role', '') == 'tool']

        summary_parts = [
            f"- {len(user_msgs)} user messages",
            f"- {len(assistant_msgs)} assistant responses",
            f"- {len(tool_msgs)} tool executions",
        ]

        # Extract key user requests
        for msg in user_msgs[:3]:
            content = getattr(msg, 'content', '')
            if content:
                summary_parts.append(f"- User requested: {content[:100]}...")

        return "\n".join(summary_parts)

    def _calculate_tokens(self, messages: List[Message], llm: "LLM") -> int:
        """Calculate token count using LLM's tokenizer"""
        try:
            message_dicts = [msg.to_dict() for msg in messages]
            return llm.count_message_tokens(message_dicts)
        except Exception as e:
            logger.warning(f"Token calculation failed: {e}")
            # Fallback: rough estimation (~4 chars per token)
            total_chars = sum(len(getattr(msg, 'content', '') or '') for msg in messages)
            return total_chars // 4
