"""Versioned prompt templates for the two roles (analyse a question, read a chunk).

A template is identified by its content hash (``sha256``), which goes into every cache key and, later, into run manifests. Templates
take named fields written ``<<name>>`` (not ``{}``, so JSON braces in the instructions need no escaping). Rendering is strict: the
fields supplied must be exactly the fields the template declares, and none may contain a marker of its own.

Inputs to the model are limited to what the research design allows a system to see: the question text, a chunk's public text and the
public attribute vocabulary. Nothing else can be rendered, because nothing else is a field.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Sequence, Tuple

from ebr.common import canonical
from ebr.llm.types import LLMError, LLMRequest, make_request

__all__ = ["PromptTemplate", "AttributeSpec", "ANALYSE_V1", "READ_V1", "format_attributes"]

_MARKER = re.compile(r"<<([a-z_]+)>>")


@dataclass(frozen=True)
class AttributeSpec:
    """One attribute of the public vocabulary: the id the model must answer with, a description, and a short phrase for follow-up queries."""

    attribute_id: str
    description: str
    phrase: str

    def __post_init__(self) -> None:
        for name in ("attribute_id", "description", "phrase"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or "\n" in value:
                raise LLMError("ATTRIBUTE", f"{name} must be a non-empty single-line string, got {value!r}")


def format_attributes(attributes: Sequence[AttributeSpec]) -> str:
    return "\n".join(f"- {a.attribute_id}: {a.description}" for a in sorted(attributes, key=lambda a: a.attribute_id))


@dataclass(frozen=True)
class PromptTemplate:
    name: str  # e.g. "analyse.v1": the version is part of the name
    role: str
    system: str
    user: str
    fields: Tuple[str, ...]
    max_tokens: int

    def __post_init__(self) -> None:
        declared = tuple(sorted(set(_MARKER.findall(self.user))))
        if declared != tuple(sorted(self.fields)):
            raise LLMError("PROMPT", f"{self.name}: declared fields {list(self.fields)} differ from the markers {list(declared)} in the text")
        if _MARKER.search(self.system):
            raise LLMError("PROMPT", f"{self.name}: the system text takes no fields")

    @property
    def sha256(self) -> str:
        return canonical.sha256_canonical({"name": self.name, "role": self.role, "system": self.system, "user": self.user,
                                           "fields": list(self.fields), "max_tokens": self.max_tokens})

    def render(self, values: Mapping[str, str], *, temperature_milli: int = 0) -> LLMRequest:
        if sorted(values) != sorted(self.fields):
            raise LLMError("PROMPT", f"{self.name}: expected fields {sorted(self.fields)}, got {sorted(values)}")
        for key, value in values.items():
            if not isinstance(value, str) or _MARKER.search(value):
                raise LLMError("PROMPT", f"{self.name}: field {key!r} must be a string without template markers")
        text = self.user
        for key in self.fields:
            text = text.replace(f"<<{key}>>", values[key])
        return make_request(self.role, self.name, self.sha256, self.system, text, values, max_tokens=self.max_tokens, temperature_milli=temperature_milli)


ANALYSE_V1 = PromptTemplate(
    name="analyse.v1", role="analyse", max_tokens=200, fields=("attributes", "question"),
    system=("You read a question about an organisation's systems and identify what it asks about. "
            "Answer with one JSON object and nothing else: no prose, no markdown."),
    user=("Question: <<question>>\n\n"
          "Attributes (use exactly one id, or null if none fits):\n<<attributes>>\n\n"
          "Return {\"subject\": <the name of the entity the question asks about, copied exactly as written in the question, or null>, "
          "\"attribute\": <one attribute id from the list, or null>}."),
)

READ_V1 = PromptTemplate(
    name="read.v1", role="read", max_tokens=1200, fields=("attributes", "chunk"),
    system=("You extract facts that a text states explicitly. Use only the text given. "
            "Answer with one JSON object and nothing else: no prose, no markdown."),
    user=("Text:\n<<chunk>>\n\n"
          "Attributes (use exactly these ids):\n<<attributes>>\n\n"
          "List every statement in the text that gives the value of one of these attributes for a named entity. "
          "Return {\"statements\": [{\"subject\": <the entity name exactly as written in the sentence>, \"attribute\": <attribute id>, "
          "\"value\": <the value exactly as written in the sentence>, \"quote\": <the whole sentence, copied exactly from the text>}]}. "
          "Return {\"statements\": []} if there is none. Do not infer anything the text does not state."),
)
