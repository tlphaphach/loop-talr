from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class WorldRules(BaseModel):
    """Genre-adaptive invariants enforced by the Python WorldStateReducer."""

    genre_mode: str = "general"
    narrative_pov: Literal["third_person", "first_person"] = "third_person"
    pov_character: str = ""
    allow_resurrection: bool = False
    strict_linear_timeline: bool = True
    unreliable_narrator: bool = False
    require_plot_threads: bool = True


class CharacterState(BaseModel):
    """Canonical character record tracked across scenes."""

    id: str
    name: str
    pronoun: str = ""
    aliases: list[str] = Field(default_factory=list)
    status: Literal["alive", "injured", "dead", "unknown"] = "alive"
    location: str = ""
    inventory: list[str] = Field(default_factory=list)
    known_facts: list[str] = Field(default_factory=list)


class StoryBible(BaseModel):
    """Immutable narrative bible synthesized before outline/prose generation."""

    premise: str = ""
    tone: str = ""
    world_rules: WorldRules = Field(default_factory=WorldRules)
    immutable_facts: list[str] = Field(default_factory=list)
    canonical_characters: list[CharacterState] = Field(default_factory=list)
    narrative_bridge: str = ""


class WorldState(BaseModel):
    """Current versioned world state snapshot after each scene."""

    time_marker: str = ""
    current_location: str = ""
    characters: dict[str, CharacterState] = Field(default_factory=dict)
    unique_items: dict[str, str] = Field(default_factory=dict)
    open_threads: list[str] = Field(default_factory=list)
    resolved_threads: list[str] = Field(default_factory=list)
    facts: list[str] = Field(default_factory=list)


class CharacterUpdate(BaseModel):
    """Incremental character state change proposed by the Delta Extractor."""

    id: str
    name: str = ""
    status: str | None = None
    location: str | None = None
    add_items: list[str] = Field(default_factory=list)
    remove_items: list[str] = Field(default_factory=list)
    new_knowledge: list[str] = Field(default_factory=list)
    evidence_quote: str = ""


class SceneDelta(BaseModel):
    """Single-pass post-scene summary and incremental state patch."""

    scene_summary: str = ""
    time_advance: str = ""
    location: str = ""
    entities_present: list[str] = Field(default_factory=list)
    character_updates: list[CharacterUpdate] = Field(default_factory=list)
    new_facts: list[str] = Field(default_factory=list)
    new_threads: list[str] = Field(default_factory=list)
    resolved_threads: list[str] = Field(default_factory=list)


class ContinuityResult(BaseModel):
    """Outcome of the 2-layer post-scene continuity gate."""

    passed: bool = True
    issues: list[str] = Field(default_factory=list)
    source: str = "deterministic"
