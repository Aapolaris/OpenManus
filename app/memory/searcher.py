"""
Archive Searcher - Keyword search for archived conversations

Provides search instructions for LLM to retrieve historical information
from archived conversations using grep and other tools.
"""

import json
from pathlib import Path
from typing import List, Optional, Dict
from datetime import datetime

from app.logger import logger


class ArchiveSearcher:
    """
    Provides search capabilities for archived conversations.

    Uses grep and other command-line tools for keyword search.
    The search instructions are meant to be executed by LLM via Bash/Python tools.
    """

    def __init__(self, archive_path: str = ".conversations"):
        self.archive_path = Path(archive_path)

    def get_search_instruction(
        self,
        keywords: List[str],
        session_id: Optional[str] = None
    ) -> str:
        """
        Generate search instructions for LLM to execute.

        Args:
            keywords: List of keywords to search
            session_id: Optional session ID to limit search scope

        Returns:
            Search instruction string
        """
        keyword_pattern = '|'.join(keywords)
        session_dir = f"{session_id}/" if session_id else ""

        instruction = f"""## Archive Search Instructions

To search for historical information in archived conversations, you can use the following commands:

### 1. Search messages
```bash
# Search for keywords in archived messages
grep -r -i "{keyword_pattern}" .conversations/{session_dir}messages.jsonl

# Show context around matches (2 lines before and after)
grep -r -i -B2 -A2 "{keyword_pattern}" .conversations/{session_dir}messages.jsonl
```

### 2. Search tool results
```bash
# Search in tool execution results
grep -r -i "{keyword_pattern}" .conversations/{session_dir}tool_results/

# Search in specific tool result file
grep -i "{keyword_pattern}" .conversations/{session_dir}tool_results/*.json
```

### 3. View archive index
```bash
# View the archive index for a session
cat .conversations/{session_dir}archive_index.json | python -m json.tool
```

### 4. Python search script
Alternatively, use PythonExecute tool:
```python
import json
from pathlib import Path

keywords = {keywords}
archive_path = Path(".conversations")

for session_dir in archive_path.iterdir():
    if not session_dir.is_dir():
        continue

    # Search messages
    messages_file = session_dir / "messages.jsonl"
    if messages_file.exists():
        with open(messages_file, 'r', encoding='utf-8') as f:
            for line in f:
                try:
                    msg = json.loads(line)
                    content = msg.get('content', '')
                    if any(kw.lower() in content.lower() for kw in keywords):
                        print(f"Found in {{session_dir.name}}: {{content[:200]}}...")
                except:
                    pass
```

Replace `{session_dir}` with specific session ID if known, or leave empty to search all sessions.
"""
        return instruction

    def search_messages(
        self,
        keywords: List[str],
        session_id: Optional[str] = None,
        max_results: int = 10
    ) -> List[Dict]:
        """
        Perform direct search in archived messages.

        Args:
            keywords: List of keywords to search
            session_id: Optional session ID to limit search
            max_results: Maximum number of results

        Returns:
            List of matching messages with context
        """
        results = []
        keywords_lower = [kw.lower() for kw in keywords]

        # Determine search scope
        if session_id:
            session_dirs = [self.archive_path / session_id]
        else:
            session_dirs = [d for d in self.archive_path.iterdir() if d.is_dir()]

        for session_dir in session_dirs:
            if not session_dir.exists():
                continue

            messages_file = session_dir / "messages.jsonl"
            if not messages_file.exists():
                continue

            with open(messages_file, "r", encoding="utf-8") as f:
                for line_num, line in enumerate(f):
                    try:
                        msg = json.loads(line)
                        content = msg.get('content', '')

                        # Check for keyword matches
                        if any(kw in content.lower() for kw in keywords_lower):
                            results.append({
                                "session_id": session_dir.name,
                                "line": line_num,
                                "role": msg.get('role', 'unknown'),
                                "content": content[:500],
                                "matched_keywords": [
                                    kw for kw in keywords_lower
                                    if kw in content.lower()
                                ]
                            })

                            if len(results) >= max_results:
                                return results

                    except json.JSONDecodeError:
                        continue

        return results

    def search_tool_results(
        self,
        keywords: List[str],
        session_id: Optional[str] = None,
        max_results: int = 10
    ) -> List[Dict]:
        """
        Search in archived tool results.

        Args:
            keywords: List of keywords to search
            session_id: Optional session ID to limit search
            max_results: Maximum number of results

        Returns:
            List of matching tool results
        """
        results = []
        keywords_lower = [kw.lower() for kw in keywords]

        # Determine search scope
        if session_id:
            session_dirs = [self.archive_path / session_id]
        else:
            session_dirs = [d for d in self.archive_path.iterdir() if d.is_dir()]

        for session_dir in session_dirs:
            if not session_dir.exists():
                continue

            tool_dir = session_dir / "tool_results"
            if not tool_dir.exists():
                continue

            for result_file in tool_dir.glob("*.json"):
                if result_file.name == "archive_index.json":
                    continue

                try:
                    with open(result_file, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    result_str = json.dumps(data, ensure_ascii=False)
                    if any(kw in result_str.lower() for kw in keywords_lower):
                        results.append({
                            "session_id": session_dir.name,
                            "file": str(result_file),
                            "tool_name": data.get('tool_name', 'unknown'),
                            "step": data.get('step', 0),
                            "result_preview": result_str[:500]
                        })

                        if len(results) >= max_results:
                            return results

                except (json.JSONDecodeError, IOError):
                    continue

        return results

    def get_session_overview(self, session_id: str) -> Dict:
        """
        Get overview of an archived session.

        Args:
            session_id: Session identifier

        Returns:
            Session overview dict
        """
        session_dir = self.archive_path / session_id
        if not session_dir.exists():
            return {"error": f"Session {session_id} not found"}

        overview = {
            "session_id": session_id,
            "path": str(session_dir)
        }

        # Read metadata
        metadata_file = session_dir / "metadata.json"
        if metadata_file.exists():
            with open(metadata_file, "r", encoding="utf-8") as f:
                overview["metadata"] = json.load(f)

        # Count messages
        messages_file = session_dir / "messages.jsonl"
        if messages_file.exists():
            with open(messages_file, "r", encoding="utf-8") as f:
                overview["message_count"] = sum(1 for _ in f)

        # Count tool results
        tool_dir = session_dir / "tool_results"
        if tool_dir.exists():
            overview["tool_result_count"] = len(list(tool_dir.glob("*.json")))

        return overview

    def list_sessions(self) -> List[Dict]:
        """
        List all archived sessions.

        Returns:
            List of session summaries
        """
        sessions = []

        for session_dir in self.archive_path.iterdir():
            if not session_dir.is_dir():
                continue

            metadata_file = session_dir / "metadata.json"
            if metadata_file.exists():
                with open(metadata_file, "r", encoding="utf-8") as f:
                    metadata = json.load(f)
                    sessions.append({
                        "session_id": session_dir.name,
                        "agent_name": metadata.get("agent_name", "unknown"),
                        "created_at": metadata.get("created_at", "unknown"),
                        "user_request": metadata.get("user_request", "")[:100]
                    })

        return sorted(
            sessions,
            key=lambda x: x.get("created_at", ""),
            reverse=True
        )

    def get_context_for_keywords(
        self,
        keywords: List[str],
        session_id: Optional[str] = None
    ) -> str:
        """
        Generate context string for keywords from archive.

        Args:
            keywords: Keywords to search
            session_id: Optional session to search

        Returns:
            Formatted context string
        """
        messages = self.search_messages(keywords, session_id, max_results=5)
        tool_results = self.search_tool_results(keywords, session_id, max_results=5)

        if not messages and not tool_results:
            return f"No archived content found for keywords: {keywords}"

        lines = [f"## Archived Context for: {', '.join(keywords)}\n"]

        if messages:
            lines.append("### Relevant Messages:")
            for msg in messages:
                lines.append(f"- [{msg['session_id']}] {msg['role']}: {msg['content'][:200]}...")
            lines.append("")

        if tool_results:
            lines.append("### Relevant Tool Results:")
            for tr in tool_results:
                lines.append(f"- [{tr['session_id']}] {tr['tool_name']} (step {tr['step']})")
                lines.append(f"  {tr['result_preview'][:150]}...")
            lines.append("")

        return "\n".join(lines)
