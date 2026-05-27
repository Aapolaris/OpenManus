"""
Memory Module - Three-layer context memory system

Layer 1: Active Memory - Context window (compressed at 70% threshold)
Layer 2: Archive Memory - File system storage with keyword search
Layer 3: Long-term Memory - Notes system (semi-automatic)
"""

from app.memory.active_memory import ActiveMemory
from app.memory.archiver import ConversationArchiver
from app.memory.compressor import ContextCompressor
from app.memory.notes import NotesManager, NoteSuggestion
from app.memory.searcher import ArchiveSearcher

__all__ = [
    "ActiveMemory",
    "ConversationArchiver",
    "ContextCompressor",
    "NotesManager",
    "NoteSuggestion",
    "ArchiveSearcher",
]
