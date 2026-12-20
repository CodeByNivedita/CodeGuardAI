"""Local semantic index for code chunks.

Honest about what this is: a deterministic, offline, hashed term-projection
embedding — not a learned language model. It needs no network, no API key and
no model download, which is why it can run inside the existing privacy
boundary. It captures identifier overlap and sub-token similarity, which is
what repository retrieval actually needs, and it is paired with exact symbol
lookup and lexical scoring in the hybrid retriever.

FAISS is used when installed and the index is large enough to benefit;
otherwise NumPy, otherwise pure Python. All three produce the same ranking
for the same vectors, so behaviour never depends on what is installed.
"""
import hashlib
import math
import struct

from codeguard.memory.redaction import split_identifier

DIMENSIONS = 256
_FAISS_THRESHOLD = 2048
_PACK = struct.Struct("<%df" % DIMENSIONS)


def _buckets(term):
    """Two signed slots per term, guaranteed distinct.

    Two independent hashes would occasionally pick the same slot with opposite
    signs and cancel a single-term vector to zero — which made a rare but real
    class of query unsearchable. Deriving the second slot as a non-zero offset
    from the first makes self-cancellation impossible while keeping the
    collision-averaging benefit of two hashes.
    """
    digest = hashlib.blake2b(term.encode("utf-8"), digest_size=16,
                             person=b"codeguard-vec-1").digest()
    value = int.from_bytes(digest, "big")
    first = value % DIMENSIONS
    offset = 1 + ((value >> 16) % (DIMENSIONS - 1))
    second = (first + offset) % DIMENSIONS
    return ((first, 1.0 if (value >> 64) & 1 else -1.0),
            (second, 1.0 if (value >> 96) & 1 else -1.0))


def embed(terms, weights=None):
    """Project a term bag into a unit vector.

    Two hashes per term (signed) keep collisions from systematically inflating
    similarity. Weights let a caller emphasise symbol names over body tokens.
    """
    vector = [0.0] * DIMENSIONS
    if not terms:
        return tuple(vector)
    for term in terms:
        weight = 1.0 if weights is None else float(weights.get(term, 1.0))
        if weight == 0.0:
            continue
        # Sub-token parts let `takewhile` partially match `take`.
        pieces = split_identifier(term) or {term}
        share = weight / math.sqrt(len(pieces))
        for piece in pieces:
            for slot, sign in _buckets(piece):
                vector[slot] += sign * share
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0.0:
        return tuple(vector)
    return tuple(v / norm for v in vector)


def pack(vector):
    """Serialise a vector for storage. Fixed width, so a short blob is invalid."""
    if len(vector) != DIMENSIONS:
        raise ValueError("Unexpected vector width")
    return _PACK.pack(*vector)


def unpack(blob):
    if type(blob) not in (bytes, memoryview) or len(blob) != _PACK.size:
        raise ValueError("Unexpected vector blob")
    return _PACK.unpack(bytes(blob))


def cosine(left, right):
    """Both sides are unit vectors, so the dot product is the cosine."""
    return sum(a * b for a, b in zip(left, right))


class VectorIndex:
    """Ranks stored chunk vectors against a query vector.

    Deterministic tie-breaking by key keeps results stable across backends and
    across runs, which matters when the ranking is shown as evidence.
    """

    def __init__(self, backend=None):
        self._keys = []
        self._rows = []
        self._backend = backend
        self._faiss = None
        self._matrix = None

    def __len__(self):
        return len(self._keys)

    def add(self, key, vector):
        if len(vector) != DIMENSIONS:
            raise ValueError("Unexpected vector width")
        self._keys.append(key)
        self._rows.append(tuple(float(v) for v in vector))
        self._matrix = None
        self._faiss = None

    def _numpy(self):
        try:
            import numpy
        except ImportError:
            return None
        if self._matrix is None:
            self._matrix = numpy.asarray(self._rows, dtype="float32")
        return numpy

    def _build_faiss(self):
        if self._backend == "python" or len(self._keys) < _FAISS_THRESHOLD:
            return None
        try:
            import faiss  # type: ignore
        except ImportError:
            return None
        numpy = self._numpy()
        if numpy is None:
            return None
        if self._faiss is None:
            index = faiss.IndexFlatIP(DIMENSIONS)
            index.add(self._matrix)
            self._faiss = index
        return self._faiss

    def search(self, vector, limit=10, *, floor=0.0):
        """Return (key, score) best first. Scores below `floor` are dropped."""
        if not self._keys or limit <= 0:
            return []
        query = tuple(float(v) for v in vector)
        if self._backend == "python":
            scored = [(cosine(row, query), key) for key, row in zip(self._keys, self._rows)]
        else:
            numpy = self._numpy()
            if numpy is None:
                scored = [(cosine(row, query), key)
                          for key, row in zip(self._keys, self._rows)]
            else:
                index = self._build_faiss()
                if index is not None:
                    probe = numpy.asarray([query], dtype="float32")
                    scores, positions = index.search(probe, min(limit * 4, len(self._keys)))
                    scored = [(float(s), self._keys[int(p)])
                              for s, p in zip(scores[0], positions[0]) if p >= 0]
                else:
                    products = self._matrix @ numpy.asarray(query, dtype="float32")
                    scored = [(float(s), key) for key, s in zip(self._keys, products)]
        scored = [(score, key) for score, key in scored if score > floor]
        scored.sort(key=lambda pair: (-pair[0], str(pair[1])))
        return [(key, score) for score, key in scored[:limit]]

    @property
    def backend(self):
        """Which implementation would answer a search of the current size."""
        if self._backend == "python":
            return "python"
        if self._numpy() is None:
            return "python"
        return "faiss" if self._build_faiss() is not None else "numpy"
