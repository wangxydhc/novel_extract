from dataclasses import dataclass
import os
from dotenv import load_dotenv

load_dotenv()


@dataclass
class Config:
    # Models
    extract_model: str = "claude-haiku-4-5"
    profile_model: str = "claude-sonnet-4-6"

    # Text processing
    chunk_size: int = 4000
    chunk_overlap: int = 200
    max_chapter_chars: int = 6000

    # Context management
    accumulated_summary_max: int = 1500

    # Profile output
    profile_max_chars: int = 8000
    character_log_max: int = 80000

    # API retry
    max_retries: int = 3

    # Output
    output_dir: str = "output"

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            extract_model=os.getenv("EXTRACT_MODEL", cls.extract_model),
            profile_model=os.getenv("PROFILE_MODEL", cls.profile_model),
            chunk_size=int(os.getenv("CHUNK_SIZE", cls.chunk_size)),
            chunk_overlap=int(os.getenv("CHUNK_OVERLAP", cls.chunk_overlap)),
            max_chapter_chars=int(os.getenv("MAX_CHAPTER_CHARS", cls.max_chapter_chars)),
            accumulated_summary_max=int(os.getenv("ACCUMULATED_SUMMARY_MAX", cls.accumulated_summary_max)),
            profile_max_chars=int(os.getenv("PROFILE_MAX_CHARS", cls.profile_max_chars)),
            character_log_max=int(os.getenv("CHARACTER_LOG_MAX", cls.character_log_max)),
            output_dir=os.getenv("OUTPUT_DIR", cls.output_dir),
        )
