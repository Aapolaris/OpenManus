"""
Layer 1: Active Memory - Context window management

Manages messages within the context window, with automatic compression
when token usage reaches the threshold (default 70%).
"""

from typing import List, Optional
from pydantic import BaseModel, Field
import uuid


class ActiveMemory(BaseModel):
    """
    Active Memory: Manages data within the context window.

    Features:
    - Token counting and threshold monitoring
    - Compression summary storage
    """

    # Core messages in context window
    messages: List = Field(default_factory=list)

    # Compression summary (generated when threshold reached)
    compressed_summary: Optional[str] = None
    compression_step: int = 0

    # Token management
    current_tokens: int = 0
    max_tokens: int = Field(default=128000)  # Default for GPT-4 class models

    # Compression threshold (70% of max_tokens)
    compression_threshold: float = 0.7

    # Session tracking
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])

    # Number of recent messages to keep during compression
    keep_recent_count: int = 10

    class Config:
        arbitrary_types_allowed = True

    @property
    def token_usage_ratio(self) -> float:
        """Current token usage as ratio of max_tokens"""
        if self.max_tokens == 0:
            return 0.0
        return self.current_tokens / self.max_tokens

    @property
    def should_compress(self) -> bool:
        """Check if compression threshold has been reached"""
        return self.token_usage_ratio >= self.compression_threshold

    def get_compression_context(self) -> str:
        """Generate context from compressed summary"""
        if self.compressed_summary:
            return f"## Conversation Summary\n{self.compressed_summary}"
        return ""

    def update_token_count(self, tokens: int) -> None:
        """Update current token count"""
        self.current_tokens = tokens

    def reset_compression(self) -> None:
        """Reset compression state after successful compression"""
        self.compressed_summary = None
        self.compression_step = 0
