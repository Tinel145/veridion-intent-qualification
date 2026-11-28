"""Local dense retrieval with a persistent catalog embedding matrix."""

import hashlib
import os
import tempfile
from pathlib import Path
from threading import Lock


MODEL = 'BAAI/bge-small-en-v1.5'
DIMENSIONS = 384
CACHE = Path(__file__).resolve().parent / '.model-cache'


class SemanticUnavailable(ValueError):
    pass


def profile_text(company):
    fields = (
        ('Offerings', company.fields['offering']),
        ('Description', company.fields['description']),
        ('Industry', company.fields['industry'] + company.fields['secondary_industry']),
        ('Business model', company.fields['model']),
        ('Markets', company.fields['market']),
    )
    # Keep the description visible within the model's input window even on
    # extensive profiles while preserving salient offering phrases.
    lines = [company.name or 'Company', 'Country: ' + (company.country or 'unknown')]
    limits = {'Offerings': 650, 'Description': 850}
    for label, values in fields:
        if values:
            lines.append(label + ': ' + '; '.join(values)[:limits.get(label, 380)])
    return '\n'.join(lines)


class DenseIndex:
    def __init__(self, companies, cache_dir=CACHE):
        try:
            import numpy as np
            from fastembed import TextEmbedding
        except ImportError as error:
            raise SemanticUnavailable(
                'Install requirements.txt in this Python environment or pass --mode rules.'
            ) from error
        self.np = np
        self.lock = Lock()
        self.ids = [company.id for company in companies]
        documents = [profile_text(company) for company in companies]
        digest = hashlib.sha256(f'{MODEL}:profile-v1:'.encode())
        for id_, document in zip(self.ids, documents):
            digest.update(f'{id_}:{document}\0'.encode())
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            os.environ.setdefault('HF_XET_CACHE', str(cache_dir / 'xet'))
            self.encoder = TextEmbedding(model_name=MODEL, cache_dir=str(cache_dir), threads=2)
            self.vectors = self.load_vectors(cache_dir / f'{digest.hexdigest()}.npy', documents)
        except (OSError, ValueError, RuntimeError) as error:
            raise SemanticUnavailable(f'Cannot initialize the local semantic model: {error}') from error

    def load_vectors(self, target, documents):
        np = self.np
        try:
            matrix = np.load(target, allow_pickle=False)
            if matrix.shape == (len(documents), DIMENSIONS) and matrix.dtype == np.float32 and np.isfinite(matrix).all():
                return matrix
        except (OSError, ValueError, EOFError):
            pass
        matrix = (self.normalized(list(self.encoder.embed(documents, batch_size=32)))
                  if documents else np.empty((0, DIMENSIONS), dtype=np.float32))
        with tempfile.NamedTemporaryFile(dir=target.parent, suffix='.npy', delete=False) as temporary:
            pending = Path(temporary.name)
        try:
            np.save(pending, matrix, allow_pickle=False)
            os.replace(pending, target)
        finally:
            pending.unlink(missing_ok=True)
        return matrix

    def normalized(self, values):
        np = self.np
        vectors = np.asarray(values, dtype=np.float32)
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.maximum(lengths, 1e-12)

    def embed_queries(self, queries):
        # The embedding operation is shared across HTTP request threads.
        with self.lock:
            return self.normalized(list(self.encoder.query_embed(queries)))

    def scores(self, query):
        vector = self.embed_queries([query])[0]
        return dict(zip(self.ids, map(float, self.vectors @ vector)))


def dense_ranking(companies, scores):
    """Naive whole-catalog cosine ranking with the same entity deduplication."""
    seen = set()
    ranked = []
    for company in sorted(companies, key=lambda company: (-scores[company.id], company.id)):
        if company.entity_key not in seen:
            seen.add(company.entity_key)
            ranked.append(company.id)
    return ranked
