"""Project configuration: every model name and path lives here.

Switching models must be a one-line change in this file. Add your own
settings (chunk size, number of passages, ...) here too, not in other files.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Models served by the local Ollama server (pull them first, see README).
CHAT_MODEL = "llama3.2:3b"
EMBED_MODEL = "nomic-embed-text"  # embeddings only; chat models can't embed
OLLAMA_URL = "http://localhost:11434"

# Model and tool-loop settings: safe starting values; change them if you have a reason.
# Pass NUM_CTX, NUM_PREDICT and TEMPERATURE to ChatOllama; MAX_ROUNDS is for your tool loop (requirement 2).
NUM_CTX = 8192      # context window in tokens. Ollama's default is much smaller (often 4096;
                    # see it with "ollama ps"), and a prompt that doesn't fit is cut off from the start without warning.
NUM_PREDICT = 1024  # most tokens in one reply; stops a small model that keeps generating without end.
TEMPERATURE = 0     # 0 = always the most likely next word, so reruns give nearly the same answers.
MAX_ROUNDS = 10     # most model calls for one question; then the tool loop stops and says so.
DATA_AS_OF = "11 January 2027"
CURRENT_TERM = "Spring 2027"
RETRIEVAL_K = 5
# All algorithms use the required InMemoryVectorStore, not another database.
RETRIEVAL_ALGORITHM = "hybrid"  # "similarity", "mmr", or dense + BM25 + RRF
RETRIEVAL_FETCH_K = 20       # Candidate pool per hybrid ranker, or before MMR.
RETRIEVAL_LAMBDA_MULT = 0.8  # 1 = relevance only; lower values favor diversity.
BM25_K1 = 1.2
BM25_B = 0.75
RRF_CONSTANT = 60
RRF_DENSE_WEIGHT = 1.0
RRF_LEXICAL_WEIGHT = 1.0
RETRIEVAL_PRESERVE_COURSE_CODES = True
# 'transition' (submission): client lookup cues, a rebuilt evidence view for the final call and
# deterministic citation formatting. 'baseline': the plain loop with the same system prompt.
ADVISING_MODE = 'transition'
ENABLE_RECORD_CHECKS = True  # Source-derived record comparisons are passed to the model as evidence.

# Data
DATA_DIR = ROOT / "data"
REGULATIONS_DIR = DATA_DIR / "regulations"
STUDENTS_FILE = DATA_DIR / "students.json"
COURSES_FILE = DATA_DIR / "courses.json"
QUESTIONS_FILE = DATA_DIR / "questions.csv"
EXPECTED_FILE = DATA_DIR / "expected.csv"

# Outputs
VECTOR_STORE_FILE = ROOT / "vectorstore.json"  # InMemoryVectorStore saved with dump()
INDEX_ARTIFACT_DIR = ROOT / "artifacts" / "index"
CHUNKS_FILE = INDEX_ARTIFACT_DIR / "chunks.jsonl"
INDEX_REPORT_FILE = INDEX_ARTIFACT_DIR / "report.json"
CHAT_TRACE_FILE = ROOT / "artifacts" / "chat-traces.jsonl"

# Structure first; sizes are characters, not tokens. Tables remain intact.
CHUNK_MAX_CHARS = 2400
CHUNK_OVERLAP_CHARS = 200
EMBED_BATCH_SIZE = 16
ANSWERS_FILE = ROOT / "answers.jsonl"

# Commercial price list for the cost estimate in batch mode.
PRICES_FILE = ROOT / "prices.json"
PRICE_MODEL = None  # None = the "default" model in prices.json
