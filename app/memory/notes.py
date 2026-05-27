"""
Layer 3: Long-term Memory - Notes System

Semi-automatic notes management: Agent suggests, user confirms.
"""

import json
from pathlib import Path
from typing import List, Optional, TYPE_CHECKING
from datetime import datetime
from pydantic import BaseModel, Field

from app.logger import logger

if TYPE_CHECKING:
    from app.llm import LLM


# Default note templates
NOTE_TEMPLATES = {
    "user_goals.md": """# User Goals

This file records the user's core objectives and requirements.

---
""",
    "key_decisions.md": """# Key Decisions

This file records important decisions made during the conversation and their reasons.

---
""",
    "entities.md": """# Entities

This file records key entities mentioned: names, projects, files, etc.

---
""",
    "lessons_learned.md": """# Lessons Learned

This file records experience and lessons from the conversation.

---
"""
}


class NoteSuggestion(BaseModel):
    """A suggestion for adding/updating a note"""
    file: str  # Target note file
    action: str = "append"  # "append" or "update"
    content: str  # Content to add
    reason: str  # Why this is being suggested
    priority: str = "medium"  # "high", "medium", "low"


# Prompt for extracting notes from conversation
NOTES_EXTRACTION_PROMPT = """Analyze the following conversation and extract information worth recording.

Please identify:
1. **User Goals**: Core objectives and requirements (record to user_goals.md)
2. **Key Decisions**: Important decisions and their reasons (record to key_decisions.md)
3. **Entities**: Key entities mentioned - names, projects, files, etc. (record to entities.md)
4. **Lessons**: Experience or insights gained (record to lessons_learned.md)

Conversation:
{conversation_text}

Output format (JSON array):
```json
[
  {{
    "file": "user_goals.md",
    "action": "append",
    "content": "Content to add",
    "reason": "Why this is important",
    "priority": "high"
  }}
]
```

Only output meaningful suggestions, not trivial information.
If nothing important found, output: []
"""


class NotesManager:
    """
    Manages long-term notes with semi-automatic maintenance.

    Files:
    - notes/user_goals.md
    - notes/key_decisions.md
    - notes/entities.md
    - notes/lessons_learned.md
    """

    def __init__(self, notes_path: str = "notes"):
        self.notes_path = Path(notes_path)
        self._initialize_notes()

    def _initialize_notes(self) -> None:
        """Create notes directory and template files if not exist"""
        self.notes_path.mkdir(parents=True, exist_ok=True)

        for filename, template in NOTE_TEMPLATES.items():
            note_file = self.notes_path / filename
            if not note_file.exists():
                with open(note_file, "w", encoding="utf-8") as f:
                    f.write(template)
                logger.info(f"Created note template: {filename}")

    async def suggest_notes(
        self,
        messages: List,
        llm: "LLM"
    ) -> List[NoteSuggestion]:
        """
        Analyze conversation and generate note suggestions.

        Args:
            messages: List of Message objects to analyze
            llm: LLM instance for analysis

        Returns:
            List of NoteSuggestion objects
        """
        try:
            conversation_text = self._format_messages(messages)

            if len(conversation_text) < 200:
                return []  # Too short to extract meaningful notes

            prompt = NOTES_EXTRACTION_PROMPT.format(
                conversation_text=conversation_text[:5000]  # Limit length
            )

            response = await llm.ask(
                messages=[{"role": "user", "content": prompt}],
                stream=False
            )

            return self._parse_suggestions(response)

        except Exception as e:
            logger.warning(f"Note suggestion failed: {e}")
            return []

    def _format_messages(self, messages: List) -> str:
        """Format messages for analysis"""
        lines = []
        for msg in messages:
            role = getattr(msg, 'role', 'unknown')
            content = getattr(msg, 'content', '')

            if not content:
                continue

            if len(content) > 500:
                content = content[:500] + "..."

            lines.append(f"{role.upper()}: {content}")

        return "\n\n".join(lines)

    def _parse_suggestions(self, response: str) -> List[NoteSuggestion]:
        """Parse LLM response into NoteSuggestion objects"""
        suggestions = []

        try:
            # Try to extract JSON from response
            json_start = response.find('[')
            json_end = response.rfind(']') + 1

            if json_start >= 0 and json_end > json_start:
                json_str = response[json_start:json_end]
                data = json.loads(json_str)

                for item in data:
                    if isinstance(item, dict) and 'file' in item:
                        suggestions.append(NoteSuggestion(
                            file=item.get('file', 'notes.md'),
                            action=item.get('action', 'append'),
                            content=item.get('content', ''),
                            reason=item.get('reason', ''),
                            priority=item.get('priority', 'medium')
                        ))

        except json.JSONDecodeError as e:
            logger.warning(f"Failed to parse suggestions: {e}")

        return suggestions

    async def confirm_and_write(
        self,
        suggestions: List[NoteSuggestion],
        user_confirmation: bool
    ) -> bool:
        """
        Write notes after user confirmation.

        Args:
            suggestions: List of suggestions to write
            user_confirmation: Whether user approved

        Returns:
            True if notes were written
        """
        if not user_confirmation or not suggestions:
            return False

        written = 0
        for suggestion in suggestions:
            try:
                note_file = self.notes_path / suggestion.file

                # Ensure file exists
                if not note_file.exists():
                    self._initialize_notes()

                # Append content with timestamp
                with open(note_file, "a", encoding="utf-8") as f:
                    f.write(f"\n## {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
                    f.write(f"{suggestion.content}\n")
                    f.write(f"*(Reason: {suggestion.reason})*\n")

                written += 1
                logger.info(f"Wrote note to {suggestion.file}")

            except Exception as e:
                logger.error(f"Failed to write note {suggestion.file}: {e}")

        return written > 0

    def format_suggestions_for_display(
        self,
        suggestions: List[NoteSuggestion]
    ) -> str:
        """Format suggestions for user display"""
        if not suggestions:
            return "No suggestions to display."

        lines = ["I found some information worth recording to notes:\n"]

        for i, s in enumerate(suggestions, 1):
            priority_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(s.priority, "⚪")
            lines.append(f"{i}. {priority_icon} **{s.file}**")
            lines.append(f"   Content: {s.content[:100]}...")
            lines.append(f"   Reason: {s.reason}")
            lines.append("")

        return "\n".join(lines)

    def read_notes(self, filename: str) -> str:
        """Read a note file"""
        note_file = self.notes_path / filename
        if note_file.exists():
            with open(note_file, "r", encoding="utf-8") as f:
                return f.read()
        return ""

    def read_all_notes(self) -> dict:
        """Read all note files"""
        notes = {}
        for filename in NOTE_TEMPLATES.keys():
            notes[filename] = self.read_notes(filename)
        return notes

    def search_notes(self, keyword: str) -> List[dict]:
        """Search for keyword in all notes"""
        results = []
        keyword_lower = keyword.lower()

        for filename in NOTE_TEMPLATES.keys():
            content = self.read_notes(filename)
            if keyword_lower in content.lower():
                # Find relevant excerpts
                lines = content.split('\n')
                excerpts = []
                for i, line in enumerate(lines):
                    if keyword_lower in line.lower():
                        start = max(0, i - 2)
                        end = min(len(lines), i + 3)
                        excerpts.append('\n'.join(lines[start:end]))

                results.append({
                    "file": filename,
                    "excerpts": excerpts[:3]  # Limit to 3 excerpts per file
                })

        return results
