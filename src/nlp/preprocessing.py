"""Text preprocessing for short student questions.

Steps (each can be switched off): spelling variants, grade letters, lowercase,
tokenise, drop punctuation, drop stop words (negations are kept), stemming.
SpellCorrector fixes typing mistakes against a known vocabulary.
"""
import re
from dataclasses import dataclass
from functools import lru_cache

from nltk.corpus import stopwords, wordnet
from nltk.stem import PorterStemmer
from nltk.tokenize import wordpunct_tokenize

# Negations change the meaning of a question, so they are never removed.
NEGATIONS = frozenset({"no", "not", "nor"})

# (pattern, replacement), applied case-insensitively.
VARIANTS = [
    (r"\bcan['’]t\b", "can not"),
    (r"\bwon['’]t\b", "will not"),
    (r"\bcannot\b", "can not"),
    (r"n['’]t\b", " not"),
    (r"['’](m|re|ve|ll|d|s)\b", ""),
    (r"\bwhats\b", "what"),
    (r"\bmid[\s-]+terms?\b", "midterm"),
    (r"\bmake[\s-]+up\b", "makeup"),
    (r"\bpre[\s-]+requisite", "prerequisite"),
    (r"\bpre[\s-]?reqs?\b", "prerequisite"),
    (r"\badd\s*(?:/|-|and)\s*drop\b", "add drop"),
    (r"\bcgpa\b", "gpa"),
    (r"\bgrade[\s-]+point[\s-]+average\b", "gpa"),
    (r"\badviser", "advisor"),
    (r"\benrol(?=\b|ment|s\b)", "enroll"),
    (r"\be-mail", "email"),
    (r"\bwi-fi\b", "wifi"),
]

# A capital letter is read as a grade only in these contexts, so the pronoun "I"
# and the article "a" are left alone. The replacement survives stop-word removal.
GRADE_PATTERNS = [
    re.compile(r"(?<!\w)([ABCD])([+-])(?![\w+-])"),
    re.compile(r"\b(?:[Aa]n?|[Gg]rades?(?: of)?|[Mm]arks? of)\s+([BCDFW])()(?![\w+-])"),
    re.compile(r"\b(?:[Aa]n|[Gg]rades?(?: of)?)\s+(A)()(?![\w+-])"),
    re.compile(r"\b(?:[Aa]n|[Gg]rades? of)\s+(I)()(?!\w)"),
    re.compile(r"\(([IDFW])()\)"),
    re.compile(r"\b([BCDFW])()(?=\s+(?:grade|mark)s?\b)"),
    re.compile(r"\b(?:[Gg]ot|[Gg]et|[Rr]eceived)\s+([BCDF])()(?![\w+-])"),
]
_SIGNS = {"+": "plus", "-": "minus", "": ""}

_stemmer = PorterStemmer()


@lru_cache(maxsize=1)
def load_stopwords():
    return frozenset(stopwords.words("english"))


def normalise_variants(text):
    for pattern, replacement in VARIANTS:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def _grade_token(match):
    letter, sign = match.group(1), match.group(2)
    before = match.string[match.start():match.start(1)].rstrip("(")
    return f"{before} grade_{letter.lower()}{_SIGNS[sign]} "


def mark_grades(text):
    """"I got a D" -> "I got a grade_d"."""
    for pattern in GRADE_PATTERNS:
        text = pattern.sub(_grade_token, text)
    return text


@dataclass(frozen=True)
class Preprocessor:
    variants: bool = True
    grades: bool = True
    lowercase: bool = True
    punctuation: bool = True
    stopwords: bool = True
    stemming: bool = True
    keep_words: frozenset = NEGATIONS

    def steps(self, text):
        """Return (step name, result) pairs, useful for teaching and debugging."""
        history = [("original", text)]
        if self.variants:
            text = normalise_variants(text)
            history.append(("variants", text))
        if self.grades:
            text = mark_grades(text)
            history.append(("grades", text))
        if self.lowercase:
            text = text.lower()
            history.append(("lowercase", text))
        tokens = wordpunct_tokenize(text)
        history.append(("tokenise", tokens))
        if self.punctuation:
            tokens = [t for t in tokens if any(c.isalnum() for c in t)]
            history.append(("punctuation", tokens))
        if self.stopwords:
            unwanted = load_stopwords() - self.keep_words
            tokens = [t for t in tokens if t.lower() not in unwanted]
            history.append(("stopwords", tokens))
        if self.stemming:
            tokens = [_stemmer.stem(t, to_lowercase=False) for t in tokens]
            history.append(("stemming", tokens))
        return history

    def __call__(self, text):
        return self.steps(text)[-1][1]


@lru_cache(maxsize=20000)
def is_english_word(word):
    return word in load_stopwords() or wordnet.morphy(word) is not None


def edit_distance(a, b):
    """Damerau-Levenshtein distance (insert, delete, substitute, swap neighbours)."""
    previous2, previous = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        current = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1,
                             previous[j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                current[j] = min(current[j], previous2[j - 2] + 1)
        previous2, previous = previous, current
    return previous[-1]


class SpellCorrector:
    """Replace a word that is neither in our vocabulary nor an English word with
    the closest vocabulary word (1 edit for 4-7 letters, 2 edits for longer ones).
    Real words such as "flight" are never changed into "fight".
    """

    def __init__(self, texts):
        self.counts, self._fixed = {}, {}
        for text in texts:
            for word in re.findall(r"[a-z]+", normalise_variants(text).lower()):
                self.counts[word] = self.counts.get(word, 0) + 1

    def correct_word(self, word):
        if word not in self._fixed:
            self._fixed[word] = self._closest(word)
        return self._fixed[word]

    def _closest(self, word):
        if len(word) < 4 or word in self.counts or is_english_word(word):
            return word
        limit = 1 if len(word) < 8 else 2
        candidates = []
        for known, count in self.counts.items():
            if len(known) >= 3 and abs(len(known) - len(word)) <= limit:
                distance = edit_distance(word, known)
                if distance <= limit:
                    candidates.append((distance, known[0] != word[0], -count, known))
        return min(candidates)[-1] if candidates else word

    def __call__(self, text):
        def replace(match):
            word = match.group(0)
            fixed = self.correct_word(word.lower())
            return word if fixed == word.lower() else fixed

        return re.sub(r"(?<![\w'])[A-Za-z]+(?![\w'])", replace, normalise_variants(text))
