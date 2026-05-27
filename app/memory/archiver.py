"""
Layer 2: Archive Memory - File system storage

Archives conversation history and tool results to local file system,
enabling historical retrieval via keyword search.
"""

import json
import base64
from pathlib import Path
from typing import List, Optional, Any, Dict
from datetime import datetime
from pydantic import BaseModel

from app.logger import logger


class ConversationArchiver:
    """
    Manages archival of conversation history and tool results.

    File structure:
    .conversations/
    └── {session_id}/
        ├── metadata.json           # Session metadata
        ├── messages.jsonl          # Original messages
        ├── tool_results/           # Tool call results
        │   ├── {tool_call_id}.json
        │   └── {tool_call_id}_image.jpg
        └── archive_index.json      # Index file
    """

    def __init__(self, base_path: str = ".conversations"):
        self.base_path = Path(base_path)
        self._ensure_base_path()

    def _ensure_base_path(self) -> None:
        """Ensure base directory exists"""
        self.base_path.mkdir(parents=True, exist_ok=True)

    def _get_session_dir(self, session_id: str) -> Path:
        """Get session directory path"""
        session_dir = self.base_path / session_id
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir

    async def archive_messages(
        self,
        messages: List[Any],
        session_id: str
    ) -> Path:
        """
        Archive messages to file system.

        Args:
            messages: List of Message objects to archive
            session_id: Session identifier

        Returns:
            Path to the messages file
        """
        if not messages:
            return Path("")

        session_dir = self._get_session_dir(session_id)
        messages_file = session_dir / "messages.jsonl"

        # Append messages to the file
        with open(messages_file, "a", encoding="utf-8") as f:
            for msg in messages:
                if hasattr(msg, 'to_json'):
                    f.write(msg.to_json() + "\n")
                elif hasattr(msg, 'model_dump_json'):
                    f.write(msg.model_dump_json() + "\n")
                elif hasattr(msg, 'dict'):
                    f.write(json.dumps(msg.dict(), ensure_ascii=False) + "\n")
                else:
                    f.write(json.dumps(str(msg), ensure_ascii=False) + "\n")

        logger.info(f"Archived {len(messages)} messages to {messages_file}")
        return messages_file

    async def archive_tool_result(
        self,
        tool_call_id: str,
        tool_name: str,
        result: Any,
        session_id: str,
        step: int = 0,
        image_data: Optional[str] = None
    ) -> str:
        """
        Archive a tool call result.

        Args:
            tool_call_id: Unique identifier for the tool call
            tool_name: Name of the tool
            result: Tool execution result
            session_id: Session identifier
            step: Current step number
            image_data: Optional base64 encoded image

        Returns:
            Path to the archived result file
        """
        session_dir = self._get_session_dir(session_id)
        tool_dir = session_dir / "tool_results"
        tool_dir.mkdir(exist_ok=True)

        # Prepare result data
        result_data = {
            "tool_call_id": tool_call_id,
            "tool_name": tool_name,
            "step": step,
            "timestamp": datetime.now().isoformat(),
            "result": self._serialize_result(result)
        }

        # Save result JSON
        result_file = tool_dir / f"{tool_call_id}.json"
        with open(result_file, "w", encoding="utf-8") as f:
            json.dump(result_data, f, ensure_ascii=False, indent=2)

        # Save image if present
        image_path = None
        if image_data:
            image_path = await self._save_image(tool_dir, tool_call_id, image_data)

        logger.info(f"Archived tool result: {tool_name} (id={tool_call_id})")
        return str(result_file)

    async def _save_image(
        self,
        tool_dir: Path,
        tool_call_id: str,
        image_data: str
    ) -> str:
        """Save base64 image to file"""
        image_file = tool_dir / f"{tool_call_id}_image.jpg"

        # Handle data URL format
        if "," in image_data:
            image_data = image_data.split(",")[1]

        try:
            with open(image_file, "wb") as f:
                f.write(base64.b64decode(image_data))
            return str(image_file)
        except Exception as e:
            logger.warning(f"Failed to save image: {e}")
            return ""

    def _serialize_result(self, result: Any) -> Any:
        """Serialize result to JSON-compatible format"""
        if isinstance(result, str):
            return result
        elif isinstance(result, dict):
            return result
        elif isinstance(result, list):
            return result
        elif hasattr(result, 'model_dump'):
            return result.model_dump()
        elif hasattr(result, 'dict'):
            return result.dict()
        else:
            return str(result)

    def update_index(
        self,
        session_id: str,
        entries: List[Dict]
    ) -> None:
        """
        Update archive index with new entries.

        Args:
            session_id: Session identifier
            entries: List of index entries to add
        """
        session_dir = self._get_session_dir(session_id)
        index_file = session_dir / "archive_index.json"

        # Load existing index
        index = []
        if index_file.exists():
            try:
                with open(index_file, "r", encoding="utf-8") as f:
                    index = json.load(f)
            except json.JSONDecodeError:
                logger.warning(f"Corrupted index file, starting fresh")

        # Append new entries
        index.extend(entries)

        # Save updated index
        with open(index_file, "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)

    def create_metadata(
        self,
        session_id: str,
        agent_name: str,
        user_request: str
    ) -> None:
        """Create session metadata file"""
        session_dir = self._get_session_dir(session_id)
        metadata_file = session_dir / "metadata.json"

        metadata = {
            "session_id": session_id,
            "agent_name": agent_name,
            "user_request": user_request,
            "created_at": datetime.now().isoformat(),
            "last_updated": datetime.now().isoformat()
        }

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

    def update_metadata(self, session_id: str, **kwargs) -> None:
        """Update session metadata"""
        session_dir = self._get_session_dir(session_id)
        metadata_file = session_dir / "metadata.json"

        if not metadata_file.exists():
            return

        with open(metadata_file, "r", encoding="utf-8") as f:
            metadata = json.load(f)

        metadata.update(kwargs)
        metadata["last_updated"] = datetime.now().isoformat()

        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

    def get_session_list(self) -> List[Dict]:
        """Get list of all archived sessions"""
        sessions = []
        for session_dir in self.base_path.iterdir():
            if session_dir.is_dir():
                metadata_file = session_dir / "metadata.json"
                if metadata_file.exists():
                    with open(metadata_file, "r", encoding="utf-8") as f:
                        sessions.append(json.load(f))
        return sorted(sessions, key=lambda x: x.get("created_at", ""), reverse=True)

    def generate_summary(
        self,
        result: Any,
        max_length: int = 200
    ) -> str:
        """
        Generate a brief summary of a tool result.

        Args:
            result: Tool execution result
            max_length: Maximum summary length

        Returns:
            Brief summary string
        """
        if isinstance(result, str):
            if len(result) <= max_length:
                return result
            return result[:max_length-3] + "..."
        elif isinstance(result, dict):
            # Try to extract key info
            if "output" in result:
                return self.generate_summary(result["output"], max_length)
            elif "error" in result:
                return f"Error: {result['error'][:max_length-10]}"
            return f"Dict with keys: {list(result.keys())[:5]}"
        elif isinstance(result, list):
            return f"List with {len(result)} items"
        else:
            return str(result)[:max_length]
