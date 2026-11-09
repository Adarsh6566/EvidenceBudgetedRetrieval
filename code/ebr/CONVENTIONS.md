# Implementation conventions (K1)

These record choices made where the M1 contracts are silent or ambiguous. They are implementation
conventions, not design or owner decisions, and they change no approved semantics. If a design document
later says otherwise, the document wins and the code and tests here change with it. Each row names the
contract text, what it leaves open, and where the convention is pinned by a test.

| # | Contract text | What it leaves open | Convention | Pinned by |
|---|---|---|---|---|
| 1 | Gen section 4.2: "Tabs are converted to spaces before hashing." | the number of spaces | one U+0020 per tab | T-U4 |
| 2 | Gen section 4.2: "no trailing whitespace on any line" | which characters count as whitespace | strip trailing U+0020 only (tabs are already spaces); NBSP and other Unicode spaces are content and are kept | T-U4 |
| 3 | Gen section 4.2: "exactly one final newline" | empty text | read literally: empty text normalises to `"\n"` | T-U4 |
| 4 | Gen section 3.2: `shuffle` is "Fisher-Yates, from the last index down, `j = randbelow(i + 1)`" | whether index 0 is drawn | iterate `i = len-1 .. 1`; index 0 draws nothing. This changes the word consumption of every later draw, so it is frozen. | T-U6 (reference vectors) |
| 5 | Gen section 3.2: `randbelow` draws until `w < floor(2^64/n)*n` | `n = 1` | follows the text literally: still consumes one word | T-U6 |
| 6 | WM section 2: ids are "salted SHA-256 of" the key (or of doc_id, ordinal, chunk-text hash) | byte layout, salt position, tuple encoding | `SHA256(salt \|\| for each part: 8-byte big-endian length \|\| UTF-8 bytes)`, hex truncated to 12 or 16 | T-U22 (known answers) |
| 7 | Gen section 4.2: offsets "index the NFC string by code points"; Val T-U4: "code-point offsets are preserved through normalisation" | what "preserved" means when NFC changes the code-point count | offsets index the string returned by `normalise_text`; normalisation is idempotent; it is not compositional across concatenation, so spans are computed on the final normalised document | T-U4 |
| 8 | Gen section 4.3 and Val T-U7 list forbidden constructs | exact rule set | the lint covers T-U7's list and Gen section 4.3: imports of `random`, `numpy.random`, `uuid`, `time`, `locale`; clock reads; unsorted `os.listdir`; `hash()`; float literals, `float()` and true division outside `questions/bm25_min.py`; iteration over a set | T-U7 |

Python minimum version: 3.11. See `pyproject.toml` for the rationale and the reproducible environment.
